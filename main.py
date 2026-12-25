
import baostock as bs
import pandas as pd
import time
import os
from datetime import datetime, timedelta

# ==============================
# 基础设置
# ==============================

OUTPUT_FILE = "选股结果.csv"

# 只获取最近120个自然日的数据
# MA20只需要最近20个交易日，没必要下载从2025年开始的全部数据
LOOKBACK_DAYS = 120

REQUEST_INTERVAL = 0.05
MIN_DATA_LENGTH = 30

COLUMNS = [
    "股票代码",
    "交易日期",
    "收盘价",
    "MA5",
    "MA10",
    "MA20",
    "成交量"
]


def save_results(result):
    df = pd.DataFrame(result, columns=COLUMNS)
    df.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig"
    )
    print(
        f"CSV已生成：{os.path.abspath(OUTPUT_FILE)}，"
        f"记录数：{len(df)}",
        flush=True
    )


# ==============================
# 获取单只股票日K
# ==============================

def get_one_stock_data(code, start_date, today):

    try:
        print(f"正在请求行情：{code}", flush=True)

        rs = bs.query_history_k_data_plus(
            code,
            "date,code,open,high,low,close,volume",
            start_date=start_date,
            end_date=today,
            frequency="d",
            adjustflag="2"
        )

        if rs.error_code != "0":
            print(
                f"{code} 行情获取失败：{rs.error_msg}",
                flush=True
            )
            return None

        rows = []

        while rs.next():
            rows.append(rs.get_row_data())

        if len(rows) < MIN_DATA_LENGTH:
            print(f"{code} 有效数据不足", flush=True)
            return None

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

        if len(df) < MIN_DATA_LENGTH:
            return None

        return df

    except Exception as e:
        print(
            f"{code} 数据处理异常：{repr(e)}",
            flush=True
        )
        return None


# ==============================
# 股票筛选
# ==============================

def check_stock(code, start_date, today):

    df = get_one_stock_data(code, start_date, today)

    if df is None:
        return None

    try:
        ma5 = df["close"].tail(5).mean()
        ma10 = df["close"].tail(10).mean()
        ma20 = df["close"].tail(20).mean()

        latest = df.iloc[-1]
        previous = df.iloc[-2]

        # 原来的选股条件，不改变
        condition = (
            latest["close"] > ma5
            and ma5 > ma10
            and ma10 > ma20
            and latest["volume"] > previous["volume"]
        )

        if condition:
            return {
                "股票代码": code,
                "交易日期": latest["date"],
                "收盘价": round(latest["close"], 2),
                "MA5": round(ma5, 2),
                "MA10": round(ma10, 2),
                "MA20": round(ma20, 2),
                "成交量": latest["volume"]
            }

        return None

    except Exception as e:
        print(
            f"{code} 筛选异常：{repr(e)}",
            flush=True
        )
        return None


# ==============================
# 主程序
# ==============================

def get_stock_data():

    login_result = bs.login()

    if login_result.error_code != "0":
        print(
            "Baostock登录失败：",
            login_result.error_msg,
            flush=True
        )
        save_results([])
        return

    print("Baostock登录成功", flush=True)

    try:
        today = datetime.now().strftime("%Y-%m-%d")

        start_date = (
            datetime.now() - timedelta(days=LOOKBACK_DAYS)
        ).strftime("%Y-%m-%d")

        print("查询日期：", today, flush=True)
        print("行情开始日期：", start_date, flush=True)

        print("正在获取A股股票列表……", flush=True)

        rs = bs.query_all_stock(day=today)

        if rs.error_code != "0":
            print(
                "股票列表获取失败：",
                rs.error_msg,
                flush=True
            )
            save_results([])
            return

        stocks = []

        while rs.next():
            stocks.append(rs.get_row_data())

        if not stocks:
            print("股票列表为空，生成空结果文件。", flush=True)
            save_results([])
            return

        main_board_stocks = [
            stock[0]
            for stock in stocks
            if stock[0].startswith("sh.60")
            or stock[0].startswith("sz.00")
        ]

        total = len(main_board_stocks)

        print(
            f"主板股票数量：{total}",
            flush=True
        )

        if total == 0:
            save_results([])
            return

        print("开始逐只扫描……", flush=True)

        result = []

        for index, code in enumerate(
            main_board_stocks, start=1
        ):

            print(
                f"\n进度 {index}/{total}，当前股票：{code}",
                flush=True
            )

            data = check_stock(
                code, start_date, today
            )

            if data is not None:
                result.append(data)
                print(
                    f"符合条件：{code}",
                    flush=True
                )

            print(
                f"当前累计符合条件：{len(result)}",
                flush=True
            )

            time.sleep(REQUEST_INTERVAL)

        save_results(result)

        print("==============================", flush=True)
        print("选股任务完成！", flush=True)
        print("扫描总数：", total, flush=True)
        print("符合条件：", len(result), flush=True)
        print("==============================", flush=True)

    except Exception as e:
        print(
            "程序发生异常：",
            repr(e),
            flush=True
        )
        raise

    finally:
        bs.logout()
        print("Baostock已退出", flush=True)


if __name__ == "__main__":
    get_stock_data()
