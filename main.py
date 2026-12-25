
import baostock as bs
import pandas as pd
from datetime import datetime

def get_stock_data():
    lg = bs.login()
    if lg.error_code != '0':
        print("行情接口登录失败")
        return

    today = datetime.now().strftime("%Y-%m-%d")
    start = "2025-01-01"

    rs = bs.query_all_stock(day=today)
    stocks = []

    while rs.error_code == '0' and rs.next():
        stocks.append(rs.get_row_data())

    result = []

    for stock in stocks:
        code = stock[0]

        if not (code.startswith("sh.60") or code.startswith("sz.00") or code.startswith("sz.001")):
            continue

        k = bs.query_history_k_data_plus(
            code,
            "date,code,open,high,low,close,volume",
            start_date=start,
            end_date=today,
            frequency="d",
            adjustflag="2"
        )

        rows = []
        while k.error_code == '0' and k.next():
            rows.append(k.get_row_data())

        if len(rows) < 30:
            continue

        df = pd.DataFrame(rows, columns=k.fields)
        df["close"] = pd.to_numeric(df["close"], errors="coerce")
        df["volume"] = pd.to_numeric(df["volume"], errors="coerce")

        df.dropna(inplace=True)

        if len(df) < 30:
            continue

        ma5 = df["close"].tail(5).mean()
        ma10 = df["close"].tail(10).mean()
        ma20 = df["close"].tail(20).mean()

        latest = df.iloc[-1]
        previous = df.iloc[-2]

        if (
            latest["close"] > ma5
            and ma5 > ma10
            and ma10 > ma20
            and latest["volume"] > previous["volume"]
        ):
            result.append({
                "股票代码": code,
                "收盘价": latest["close"],
                "MA5": round(ma5, 2),
                "MA10": round(ma10, 2),
                "MA20": round(ma20, 2)
            })

    pd.DataFrame(result).to_csv(
        "选股结果.csv",
        index=False,
        encoding="utf-8-sig"
    )

    bs.logout()
    print("选股完成，入选数量：", len(result))


if __name__ == "__main__":
    get_stock_data()
