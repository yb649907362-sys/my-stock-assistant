
# =====================================================
# 智能选股助手 V4.1
# 日线 + 周线双周期评分引擎
# =====================================================

import pandas as pd

from config import (
    GRADE_A_SCORE,
    GRADE_B_SCORE,
    GRADE_C_SCORE,
)


def calculate_score(df, pattern_result=None, weekly=None):

    result = {
        "综合评分": 0,
        "趋势评分": 0,
        "量价评分": 0,
        "形态评分": 0,
        "位置评分": 0,
        "周线评分": 0,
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

    d = d.dropna(subset=required).reset_index(drop=True)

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

    # =================================================
    # 一、日线趋势评分：20分
    # =================================================

    trend = 0

    if ma5 > ma10:
        trend += 5
        result["评分说明"].append("日线短期均线向上")

    if ma10 > ma20:
        trend += 5
        result["评分说明"].append("日线中期均线向上")

    if close > ma20:
        trend += 4
        result["评分说明"].append("收盘站上20日线")

    if ma20 > ma60:
        trend += 4
        result["评分说明"].append("中长期趋势改善")

    if close >= ma5:
        trend += 2

    result["趋势评分"] = min(trend, 20)

    # =================================================
    # 二、量价评分：15分
    # =================================================

    volume_score = 0

    previous_avg = last.get("前5日均量", None)

    if previous_avg is not None and pd.notna(previous_avg):

        previous_avg = float(previous_avg)

        if previous_avg > 0:

            volume_ratio = volume / previous_avg

            if 1.2 <= volume_ratio <= 2.5:
                volume_score += 8
                result["评分说明"].append("成交量温和放大")

            elif 1.0 <= volume_ratio < 1.2:
                volume_score += 5

            elif 0.7 <= volume_ratio < 1.0:
                volume_score += 7
                result["评分说明"].append("成交量适度收缩")

    previous_close = float(prev["close"])

    if close > previous_close:
        volume_score += 7
        result["评分说明"].append("收盘价上涨")

    elif close == previous_close:
        volume_score += 4

    result["量价评分"] = min(volume_score, 15)

    # =================================================
    # 三、形态评分：30分
    # =================================================

    pattern_score = 0

    if pattern_result:

        pattern_flags = [
            ("底部蓄势", 10),
            ("涨停回调", 10),
            ("箱体突破", 10),
            ("缩量回踩", 9),
            ("均线企稳", 6),
            ("止跌反弹", 5),
        ]

        for key, points in pattern_flags:

            if pattern_result.get(key, False):
                pattern_score += points

        result["评分说明"].extend(
            pattern_result.get("形态说明", [])
        )

    result["形态评分"] = min(pattern_score, 30)

    # =================================================
    # 四、价格位置评分：15分
    # =================================================

    recent = d.tail(60)

    high60 = float(recent["close"].max())
    low60 = float(recent["close"].min())

    position_score = 0

    if high60 > low60:

        position = (
            (close - low60) /
            (high60 - low60)
        )

        if position <= 0.35:
            position_score = 15
            result["评分说明"].append("处于60日相对低位")

        elif position <= 0.55:
            position_score = 12
            result["评分说明"].append("处于相对低位区域")

        elif position <= 0.75:
            position_score = 9
            result["评分说明"].append("处于中间位置")

        elif position <= 0.90:
            position_score = 4
            result["评分说明"].append("接近阶段高位")

        else:
            position_score = 1
            result["评分说明"].append("处于阶段高位")

    result["位置评分"] = position_score

    # =================================================
    # 五、周线趋势评分：20分
    # =================================================

    weekly_score = 0

    if weekly is not None and not weekly.empty:

        w = weekly.dropna(
            subset=["close", "MA5", "MA10", "MA20"]
        )

        if not w.empty:

            wlast = w.iloc[-1]

            wclose = float(wlast["close"])
            wma5 = float(wlast["MA5"])
            wma10 = float(wlast["MA10"])
            wma20 = float(wlast["MA20"])

            if min(wclose, wma5, wma10, wma20) > 0:

                if wma5 > wma10 > wma20:
                    weekly_score += 8
                    result["评分说明"].append("周线均线多头排列")

                elif wma5 > wma10:
                    weekly_score += 5
                    result["评分说明"].append("周线短期趋势改善")

                elif wma5 < wma10 < wma20:
                    weekly_score += 1
                    result["评分说明"].append("周线均线仍偏弱")

                else:
                    weekly_score += 3
                    result["评分说明"].append("周线处于整理状态")

                if wclose > wma20:
                    weekly_score += 6
                    result["评分说明"].append("周收盘站上周MA20")

                elif wclose >= wma20 * 0.97:
                    weekly_score += 3

                if wma20 >= float(w.iloc[-2]["MA20"]) if len(w) >= 2 else False:
                    weekly_score += 3
                    result["评分说明"].append("周MA20保持上行")

                if wclose >= wma5:
                    weekly_score += 3

    result["周线评分"] = min(weekly_score, 20)

    # =================================================
    # 六、综合评分：100分
    # =================================================

    total = (
        result["趋势评分"]
        + result["量价评分"]
        + result["形态评分"]
        + result["位置评分"]
        + result["周线评分"]
    )

    result["综合评分"] = min(int(total), 100)

    # =================================================
    # 七、评级
    # =================================================

    if total >= GRADE_A_SCORE:
        result["评级"] = "A"

    elif total >= GRADE_B_SCORE:
        result["评级"] = "B"

    elif total >= GRADE_C_SCORE:
        result["评级"] = "C"

    else:
        result["评级"] = "D"

    return result
