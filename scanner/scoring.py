
import pandas as pd

from config import (
    GRADE_A_SCORE,
    GRADE_B_SCORE,
    GRADE_C_SCORE,
)


def calculate_score(df, pattern_result=None):
    """
    V4.0 综合评分引擎

    满分100分：
    趋势评分：25分
    量价评分：20分
    形态评分：35分
    位置评分：20分
    """

    result = {
        "综合评分": 0,
        "趋势评分": 0,
        "量价评分": 0,
        "形态评分": 0,
        "位置评分": 0,
        "评级": "D",
        "评分说明": []
    }

    if df is None or len(df) < 60:
        return result

    d = df.copy()

    required = [
        "close", "volume",
        "MA5", "MA10", "MA20", "MA60"
    ]

    if not all(col in d.columns for col in required):
        return result

    d = d.dropna(subset=required)

    if len(d) < 20:
        return result

    last = d.iloc[-1]
    prev = d.iloc[-2]

    close = float(last["close"])
    volume = float(last["volume"])

    ma5 = float(last["MA5"])
    ma10 = float(last["MA10"])
    ma20 = float(last["MA20"])
    ma60 = float(last["MA60"])

    if min(close, ma5, ma10, ma20, ma60) <= 0:
        return result

    # =========================
    # 一、趋势评分：25分
    # =========================

    trend = 0

    if ma5 > ma10:
        trend += 6
        result["评分说明"].append("短期均线向上")

    if ma10 > ma20:
        trend += 6
        result["评分说明"].append("中期均线向上")

    if close > ma20:
        trend += 5
        result["评分说明"].append("收盘站上20日线")

    if ma20 > ma60:
        trend += 5
        result["评分说明"].append("中长期趋势改善")

    if close >= ma5:
        trend += 3

    result["趋势评分"] = min(trend, 25)

    # =========================
    # 二、量价评分：20分
    # =========================

    volume_score = 0

    previous_avg = last.get("前5日均量", None)

    if previous_avg is None or pd.isna(previous_avg):
        if "前5日均量" in d.columns:
            previous_avg = d["前5日均量"].iloc[-1]

    if previous_avg is not None and not pd.isna(previous_avg):
        previous_avg = float(previous_avg)

        if previous_avg > 0:
            volume_ratio = volume / previous_avg

            if 1.2 <= volume_ratio <= 2.5:
                volume_score += 10
                result["评分说明"].append("成交量温和放大")

            elif 1.0 <= volume_ratio < 1.2:
                volume_score += 6

            elif 0.7 <= volume_ratio < 1.0:
                volume_score += 8
                result["评分说明"].append("成交量收缩")

    previous_close = float(prev["close"])

    if close > previous_close:
        volume_score += 10
        result["评分说明"].append("收盘价上涨")

    elif close == previous_close:
        volume_score += 5

    result["量价评分"] = min(volume_score, 20)

    # =========================
    # 三、形态评分：35分
    # =========================

    pattern_score = 0

    if pattern_result:
        pattern_flags = [
            ("底部蓄势", 12),
            ("涨停回调", 12),
            ("箱体突破", 12),
            ("缩量回踩", 10),
            ("均线企稳", 7),
            ("止跌反弹", 5),
        ]

        for key, points in pattern_flags:
            if pattern_result.get(key, False):
                pattern_score += points

        result["评分说明"].extend(
            pattern_result.get("形态说明", [])
        )

    result["形态评分"] = min(pattern_score, 35)

    # =========================
    # 四、位置评分：20分
    # =========================

    position_score = 0

    recent = d.tail(60)

    high60 = float(recent["close"].max())
    low60 = float(recent["close"].min())

    if high60 > low60:
        position = (
            (close - low60) /
            (high60 - low60)
        )

        if position <= 0.35:
            position_score = 20
            result["评分说明"].append("处于60日相对低位")

        elif position <= 0.55:
            position_score = 16
            result["评分说明"].append("处于相对低位区域")

        elif position <= 0.75:
            position_score = 11
            result["评分说明"].append("处于中间位置")

        elif position <= 0.90:
            position_score = 5
            result["评分说明"].append("接近阶段高位")

        else:
            position_score = 2
            result["评分说明"].append("处于阶段高位")

    result["位置评分"] = position_score

    # =========================
    # 五、综合评分
    # =========================

    total = (
        result["趋势评分"]
        + result["量价评分"]
        + result["形态评分"]
        + result["位置评分"]
    )

    result["综合评分"] = min(int(total), 100)

    # =========================
    # 六、评级：读取配置文件
    # =========================

    if total >= GRADE_A_SCORE:
        result["评级"] = "A"

    elif total >= GRADE_B_SCORE:
        result["评级"] = "B"

    elif total >= GRADE_C_SCORE:
        result["评级"] = "C"

    else:
        result["评级"] = "D"

    return result
