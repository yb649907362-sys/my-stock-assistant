
# =====================================================
# 智能选股助手 V4.0
# 股票形态识别引擎
# =====================================================

import pandas as pd

from config import (
    ENABLE_BOTTOM_CONVERGENCE,
    ENABLE_BOX_BREAKOUT,
    ENABLE_SHRINK_PULLBACK,
    MA_CONVERGENCE_LIMIT,
    BOX_PERIOD,
    BREAKOUT_VOLUME_RATIO,
    SHRINK_VOLUME_RATIO,
    PULLBACK_DISTANCE_LIMIT,
)


def detect_patterns(df):
    """
    V4.0 股票形态识别引擎

    形态：
    1. 底部缩量蓄势
    2. 涨停后回调
    3. 箱体有效突破
    4. 缩量回踩
    5. 均线企稳
    6. 止跌反弹

    只有底部蓄势强制使用均线粘合阈值。
    其他形态独立识别。
    """

    result = {
        "底部蓄势": False,
        "涨停回调": False,
        "箱体突破": False,
        "缩量回踩": False,
        "均线企稳": False,
        "止跌反弹": False,
        "形态评分": 0,
        "形态说明": []
    }

    if df is None or len(df) < 60:
        return result

    d = df.copy()

    required = [
        "close",
        "volume",
        "MA5",
        "MA10",
        "MA20"
    ]

    if not all(c in d.columns for c in required):
        return result

    d = d.dropna(
        subset=required
    ).reset_index(drop=True)

    if len(d) < 30:
        return result

    last = d.iloc[-1]
    prev = d.iloc[-2]

    close = float(last["close"])
    volume = float(last["volume"])

    ma5 = float(last["MA5"])
    ma10 = float(last["MA10"])
    ma20 = float(last["MA20"])

    if min(close, ma5, ma10, ma20) <= 0:
        return result

    # 前5个交易日均量，不包含当天
    previous_volume = (
        d["volume"].shift(1).tail(5).mean()
    )

    if (
        pd.isna(previous_volume)
        or previous_volume <= 0
    ):
        return result

    volume_ratio = volume / previous_volume

    # =================================================
    # 1. 底部缩量蓄势
    # 只有该形态强制满足配置中的均线粘合阈值
    # =================================================

    if ENABLE_BOTTOM_CONVERGENCE and len(d) >= 20:

        recent = d.tail(10)

        price_range = (
            recent["close"].max()
            - recent["close"].min()
        ) / close * 100

        recent_avg_volume = (
            d["volume"].shift(1).tail(10).mean()
        )

        ma_spread = (
            max(ma5, ma10, ma20)
            - min(ma5, ma10, ma20)
        ) / min(ma5, ma10, ma20) * 100

        near_mid_term_ma = (
            ma20 * 0.95 <= close <= ma20 * 1.08
        )

        convergence_valid = (
            ma_spread <= MA_CONVERGENCE_LIMIT
        )

        if (
            price_range <= 12
            and volume < recent_avg_volume
            and convergence_valid
            and near_mid_term_ma
        ):
            result["底部蓄势"] = True
            result["形态评分"] += 20
            result["形态说明"].append(
                "底部缩量蓄势（均线粘合达标）"
            )

    # =================================================
    # 2. 涨停后1-2日回调
    # =================================================

    if "涨跌幅" in d.columns and len(d) >= 3:

        prior = d.iloc[-3:-1]

        limit_up_rows = prior[
            prior["涨跌幅"] >= 9.5
        ]

        if not limit_up_rows.empty:

            limit_up_close = float(
                limit_up_rows.iloc[-1]["close"]
            )

            pullback_ratio = (
                close / limit_up_close - 1
            ) * 100

            supported = close >= ma10 * 0.97

            reasonable_pullback = (
                -10 <= pullback_ratio <= 3
            )

            shrinking = volume_ratio <= 1.0

            if (
                supported
                and reasonable_pullback
                and shrinking
            ):
                result["涨停回调"] = True
                result["形态评分"] += 20
                result["形态说明"].append(
                    "涨停后缩量回调"
                )

    # =================================================
    # 3. 箱体有效突破
    # 不受3%均线粘合条件限制
    # =================================================

    if ENABLE_BOX_BREAKOUT:

        period = max(10, int(BOX_PERIOD))

        if len(d) > period:

            box = d.iloc[-period-1:-1]

            if "high" in box.columns:

                resistance = float(
                    box["high"].max()
                )

            else:

                resistance = float(
                    box["close"].max()
                )

            breakout_volume = (
                volume_ratio >= BREAKOUT_VOLUME_RATIO
            )

            if (
                close > resistance
                and breakout_volume
                and close >= ma20
            ):
                result["箱体突破"] = True
                result["形态评分"] += 20
                result["形态说明"].append(
                    "放量突破箱体"
                )

    # =================================================
    # 4. 缩量回踩
    # 不受3%均线粘合条件限制
    # =================================================

    if ENABLE_SHRINK_PULLBACK:

        distance = (
            abs(close - ma10) / ma10 * 100
        )

        near_ma10 = (
            distance <= PULLBACK_DISTANCE_LIMIT
        )

        supported = (
            close >= ma10 * 0.97
        )

        shrinking = (
            volume_ratio < SHRINK_VOLUME_RATIO
        )

        if (
            near_ma10
            and supported
            and shrinking
        ):
            result["缩量回踩"] = True
            result["形态评分"] += 15
            result["形态说明"].append(
                "缩量回踩10日线"
            )

    # =================================================
    # 5. 均线企稳
    # =================================================

    if (
        close >= ma5
        and ma5 >= ma10
        and close >= ma20
    ):
        result["均线企稳"] = True
        result["形态评分"] += 15
        result["形态说明"].append(
            "均线支撑企稳"
        )

    # =================================================
    # 6. 止跌反弹
    # =================================================

    prev_close = float(prev["close"])
    prev_volume = float(prev["volume"])

    if (
        close > prev_close
        and volume >= prev_volume
        and close >= ma5
    ):
        result["止跌反弹"] = True
        result["形态评分"] += 10
        result["形态说明"].append(
            "放量止跌反弹"
        )

    result["形态评分"] = min(
        result["形态评分"],
        100
    )

    return result
