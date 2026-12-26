
import os
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED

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


def china_now():
    return datetime.now(CHINA_TZ)


def worker_init():
    global WORKER_READY

    try:
        WORKER_READY = bool(login_baostock())
    except Exception:
        WORKER_READY = False


def safe_float(value, digits=3):
    try:
        number = float(value)

        if not pd.notna(number):
            return None

        return round(number, digits)

    except (TypeError, ValueError, OverflowError):
        return None


def calculate_weekly(df):
    """
    使用已经结束的周K计算周线指标。
    当前自然周不参与周线评分。
    """

    required = ["date", "open", "high", "low", "close", "volume"]

    if df is None or df.empty:
        return pd.DataFrame()

    if not all(column in df.columns for column in required):
        return pd.DataFrame()

    data = df[required].copy()

    data["date"] = pd.to_datetime(
        data["date"], errors="coerce"
    )

    for column in ["open", "high", "low", "close", "volume"]:
        data[column] = pd.to_numeric(
            data[column], errors="coerce"
        )

    data = data.dropna(
        subset=["date", "close", "volume"]
    )

    data = data.sort_values("date").drop_duplicates(
        subset=["date"], keep="last"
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


def scan_one_stock(stock):
    code, name = stock

    try:
        if not WORKER_READY:
            return None, f"{code}：行情登录失败"

        df = get_daily_data(code)

        if df is None or len(df) < MIN_DAILY_BARS:
            return None, None

        df = calculate_indicators(df)

        if df is None or df.empty:
            return None, None

        latest = df.iloc[-1]

        close = safe_float(latest["close"], 4)

        if close is None or close <= 0 or close > PRICE_LIMIT:
            return None, None

        weekly = calculate_weekly(df)

        if len(weekly) < MIN_WEEKLY_BARS:
            return None, None

        wlast = weekly.iloc[-1]

        required_weekly = ["MA5", "MA10", "MA20"]

        if any(
            pd.isna(wlast[column])
            for column in required_weekly
        ):
            return None, None

        pattern = detect_patterns(df)

        # 日线与周线共同参与综合评分
        score = calculate_score(
            df,
            pattern,
            weekly
        )

        total_score = int(score["综合评分"])

        if total_score < MIN_SCORE:
            return None, None

        grade = (
            "A" if total_score >= GRADE_A_SCORE
            else "B" if total_score >= GRADE_B_SCORE
            else "C" if total_score >= GRADE_C_SCORE
            else "D"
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
                latest["均线粘合度"], 2
            ),

            "成交量比": safe_float(
                latest["量比"], 2
            ),

            "综合评分": total_score,
            "趋势评分": score["趋势评分"],
            "量价评分": score["量价评分"],
            "形态评分": score["形态评分"],
            "位置评分": score["位置评分"],
            "周线评分": score["周线评分"],

            "评级": grade,

            "评分说明": "；".join(
                score.get("评分说明", [])
            ),

            "形态": "、".join(
                pattern.get("形态说明", [])
            ),

            "形态详情": (
                pattern if INCLUDE_SCAN_DETAILS else {}
            ),
        }

        return result, None

    except Exception as e:
        return None, f"{code}：{str(e)}"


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
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    columns = [
        "代码", "名称", "日期", "收盘价",
        "MA5", "MA10", "MA20", "MA30", "MA60",
        "周收盘价", "周MA5", "周MA10", "周MA20",
        "均线粘合度", "成交量比",
        "综合评分", "趋势评分", "量价评分",
        "形态评分", "位置评分", "周线评分",
        "评级", "评分说明", "形态", "形态详情",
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
            atomic_save_csv(df, CSV_FILE)
            atomic_save_json(df, JSON_FILE)
        else:
            df.to_csv(
                CSV_FILE,
                index=False,
                encoding=CSV_ENCODING
            )

            content = df.to_json(
                orient="records",
                force_ascii=False,
                indent=2
            )

            with open(
                JSON_FILE,
                "w",
                encoding=JSON_ENCODING
            ) as file:
                file.write(content)

    if SAVE_SCAN_HISTORY:
        timestamp = china_now().strftime(
            "%Y%m%d_%H%M%S"
        )

        history_file = (
            HISTORY_DIR / f"scan_{timestamp}.csv"
        )

        df.to_csv(
            history_file,
            index=False,
            encoding=CSV_ENCODING
        )

    return df


def save_status(status):
    RESULT_DIR.mkdir(parents=True, exist_ok=True)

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

    os.replace(temp, STATUS_FILE)


def main():
    start_time = time.time()

    print("=" * 55)
    print("智能选股助手 V4.0 启动")
    print("收盘价上限：", PRICE_LIMIT)
    print("最低评分：", MIN_SCORE)
    print("日线 + 周线双周期评分：已启用")
    print("工作进程：", MAX_WORKERS)
    print("启动时间：", china_now().isoformat())
    print("=" * 55)

    save_status({
        "status": "running",
        "version": "V4.0",
        "started_at": china_now().isoformat(),
    })

    try:
        stocks = get_stock_list()

        if not stocks:
            raise RuntimeError("无法获取股票列表")

        total = len(stocks)

        print("待扫描股票：", total)

        results = []
        failed = 0
        completed = 0

        stock_iter = iter(stocks)

        max_workers = max(1, int(MAX_WORKERS))
        max_pending = max(
            max_workers,
            int(MAX_PENDING)
        )

        with ProcessPoolExecutor(
            max_workers=max_workers,
            initializer=worker_init
        ) as executor:

            pending = set()

            for _ in range(min(max_pending, total)):
                stock = next(stock_iter, None)

                if stock is not None:
                    pending.add(
                        executor.submit(
                            scan_one_stock,
                            stock
                        )
                    )

            while pending:
                done, pending = wait(
                    pending,
                    return_when=FIRST_COMPLETED
                )

                for future in done:
                    completed += 1

                    try:
                        result, error = future.result()

                        if result is not None:
                            results.append(result)

                        if error:
                            failed += 1
                            print(error)

                    except Exception as e:
                        failed += 1
                        print("扫描任务异常：", str(e))

                    stock = next(stock_iter, None)

                    if stock is not None:
                        pending.add(
                            executor.submit(
                                scan_one_stock,
                                stock
                            )
                        )

                    interval = max(
                        1, int(PROGRESS_INTERVAL)
                    )

                    if (
                        completed % interval == 0
                        or completed == total
                    ):
                        elapsed = time.time() - start_time

                        print(
                            f"扫描进度：{completed}/{total} "
                            f"入选：{len(results)} "
                            f"失败：{failed} "
                            f"耗时：{elapsed:.1f}秒"
                        )

        df = save_results(results)

        elapsed = round(
            time.time() - start_time, 2
        )

        save_status({
            "status": "success",
            "version": "V4.0",
            "total": total,
            "selected": len(df),
            "failed": failed,
            "elapsed_seconds": elapsed,
            "updated_at": china_now().isoformat(),
        })

        print("=" * 55)
        print("V4.0 扫描完成")
        print("总扫描：", total)
        print("符合条件：", len(df))
        print("失败：", failed)
        print("耗时：", elapsed, "秒")
        print("结果文件：", CSV_FILE)
        print("JSON文件：", JSON_FILE)
        print("=" * 55)

    except Exception as e:
        save_status({
            "status": "failed",
            "version": "V4.0",
            "message": str(e),
            "updated_at": china_now().isoformat(),
        })

        print("扫描程序发生错误：", str(e))
        raise


if __name__ == "__main__":
    main()
