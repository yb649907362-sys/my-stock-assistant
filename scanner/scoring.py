"""Conservative multi-timeframe scoring for high-selectivity candidates."""

import pandas as pd


def _num(value, default=0.0):
    try:
        value = float(value)
        return default if pd.notna(value) else default
    except (TypeError, ValueError, OverflowError):
        return default


def calculate_score(df, pattern_result=None, weekly=None):
    result = {
        "综合评分": 0, "趋势评分": 0, "量价评分": 0,
        "形态评分": 0, "位置评分": 0, "周线评分": 0,
        "评分说明": [],
    }
    if df is None or len(df) < 60:
        return result

    required = ["close", "volume", "MA5", "MA10", "MA20"]
    if not all(c in df.columns for c in required):
        return result
    d = df[required].copy()
    for col in required:
        d[col] = pd.to_numeric(d[col], errors="coerce")
    d = d.dropna(subset=required).reset_index(drop=True)
    if len(d) < 60:
        return result

    last = d.iloc[-1]
    close, volume = _num(last["close"]), _num(last["volume"])
    ma5, ma10, ma20 = (_num(last[x]) for x in ("MA5", "MA10", "MA20"))
    if min(close, volume, ma5, ma10, ma20) <= 0:
        return result

    notes = []
    trend = 0
    if ma5 > ma10:
        trend += 6
        notes.append("日线MA5高于MA10")
    if ma10 > ma20:
        trend += 6
        notes.append("日线MA10高于MA20")
    if close >= ma20:
        trend += 4
        notes.append("收盘价站在日MA20上方")
    ma20_5ago = _num(d.iloc[-6]["MA20"])
    if ma20_5ago > 0 and ma20 >= ma20_5ago * 1.005:
        trend += 4
        notes.append("日MA20方向向上")
    result["趋势评分"] = trend

    # Compare today's volume to prior bars, not a mean containing today.
    prior5_vol = _num(d["volume"].iloc[-6:-1].mean())
    volume_score = 0
    if prior5_vol > 0:
        ratio = volume / prior5_vol
        if 0.75 <= ratio <= 1.8:
            volume_score += 5
            notes.append("量能处于温和有效区间")
        if close > _num(d.iloc[-2]["close"]) and ratio >= 1.05:
            volume_score += 5
            notes.append("上涨伴随量能确认")
    result["量价评分"] = volume_score

    if isinstance(pattern_result, dict):
        result["形态评分"] = min(max(int(_num(pattern_result.get("形态评分", 0))), 0), 40)
        pnotes = pattern_result.get("形态说明", [])
        if isinstance(pnotes, list):
            notes.extend(str(x) for x in pnotes)
        elif pnotes:
            notes.append(str(pnotes))

    # Prefer the lower-middle part of the 60-session range, but reject a
    # candidate already stretched far above its medium-term average.
    high60 = _num(d["close"].tail(60).max())
    low60 = _num(d["close"].tail(60).min())
    position_score = 0
    if high60 > low60:
        pos = (close - low60) / (high60 - low60)
        if 0.15 <= pos <= 0.65:
            position_score = 12
            notes.append("处于60日区间低位至中低位")
        elif 0.65 < pos <= 0.78:
            position_score = 6
            notes.append("处于60日区间中位偏上")
    extension = (close / ma20 - 1) * 100
    if extension <= 8:
        position_score += 8
        notes.append("距离日MA20不超过8%，未明显乖离")
    elif extension <= 12:
        position_score += 4
        notes.append("距离日MA20不超过12%")
    result["位置评分"] = min(position_score, 20)

    weekly_required = ["close", "MA5", "MA10", "MA20"]
    weekly_score = 0
    if weekly is not None and hasattr(weekly, "empty") and not weekly.empty and all(c in weekly.columns for c in weekly_required):
        w = weekly.copy()
        for col in weekly_required:
            w[col] = pd.to_numeric(w[col], errors="coerce")
        w = w.dropna(subset=weekly_required)
        if len(w) >= 20:
            wl = w.iloc[-1]
            wc, wm5, wm10, wm20 = (_num(wl[x]) for x in ("close", "MA5", "MA10", "MA20"))
            if wc >= wm20:
                weekly_score += 5
                notes.append("周收盘价站在周MA20上方")
            if wm5 >= wm10:
                weekly_score += 5
                notes.append("周MA5不弱于周MA10")
            if wm10 >= wm20:
                weekly_score += 5
                notes.append("周MA10不弱于周MA20")
            wm20_3ago = _num(w.iloc[-4]["MA20"])
            if wm20_3ago > 0 and wm20 >= wm20_3ago:
                weekly_score += 5
                notes.append("周MA20走平或向上")
    result["周线评分"] = weekly_score

    total = (
        result["趋势评分"] / 20 * 20
        + result["量价评分"] / 10 * 10
        + result["形态评分"] / 40 * 40
        + result["位置评分"] / 20 * 15
        + result["周线评分"] / 20 * 15
    )
    result["综合评分"] = min(max(round(total), 0), 100)
    result["评分说明"] = notes
    return result
