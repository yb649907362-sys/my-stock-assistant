
import baostock as bs
import pandas as pd
from datetime import datetime, timedelta
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import time
import os
import atexit

# =================================
# 1. 基础设置
# =================================

OUTPUT_FILE = "选股结果.csv"
LOOKBACK_DAYS = 150

MAX_WORKERS = 3
SAVE_INTERVAL = 100
PROGRESS_INTERVAL = 50

MAX_RETRIES = 2
MAX_PENDING = MAX_WORKERS * 4

FIELDS = "date,code,open,high,low,close,volume"

COLUMNS = [
    "代码", "名称", "日期", "收盘价",
    "MA5", "MA10", "MA20",
    "成交量", "前一日成交量"
]

_WORKER_LOGIN_OK = False


# =================================
# 2. 子进程初始化
# =================================

def worker_init():
    global _WORKER_LOGIN_OK

    try:
        lg = bs.login()

        if lg.error_code == "0":
            _WORKER_LOGIN_OK = True
            atexit.register(bs.logout)
            print("子进程行情接口登录成功", flush=True)
        else:
            _WORKER_LOGIN_OK = False
            print("子进程登录失败：" + lg.error_msg, flush=True)

    except Exception as e:
        _WORKER_LOGIN_OK = False
        print("子进程初始化异常：" + str(e), flush=True)


# =================================
# 3. 单只股票扫描
# =================================

def scan_one_stock(item):

    global _WORKER_LOGIN_OK

    code, name, start_date, end_date = item

    if not _WORKER_LOGIN_OK:
        return None, "子进程未登录：" + code

    for attempt in range(MAX_RETRIES + 1):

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
                if attempt < MAX_RETRIES:
                    time.sleep(1 + attempt)
                    continue

                return None, "行情请求失败：" + code

            rows = []

            while rs.next():
                rows.append(rs.get_row_data())

            if len(rows) < 21:
                return None, None

            df = pd.DataFrame(rows, columns=rs.fields)

            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = pd.to_numeric(
                    df[col], errors="coerce"
                )

            df = df.dropna(
                subset=["close", "volume"]
            )

            df = df.sort_values(
                "date"
            ).reset_index(drop=True)

            if len(df) < 21:
                return None, None

            # 均线计算
            df["MA5"] = df["close"].rolling(5).mean()
            df["MA10"] = df["close"].rolling(10).mean()
            df["MA20"] = df["close"].rolling(20).mean()

            latest = df.iloc[-1]
            previous = df.iloc[-2]

            # 原有四项选股条件
            condition = (
                latest["close"] > latest["MA5"]
                and latest["MA5"] > latest["MA10"]
                and latest["MA10"] > latest["MA20"]
                and latest["volume"] > previous["volume"]
            )

            if condition:

                result = {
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

                return result, None

            return None, None

        except Exception as e:

            if attempt < MAX_RETRIES:
                time.sleep(1 + attempt)
            else:
                return None, str(code) + ":" + str(e)

    return None, None


# =================================
# 4. 安全保存结果
# =================================

def save_results(results):

    df = pd.DataFrame(results, columns=COLUMNS)

    temp_file = OUTPUT_FILE + ".tmp"

    df.to_csv(
        temp_file,
        index=False,
        encoding="utf-8-sig"
    )

    os.replace(temp_file, OUTPUT_FILE)

    print(
        "结果保存成功，目前符合条件："
        + str(len(results)) + "只",
        flush=True
    )


# =================================
# 5. 获取股票列表
# =================================

def get_stock_list():

    print("正在登录 Baostock...", flush=True)

    lg = bs.login()

    if lg.error_code != "0":
        print("登录失败：" + lg.error_msg, flush=True)
        return []

    today = datetime.now().strftime("%Y-%m-%d")

    start_date = (
        datetime.now() - timedelta(days=LOOKBACK_DAYS)
    ).strftime("%Y-%m-%d")

    print("正在获取股票列表...", flush=True)

    rs = bs.query_all_stock(day=today)

    if rs.error_code != "0":
        print("获取股票列表失败：" + rs.error_msg, flush=True)
        bs.logout()
        return []

    stocks = []

    while rs.next():

        row = rs.get_row_data()

        code = row[0]
        name = row[2] if len(row) > 2 else ""

        # 沪市60开头、深市00开头
        if code.startswith("sh.60") or code.startswith("sz.00"):

            stocks.append((
                code,
                name,
                start_date,
                today
            ))

    bs.logout()

    return stocks


# =================================
# 6. 主程序
# =================================

def main():

    start_time = time.time()

    print("================================", flush=True)
    print("自动选股系统 V2.0 启动", flush=True)
    print("================================", flush=True)

    stocks = get_stock_list()

    if not stocks:
        print("没有获取到股票列表，程序停止。", flush=True)
        return

    total = len(stocks)

    print("待扫描股票数量：" + str(total), flush=True)
    print("并行进程数量：" + str(MAX_WORKERS), flush=True)

    results = []
    completed = 0
    failed = 0
    pending = {}

    save_results(results)

    with ProcessPoolExecutor(
        max_workers=MAX_WORKERS,
        initializer=worker_init
    ) as executor:

        stock_iter = iter(stocks)

        # 控制同时提交的任务数量
        def submit_tasks():

            while len(pending) < MAX_PENDING:

                try:
                    item = next(stock_iter)
                except StopIteration:
                    break

                future = executor.submit(
                    scan_one_stock,
                    item
                )

                pending[future] = item[0]

        submit_tasks()

        while pending:

            done, _ = wait(
                pending,
                return_when=FIRST_COMPLETED
            )

            for future in done:

                code = pending.pop(future)
                completed += 1

                try:
                    result, error = future.result()

                    if result is not None:
                        results.append(result)

                    if error:
                        failed += 1
                        print("扫描异常：" + error, flush=True)

                except Exception as e:

                    failed += 1

                    print(
                        "任务异常：" + code + " " + str(e),
                        flush=True
                    )

                if (
                    completed % PROGRESS_INTERVAL == 0
                    or completed == total
                ):

                    elapsed = int(time.time() - start_time)

                    print(
                        "扫描进度："
                        + str(completed) + "/" + str(total)
                        + "，入选：" + str(len(results))
                        + "只，失败：" + str(failed)
                        + "只，用时：" + str(elapsed) + "秒",
                        flush=True
                    )

                if completed % SAVE_INTERVAL == 0:
                    save_results(results)

            submit_tasks()

    # 最终保存
    save_results(results)

    elapsed = round(time.time() - start_time, 1)

    print("================================", flush=True)
    print("全部扫描完成！", flush=True)
    print("总扫描数量：" + str(completed), flush=True)
    print("符合条件数量：" + str(len(results)), flush=True)
    print("失败数量：" + str(failed), flush=True)
    print("总耗时：" + str(elapsed) + "秒", flush=True)
    print("================================", flush=True)


if __name__ == "__main__":
    main()
