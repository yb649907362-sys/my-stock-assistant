"""High-selectivity daily-chart pattern recognition for the main-board scanner."""

import pandas as pd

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


def _num(value, default=0.0):
    try:
        value = float(value)
        return default if pd.isna(value) else value
    except (TypeError, ValueError, OverflowError):
        return default


def detect_patterns(df):
    """Return core setup flags, confirmation flags and a 0-40 setup score.

    Core setups are bottom consolidation, limit-up pullback, box breakout and
    low-volume pullback. A stock without at least one core setup is not a
    selectable candidate, regardless of its trend score.
    """
    result = {
        "底部蓄势": False,
        "涨停回调": False,
        "箱体突破": False,
        "缩量回踩": False,
        "均线企稳": False,
        "止跌反弹": False,
        "核心形态数量": 0,
        "确认信号数量": 0,
        "形态评分": 0,
        "形态说明": [],
    }

    required = ["open", "high", "low", "close", "volume", "MA5", "MA10", "MA20"]
    if df is None or len(df) < max(60, BOX_PERIOD + 5) or not all(c in df.columns for c in required):
        result["形态说明"] = ["数据不足或缺少必要指标"]
        return result

    d = df[required].copy().reset_index(drop=True)
    for col in required:
        d[col] = pd.to_numeric(d[col], errors="coerce")
    d = d.dropna(subset=required).reset_index(drop=True)
    if len(d) < max(60, BOX_PERIOD + 5):
        result["形态说明"] = ["有效数据不足"]
        return result

    last = d.iloc[-1]
    prev = d.iloc[-2]
    close, op, high, low, volume = (_num(last[x]) for x in ("close", "open", "high", "low", "volume"))
    ma5, ma10, ma20 = (_num(last[x]) for x in ("MA5", "MA10", "MA20"))
    prev_close = _num(prev["close"])
    if min(close, ma5, ma10, ma20, volume) <= 0:
        result["形态说明"] = ["价格、成交量或均线无效"]
        return result

    notes = []
    score = 0
    core_count = 0
    confirm_count = 0

    # Use only completed bars before today as volume baselines. This avoids
    # comparing today's volume with an average that already includes itself.
    prior5_vol = _num(d["volume"].iloc[-6:-1].mean())
    prior10_vol = _num(d["volume"].iloc[-11:-1].mean())
    vol5 = _num(d["volume"].tail(5).mean())
    ma_spread = (max(ma5, ma10, ma20) - min(ma5, ma10, ma20)) / min(ma5, ma10, ma20) * 100

    # 1) Bottom accumulation: compressed MAs, tight range, near MA20 and
    # without a material deterioration in the medium-term average.
    if ENABLE_BOTTOM_CONVERGENCE:
        recent = d.tail(15)
        range_pct = (_num(recent["high"].max()) / max(_num(recent["low"].min()), 0.001) - 1) * 100
        ma20_5ago = _num(d.iloc[-6]["MA20"])
        ma20_stable = ma20_5ago > 0 and ma20 >= ma20_5ago * 0.98
        near_ma20 = ma20 * 0.97 <= close <= ma20 * 1.08
        volume_quiet = prior10_vol > 0 and vol5 <= prior10_vol * 1.15
        if ma_spread <= MA_CONVERGENCE_LIMIT and range_pct <= 18 and ma20_stable and near_ma20 and volume_quiet:
            result["底部蓄势"] = True
            score += 12
            core_count += 1
            notes.append("底部蓄势：均线收敛、区间收窄、MA20走平")

    # 2) Box breakout: compare today's bar against the preceding 20 bars;
    # volume baseline excludes today and breakout must not be excessively extended.
    if ENABLE_BOX_BREAKOUT and len(d) > BOX_PERIOD + 5:
        box = d.iloc[-(BOX_PERIOD + 1):-1]
        box_high = _num(box["high"].max())
        box_low = _num(box["low"].min())
        box_width = (box_high / max(box_low, 0.001) - 1) * 100
        breakout = close > box_high * 1.002 and prev_close <= box_high * 1.01
        volume_confirm = prior5_vol > 0 and volume >= prior5_vol * max(BREAKOUT_VOLUME_RATIO, 1.25)
        not_chasing = close <= ma20 * 1.12
        if box_width <= 22 and breakout and volume_confirm and not_chasing:
            result["箱体突破"] = True
            score += 15
            core_count += 1
            notes.append("箱体突破：窄幅整理后放量站上箱顶")

    # 3) Shrinking pullback: recent pullback near MA10/MA20 with today's
    # volume clearly below the prior five-session average.
    if ENABLE_SHRINK_PULLBACK and len(d) >= 8:
        pullback_3d = close < prev_close and _num(d.iloc[-3]["close"]) < _num(d.iloc[-4]["close"])
        volume_shrink = prior5_vol > 0 and volume <= prior5_vol * min(SHRINK_VOLUME_RATIO, 0.85)
        support_ok = close >= ma10 * (1 - PULLBACK_DISTANCE_LIMIT / 100) and close >= ma20 * 0.97
        no_breakdown = close >= low * 1.002 and low >= ma20 * 0.95
        if pullback_3d and volume_shrink and support_ok and no_breakdown:
            result["缩量回踩"] = True
            score += 13
            core_count += 1
            notes.append("缩量回踩：回调量能收缩且守住10/20日线区域")

    # 4) Limit-up pullback: recognize a recent main-board limit-up, followed
    # by 1-3 sessions of controlled pullback with lower volume.
    recent = d.tail(5).reset_index(drop=True)
    limitup_pos = None
    for i in range(1, len(recent) - 1):
        pclose = _num(recent.iloc[i - 1]["close"])
        this_close = _num(recent.iloc[i]["close"])
        if pclose > 0 and (this_close / pclose - 1) * 100 >= 9.5:
            limitup_pos = i
    if limitup_pos is not None:
        days_after = len(recent) - 1 - limitup_pos
        limitup_vol = _num(recent.iloc[limitup_pos]["volume"])
        pullback_low = _num(recent.iloc[limitup_pos + 1:]["low"].min())
        controlled = 1 <= days_after <= 3 and limitup_vol > 0 and volume <= limitup_vol * 0.85
        support = pullback_low >= ma20 * 0.97 and close >= ma10 * 0.97
        not_extended = close <= ma20 * 1.15
        if controlled and support and not_extended:
            result["涨停回调"] = True
            score += 13
            core_count += 1
            notes.append("涨停回调：涨停后1至3日缩量整理，支撑未破")

    # Confirmation signals add quality but cannot substitute for a core setup.
    if low <= ma10 * 1.015 and close >= ma10 and close >= ma20 and close >= op:
        result["均线企稳"] = True
        score += 4
        confirm_count += 1
        notes.append("确认：回踩10日线收复并站稳")

    recent_low = _num(d["low"].tail(5).min())
    prior_low = _num(d["low"].iloc[-10:-5].min())
    if prior_low > 0 and recent_low >= prior_low * 0.995 and close > prev_close and close >= op and close > ma5:
        result["止跌反弹"] = True
        score += 4
        confirm_count += 1
        notes.append("确认：低点止跌并出现向上收复")

    result["核心形态数量"] = core_count
    result["确认信号数量"] = confirm_count
    result["形态评分"] = min(score, 40)
    if not notes:
        notes.append("无符合高标准的核心形态")
    result["形态说明"] = notes
    return result
