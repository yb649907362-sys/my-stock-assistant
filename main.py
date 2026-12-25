
import baostock as bs
import pandas as pd
from datetime import datetime, timedelta
from concurrent.futures import ProcessPoolExecutor, as_completed
import time
import os

# ==============================
# 基础设置
# ==============================

OUTPUT_FILE = "选股结果.csv"
LOOKBACK_DAYS = 120
MAX_WORKERS = 4
SAVE_INTERVAL = 50

FIELDS = "date,code,open,high,low,close,volume"


# ==============================
# 每个子进程独立登录行情接口
# ==============================

def worker_init():
    lg = bs.login()
    if lg.error_code != "0":
        print("子进程行情接口登录失败：" + lg.error_msg, flush=True)


# ==============================
# 单只股票获取与筛选
# ==============================

def scan_one_stock(item):
    code, name, start_date, end_date = item

    try:
        rs = bs.query_history_k_data_plus(
            code,
            FIELDS,
            start_date=start_date,
            end_date=end_date,
            frequency="d",
            adjustflag="2"
        )

        if rs.error_code != "0":
            return None

        rows = []

        while rs.next():
            rows.append(rs.get_row_data())

        if len(rows) < 21:
            return None

        df = pd.DataFrame(rows, columns=rs.fields)

        df["close"] = pd.to_numeric(df["close"], errors="coerce")
        df["volume"] = pd.to_numeric(df["volume"], errors="coerce")

        df = df.dropna(subset=["close", "volume"])
        df = df.sort_values("date").reset_index(drop=True)

        if len(df) < 21:
            return None

        df["MA5"] = df["close"].rolling(5).mean()
        df["MA10"] = df["close"].rolling(10).mean()
        df["MA20"] = df["close"].rolling(20).mean()

        latest = df.iloc[-1]
        previous = df.iloc[-2]

        # 原来的四项选股条件，全部保留
        condition = (
            latest["close"] > latest["MA5"]
            and latest["MA5"] > latest["MA10"]
            and latest["MA10"] > latest["MA20"]
            and latest["volume"] > previous["volume"]
        )

        if condition:
            return {
                "代码": code,
                "名称": name,
                "日期": latest["date"],
                "收盘价": round(latest["close"], 2),
                "MA5": round(latest["MA5"], 2),
                "MA10": round(latest["MA10"], 2),
                "MA20": round(latest["MA20"], 2),
                "成交量": latest["volume"],
                "前一日成交量": previous["volume"]
            }

        return None

    except Exception as e:
        return None


# ==============================
# 保存结果
# ==============================

def save_results(results):
    columns = [
        "代码", "名称", "日期", "收盘价",
        "MA5", "MA10", "MA20",
        "成交量", "前一日成交量"
    ]

    df = pd.DataFrame(results, columns=columns)
    df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
    print("已保存结果，当前符合条件：" + str(len(results)) + "只", flush=True)


# ==============================
# 主程序
# ==============================

def main():

    print("开始登录 Baostock...", flush=True)

    lg = bs.login()

    if lg.error_code != "0":
        print("行情接口登录失败：" + lg.error_msg, flush=True)
        return

    today = datetime.now().strftime("%Y-%m-%d")
    start_date = (
        datetime.now() - timedelta(days=LOOKBACK_DAYS)
    ).strftime("%Y-%m-%d")

    print("正在获取股票列表...", flush=True)

    rs = bs.query_all_stock(day=today)

    if rs.error_code != "0":
        print("获取股票列表失败：" + rs.error_msg, flush=True)
        bs.logout()
        return

    stocks = []

    while rs.next():
        row = rs.get_row_data()
        code = row[0]
        name = row[2] if len(row) > 2 else ""

        # 只保留沪市60开头、深市00开头的主板股票
        if code.startswith("sh.60") or code.startswith("sz.00"):
            stocks.append((code, name, start_date, today))

    bs.logout()

    total = len(stocks)

    print("主板股票数量：" + str(total), flush=True)
    print("并行进程数量：" + str(MAX_WORKERS), flush=True)

    results = []
    completed = 0

    # 先创建空结果文件，避免没有结果文件
    save_results(results)

    with ProcessPoolExecutor(
        max_workers=MAX_WORKERS,
        initializer=worker_init
    ) as executor:

        futures = {
            executor.submit(scan_one_stock, item): item[0]
            for item in stocks
        }

        for future in as_completed(futures):

            completed += 1

            try:
                result = future.result()
                if result is not None:
                    results.append(result)

            except Exception as e:
                print("任务异常：" + str(e), flush=True)

            if completed % 20 == 0 or completed == total:
                print(
                    "扫描进度："
                    + str(completed) + "/" + str(total)
                    + "，符合条件：" + str(len(results)) + "只",
                    flush=True
                )

            # 每完成50只就保存一次
            if completed % SAVE_INTERVAL == 0:
                save_results(results)

    save_results(results)

    print("==========================", flush=True)
    print("扫描全部结束！", flush=True)
    print("总扫描数量：" + str(completed), flush=True)
    print("符合条件数量：" + str(len(results)), flush=True)
    print("==========================", flush=True)


if __name__ == "__main__":
    main()
