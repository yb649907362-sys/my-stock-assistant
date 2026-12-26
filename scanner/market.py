
# =====================================================
# 智能选股助手 V4.0
# 行情获取模块
# =====================================================

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import baostock as bs
import pandas as pd

from config import (
    MARKET_PREFIXES,
    LOOKBACK_DAYS,
    MIN_DAILY_BARS,
    STALE_DAYS,
    EXCLUDE_ST,
    EXCLUDE_DELISTING,
    REQUEST_RETRY,
    RETRY_DELAY_SECONDS,
)


CHINA_TZ = ZoneInfo("Asia/Shanghai")


def china_now():
    return datetime.now(CHINA_TZ)


# =====================================================
# Baostock 登录
# =====================================================

def login_baostock():

    try:
        result = bs.login()

        if result.error_code == "0":
            return True

        print("行情接口登录失败：", result.error_msg)

    except Exception as e:
        print("行情接口登录异常：", e)

    return False


# =====================================================
# Baostock 退出
# =====================================================

def logout_baostock():

    try:
        bs.logout()
    except Exception:
        pass


# =====================================================
# 股票名称风险过滤
# =====================================================

def is_excluded_stock(name):

    if not name:
        return True

    name = str(name).upper().strip()

    if EXCLUDE_ST:
        if "ST" in name or "*" in name:
            return True

    if EXCLUDE_DELISTING:
        keywords = ["退", "整理", "摘牌"]

        if any(word in name for word in keywords):
            return True

    return False


# =====================================================
# 获取沪深主板股票列表
# =====================================================

def get_stock_list():

    stocks = []

    if not login_baostock():
        return []

    try:

        rs = bs.query_stock_basic()

        if rs.error_code != "0":
            print("获取股票列表失败：", rs.error_msg)
            return []

        while rs.next():

            row = rs.get_row_data()

            if len(row) < 6:
                continue

            code = row[0]
            name = row[1]
            status = row[5]

            if not code.startswith(MARKET_PREFIXES):
                continue

            if EXCLUDE_DELISTING and status != "1":
                continue

            if is_excluded_stock(name):
                continue

            stocks.append((code, name))

        stocks = list(dict.fromkeys(stocks))

        print("股票列表获取完成")
        print("符合范围股票数量：", len(stocks))

        return stocks

    except Exception as e:

        print("股票列表处理异常：", e)
        return []

    finally:
        logout_baostock()


# =====================================================
# 获取单只股票日线行情
#
# 调用前必须确保当前进程已登录 Baostock
# =====================================================

def get_daily_data(code):

    now = china_now()

    end_date = now.strftime("%Y-%m-%d")

    start_date = (
        now - timedelta(days=LOOKBACK_DAYS)
    ).strftime("%Y-%m-%d")

    fields = (
        "date,code,open,high,low,close,"
        "preclose,volume,amount,turn,"
        "tradestatus,pctChg,isST"
    )

    retries = max(0, int(REQUEST_RETRY))

    for attempt in range(retries + 1):

        try:

            rs = bs.query_history_k_data_plus(
                code,
                fields,
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="2"
            )

            if rs.error_code != "0":

                print(
                    code,
                    "行情请求失败：",
                    rs.error_msg
                )

                if attempt < retries:
                    time.sleep(RETRY_DELAY_SECONDS)
                    continue

                return None

            rows = []

            while rs.next():
                rows.append(rs.get_row_data())

            if not rows:
                return None

            df = pd.DataFrame(
                rows,
                columns=rs.fields
            )

            return clean_daily_data(df)

        except Exception as e:

            print(
                code,
                "行情获取异常：",
                str(e)
            )

            if attempt < retries:
                time.sleep(RETRY_DELAY_SECONDS)

    return None


# =====================================================
# 行情数据清洗
# =====================================================

def clean_daily_data(df):

    if df is None or df.empty:
        return None

    df = df.copy()

    numeric_columns = [
        "open",
        "high",
        "low",
        "close",
        "preclose",
        "volume",
        "amount",
        "turn",
        "pctChg",
        "isST",
    ]

    for column in numeric_columns:

        if column in df.columns:

            df[column] = pd.to_numeric(
                df[column],
                errors="coerce"
            )

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    )

    required_columns = [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "tradestatus",
    ]

    if not all(
        column in df.columns
        for column in required_columns
    ):
        return None

    df = df.dropna(
        subset=required_columns
    )

    # 只保留正常交易日
    df = df[
        df["tradestatus"].astype(str) == "1"
    ]

    # 排除无效价格和成交量
    df = df[
        (df["close"] > 0)
        & (df["open"] > 0)
        & (df["high"] > 0)
        & (df["low"] > 0)
        & (df["volume"] > 0)
    ]

    # 排除异常K线
    df = df[
        (df["high"] >= df["low"])
        & (df["high"] >= df["close"])
        & (df["high"] >= df["open"])
        & (df["low"] <= df["close"])
        & (df["low"] <= df["open"])
    ]

    # 排除ST数据
    if EXCLUDE_ST and "isST" in df.columns:

        df = df[
            df["isST"].fillna(0) == 0
        ]

    # 排序、去重
    df = (
        df.sort_values("date")
        .drop_duplicates(
            subset=["date"],
            keep="last"
        )
        .reset_index(drop=True)
    )

    if len(df) < MIN_DAILY_BARS:
        return None

    # 使用北京时间检查行情新鲜度
    latest_date = df["date"].iloc[-1].date()

    today = china_now().date()

    stale_days = (today - latest_date).days

    if stale_days < 0 or stale_days > STALE_DAYS:
        return None

    return df


# =====================================================
# 获取最新交易日期
# =====================================================

def get_latest_trade_date(df):

    if df is None or df.empty:
        return None

    return pd.Timestamp(
        df["date"].iloc[-1]
    ).strftime("%Y-%m-%d")
