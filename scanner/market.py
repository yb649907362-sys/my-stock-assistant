
# =====================================================
# 智能选股助手 V4.0
# 行情获取模块 - 效率优化版
# =====================================================

import os
import time
import signal
import socket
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
)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# 行情请求优化参数
REQUEST_TIMEOUT_SECONDS = 20
SOCKET_TIMEOUT_SECONDS = 180
REQUEST_MAX_RETRIES = 1
REQUEST_RETRY_DELAY = 1
MIN_MAINBOARD_STOCK_COUNT = 2500

# The Baostock stock-universe response is large and can take around two
# minutes. Daily-bar requests are separately bounded by SIGALRM below.
socket.setdefaulttimeout(SOCKET_TIMEOUT_SECONDS)


def china_now():
    return datetime.now(CHINA_TZ)


def log(message):
    print(
        f"[行情优化][PID:{os.getpid()}] {message}",
        flush=True
    )


def timeout_handler(signum, frame):
    raise TimeoutError(
        f"行情请求超过{REQUEST_TIMEOUT_SECONDS}秒"
    )


def enable_request_timeout():
    if not hasattr(signal, "SIGALRM"):
        return False

    try:
        signal.signal(signal.SIGALRM, timeout_handler)
        return True
    except Exception:
        return False


# =====================================================
# Baostock 登录与退出
# =====================================================

def login_baostock():
    try:
        log("正在登录 Baostock")
        result = bs.login()

        if result.error_code == "0":
            log("Baostock 登录成功")
            return True

        log("登录失败：" + str(result.error_msg))

    except Exception as e:
        log("登录异常：" + str(e))

    return False


def logout_baostock():
    try:
        bs.logout()
        log("Baostock 已退出")
    except Exception as e:
        log("退出异常：" + str(e))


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
    """Fetch the active Shanghai/Shenzhen main-board universe with bounded retries."""
    for attempt in range(REQUEST_MAX_RETRIES + 1):
        stocks = []

        if not login_baostock():
            log(f"股票列表登录失败，第{attempt + 1}次尝试")
            if attempt < REQUEST_MAX_RETRIES:
                time.sleep(REQUEST_RETRY_DELAY)
                continue
            return []

        try:
            log("正在获取沪深主板股票列表")

            rs = bs.query_stock_basic()
            if rs.error_code != "0":
                raise RuntimeError(
                    "获取股票列表失败：" + str(rs.error_msg)
                )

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

            if len(stocks) < MIN_MAINBOARD_STOCK_COUNT:
                raise RuntimeError(
                    f"沪深主板股票列表不完整：仅收到{len(stocks)}只，"
                    f"至少需要{MIN_MAINBOARD_STOCK_COUNT}只；拒绝开始扫描"
                )

            log(f"股票列表完整性检查通过：{len(stocks)}只")
            return stocks

        except Exception as exc:
            log(f"股票列表获取异常，第{attempt + 1}次尝试：{exc}")

        finally:
            logout_baostock()

        if attempt < REQUEST_MAX_RETRIES:
            time.sleep(REQUEST_RETRY_DELAY)

    return []


# =====================================================
# 获取单只股票日线行情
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

    timeout_enabled = enable_request_timeout()

    for attempt in range(REQUEST_MAX_RETRIES + 1):
        start_time = time.time()

        try:
            log(
                f"{code} 请求行情 "
                f"{attempt + 1}/{REQUEST_MAX_RETRIES + 1}"
            )

            if timeout_enabled:
                signal.setitimer(
                    signal.ITIMER_REAL,
                    REQUEST_TIMEOUT_SECONDS
                )

            rs = bs.query_history_k_data_plus(
                code,
                fields,
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="2"
            )

            if rs.error_code != "0":
                log(
                    f"{code} 行情接口错误："
                    f"{rs.error_msg}"
                )

                if attempt < REQUEST_MAX_RETRIES:
                    time.sleep(REQUEST_RETRY_DELAY)
                    continue

                return None

            rows = []

            while rs.next():
                rows.append(rs.get_row_data())

            if not rows:
                log(f"{code} 没有行情记录")
                return None

            df = pd.DataFrame(
                rows,
                columns=rs.fields
            )

            cleaned = clean_daily_data(df)

            elapsed = round(
                time.time() - start_time,
                2
            )

            if cleaned is None:
                log(
                    f"{code} 数据清洗未通过，"
                    f"原始记录：{len(rows)}，"
                    f"耗时：{elapsed}秒"
                )
                return None

            log(
                f"{code} 获取成功，"
                f"有效记录：{len(cleaned)}，"
                f"耗时：{elapsed}秒"
            )

            return cleaned

        except TimeoutError as e:
            log(f"{code} 请求超时：{e}")

            if attempt < REQUEST_MAX_RETRIES:
                time.sleep(REQUEST_RETRY_DELAY)

        except Exception as e:
            log(f"{code} 请求异常：{str(e)}")

            if attempt < REQUEST_MAX_RETRIES:
                time.sleep(REQUEST_RETRY_DELAY)

        finally:
            if timeout_enabled:
                signal.setitimer(
                    signal.ITIMER_REAL,
                    0
                )

    log(f"{code} 请求失败，跳过")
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

    df = df[
        df["tradestatus"].astype(str) == "1"
    ]

    df = df[
        (df["close"] > 0)
        & (df["open"] > 0)
        & (df["high"] > 0)
        & (df["low"] > 0)
        & (df["volume"] > 0)
    ]

    df = df[
        (df["high"] >= df["low"])
        & (df["high"] >= df["close"])
        & (df["high"] >= df["open"])
        & (df["low"] <= df["close"])
        & (df["low"] <= df["open"])
    ]

    if EXCLUDE_ST and "isST" in df.columns:
        df = df[
            df["isST"].fillna(0) == 0
        ]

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
