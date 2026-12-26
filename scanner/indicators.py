
import pandas as pd
import numpy as np

from config import MA_CONVERGENCE_LIMIT


def calculate_indicators(df):
    """
    V4.0 技术指标计算模块

    包含：
    1. 日线均线系统
    2. 成交量均线
    3. 相对前5日均量的成交量比
    4. 均线粘合度
    5. 均线多头排列
    6. 放量、缩量
    7. 近5日高低点
    """

    if df is None or df.empty:
        return df

    df = df.copy()

    required = ["close", "volume"]

    for col in required:
        if col not in df.columns:
            return pd.DataFrame()

    # 数据类型统一
    for col in ["close", "volume", "open", "high", "low"]:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col], errors="coerce"
            )

    # 删除无效价格和成交量
    df = df.dropna(
        subset=["close", "volume"]
    ).copy()

    df = df[
        (df["close"] > 0) &
        (df["volume"] >= 0)
    ].copy()

    if df.empty:
        return df

    df = df.sort_values("date").reset_index(drop=True)

    # =========================
    # 一、日线均线
    # =========================

    for n in [5, 10, 20, 30, 60]:
        df[f"MA{n}"] = (
            df["close"].rolling(
                window=n,
                min_periods=n
            ).mean()
        )

    # =========================
    # 二、成交量均线
    # =========================

    df["VOL_MA5"] = (
        df["volume"].rolling(5).mean()
    )

    df["VOL_MA10"] = (
        df["volume"].rolling(10).mean()
    )

    # 使用前5个交易日的平均成交量
    # 不把当天成交量放入比较基准
    df["前5日均量"] = (
        df["volume"]
        .shift(1)
        .rolling(5)
        .mean()
    )

    df["量比"] = (
        df["volume"] /
        df["前5日均量"].replace(0, np.nan)
    )

    # =========================
    # 三、涨跌幅
    # =========================

    df["涨跌幅"] = (
        df["close"].pct_change() * 100
    )

    # =========================
    # 四、均线粘合度
    # =========================

    ma_cols = ["MA5", "MA10", "MA20"]

    ma_max = df[ma_cols].max(axis=1)
    ma_min = df[ma_cols].min(axis=1)

    df["均线粘合度"] = (
        (ma_max - ma_min) /
        ma_min.replace(0, np.nan) * 100
    )

    df["均线粘合"] = (
        df["均线粘合度"] <= MA_CONVERGENCE_LIMIT
    )

    # =========================
    # 五、均线排列
    # =========================

    df["均线多头"] = (
        (df["MA5"] > df["MA10"]) &
        (df["MA10"] > df["MA20"])
    )

    df["均线空头"] = (
        (df["MA5"] < df["MA10"]) &
        (df["MA10"] < df["MA20"])
    )

    # =========================
    # 六、量价状态
    # =========================

    df["放量"] = (
        df["量比"] >= 1.5
    )

    df["温和放量"] = (
        (df["量比"] >= 1.2) &
        (df["量比"] < 1.5)
    )

    df["缩量"] = (
        df["量比"] <= 0.8
    )

    # =========================
    # 七、近5日高低点
    # =========================

    if "high" in df.columns:
        df["近5日高点"] = (
            df["high"].rolling(5).max()
        )

    if "low" in df.columns:
        df["近5日低点"] = (
            df["low"].rolling(5).min()
        )

    # =========================
    # 八、数据有效性
    # =========================

    df["指标有效"] = (
        df["MA5"].notna() &
        df["MA10"].notna() &
        df["MA20"].notna() &
        df["MA60"].notna()
    )

    return df
