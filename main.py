
import os
import time
from datetime import datetime, timedelta
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED

import baostock as bs
import pandas as pd
import numpy as np


# =====================================================
# V3.1 配置
# =====================================================

OUTPUT_FILE = "选股结果_V3.csv"

# 最近300个自然日，满足周线MA20计算需要
LOOKBACK_DAYS = 300

MAX_WORKERS = 3
MAX_PENDING = MAX_WORKERS * 4

PRICE_LIMIT = 100.0
MA_CONVERGENCE_LIMIT = 3.0
STALE_DAYS = 7
MIN_SCORE = 45

PROGRESS_INTERVAL = 50


# =====================================================
# 多进程登录
# =====================================================

worker_login_ok = False


def worker_init():
    global worker_login_ok

    try:
        lg = bs.login()
        worker_login_ok = (lg.error_code == "0")
    except Exception:
        worker_login_ok = False


# =====================================================
# 获取主板股票列表
# =====================================================

def get_stock_list():

    stocks = []

    try:
        lg = bs.login()

        if lg.error_code != "0":
            print("股票列表接口登录失败")
            return []

        rs = bs.query_stock_basic()

        if rs.error_code != "0":
            print("获取股票列表失败")
            return []

        while rs.next():

            row = rs.get_row_data()

            code = row[0]
            name = row[1]

            if not (
                code.startswith("sh.60")
                or code.startswith("sz.00")
            ):
                continue

            upper_name = name.upper()

            if "ST" in upper_name or "退" in name:
                continue

            stocks.append((code, name))

    except Exception as e:
        print("获取股票列表异常：", e)

    finally:
        try:
            bs.logout()
        except Exception:
            pass

    return stocks


# =====================================================
# 安全保存
# =====================================================

def safe_save(df, filename):

    temp_file = filename + ".tmp"

    df.to_csv(
        temp_file,
        index=False,
        encoding="utf-8-sig"
    )

    os.replace(temp_file, filename)


# =====================================================
# 获取并整理行情数据
# =====================================================

def get_daily_data(code):

    end_date = datetime.now().strftime("%Y-%m-%d")

    start_date = (
        datetime.now() - timedelta(days=LOOKBACK_DAYS)
    ).strftime("%Y-%m-%d")

    rs = bs.query_history_k_data_plus(
        code,
        "date,open,high,low,close,volume,tradestatus",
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

    if not rows:
        return None

    df = pd.DataFrame(rows, columns=rs.fields)

    # 一次性转换数值字段
    numeric_cols = [
        "open", "high", "low", "close", "volume"
    ]

    for col in numeric_cols:
        df[col] = pd.to_numeric(
            df[col], errors="coerce"
        )

    df["date"] = pd.to_datetime(
        df["date"], errors="coerce"
    )

    df = df.dropna(
        subset=["date", "close", "high", "volume"]
    )

    # 只保留正常交易日
    df = df[
        df["tradestatus"].astype(str) == "1"
    ]

    df = df[
        (df["close"] > 0)
        & (df["volume"] > 0)
    ]

    df = (
        df.sort_values("date")
        .drop_duplicates("date")
        .reset_index(drop=True)
    )

    if len(df) < 60:
        return None

    return df


# =====================================================
# 日线指标
# =====================================================

def calculate_daily(df):

    df = df.copy()

    df["MA5"] = df["close"].rolling(5).mean()
    df["MA10"] = df["close"].rolling(10).mean()
    df["MA20"] = df["close"].rolling(20).mean()

    df["VOL5"] = df["volume"].rolling(5).mean()

    # 前20个交易日最高价，不包含当天
    df["BOX_HIGH"] = (
        df["high"].shift(1).rolling(20).max()
    )

    df["CHANGE5"] = (
        df["close"] / df["close"].shift(5) - 1
    ) * 100

    return df


# =====================================================
# 周线指标
# =====================================================

def calculate_weekly(df):

    weekly = (
        df.set_index("date")
        .resample("W-FRI")
        .agg({
            "close": "last",
            "volume": "sum"
        })
        .dropna(subset=["close"])
        .reset_index()
    )

    # 周线必须有足够数据
    if len(weekly) < 25:
        return None

    weekly["WMA5"] = weekly["close"].rolling(5).mean()
    weekly["WMA10"] = weekly["close"].rolling(10).mean()
    weekly["WMA20"] = weekly["close"].rolling(20).mean()

    return weekly


# =====================================================
# 综合评分
# =====================================================

def score_stock(df, weekly, code, name):

    latest = df.iloc[-1]
    previous = df.iloc[-2]
    week = weekly.iloc[-1]

    close = float(latest["close"])

    ma5 = float(latest["MA5"])
    ma10 = float(latest["MA10"])
    ma20 = float(latest["MA20"])

    wclose = float(week["close"])
    wma5 = float(week["WMA5"])
    wma10 = float(week["WMA10"])
    wma20 = float(week["WMA20"])

    values = [
        close, ma5, ma10, ma20,
        wclose, wma5, wma10, wma20
    ]

    if not all(np.isfinite(x) for x in values):
        return None

    if min(ma5, ma10, ma20, wma5, wma10, wma20) <= 0:
        return None

    score = 0
    reasons = []

    # 1. 周线趋势：25分
    if wclose > wma20:
        score += 10
        reasons.append("周收盘站上周MA20")

    if wma5 > wma10 > wma20:
        score += 10
        reasons.append("周线均线多头排列")

    old_wma20 = weekly["WMA20"].iloc[-6]

    if pd.notna(old_wma20) and wma20 > float(old_wma20):
        score += 5
        reasons.append("周MA20向上")

    # 2. 日线趋势：20分
    if close > ma20:
        score += 8
        reasons.append("收盘站上MA20")

    if ma5 > ma10 > ma20:
        score += 7
        reasons.append("日线均线多头排列")

    old_ma20 = df["MA20"].iloc[-6]

    if pd.notna(old_ma20) and ma20 > float(old_ma20):
        score += 5
        reasons.append("日MA20向上")

    # 3. 均线粘合：15分
    convergence = (
        max(ma5, ma10, ma20)
        - min(ma5, ma10, ma20)
    ) / close * 100

    if convergence <= MA_CONVERGENCE_LIMIT:
        score += 15
        reasons.append("均线高度粘合")

    elif convergence <= 5:
        score += 10
        reasons.append("均线接近粘合")

    elif convergence <= 8:
        score += 5

    # 4. 成交量：15分
    today_volume = float(latest["volume"])
    previous_volume = float(previous["volume"])

    if previous_volume <= 0:
        return None

    volume_ratio = today_volume / previous_volume

    price_change = (
        close / float(previous["close"]) - 1
    ) * 100

    if 1.2 <= volume_ratio <= 3:
        volume_score = 12
        reasons.append("温和放量")

    elif 1 <= volume_ratio < 1.2:
        volume_score = 8

    elif volume_ratio > 3:
        volume_score = 8
        reasons.append("明显放量")

    else:
        volume_score = 5
        reasons.append("成交量缩小")

    if price_change < -1 and volume_ratio > 1.5:
        volume_score = 0
        reasons.append("放量下跌，注意风险")

    score += volume_score

    # 5. 缩量回踩：10分
    distance_ma10 = abs(close - ma10) / ma10 * 100
    distance_ma20 = abs(close - ma20) / ma20 * 100

    pullback_score = 0

    if (
        close >= ma20
        and distance_ma10 <= 3
        and -3 <= price_change <= 2
        and volume_ratio <= 1.1
    ):
        pullback_score = 10
        reasons.append("MA10附近缩量回踩")

    elif (
        close >= ma20
        and distance_ma20 <= 3
        and volume_ratio < 1
    ):
        pullback_score = 7
        reasons.append("MA20附近缩量企稳")

    score += pullback_score

    # 6. 箱体突破：10分
    box_high = latest["BOX_HIGH"]
    breakout_score = 0

    if (
        pd.notna(box_high)
        and close > float(box_high)
        and volume_ratio >= 1.2
    ):
        breakout_score = 10
        reasons.append("放量突破20日箱体")

    score += breakout_score

    # 7. 价格位置：5分
    distance_ma20 = (close / ma20 - 1) * 100

    if -2 <= distance_ma20 <= 5:
        score += 5
        reasons.append("价格靠近MA20")

    elif -5 <= distance_ma20 <= 8:
        score += 3

    elif distance_ma20 > 15:
        reasons.append("价格明显偏离MA20")

    # 信号分类
    change5 = float(latest["CHANGE5"])

    if distance_ma20 > 12 or change5 > 15:
        signal = "高位偏离，谨慎观察"

    elif breakout_score == 10:
        signal = "放量突破型"

    elif (
        convergence <= MA_CONVERGENCE_LIMIT
        and volume_ratio <= 1.1
        and close >= ma20
    ):
        signal = "均线粘合蓄势型"

    elif pullback_score > 0:
        signal = "缩量回踩型"

    else:
        signal = "趋势跟踪型"

    if score >= 75:
        grade = "A"
    elif score >= 60:
        grade = "B"
    elif score >= 45:
        grade = "C"
    else:
        grade = "D"

    return {
        "代码": code,
        "名称": name,
        "日期": latest["date"].strftime("%Y-%m-%d"),
        "收盘价": round(close, 2),
        "MA5": round(ma5, 2),
        "MA10": round(ma10, 2),
        "MA20": round(ma20, 2),
        "周收盘价": round(wclose, 2),
        "周MA5": round(wma5, 2),
        "周MA10": round(wma10, 2),
        "周MA20": round(wma20, 2),
        "均线粘合率%": round(convergence, 2),
        "成交量比": round(volume_ratio, 2),
        "近5日涨幅%": round(change5, 2),
        "距MA20偏离%": round(distance_ma20, 2),
        "综合评分": score,
        "等级": grade,
        "信号类型": signal,
        "入选理由": "；".join(reasons)
    }


# =====================================================
# 单只股票扫描
# =====================================================

def scan_one_stock(stock):

    code, name = stock

    try:

        if not worker_login_ok:
            return None, code + "：进程登录失败"

        df = get_daily_data(code)

        if df is None:
            return None, None

        latest_date = df["date"].iloc[-1]

        stale_days = (
            pd.Timestamp.now().normalize()
            - latest_date.normalize()
        ).days

        if stale_days > STALE_DAYS:
            return None, None

        close = float(df["close"].iloc[-1])

        if close > PRICE_LIMIT:
            return None, None

        # 计算日线和周线
        df = calculate_daily(df)

        weekly = calculate_weekly(df)

        if weekly is None:
            return None, None

        result = score_stock(
            df, weekly, code, name
        )

        if result is None:
            return None, None

        if result["综合评分"] < MIN_SCORE:
            return None, None

        return result, None

    except Exception as e:
        return None, code + "：" + str(e)


# =====================================================
# 主程序
# =====================================================

def main():

    start_time = time.time()

    print("=" * 45)
    print("自动选股系统 V3.1 启动")
    print("均线粘合阈值：3%")
    print("行情读取范围：最近300个自然日")
    print("工作进程：", MAX_WORKERS)
    print("=" * 45)

    stocks = get_stock_list()

    if not stocks:
        print("没有获取到股票列表")
        return

    total = len(stocks)

    print("股票总数：", total)

    results = []
    failed = 0
    completed = 0

    stock_iter = iter(stocks)

    with ProcessPoolExecutor(
        max_workers=MAX_WORKERS,
        initializer=worker_init
    ) as executor:

        pending = set()

        for _ in range(min(MAX_PENDING, total)):

            stock = next(stock_iter, None)

            if stock is None:
                break

            pending.add(
                executor.submit(scan_one_stock, stock)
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
                    print("任务异常：", e)

                stock = next(stock_iter, None)

                if stock is not None:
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

                    speed = (
                        completed / elapsed
                        if elapsed > 0 else 0
                    )

                    print(
                        f"扫描进度：{completed}/{total}，"
                        f"入选：{len(results)}，"
                        f"失败：{failed}，"
                        f"速度：{speed:.2f}只/秒"
                    )

    # 保存结果
    if results:

        result_df = pd.DataFrame(results)

        result_df = result_df.sort_values(
            by=["综合评分", "成交量比"],
            ascending=[False, False]
        )

        safe_save(result_df, OUTPUT_FILE)

        print("\n评分前20名：")
        print(result_df.head(20).to_string(index=False))

    else:

        result_df = pd.DataFrame(
            columns=[
                "代码", "名称", "日期", "收盘价",
                "综合评分", "等级", "信号类型"
            ]
        )

        safe_save(result_df, OUTPUT_FILE)

        print("本次没有符合最低评分条件的股票")

    elapsed = time.time() - start_time

    print("\n" + "=" * 45)
    print("V3.1扫描完成")
    print("总扫描数量：", total)
    print("符合条件数量：", len(results))
    print("失败数量：", failed)
    print("总耗时：", round(elapsed, 1), "秒")
    print("结果文件：", OUTPUT_FILE)
    print("=" * 45)


if __name__ == "__main__":
    main()
