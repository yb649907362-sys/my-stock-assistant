import os
import json
import time
from datetime import datetime
from concurrent.futures import (
    ProcessPoolExecutor,
    wait,
    FIRST_COMPLETED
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


def worker_init():
    global WORKER_READY
    WORKER_READY = login_baostock()


def calculate_weekly(df):
    data = df.copy()
    data["date"] = pd.to_datetime(data["date"])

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
        .dropna()
    )

    for n in (5, 10, 20):
        weekly[f"MA{n}"] = (
            weekly["close"].rolling(n).mean()
        )

    return weekly


def scan_one_stock(stock):
    code, name = stock

    try:
        if not WORKER_READY:
            return None, code + "：行情登录失败"

        df = get_daily_data(code)

        if df is None or len(df) < MIN_DAILY_BARS:
            return None, None

        df = calculate_indicators(df)

        if df is None or df.empty:
            return None, None

        last = df.iloc[-1]

        close = float(last["close"])

        if close <= 0 or close > PRICE_LIMIT:
            return None, None

        weekly = calculate_weekly(df)

        if len(weekly) < MIN_WEEKLY_BARS:
            return None, None

        pattern = detect_patterns(df)

        score = calculate_score(df, pattern)

        total_score = score["综合评分"]

        if total_score < MIN_SCORE:
            return None, None

        latest = df.iloc[-1]
        wlast = weekly.iloc[-1]

        result = {
            "代码": code,
            "名称": name,
            "日期": pd.Timestamp(
                latest["date"]
            ).strftime("%Y-%m-%d"),

            "收盘价": round(close, 2),

            "MA5": round(float(latest["MA5"]), 3),
            "MA10": round(float(latest["MA10"]), 3),
            "MA20": round(float(latest["MA20"]), 3),

            "MA30": round(float(latest["MA30"]), 3),
            "MA60": round(float(latest["MA60"]), 3),

            "周收盘价": round(float(wlast["close"]), 3),
            "周MA5": round(float(wlast["MA5"]), 3),
            "周MA10": round(float(wlast["MA10"]), 3),
            "周MA20": round(float(wlast["MA20"]), 3),

            "均线粘合度": round(
                float(latest["均线粘合度"]), 2
            ),

            "成交量比": round(
                float(latest["量比"]), 2
            ),

            "综合评分": total_score,

            "趋势评分": score["趋势评分"],
            "量价评分": score["量价评分"],
            "形态评分": score["形态评分"],
            "位置评分": score["位置评分"],

            "评级": (
                "A" if total_score >= GRADE_A_SCORE
                else "B" if total_score >= GRADE_B_SCORE
                else "C" if total_score >= GRADE_C_SCORE
                else "D"
            ),

            "形态": "、".join(
                pattern["形态说明"]
            ),

            "形态详情": (
                pattern if INCLUDE_SCAN_DETAILS
                else {}
            )
        }

        return result, None

    except Exception as e:
        return None, code + "：" + str(e)


def atomic_save(df, path):
    path = str(path)
    temp = path + ".tmp"

    df.to_csv(
        temp,
        index=False,
        encoding=CSV_ENCODING
    )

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
        "形态评分", "位置评分", "评级", "形态"
    ]

    df = pd.DataFrame(results)

    if df.empty:
        df = pd.DataFrame(columns=columns)
    else:
        df = df.sort_values(
            by=["综合评分", "成交量比"],
            ascending=[False, False]
        )

    if SAVE_EMPTY_RESULTS or not df.empty:
        if USE_ATOMIC_SAVE:
            atomic_save(df, CSV_FILE)
        else:
            df.to_csv(
                CSV_FILE,
                index=False,
                encoding=CSV_ENCODING
            )

        json_path = str(JSON_FILE)
        temp_json = json_path + ".tmp"

        df.to_json(
            temp_json,
            orient="records",
            force_ascii=False,
            indent=2
        )

        os.replace(temp_json, json_path)

    if SAVE_SCAN_HISTORY:
        timestamp = datetime.now().strftime(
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

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(
            status,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp, STATUS_FILE)


def main():
    start_time = time.time()

    print("=" * 50)
    print("智能选股助手 V4.0 启动")
    print("收盘价上限：", PRICE_LIMIT)
    print("最低评分：", MIN_SCORE)
    print("工作进程：", MAX_WORKERS)
    print("=" * 50)

    stocks = get_stock_list()

    if not stocks:
        save_status({
            "status": "failed",
            "message": "无法获取股票列表",
            "time": datetime.now().isoformat()
        })
        print("股票列表获取失败")
        return

    total = len(stocks)
    results = []
    failed = 0
    completed = 0

    print("待扫描股票：", total)

    stock_iter = iter(stocks)

    with ProcessPoolExecutor(
        max_workers=MAX_WORKERS,
        initializer=worker_init
    ) as executor:

        pending = set()

        for _ in range(min(MAX_PENDING, total)):
            stock = next(stock_iter, None)

            if stock:
                pending.add(
                    executor.submit(
                        scan_one_stock, stock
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

                    if result:
                        results.append(result)

                    if error:
                        failed += 1
                        print(error)

                except Exception as e:
                    failed += 1
                    print("扫描任务异常：", e)

                stock = next(stock_iter, None)

                if stock:
                    pending.add(
                        executor.submit(
                            scan_one_stock, stock
                        )
                    )

                if (
                    completed % PROGRESS_INTERVAL == 0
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

    elapsed = round(time.time() - start_time, 2)

    save_status({
        "status": "success",
        "version": "V4.0",
        "total": total,
        "selected": len(df),
        "failed": failed,
        "elapsed_seconds": elapsed,
        "updated_at": datetime.now().isoformat()
    })

    print("=" * 50)
    print("V4.0 扫描完成")
    print("总扫描：", total)
    print("符合条件：", len(df))
    print("失败：", failed)
    print("耗时：", elapsed, "秒")
    print("结果文件：", CSV_FILE)
    print("JSON文件：", JSON_FILE)
    print("=" * 50)


if __name__ == "__main__":
    main()
