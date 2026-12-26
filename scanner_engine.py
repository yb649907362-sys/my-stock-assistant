
# =====================================================
# 智能选股助手 V4.0
# 扫描引擎 - 稳定调度优化版
# =====================================================

import os
import json
import time
import signal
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
)

from scanner.indicators import calculate_indicators
from scanner.patterns import detect_patterns
from scanner.scoring import calculate_score


WORKER_READY = False
CHINA_TZ = ZoneInfo("Asia/Shanghai")
LOGIN_TIMEOUT_SECONDS = 20


# =====================================================
# 基础工具
# =====================================================

def log(message):
    print(
        f"[PID:{os.getpid()}] {message}",
        flush=True
    )


def china_now():
    return datetime.now(CHINA_TZ)


def safe_float(value, digits=3):
    try:
        number = float(value)

        if pd.isna(number):
            return None

        return round(number, digits)

    except (TypeError, ValueError, OverflowError):
        return None


# =====================================================
# 工作进程初始化
# =====================================================

def login_timeout_handler(signum, frame):
    raise TimeoutError("Baostock登录超过20秒")


def worker_init():
    global WORKER_READY

    WORKER_READY = False

    log("工作进程启动，准备登录行情接口")

    try:
        if hasattr(signal, "SIGALRM"):
            signal.signal(
                signal.SIGALRM,
                login_timeout_handler
            )
            signal.alarm(LOGIN_TIMEOUT_SECONDS)

        WORKER_READY = bool(login_baostock())

    except Exception as e:
        WORKER_READY = False
        log(f"工作进程登录异常：{e}")

    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)

    if WORKER_READY:
        log("行情接口登录成功")
    else:
        log("警告：行情接口登录失败")


# =====================================================
# 日线转周线
# 只使用已经结束的自然周
# =====================================================

def calculate_weekly(df):

    required = [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume"
    ]

    if df is None or df.empty:
        return pd.DataFrame()

    if not all(
        column in df.columns
        for column in required
    ):
        return pd.DataFrame()

    data = df[required].copy()

    data["date"] = pd.to_datetime(
        data["date"],
        errors="coerce"
    )

    for column in [
        "open",
        "high",
        "low",
        "close",
        "volume"
    ]:
        data[column] = pd.to_numeric(
            data[column],
            errors="coerce"
        )

    data = data.dropna(
        subset=["date", "close", "volume"]
    )

    data = data.sort_values("date").drop_duplicates(
        subset=["date"],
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
            "volume": "sum"
        })
        .dropna(subset=["close"])
    )

    today = china_now().date()

    current_week_start = pd.Timestamp(
        today - timedelta(days=today.weekday())
    )

    weekly = weekly.loc[
        weekly.index < current_week_start
    ].copy()

    for period in (5, 10, 20):
        weekly[f"MA{period}"] = (
            weekly["close"].rolling(period).mean()
        )

    return weekly


# =====================================================
# 单只股票扫描
# =====================================================

def scan_one_stock(stock):

    code, name = stock

    log(f"开始扫描：{code} {name}")

    try:

        if not WORKER_READY:
            return None, f"{code}：行情接口未登录"

        df = get_daily_data(code)

        if df is None or len(df) < MIN_DAILY_BARS:
            log(f"{code} 日线数据不足或获取失败")
            return None, None

        df = calculate_indicators(df)

        if df is None or df.empty:
            log(f"{code} 指标计算失败")
            return None, None

        latest = df.iloc[-1]

        close = safe_float(
            latest["close"],
            4
        )

        if (
            close is None
            or close <= 0
            or close > PRICE_LIMIT
        ):
            log(f"{code} 价格不符合条件")
            return None, None

        weekly = calculate_weekly(df)

        if len(weekly) < MIN_WEEKLY_BARS:
            log(f"{code} 周线数据不足")
            return None, None

        wlast = weekly.iloc[-1]

        if any(
            pd.isna(wlast[column])
            for column in ["MA5", "MA10", "MA20"]
        ):
            log(f"{code} 周线均线不足")
            return None, None

        pattern = detect_patterns(df)

        score = calculate_score(
            df,
            pattern,
            weekly
        )

        total_score = int(
            score["综合评分"]
        )

        if total_score < MIN_SCORE:
            log(f"{code} 评分不足：{total_score}")
            return None, None

        grade = (
            "A" if total_score >= GRADE_A_SCORE
            else "B" if total_score >= GRADE_B_SCORE
            else "C" if total_score >= GRADE_C_SCORE
        )

        explanations = score.get(
            "评分说明",
            []
        )

        if isinstance(explanations, list):
            explanations = "；".join(
                str(x) for x in explanations
            )

        pattern_names = pattern.get(
            "形态说明",
            []
        )

        if isinstance(pattern_names, list):
            pattern_names = "、".join(
                str(x) for x in pattern_names
            )

        result = {
            "代码": code,
            "名称": name,
            "日期": pd.Timestamp(
                latest["date"]
            ).strftime("%Y-%m-%d"),

            "收盘价": safe_float(close, 2),

            "MA5": safe_float(latest["MA5"]),
            "MA10": safe_float(latest["MA10"]),
            "MA20": safe_float(latest["MA20"]),
            "MA30": safe_float(latest["MA30"]),
            "MA60": safe_float(latest["MA60"]),

            "周收盘价": safe_float(wlast["close"]),
            "周MA5": safe_float(wlast["MA5"]),
            "周MA10": safe_float(wlast["MA10"]),
            "周MA20": safe_float(wlast["MA20"]),

            "均线粘合度": safe_float(
                latest["均线粘合度"],
                2
            ),

            "成交量比": safe_float(
                latest["量比"],
                2
            ),

            "综合评分": total_score,
            "趋势评分": score["趋势评分"],
            "量价评分": score["量价评分"],
            "形态评分": score["形态评分"],
            "位置评分": score["位置评分"],
            "周线评分": score.get("周线评分", 0),

            "评级": grade,
            "评分说明": explanations,
            "形态": pattern_names,

            "形态详情": (
                pattern
                if INCLUDE_SCAN_DETAILS
                else {}
            )
        }

        log(
            f"扫描完成：{code} {name}，"
            f"评分：{total_score}"
        )

        return result, None

    except Exception as e:

        log(f"扫描异常：{code} {name}，{e}")

        return None, f"{code}：{str(e)}"


# =====================================================
# 安全保存
# =====================================================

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


# =====================================================
# 保存扫描结果
# =====================================================

def save_results(results):

    RESULT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    HISTORY_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    columns = [
        "代码", "名称", "日期", "收盘价",
        "MA5", "MA10", "MA20", "MA30", "MA60",
        "周收盘价", "周MA5", "周MA10", "周MA20",
        "均线粘合度", "成交量比",
        "综合评分", "趋势评分", "量价评分",
        "形态评分", "位置评分", "周线评分",
        "评级", "评分说明", "形态", "形态详情"
    ]

    df = pd.DataFrame(results)

    if df.empty:
        df = pd.DataFrame(columns=columns)

    else:
        df = df.sort_values(
            by=["综合评分", "成交量比"],
            ascending=[False, False]
        ).reset_index(drop=True)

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

        timestamp = china_now().strftime(
            "%Y%m%d_%H%M%S"
        )

        history_file = (
            HISTORY_DIR
            / f"scan_{timestamp}.csv"
        )

        df.to_csv(
            history_file,
            index=False,
            encoding=CSV_ENCODING
        )

    log(f"结果保存完成，入选数量：{len(df)}")

    return df


# =====================================================
# 保存运行状态
# =====================================================

def save_status(status):

    RESULT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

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


# =====================================================
# 主扫描程序
# =====================================================

def main():

    start_time = time.time()

    print("=" * 60, flush=True)
    print("智能选股助手 V4.0 启动", flush=True)
    print("收盘价上限：", PRICE_LIMIT, flush=True)
    print("最低评分：", MIN_SCORE, flush=True)
    print("日线 + 周线双周期评分：已启用", flush=True)
    print("工作进程：", MAX_WORKERS, flush=True)
    print("启动时间：", china_now().isoformat(), flush=True)
    print("=" * 60, flush=True)

    save_status({
        "status": "running",
        "version": "V4.0",
        "started_at": china_now().isoformat()
    })

    try:

        log("开始获取股票列表")

        stocks = get_stock_list()

        if not stocks:
            raise RuntimeError(
                "无法获取股票列表"
            )

        total = len(stocks)

        log(
            f"股票列表获取完成，"
            f"待扫描股票：{total}"
        )

        results = []
        failed = 0
        completed = 0

        stock_iter = iter(stocks)

        max_workers = max(
            1,
            int(MAX_WORKERS)
        )

        max_pending = max(
            max_workers,
            int(MAX_PENDING)
        )

        interval = max(
            1,
            int(PROGRESS_INTERVAL)
        )

        log(
            f"启动进程池：工作进程={max_workers}，"
            f"最大待处理任务={max_pending}"
        )

        with ProcessPoolExecutor(
            max_workers=max_workers,
            initializer=worker_init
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
                f"首批任务提交完成：{len(pending)}"
            )

            last_heartbeat = time.time()

            while pending:

                done, not_done = wait(
                    list(pending.keys()),
                    timeout=15,
                    return_when=FIRST_COMPLETED
                )

                if not done:

                    now = time.time()

                    if now - last_heartbeat >= 30:

                        elapsed = now - start_time

                        log(
                            f"扫描心跳："
                            f"{completed}/{total}，"
                            f"待处理：{len(pending)}，"
                            f"入选：{len(results)}，"
                            f"失败：{failed}，"
                            f"运行：{elapsed:.1f}秒"
                        )

                        last_heartbeat = now

                    continue

                # 先处理已经完成的任务
                for future in done:

                    stock = pending.pop(
                        future,
                        None
                    )

                    completed += 1

                    try:

                        result, error = future.result()

                        if result is not None:
                            results.append(result)

                        if error:
                            failed += 1
                            log(f"任务异常：{error}")

                    except Exception as e:

                        failed += 1

                        stock_name = (
                            f"{stock[0]} {stock[1]}"
                            if stock
                            else "未知股票"
                        )

                        log(
                            f"任务执行异常："
                            f"{stock_name}，{e}"
                        )

                    # 完成一个任务，补充一个新任务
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

                    if (
                        completed % interval == 0
                        or completed == total
                    ):

                        elapsed = time.time() - start_time

                        log(
                            f"扫描进度：{completed}/{total}，"
                            f"入选：{len(results)}，"
                            f"失败：{failed}，"
                            f"待处理：{len(pending)}，"
                            f"耗时：{elapsed:.1f}秒"
                        )

        if completed != total:
            raise RuntimeError(
                f"扫描任务数量异常："
                f"计划{total}，完成{completed}"
            )

        if failed == total:
            raise RuntimeError(
                "所有工作任务均失败，请检查行情接口登录"
            )

        log("全部扫描任务结束，开始保存结果")

        df = save_results(results)

        elapsed = round(
            time.time() - start_time,
            2
        )

        save_status({
            "status": "success",
            "version": "V4.0",
            "total": total,
            "completed": completed,
            "selected": len(df),
            "failed": failed,
            "elapsed_seconds": elapsed,
            "updated_at": china_now().isoformat()
        })

        print("=" * 60, flush=True)
        print("V4.0 扫描完成", flush=True)
        print("总扫描：", total, flush=True)
        print("已完成：", completed, flush=True)
        print("符合条件：", len(df), flush=True)
        print("失败：", failed, flush=True)
        print("耗时：", elapsed, "秒", flush=True)
        print("结果文件：", CSV_FILE, flush=True)
        print("JSON文件：", JSON_FILE, flush=True)
        print("=" * 60, flush=True)

    except Exception as e:

        save_status({
            "status": "failed",
            "version": "V4.0",
            "message": str(e),
            "updated_at": china_now().isoformat()
        })

        log(f"扫描程序发生错误：{e}")

        raise


if __name__ == "__main__":
    main()
