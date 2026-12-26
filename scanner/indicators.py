import pandas as pd
import numpy as np


def calculate_indicators(df):
    """
    V4.0 技术指标计算模块
    """
    if df is None or df.empty:
        return df

    df = df.copy()

    required = ["close", "volume"]
    for col in required:
        if col not in df.columns:
            return df

    for col in ["close", "volume", "open", "high", "low"]:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col], errors="coerce"
            )

    # 均线系统
    for n in [5, 10, 20, 30, 60]:
        df[f"MA{n}"] = df["close"].rolling(
            window=n
        ).mean()

    # 成交量均线
    df["VOL_MA5"] = df["volume"].rolling(5).mean()
    df["VOL_MA10"] = df["volume"].rolling(10).mean()

    # 成交量比值
    df["量比"] = (
        df["volume"] /
        df["volume"].shift(1).replace(0, np.nan)
    )

    # 涨跌幅
    df["涨跌幅"] = df["close"].pct_change() * 100

    # 均线粘合程度
    ma_cols = ["MA5", "MA10", "MA20"]
    ma_max = df[ma_cols].max(axis=1)
    ma_min = df[ma_cols].min(axis=1)

    df["均线粘合度"] = (
        (ma_max - ma_min) /
        df["close"].replace(0, np.nan) * 100
    )

    # 均线多头排列
    df["均线多头"] = (
        (df["MA5"] > df["MA10"]) &
        (df["MA10"] > df["MA20"])
    )

    # 均线粘合：3%以内
    df["均线粘合"] = (
        df["均线粘合度"] <= 3
    )

    # 放量
    df["放量"] = (
        df["volume"] > df["VOL_MA5"] * 1.5
    )

    # 缩量
    df["缩量"] = (
        df["volume"] < df["VOL_MA5"] * 0.8
    )

    # 近5日最高价
    if "high" in df.columns:
        df["近5日高点"] = df["high"].rolling(5).max()

    # 近5日最低价
    if "low" in df.columns:
        df["近5日低点"] = df["low"].rolling(5).min()

    return df
