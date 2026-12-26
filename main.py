
import baostock as bs
import pandas as pd
import numpy as np
import os
import time
from datetime import datetime, timedelta
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED


# =====================================================
# V3.0 自动选股系统
# =====================================================

START_DATE = "2025-01-01"

OUTPUT_FILE = "选股结果_V3.csv"

MAX_WORKERS = 3
MAX_PENDING = MAX_WORKERS * 4

PRICE_LIMIT = 100.0

# 均线粘合阈值：3%
MA_CONVERGENCE_LIMIT = 3.0

# 数据超过7个自然日未更新，视为过期
STALE_DAYS = 7

# 综合评分最低入选线
MIN_SCORE = 45

PROGRESS_INTERVAL = 50


# =====================================================
# 工作进程登录行情接口
# =====================================================

def worker_init():

    global worker_login_ok

    try:
        lg = bs.login()

        worker_login_ok = (
            lg.error_code == "0"
        )

    except Exception:
        worker_login_ok = False


# =====================================================
# 获取股票列表
# =====================================================

def get_stock_list():

    lg = bs.login()

    if lg.error_code != "0":
        print("行情接口登录失败")
        return []

    rs = bs.query_stock_basic()

    stocks = []

    while rs.error_code == "0" and rs.next():

        row = rs.get_row_data()

        code = row[0]
        name = row[1]

        # 只保留沪市主板和深市主板
        if not (
            code.startswith("sh.60")
            or code.startswith("sz.00")
        ):
            continue

        # 排除风险警示和退市类股票
        upper_name = name.upper()

        if (
            "ST" in upper_name
            or "退" in name
        ):
            continue

        stocks.append((code, name))

    bs.logout()

    return stocks


# =====================================================
# 安全保存CSV
# =====================================================

def safe_save(df, filename):

    temp_file = filename + ".tmp"

    df.to_csv(
        temp_file,
        index=False,
        encoding="utf-8-sig"
    )

    os.replace(
        temp_file,
        filename
    )


# =====================================================
# 计算技术指标
# =====================================================

def calculate_indicators(df):

    df = df.copy()

    numeric_cols = [
        "open",
        "high",
        "low",
        "close",
        "volume"
    ]

    for col in numeric_cols:

        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    )

    df = df.dropna(
        subset=["date", "close", "volume"]
    )

    df = df[
        (df["close"] > 0)
        & (df["volume"] > 0)
    ]

    df = df.sort_values("date")
    df = df.drop_duplicates("date")

    if len(df) < 60:
        return None

    # -------------------------
    # 日线均线
    # -------------------------

    for n in [5, 10, 20, 60, 120]:

        df[f"MA{n}"] = (
            df["close"]
            .rolling(n)
            .mean()
        )

    # 成交量均线
    df["VOL5"] = (
        df["volume"]
        .rolling(5)
        .mean()
    )

    # 前20日最高价，不包含今天
    df["前20日最高"] = (
        df["high"]
        .shift(1)
        .rolling(20)
        .max()
    )

    # 近5日涨幅
    df["近5日涨幅"] = (
        df["close"]
        / df["close"].shift(5)
        - 1
    ) * 100

    # -------------------------
    # 周线指标
    # -------------------------

    weekly = (
        df.set_index("date")
        .resample("W-FRI")
        .agg({
            "close": "last",
            "volume": "sum"
        })
        .dropna(subset=["close"])
    )

    # 不使用尚未结束的当前周
    today = pd.Timestamp.now().normalize()

    if (
        len(weekly) > 0
        and weekly.index[-1] > today
    ):
        weekly = weekly.iloc[:-1]

    for n in [5, 10, 20]:

        weekly[f"WMA{n}"] = (
            weekly["close"]
            .rolling(n)
            .mean()
        )

    if len(weekly) < 25:
        return None

    return df, weekly


# =====================================================
# 100分综合评分
# =====================================================

def score_stock(df, weekly, code, name):

    latest = df.iloc[-1]
    previous = df.iloc[-2]

    week = weekly.iloc[-1]

    # 取值
    close = float(latest["close"])

    ma5 = float(latest["MA5"])
    ma10 = float(latest["MA10"])
    ma20 = float(latest["MA20"])

    if not all(
        np.isfinite(x)
        for x in [close, ma5, ma10, ma20]
    ):
        return None

    if min(ma5, ma10, ma20) <= 0:
        return None

    # 周线均线
    wclose = float(week["close"])
    wma5 = float(week["WMA5"])
    wma10 = float(week["WMA10"])
    wma20 = float(week["WMA20"])

    if not all(
        np.isfinite(x)
        for x in [wclose, wma5, wma10, wma20]
    ):
        return None

    score = 0

    reasons = []

    # =================================================
    # 1. 周线趋势：25分
    # =================================================

    weekly_score = 0

    if wclose > wma20:
        weekly_score += 10
        reasons.append("周收盘站上周MA20")

    if wma5 > wma10 > wma20:
        weekly_score += 10
        reasons.append("周线均线多头排列")

    if len(weekly) >= 6:

        old_wma20 = weekly["WMA20"].iloc[-6]

        if pd.notna(old_wma20) and wma20 > old_wma20:
            weekly_score += 5
            reasons.append("周MA20向上")

    score += weekly_score

    # =================================================
    # 2. 日线趋势：20分
    # =================================================

    daily_score = 0

    if close > ma20:
        daily_score += 8
        reasons.append("收盘站上MA20")

    if ma5 > ma10 > ma20:
        daily_score += 7
        reasons.append("日线均线多头排列")

    old_ma20 = df["MA20"].iloc[-6]

    if pd.notna(old_ma20) and ma20 > old_ma20:
        daily_score += 5
        reasons.append("日MA20向上")

    score += daily_score

    # =================================================
    # 3. 均线粘合：15分
    # =================================================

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

    # =================================================
    # 4. 成交量分析：15分
    # =================================================

    today_volume = float(latest["volume"])
    previous_volume = float(previous["volume"])

    if previous_volume <= 0:
        return None

    volume_ratio = (
        today_volume / previous_volume
    )

    price_change = (
        close / float(previous["close"]) - 1
    ) * 100

    volume_score = 0

    if 1.2 <= volume_ratio <= 3.0:
        volume_score = 12
        reasons.append("温和放量")

    elif 1.0 <= volume_ratio < 1.2:
        volume_score = 8

    elif volume_ratio > 3.0:
        volume_score = 8
        reasons.append("明显放量")

    else:
        volume_score = 5
        reasons.append("成交量缩小")

    # 放量下跌，降低量价评分
    if price_change < -1 and volume_ratio > 1.5:

        volume_score = 0

        reasons.append("放量下跌，注意风险")

    score += volume_score

    # =================================================
    # 5. 缩量回踩：10分
    # =================================================

    distance_ma10 = abs(
        close - ma10
    ) / ma10 * 100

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
        and abs(close - ma20) / ma20 * 100 <= 3
        and volume_ratio < 1
    ):

        pullback_score = 7

        reasons.append("MA20附近缩量企稳")

    score += pullback_score

    # =================================================
    # 6. 箱体突破：10分
    # =================================================

    breakout_score = 0

    box_high = latest["前20日最高"]

    if (
        pd.notna(box_high)
        and close > float(box_high)
        and volume_ratio >= 1.2
    ):

        breakout_score = 10

        reasons.append("放量突破20日箱体")

    score += breakout_score

    # =================================================
    # 7. 价格位置：5分
    # =================================================

    distance_ma20 = (
        close / ma20 - 1
    ) * 100

    position_score = 0

    if -2 <= distance_ma20 <= 5:
        position_score = 5
        reasons.append("价格靠近MA20")

    elif -5 <= distance_ma20 <= 8:
        position_score = 3

    elif distance_ma20 > 15:
        reasons.append("价格明显偏离MA20")

    score += position_score

    # =================================================
    # 信号分类
    # =================================================

    if (
        distance_ma20 > 12
        or float(latest["近5日涨幅"]) > 15
    ):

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

    # =================================================
    # 评分等级
    # =================================================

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
        "近5日涨幅%": round(
            float(latest["近5日涨幅"]), 2
        ),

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
            return None, code + "：行情接口登录失败"

        end_date = datetime.now().strftime("%Y-%m-%d")

        rs = bs.query_history_k_data_plus(
            code,
            "date,code,open,high,low,close,volume,tradestatus",
            start_date=START_DATE,
            end_date=end_date,
            frequency="d",
            adjustflag="2"
        )

        if rs.error_code != "0":
            return None, code + "：行情请求失败"

        rows = []

        while rs.next():
            rows.append(rs.get_row_data())

        if not rows:
            return None, None

        df = pd.DataFrame(
            rows,
            columns=rs.fields
        )

        # 只保留正常交易日
        if "tradestatus" in df.columns:

            df = df[
                df["tradestatus"].astype(str) == "1"
            ]

        if len(df) < 60:
            return None, None

        df["close"] = pd.to_numeric(
            df["close"],
            errors="coerce"
        )

        # 价格过滤
        latest_close = df["close"].iloc[-1]

        if pd.isna(latest_close):
            return None, None

        if latest_close > PRICE_LIMIT:
            return None, None

        result = calculate_indicators(df)

        if result is None:
            return None, None

        daily, weekly = result

        latest_date = daily["date"].iloc[-1]

        # 过期数据过滤
        stale_days = (
            pd.Timestamp.now().normalize()
            - latest_date.normalize()
        ).days

        if stale_days > STALE_DAYS:
            return None, None

        result = score_stock(
            daily,
            weekly,
            code,
            name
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
    print("自动选股系统 V3.0 启动")
    print("均线粘合阈值：3%")
    print("综合评分最低入选线：45分")
    print("=" * 45)

    stocks = get_stock_list()

    if not stocks:

        print("未获取到股票列表")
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

        # 先提交有限数量的任务
        for _ in range(min(MAX_PENDING, total)):

            stock = next(stock_iter, None)

            if stock is None:
                break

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

                except Exception:
                    failed += 1

                # 补充新任务
                stock = next(stock_iter, None)

                if stock is not None:

                    pending.add(
                        executor.submit(
                            scan_one_stock,
                            stock
                        )
                    )

                if completed % PROGRESS_INTERVAL == 0:

                    print(
                        f"扫描进度：{completed}/{total}，"
                        f"入选：{len(results)}，"
                        f"失败：{failed}"
                    )

    # =================================================
    # 排序和保存
    # =================================================

    if results:

        result_df = pd.DataFrame(results)

        result_df = result_df.sort_values(
            by=["综合评分", "成交量比"],
            ascending=[False, False]
        )

        safe_save(
            result_df,
            OUTPUT_FILE
        )

        print("\n前20名候选股票：")

        print(
            result_df.head(20).to_string(
                index=False
            )
        )

    else:

        print("本次没有符合最低评分条件的股票")

        empty_df = pd.DataFrame(
            columns=[
                "代码",
                "名称",
                "日期",
                "收盘价",
                "综合评分",
                "等级",
                "信号类型"
            ]
        )

        safe_save(
            empty_df,
            OUTPUT_FILE
        )

    elapsed = time.time() - start_time

    print("\n" + "=" * 45)

    print("V3.0扫描完成")

    print("总扫描数量：", total)

    print("符合条件数量：", len(results))

    print("失败数量：", failed)

    print("总耗时：", round(elapsed, 1), "秒")

    print("结果文件：", OUTPUT_FILE)

    print("=" * 45)


if __name__ == "__main__":

    main()
