
import pandas as pd


def safe_number(value, default=0.0):
    try:
        number = float(value)

        if pd.isna(number):
            return default

        return number

    except (TypeError, ValueError, OverflowError):
        return default


def calculate_score(df, pattern_result=None, weekly=None):
    """
    智能选股助手 V4.0 综合评分引擎

    日线评分：
        趋势评分：20分
        量价评分：20分
        形态评分：40分
        位置评分：20分

    周线评分：20分

    最终综合评分：100分

    保留原有日线评分逻辑，
    日线总分按85%计入，
    周线评分按15分计入。
    """

    result = {
        "综合评分": 0,
        "趋势评分": 0,
        "量价评分": 0,
        "形态评分": 0,
        "位置评分": 0,
        "周线评分": 0,
        "评分说明": [],
    }

    if df is None or len(df) < 30:
        return result

    d = df.copy()

    required = [
        "close",
        "volume",
        "MA5",
        "MA10",
        "MA20",
    ]

    if not all(column in d.columns for column in required):
        return result

    last = d.iloc[-1]

    close = safe_number(last.get("close"))
    volume = safe_number(last.get("volume"))
    ma5 = safe_number(last.get("MA5"))
    ma10 = safe_number(last.get("MA10"))
    ma20 = safe_number(last.get("MA20"))

    if min(close, ma5, ma10, ma20) <= 0:
        return result

    notes = []

    # =================================================
    # 一、均线趋势评分：最高20分
    # =================================================

    if ma5 > ma10:
        result["趋势评分"] += 8
        notes.append("日线MA5高于MA10")

    if ma10 > ma20:
        result["趋势评分"] += 7
        notes.append("日线MA10高于MA20")

    if close > ma20:
        result["趋势评分"] += 5
        notes.append("收盘价站上MA20")

    # =================================================
    # 二、量价评分：最高20分
    # =================================================

    if len(d) >= 6:
        vol_ma5 = safe_number(
            d["volume"].tail(5).mean()
        )

        if vol_ma5 > 0 and volume > vol_ma5 * 1.2:
            result["量价评分"] += 10
            notes.append("成交量温和放大")

        previous_close = safe_number(
            d.iloc[-2].get("close")
        )

        if previous_close > 0 and close > previous_close:
            result["量价评分"] += 10
            notes.append("日线价格上涨")

    # =================================================
    # 三、形态评分：最高40分
    # =================================================

    if isinstance(pattern_result, dict):
        pattern_score = safe_number(
            pattern_result.get("形态评分", 0)
        )

        result["形态评分"] = min(
            max(int(pattern_score * 0.4), 0),
            40
        )

        pattern_notes = pattern_result.get(
            "形态说明",
            []
        )

        if isinstance(pattern_notes, list):
            notes.extend(
                str(item)
                for item in pattern_notes
            )

        elif pattern_notes:
            notes.append(str(pattern_notes))

    # =================================================
    # 四、位置评分：最高20分
    # =================================================

    if len(d) >= 20:
        high20 = safe_number(
            d["close"].tail(20).max()
        )

        low20 = safe_number(
            d["close"].tail(20).min()
        )

        if high20 > low20:
            position = (
                (close - low20)
                / (high20 - low20)
            )

            if position <= 0.45:
                result["位置评分"] += 20
                notes.append("处于近期相对低位")

            elif position <= 0.65:
                result["位置评分"] += 12
                notes.append("处于近期中低位置")

            elif position <= 0.8:
                result["位置评分"] += 6
                notes.append("处于近期中间位置")

    # =================================================
    # 五、周线趋势评分：最高20分
    # =================================================

    if (
        weekly is not None
        and not weekly.empty
        and all(
            column in weekly.columns
            for column in [
                "close",
                "MA5",
                "MA10",
                "MA20",
            ]
        )
    ):
        weekly_valid = weekly.dropna(
            subset=[
                "close",
                "MA5",
                "MA10",
                "MA20",
            ]
        )

        if not weekly_valid.empty:
            wlast = weekly_valid.iloc[-1]

            weekly_close = safe_number(
                wlast.get("close")
            )

            weekly_ma5 = safe_number(
                wlast.get("MA5")
            )

            weekly_ma10 = safe_number(
                wlast.get("MA10")
            )

            weekly_ma20 = safe_number(
                wlast.get("MA20")
            )

            if min(
                weekly_close,
                weekly_ma5,
                weekly_ma10,
                weekly_ma20,
            ) > 0:

                if weekly_close > weekly_ma5:
                    result["周线评分"] += 5
                    notes.append("周收盘价站上周MA5")

                if weekly_ma5 > weekly_ma10:
                    result["周线评分"] += 5
                    notes.append("周MA5高于周MA10")

                if weekly_ma10 > weekly_ma20:
                    result["周线评分"] += 5
                    notes.append("周MA10高于周MA20")

                if weekly_close > weekly_ma20:
                    result["周线评分"] += 5
                    notes.append("周收盘价站上周MA20")

    # =================================================
    # 六、计算最终综合评分：最高100分
    # =================================================

    daily_total = (
        result["趋势评分"]
        + result["量价评分"]
        + result["形态评分"]
        + result["位置评分"]
    )

    # 原日线评分占85%
    daily_weighted = daily_total * 0.85

    # 周线评分最高贡献15分
    weekly_weighted = (
        result["周线评分"] * 0.75
    )

    total_score = (
        daily_weighted
        + weekly_weighted
    )

    result["综合评分"] = min(
        max(round(total_score), 0),
        100
    )

    result["评分说明"] = notes

    return result
