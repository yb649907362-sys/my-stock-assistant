
# =====================================================
# 智能选股助手 V4.0
# 综合评分模块 - 日线周线双周期版
# =====================================================

import pandas as pd

from config import (
    MIN_SCORE,
    GRADE_A_SCORE,
    GRADE_B_SCORE,
    GRADE_C_SCORE,
)


def number(value, default=0):
    try:
        result = float(value)

        if pd.isna(result):
            return default

        return result

    except (TypeError, ValueError):
        return default


# =====================================================
# 日线趋势评分 20分
# =====================================================

def trend_score(df):

    last = df.iloc[-1]

    close = number(last["close"])
    ma5 = number(last["MA5"])
    ma10 = number(last["MA10"])
    ma20 = number(last["MA20"])

    score = 0

    if close > ma5:
        score += 5

    if ma5 > ma10:
        score += 5

    if ma10 > ma20:
        score += 5

    if close > ma20:
        score += 5

    return score


# =====================================================
# 量价评分 15分
# =====================================================

def volume_price_score(df):

    last = df.iloc[-1]

    volume = number(last["volume"])
    vol_ma5 = number(last.get("VOL_MA5", 0))
    vol_ma10 = number(last.get("VOL_MA10", 0))

    close = number(last["close"])
    open_price = number(last["open"])

    score = 0

    if vol_ma5 > 0:

        ratio = volume / vol_ma5

        if 1.2 <= ratio <= 2.5:
            score += 6

        elif 1.0 <= ratio < 1.2:
            score += 4

        elif 0.7 <= ratio < 1.0:
            score += 3

    if vol_ma10 > 0 and vol_ma5 > vol_ma10:
        score += 4

    if close > open_price:
        score += 5

    return min(15, score)


# =====================================================
# 形态评分 30分
# =====================================================

def pattern_score(pattern_result):

    if not isinstance(pattern_result, dict):
        return 0

    score = number(
        pattern_result.get("形态评分", 0)
    )

    return max(
        0,
        min(30, int(score))
    )


# =====================================================
# 位置评分 15分
# =====================================================

def position_score(df):

    last = df.iloc[-1]

    close = number(last["close"])
    ma20 = number(last["MA20"])

    if close <= 0 or ma20 <= 0:
        return 0

    distance = (
        close - ma20
    ) / ma20 * 100

    score = 0

    if -3 <= distance <= 3:
        score = 15

    elif -5 <= distance < -3:
        score = 12

    elif 3 < distance <= 6:
        score = 12

    elif -8 <= distance < -5:
        score = 8

    elif 6 < distance <= 10:
        score = 8

    elif distance > 10:
        score = 4

    return score


# =====================================================
# 周线评分 20分
# =====================================================

def weekly_score(weekly):

    if (
        weekly is None
        or weekly.empty
        or len(weekly) < 20
    ):
        return 0

    last = weekly.iloc[-1]

    close = number(last["close"])
    ma5 = number(last["MA5"])
    ma10 = number(last["MA10"])
    ma20 = number(last["MA20"])

    score = 0

    if close > ma5:
        score += 5

    if ma5 > ma10:
        score += 5

    if ma10 > ma20:
        score += 5

    if close > ma20:
        score += 5

    return score


# =====================================================
# 综合评分
# =====================================================

def calculate_score(
    df,
    pattern_result=None,
    weekly=None
):

    if (
        df is None
        or df.empty
        or len(df) < 20
    ):
        return {
            "综合评分": 0,
            "趋势评分": 0,
            "量价评分": 0,
            "形态评分": 0,
            "位置评分": 0,
            "周线评分": 0,
            "评级": "未达标",
            "评分说明": ["日线数据不足"]
        }

    trend = trend_score(df)
    volume = volume_price_score(df)
    pattern = pattern_score(pattern_result)
    position = position_score(df)
    weekly_points = weekly_score(weekly)

    total = (
        trend
        + volume
        + pattern
        + position
        + weekly_points
    )

    total = min(100, int(total))

    if total >= GRADE_A_SCORE:
        grade = "A"

    elif total >= GRADE_B_SCORE:
        grade = "B"

    elif total >= GRADE_C_SCORE:
        grade = "C"

    else:
        grade = "未达标"

    explanations = [
        f"日线趋势：{trend}/20",
        f"量价表现：{volume}/15",
        f"形态识别：{pattern}/30",
        f"价格位置：{position}/15",
        f"周线趋势：{weekly_points}/20",
        f"综合评分：{total}/100"
    ]

    if total < MIN_SCORE:
        explanations.append(
            f"低于最低入选分数{MIN_SCORE}"
        )

    return {
        "综合评分": total,
        "趋势评分": trend,
        "量价评分": volume,
        "形态评分": pattern,
        "位置评分": position,
        "周线评分": weekly_points,
        "评级": grade,
        "评分说明": explanations
    }
