
# ============================================================
# 智能选股助手 V5.0
# 全市场扫描引擎
# ============================================================

import os
import json
import time
import multiprocessing
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import (
    ProcessPoolExecutor,
    wait,
    FIRST_COMPLETED,
)

import pandas as pd

from config import (
    PRICE_LIMIT,
    MIN_DAILY_BARS,
    MIN_WEEKLY_BARS,
    MIN_SCORE,
    MIN_PATTERN_SCORE,
    MIN_CORE_PATTERNS,
    MIN_CONFIRM_SIGNALS,
    MIN_WEEKLY_SCORE,
    MAX_RESULTS,
    MAX_WORKERS,
    MAX_PENDING,
    PROGRESS_INTERVAL,
    RESULT_DIR,
    HISTORY_DIR,
    CSV_FILE,
    JSON_FILE,
    STATUS_FILE,
    CSV_ENCODING,
    JSON_ENCODING,
    SAVE_EMPTY_RESULTS,
    USE_ATOMIC_SAVE,
    SAVE_SCAN_HISTORY,
    INCLUDE_SCAN_DETAILS,
    GRADE_A_SCORE,
    GRADE_B_SCORE,
    GRADE_C_SCORE,
)

from scanner.market import (
    get_stock_list,
    get_daily_data,
    login_baostock,
    logout_baostock,
)

from scanner.indicators import calculate_indicators
from scanner.patterns import detect_patterns
from scanner.scoring import calculate_score


VERSION = "V6.1"
CHINA_TZ = ZoneInfo("Asia/Shanghai")
WORKER_READY = False


# ============================================================
# 基础工具
# ============================================================

def china_now():
    return datetime.now(CHINA_TZ)


def log(message):
    print(
        f"[V6.1][PID:{os.getpid()}] {message}",
        flush=True
    )


def safe_float(value, digits=3):
    try:
        number = float(value)

        if pd.isna(number):
            return None

        return round(number, digits)

    except (TypeError, ValueError, OverflowError):
        return None


def safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


# ============================================================
# 状态保存
# ============================================================

def save_status(status):
    RESULT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    status["version"] = VERSION
    status["updated_at"] = china_now().isoformat()

    temp = str(STATUS_FILE) + ".tmp"

    with open(
        temp,
        "w",
        encoding=JSON_ENCODING
    ) as file:
        json.dump(
            status,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(
        temp,
        STATUS_FILE
    )


# ============================================================
# 工作进程初始化
# ============================================================

def worker_init():
    global WORKER_READY

    # Retry transient provider connection failures before failing the pool.
    last_error = None
    for attempt in range(3):
        try:
            WORKER_READY = bool(login_baostock())
            if WORKER_READY:
                log("行情接口登录成功")
                return
            last_error = "Baostock 登录返回失败"
        except Exception as exc:
            last_error = str(exc)
            log(f"工作进程登录第{attempt + 1}次失败：{exc}")

        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))

    WORKER_READY = False
    raise RuntimeError(f"Baostock 行情接口登录失败：{last_error}")


# ============================================================
# 日线转换周线
# ============================================================

def calculate_weekly(df):

    if df is None or df.empty:
        return pd.DataFrame()

    required = [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]

    if not all(
        column in df.columns
        for column in required
    ):
        return pd.DataFrame()

    data = df[required].copy()

    # Market data is already normalized by clean_daily_data().
    # Convert only when a caller supplies unnormalized input.
    if not pd.api.types.is_datetime64_any_dtype(data["date"]):
        data["date"] = pd.to_datetime(
            data["date"],
            errors="coerce"
        )

    for column in [
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]:
        if not pd.api.types.is_numeric_dtype(data[column]):
            data[column] = pd.to_numeric(
                data[column],
                errors="coerce"
            )

    data = data.dropna(
        subset=["date", "close", "volume"]
    )

    data = data.sort_values("date")

    data = data.drop_duplicates(
        "date",
        keep="last"
    )

    if data.empty:
        return pd.DataFrame()

    weekly = (
        data.set_index("date")
        .resample("W-FRI")
        .agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        })
        .dropna(subset=["close"])
    )

    today = china_now().date()

    current_week_start = pd.Timestamp(
        today - timedelta(
            days=today.weekday()
        )
    )

    weekly = weekly.loc[
        weekly.index < current_week_start
    ].copy()

    for period in (5, 10, 20):
        weekly[f"MA{period}"] = (
            weekly["close"]
            .rolling(
                window=period,
                min_periods=period
            )
            .mean()
        )

    return weekly


# ============================================================
# 单只股票扫描
# ============================================================

def scan_one_stock(stock):

    code, name = stock

    try:

        if not WORKER_READY:
            return None, f"{code} 行情接口未登录"

        df = get_daily_data(code)

        if df is None or len(df) < MIN_DAILY_BARS:
            return None, None

        # Apply the configured price ceiling before rolling indicators.
        # The eligibility rule is unchanged; this skips unnecessary CPU work.
        raw_close = safe_float(df.iloc[-1].get("close"), 4)
        if raw_close is None or raw_close <= 0 or raw_close > PRICE_LIMIT:
            return None, None

        df = calculate_indicators(df)

        if df is None or df.empty:
            return None, None

        latest = df.iloc[-1]
        close = safe_float(latest.get("close"), 4)

        if close is None or close <= 0 or close > PRICE_LIMIT:
            return None, None

        weekly = calculate_weekly(df)

        if len(weekly) < MIN_WEEKLY_BARS:
            return None, None

        weekly_valid = weekly.dropna(
            subset=[
                "close",
                "MA5",
                "MA10",
                "MA20",
            ]
        )

        if weekly_valid.empty:
            return None, None

        wlast = weekly_valid.iloc[-1]

        pattern = detect_patterns(df)

        score = calculate_score(
            df,
            pattern,
            weekly
        )

        total_score = safe_int(score.get("综合评分", 0))
        pattern_score = safe_int(pattern.get("形态评分", 0))
        core_patterns = safe_int(pattern.get("核心形态数量", 0))
        confirm_signals = safe_int(pattern.get("确认信号数量", 0))
        weekly_score = safe_int(score.get("周线评分", 0))

        # Strict quality gate: a high numeric score alone is insufficient.
        # Require a real chart setup plus multi-timeframe confirmation.
        if (
            total_score < MIN_SCORE
            or pattern_score < MIN_PATTERN_SCORE
            or core_patterns < MIN_CORE_PATTERNS
            or confirm_signals < MIN_CONFIRM_SIGNALS
            or weekly_score < MIN_WEEKLY_SCORE
        ):
            return None, None

        # Reject materially extended prices to reduce late breakout chasing.
        ma20_value = safe_float(latest.get("MA20"), 4)
        if ma20_value is None or ma20_value <= 0:
            return None, None
        extension_pct = (close / ma20_value - 1) * 100
        if extension_pct > 15:
            return None, None

        if total_score >= GRADE_A_SCORE:
            grade = "A"
        elif total_score >= GRADE_B_SCORE:
            grade = "B"
        elif total_score >= GRADE_C_SCORE:
            grade = "C"
        else:
            grade = "D"

        score_notes = score.get(
            "评分说明",
            []
        )

        if isinstance(score_notes, list):
            score_notes = "；".join(
                str(item)
                for item in score_notes
            )

        pattern_notes = pattern.get(
            "形态说明",
            []
        )

        if isinstance(pattern_notes, list):
            pattern_notes = "、".join(
                str(item)
                for item in pattern_notes
            )

        result = {
            "代码": code,
            "名称": name,

            "日期": pd.Timestamp(
                latest["date"]
            ).strftime("%Y-%m-%d"),

            "收盘价": safe_float(close, 2),

            "MA5": safe_float(latest.get("MA5")),
            "MA10": safe_float(latest.get("MA10")),
            "MA20": safe_float(latest.get("MA20")),
            "MA30": safe_float(latest.get("MA30")),
            "MA60": safe_float(latest.get("MA60")),

            "周收盘价": safe_float(wlast.get("close")),
            "周MA5": safe_float(wlast.get("MA5")),
            "周MA10": safe_float(wlast.get("MA10")),
            "周MA20": safe_float(wlast.get("MA20")),

            "均线粘合度": safe_float(
                latest.get("均线粘合度"),
                2
            ),

            "成交量比": safe_float(
                latest.get("量比"),
                2
            ),

            "综合评分": total_score,

            "趋势评分": score.get("趋势评分", 0),
            "量价评分": score.get("量价评分", 0),
            "形态评分": score.get("形态评分", 0),
            "核心形态数量": core_patterns,
            "确认信号数量": confirm_signals,
            "位置评分": score.get("位置评分", 0),
            "周线评分": score.get("周线评分", 0),

            "评级": grade,
            "评分说明": score_notes,
            "形态": pattern_notes,

            "形态详情": (
                pattern
                if INCLUDE_SCAN_DETAILS
                else {}
            ),
        }

        return result, None

    except Exception as exc:

        log(
            f"扫描异常：{code} {name}：{exc}"
        )

        return None, f"{code} {name}：{exc}"


# ============================================================
# 结果保存
# ============================================================

RESULT_COLUMNS = [
    "代码",
    "名称",
    "日期",
    "收盘价",
    "MA5",
    "MA10",
    "MA20",
    "MA30",
    "MA60",
    "周收盘价",
    "周MA5",
    "周MA10",
    "周MA20",
    "均线粘合度",
    "成交量比",
    "综合评分",
    "趋势评分",
    "量价评分",
    "形态评分",
    "核心形态数量",
    "确认信号数量",
    "位置评分",
    "周线评分",
    "评级",
    "评分说明",
    "形态",
    "形态详情",
]


def atomic_save_csv(df, path):

    path = str(path)
    temp = path + ".tmp"

    df.to_csv(
        temp,
        index=False,
        encoding=CSV_ENCODING
    )

    os.replace(temp, path)


def atomic_save_json(df, path):

    path = str(path)
    temp = path + ".tmp"

    content = df.to_json(
        orient="records",
        force_ascii=False,
        indent=2
    )

    with open(
        temp,
        "w",
        encoding=JSON_ENCODING
    ) as file:
        file.write(content)

    os.replace(temp, path)


def save_results(results):

    RESULT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    HISTORY_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    df = pd.DataFrame(results)

    if df.empty:
        df = pd.DataFrame(
            columns=RESULT_COLUMNS
        )

    else:
        df = df.sort_values(
            by=["综合评分", "形态评分", "周线评分", "成交量比"],
            ascending=[False, False, False, False],
        ).reset_index(drop=True)

        # The user-facing shortlist is deliberately capped at ten names.
        # Do not pad the list: fewer than three is preferable to weak setups.
        df = df.head(MAX_RESULTS).reset_index(drop=True)

    if SAVE_EMPTY_RESULTS or not df.empty:

        if USE_ATOMIC_SAVE:

            atomic_save_csv(
                df,
                CSV_FILE
            )

            atomic_save_json(
                df,
                JSON_FILE
            )

        else:

            df.to_csv(
                CSV_FILE,
                index=False,
                encoding=CSV_ENCODING
            )

            with open(
                JSON_FILE,
                "w",
                encoding=JSON_ENCODING
            ) as file:
                file.write(
                    df.to_json(
                        orient="records",
                        force_ascii=False,
                        indent=2
                    )
                )

    if SAVE_SCAN_HISTORY:

        stamp = china_now().strftime(
            "%Y%m%d_%H%M%S"
        )

        history_file = (
            HISTORY_DIR
            / f"scan_{stamp}.csv"
        )

        df.to_csv(
            history_file,
            index=False,
            encoding=CSV_ENCODING
        )

    log(
        f"结果保存完成，入选数量：{len(df)}"
    )

    return df


# ============================================================
# 全市场扫描主程序
# ============================================================

def main():

    start_time = time.time()

    results = []
    failed = 0
    completed = 0
    total = 0

    log("=" * 55)
    log("智能选股助手 V6.1 启动")
    log(f"收盘价上限：{PRICE_LIMIT}元")
    log(f"最低评分：{MIN_SCORE}")
    log(f"工作进程：{MAX_WORKERS}")
    log("日线 + 周线联合分析：已启用")
    log("全市场扫描：已启用")
    log("=" * 55)

    save_status({
        "status": "running",
        "progress": 0,
        "total": 0,
        "completed": 0,
        "selected": 0,
        "failed": 0,
        "message": "正在获取股票列表",
        "started_at": china_now().isoformat(),
    })

    try:

        log("开始获取沪深主板股票列表")

        stocks = get_stock_list()

        if not stocks:
            raise RuntimeError(
                "获取股票列表失败，请检查行情接口"
            )

        total = len(stocks)

        log(f"待扫描股票：{total}只")

        save_status({
            "status": "running",
            "progress": 0,
            "total": total,
            "completed": 0,
            "selected": 0,
            "failed": 0,
            "message": "股票列表获取成功，准备扫描",
        })

        max_workers = max(
            1,
            safe_int(MAX_WORKERS, 3)
        )

        max_pending = max(
            max_workers,
            safe_int(MAX_PENDING, 12)
        )

        progress_interval = max(
            1,
            safe_int(PROGRESS_INTERVAL, 50)
        )

        stock_iter = iter(stocks)

        # The API starts scans from a background thread. Use spawn instead of
        # forking a multithreaded web server process (which can inherit locked
        # sockets/locks and hang unpredictably).
        with ProcessPoolExecutor(
            max_workers=max_workers,
            initializer=worker_init,
            mp_context=multiprocessing.get_context("spawn"),
        ) as executor:

            pending = {}

            # 首批任务
            for _ in range(
                min(max_pending, total)
            ):

                stock = next(
                    stock_iter,
                    None
                )

                if stock is None:
                    break

                future = executor.submit(
                    scan_one_stock,
                    stock
                )

                pending[future] = stock

            log(
                f"扫描进程启动：{max_workers}个工作进程"
            )

            while pending:

                done, _ = wait(
                    list(pending.keys()),
                    timeout=20,
                    return_when=FIRST_COMPLETED,
                )

                if not done:

                    elapsed = round(
                        time.time() - start_time,
                        1
                    )

                    progress = round(
                        completed / total * 100,
                        1
                    )

                    save_status({
                        "status": "running",
                        "progress": progress,
                        "total": total,
                        "completed": completed,
                        "selected": len(results),
                        "failed": failed,
                        "message": "正在获取行情并分析股票",
                        "elapsed_seconds": elapsed,
                    })

                    continue

                for future in done:

                    stock = pending.pop(future)

                    completed += 1

                    try:

                        result, error = future.result()

                        if result is not None:
                            results.append(result)

                        if error:
                            failed += 1
                            log(error)

                    except Exception as exc:

                        failed += 1

                        log(
                            f"任务失败：{stock[0]} {exc}"
                        )

                    # 持续补充新任务
                    next_stock = next(
                        stock_iter,
                        None
                    )

                    if next_stock is not None:

                        new_future = executor.submit(
                            scan_one_stock,
                            next_stock
                        )

                        pending[new_future] = next_stock

                    # 定期更新扫描进度
                    if (
                        completed % progress_interval == 0
                        or completed == total
                    ):

                        elapsed = round(
                            time.time() - start_time,
                            1
                        )

                        progress = round(
                            completed / total * 100,
                            1
                        )

                        log(
                            f"进度：{completed}/{total} "
                            f"({progress}%) "
                            f"入选：{len(results)} "
                            f"失败：{failed} "
                            f"耗时：{elapsed}秒"
                        )

                        save_status({
                            "status": "running",
                            "progress": progress,
                            "total": total,
                            "completed": completed,
                            "selected": len(results),
                            "failed": failed,
                            "message": "正在扫描全市场",
                            "elapsed_seconds": elapsed,
                        })

        # 保存最终结果
        log("全部股票扫描结束，正在保存结果")

        df = save_results(results)

        elapsed = round(
            time.time() - start_time,
            2
        )

        save_status({
            "status": "success",
            "progress": 100,
            "total": total,
            "completed": completed,
            "selected": len(df),
            "failed": failed,
            "elapsed_seconds": elapsed,
            "message": "扫描完成",
            "result_csv": str(CSV_FILE),
            "result_json": str(JSON_FILE),
        })

        log("=" * 55)
        log("V6.1 全市场扫描完成")
        log(f"扫描总数：{total}")
        log(f"完成数量：{completed}")
        log(f"入选数量：{len(df)}")
        log(f"失败数量：{failed}")
        log(f"运行耗时：{elapsed}秒")
        log(f"结果文件：{CSV_FILE}")
        log("=" * 55)

        return df

    except Exception as exc:

        log(f"扫描程序发生错误：{exc}")

        save_status({
            "status": "failed",
            "progress": 0,
            "total": total,
            "completed": completed,
            "selected": len(results),
            "failed": failed,
            "message": str(exc),
        })

        raise

    finally:

        try:
            logout_baostock()
        except Exception:
            pass


if __name__ == "__main__":
    main()
