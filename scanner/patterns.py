
# =====================================================
# 智能选股助手 V4.0
# 形态识别模块 - 完整优化版
# =====================================================

import pandas as pd
import numpy as np

from config import (
    MA_CONVERGENCE_LIMIT,
    ENABLE_BOTTOM_CONVERGENCE,
    ENABLE_BOX_BREAKOUT,
    ENABLE_SHRINK_PULLBACK,
    BOX_PERIOD,
    BREAKOUT_VOLUME_RATIO,
    SHRINK_VOLUME_RATIO,
    PULLBACK_DISTANCE_LIMIT,
)


def safe_number(value, default=0):
    try:
        number = float(value)

        if pd.isna(number):
            return default

        return number

    except (TypeError, ValueError):
        return default


def detect_patterns(df):

    result = {
        "底部蓄势": False,
        "涨停回调": False,
        "箱体突破": False,
        "缩量回踩": False,
        "均线企稳": False,
        "止跌反弹": False,
        "形态评分": 0,
        "形态说明": [],
    }

    if df is None or len(df) < 30:
        result["形态说明"].append("数据不足")
        return result

    data = df.copy().reset_index(drop=True)

    required = [
        "open", "high", "low", "close",
        "volume", "MA5", "MA10", "MA20"
    ]

    if not all(
        column in data.columns
        for column in required
    ):
        result["形态说明"].append("缺少必要指标")
        return result

    for column in required:
        data[column] = pd.to_numeric(
            data[column],
            errors="coerce"
        )

    data = data.dropna(
        subset=required
    ).reset_index(drop=True)

    if len(data) < 30:
        result["形态说明"].append("有效数据不足")
        return result

    last = data.iloc[-1]
    prev = data.iloc[-2]
    prev2 = data.iloc[-3]

    close = safe_number(last["close"])
    open_price = safe_number(last["open"])
    high = safe_number(last["high"])
    low = safe_number(last["low"])
    volume = safe_number(last["volume"])

    ma5 = safe_number(last["MA5"])
    ma10 = safe_number(last["MA10"])
    ma20 = safe_number(last["MA20"])

    prev_close = safe_number(prev["close"])
    prev_volume = safe_number(prev["volume"])

    ma_values = [ma5, ma10, ma20]

    if (
        close <= 0
        or min(ma_values) <= 0
        or volume <= 0
    ):
        result["形态说明"].append("价格或均线无效")
        return result

    # =================================================
    # 计算均线粘合度
    # =================================================

    ma_max = max(ma_values)
    ma_min = min(ma_values)

    convergence = (
        (ma_max - ma_min) / ma_min * 100
    )

    # =================================================
    # 计算成交量参考
    # =================================================

    vol_ma5 = safe_number(
        data["volume"].tail(5).mean()
    )

    vol_ma10 = safe_number(
        data["volume"].tail(10).mean()
    )

    previous_vol_ma5 = safe_number(
        data["volume"].iloc[-6:-1].mean()
    )

    volume_ratio = (
        volume / vol_ma5
        if vol_ma5 > 0
        else 0
    )

    # =================================================
    # 1. 底部蓄势
    # =================================================

    if ENABLE_BOTTOM_CONVERGENCE:

        recent = data.tail(10)

        recent_high = safe_number(
            recent["high"].max()
        )

        recent_low = safe_number(
            recent["low"].min()
        )

        price_range = (
            (recent_high - recent_low)
            / recent_low * 100
            if recent_low > 0
            else 999
        )

        bottom_position = (
            close <= ma20 * 1.08
            and close >= ma20 * 0.95
        )

        if (
            convergence <= MA_CONVERGENCE_LIMIT
            and price_range <= 15
            and bottom_position
            and volume <= vol_ma10 * 1.5
        ):
            result["底部蓄势"] = True
            result["形态评分"] += 10
            result["形态说明"].append(
                "底部蓄势：均线粘合不超过3%"
            )

    # =================================================
    # 2. 涨停回调
    # =================================================

    recent = data.tail(4).copy()

    recent["涨幅"] = (
        recent["close"]
        / recent["close"].shift(1)
        - 1
    ) * 100

    limit_up_found = False
    limit_up_index = None

    for i in range(len(recent) - 1):

        row = recent.iloc[i]

        pct = safe_number(row["涨幅"], -999)

        # 主板普通股票涨停约10%
        if pct >= 9.7:

            limit_up_found = True
            limit_up_index = i

    if (
        limit_up_found
        and limit_up_index is not None
        and limit_up_index < len(recent) - 1
    ):

        days_after = (
            len(recent) - 1 - limit_up_index
        )

        if days_after in (1, 2):

            limit_high = safe_number(
                recent.iloc[limit_up_index]["high"]
            )

            pullback_low = safe_number(
                recent.iloc[limit_up_index + 1:]["low"].min()
            )

            support = max(
                safe_number(last["MA10"]),
                safe_number(last["MA20"])
            )

            if (
                pullback_low >= support * 0.97
                and close <= limit_high
            ):

                result["涨停回调"] = True
                result["形态评分"] += 8
                result["形态说明"].append(
                    "涨停后1至2日回调，支撑尚存"
                )

    # =================================================
    # 3. 箱体突破
    # =================================================

    if ENABLE_BOX_BREAKOUT and len(data) > BOX_PERIOD:

        box = data.iloc[
            -(BOX_PERIOD + 1):-1
        ]

        box_high = safe_number(
            box["high"].max()
        )

        box_low = safe_number(
            box["low"].min()
        )

        previous_close = safe_number(
            prev["close"]
        )

        breakout = (
            close > box_high
            and previous_close <= box_high
        )

        breakout_volume = (
            vol_ma5 > 0
            and volume >= vol_ma5 * BREAKOUT_VOLUME_RATIO
        )

        if breakout and breakout_volume:

            result["箱体突破"] = True
            result["形态评分"] += 10
            result["形态说明"].append(
                "20日箱体放量突破"
            )

    # =================================================
    # 4. 缩量回踩
    # =================================================

    if ENABLE_SHRINK_PULLBACK:

        previous_close_3 = safe_number(
            data.iloc[-4]["close"]
        )

        pullback = (
            close < prev_close
            and prev_close < previous_close_3
        )

        shrink = (
            previous_vol_ma5 > 0
            and vol_ma5 <= previous_vol_ma5
            and volume <= vol_ma5 * SHRINK_VOLUME_RATIO
        )

        support = (
            close >= ma10 * (
                1 - PULLBACK_DISTANCE_LIMIT / 100
            )
            and close >= ma20 * (
                1 - PULLBACK_DISTANCE_LIMIT / 100
            )
        )

        if pullback and shrink and support:

            result["缩量回踩"] = True
            result["形态评分"] += 10
            result["形态说明"].append(
                "连续回调缩量，均线支撑有效"
            )

    # =================================================
    # 5. 均线企稳
    # =================================================

    ma_support = (
        low <= ma10 * 1.015
        and close >= ma10
        and close >= ma20
    )

    bullish = close >= open_price

    if ma_support and bullish:

        result["均线企稳"] = True
        result["形态评分"] += 7
        result["形态说明"].append(
            "回踩10日线后企稳"
        )

    # =================================================
    # 6. 止跌反弹
    # =================================================

    recent_five = data.tail(5)

    recent_low = safe_number(
        recent_five["low"].min()
    )

    previous_low = safe_number(
        data.iloc[-6:-1]["low"].min()
    )

    stop_falling = (
        recent_low >= previous_low * 0.995
    )

    rebound = (
        close > prev_close
        and close >= open_price
        and close > ma5
    )

    volume_stable = (
        volume >= vol_ma5 * 0.7
    )

    if stop_falling and rebound and volume_stable:

        result["止跌反弹"] = True
        result["形态评分"] += 8
        result["形态说明"].append(
            "低点企稳，出现反弹信号"
        )

    # =================================================
    # 评分上限
    # =================================================

    result["形态评分"] = min(
        30,
        int(result["形态评分"])
    )

    if not result["形态说明"]:
        result["形态说明"].append(
            "暂无明确形态信号"
        )

    return result
