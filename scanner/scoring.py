import pandas as pd


def calculate_score(df, pattern_result=None):
    """
    V4.0 综合评分引擎
    满分100分
    """

    result = {
        "综合评分": 0,
        "趋势评分": 0,
        "量价评分": 0,
        "形态评分": 0,
        "位置评分": 0,
        "评分说明": []
    }

    if df is None or len(df) < 30:
        return result

    d = df.copy()

    last = d.iloc[-1]
    score = 0

    close = float(last["close"])
    volume = float(last["volume"])

    ma5 = float(last["MA5"])
    ma10 = float(last["MA10"])
    ma20 = float(last["MA20"])

    # 一、均线趋势评分：20分

    if ma5 > ma10:
        result["趋势评分"] += 8

    if ma10 > ma20:
        result["趋势评分"] += 7

    if close > ma20:
        result["趋势评分"] += 5

    # 二、量价评分：20分

    if len(d) >= 6:
        vol_ma5 = float(
            d["volume"].tail(5).mean()
        )

        if volume > vol_ma5 * 1.2:
            result["量价评分"] += 10
            result["评分说明"].append("成交量温和放大")

        if close > float(d.iloc[-2]["close"]):
            result["量价评分"] += 10
            result["评分说明"].append("价格上涨")

    # 三、形态评分：40分

    if pattern_result:
        pattern_score = pattern_result.get(
            "形态评分", 0
        )

        result["形态评分"] = min(
            int(pattern_score * 0.4), 40
        )

        result["评分说明"].extend(
            pattern_result.get("形态说明", [])
        )

    # 四、位置评分：20分

    if len(d) >= 20:
        high20 = float(
            d["close"].tail(20).max()
        )

        low20 = float(
            d["close"].tail(20).min()
        )

        if high20 > low20:
            position = (
                (close - low20) /
                (high20 - low20)
            )

            if position <= 0.45:
                result["位置评分"] += 20
                result["评分说明"].append(
                    "处于近期相对低位"
                )
            elif position <= 0.65:
                result["位置评分"] += 12
            elif position <= 0.8:
                result["位置评分"] += 6

    # 总评分

    score = (
        result["趋势评分"]
        + result["量价评分"]
        + result["形态评分"]
        + result["位置评分"]
    )

    result["综合评分"] = min(score, 100)

    # 评级

    if score >= 85:
        result["评级"] = "A"
    elif score >= 75:
        result["评级"] = "B"
    elif score >= 60:
        result["评级"] = "C"
    else:
        result["评级"] = "D"

    return result
