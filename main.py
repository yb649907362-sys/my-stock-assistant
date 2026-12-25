
import baostock as bs
import pandas as pd
from datetime import datetime


# ==============================
# 基础设置
# ==============================

START_DATE = "2025-01-01"
OUTPUT_FILE = "选股结果.csv"


# ==============================
# 获取单只股票日K数据
# ==============================

def get_one_stock_data(code, today):

    try:
        rs = bs.query_history_k_data_plus(
            code,
            "date,code,open,high,low,close,volume",
            start_date=START_DATE,
            end_date=today,
            frequency="d",
            adjustflag="2"
        )

        if rs.error_code != "0":
            print(f"{code} 行情获取失败：{rs.error_msg}")
            return None

        rows = []

        while rs.next():
            rows.append(rs.get_row_data())

        if len(rows) < 30:
            return None

        df = pd.DataFrame(rows, columns=rs.fields)

        # 转换数值类型
        numeric_columns = [
            "open", "high", "low", "close", "volume"
        ]

        for col in numeric_columns:
            df[col] = pd.to_numeric(
                df[col], errors="coerce"
            )

        # 删除无效数据
        df = df.dropna(
            subset=["close", "volume"]
        )

        # 按交易日期排序
        df = df.sort_values("date").reset_index(drop=True)

        if len(df) < 30:
            return None

        return df

    except Exception as e:
        print(f"{code} 数据处理异常：{e}")
        return None


# ==============================
# 股票筛选
# ==============================

def check_stock(code, today):

    df = get_one_stock_data(code, today)

    if df is None:
        return None

    try:
        # 计算均线
        ma5 = df["close"].tail(5).mean()
        ma10 = df["close"].tail(10).mean()
        ma20 = df["close"].tail(20).mean()

        latest = df.iloc[-1]
        previous = df.iloc[-2]

        # 原始选股条件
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
        print(f"{code} 筛选异常：{e}")
        return None


# ==============================
# 主程序
# ==============================

def get_stock_data():

    login_result = bs.login()

    if login_result.error_code != "0":
        print("行情接口登录失败：", login_result.error_msg)
        return

    print("行情接口登录成功")

    try:
        today = datetime.now().strftime("%Y-%m-%d")

        print("当前查询日期：", today)
        print("正在获取A股股票列表……")

        rs = bs.query_all_stock(day=today)

        if rs.error_code != "0":
            print("股票列表获取失败：", rs.error_msg)
            return

        stocks = []

        while rs.next():
            stocks.append(rs.get_row_data())

        if not stocks:
            print("没有获取到股票列表，请检查交易日期或行情接口。")
            return

        print("股票列表获取成功，数量：", len(stocks))

        result = []

        for index, stock in enumerate(stocks, start=1):

            code = stock[0]

            # 只筛选沪市主板和深市主板
            # 排除创业板、科创板、北交所
            if not (
                code.startswith("sh.60")
                or code.startswith("sz.00")
            ):
                continue

            data = check_stock(code, today)

            if data is not None:
                result.append(data)
                print("发现符合条件的股票：", code)

            if index % 100 == 0:
                print(
                    f"扫描进度：{index}/{len(stocks)}"
                )

        # 保存选股结果
        result_df = pd.DataFrame(result)

        result_df.to_csv(
            OUTPUT_FILE,
            index=False,
            encoding="utf-8-sig"
        )

        print("--------------------------------")
        print("选股任务完成！")
        print("扫描股票总数：", len(stocks))
        print("符合条件数量：", len(result))
        print("结果文件：", OUTPUT_FILE)
        print("--------------------------------")

    except Exception as e:
        print("程序运行发生错误：", e)

    finally:
        bs.logout()
        print("行情接口已退出")


# ==============================
# 程序入口
# ==============================

if __name__ == "__main__":
    get_stock_data()
