import pandas as pd


def detect_patterns(df):
    """
    V4.0 股票形态识别引擎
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

    if df is None or len(df) < 30:
        return result

    d = df.copy()

    required = ["close", "volume", "MA5", "MA10", "MA20"]
    if not all(c in d.columns for c in required):
        return result

    d = d.dropna(subset=required)

    if len(d) < 20:
        return result

    last = d.iloc[-1]
    prev = d.iloc[-2]

    close = float(last["close"])
    volume = float(last["volume"])

    # 1. 底部蓄势：近期波动收窄
    recent = d.tail(10)
    amplitude = (
        recent["close"].max() -
        recent["close"].min()
    ) / max(close, 0.01) * 100

    if amplitude <= 12 and volume < d["volume"].tail(20).mean():
        result["底部蓄势"] = True
        result["形态评分"] += 20
        result["形态说明"].append("底部缩量蓄势")

    # 2. 涨停后1-2日回调
    if "涨跌幅" in d.columns:
        prior = d.iloc[-3:-1]
        if len(prior) == 2:
            if (prior["涨跌幅"] >= 9.5).any():
                if close >= float(last["MA10"]) * 0.97:
                    result["涨停回调"] = True
                    result["形态评分"] += 20
                    result["形态说明"].append("涨停后回调")

    # 3. 箱体突破
    if len(d) >= 21:
        box = d.iloc[-21:-1]
        resistance = float(box["close"].max())

        if close > resistance and volume > float(
            d["volume"].tail(5).mean()
        ):
            result["箱体突破"] = True
            result["形态评分"] += 20
            result["形态说明"].append("箱体向上突破")

    # 4. 缩量回踩
    if (
        close >= float(last["MA10"]) * 0.98
        and volume < float(d["volume"].tail(5).mean())
    ):
        result["缩量回踩"] = True
        result["形态评分"] += 15
        result["形态说明"].append("缩量回踩均线")

    # 5. 均线企稳
    if (
        close >= float(last["MA5"])
        and float(last["MA5"]) >= float(last["MA10"])
        and close >= float(last["MA20"])
    ):
        result["均线企稳"] = True
        result["形态评分"] += 15
        result["形态说明"].append("均线支撑企稳")

    # 6. 止跌反弹
    if (
        close > float(prev["close"])
        and volume >= float(prev["volume"])
        and close >= float(last["MA5"])
    ):
        result["止跌反弹"] = True
        result["形态评分"] += 10
        result["形态说明"].append("放量止跌反弹")

    result["形态评分"] = min(result["形态评分"], 100)

    return result
