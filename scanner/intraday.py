"""Intraday candidate selectors: THS hot rank and XTick opening auction.

The hot-rank endpoint is public but undocumented and may change. Auction data
requires a user-owned XTick token configured as XTICK_TOKEN on the server.
No simulated or cached data is returned as live data.
"""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

CHINA_TZ = ZoneInfo("Asia/Shanghai")
THS_URL = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock"
XTICK_URL = "https://api.xtick.top/doc/bid/time"


def _get_json(url, headers=None, timeout=12):
    request = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"数据源 HTTP 状态异常：{response.status}")
        raw = response.read()
        if len(raw) > 8 * 1024 * 1024:
            raise RuntimeError("数据源响应过大，已拒绝处理")
        return json.loads(raw.decode("utf-8"))


def _main_board(code):
    code = str(code or "").strip()
    return (
        (code.startswith("60") or code.startswith("68") is False and code.startswith("60"))
        or code.startswith("00") or code.startswith("001")
    ) and not code.startswith(("300", "301", "688", "689", "8", "4")


def _number(value, default=0.0):
    try:
        result = float(str(value).replace(",", "").replace("%", "").strip())
        if result != result or abs(result) == float("inf"):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def fetch_ths_hotlist(period="day"):
    if period not in ("day", "hour"):
        raise ValueError("热榜周期只支持 day 或 hour")
    query = urllib.parse.urlencode({
        "stock_type": "a",
        "type": period,
        "list_type": "normal",
    })
    payload = _get_json(
        THS_URL + "?" + query,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://eq.10jqka.com.cn/",
        },
    )
    if not isinstance(payload, dict) or payload.get("status_code") not in (0, "0", None):
        raise RuntimeError("同花顺热榜接口返回异常：" + str(payload.get("status_msg", "未知错误"))[:160])
    data = payload.get("data") or {}
    rows = data.get("stock_list") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) < 50:
        raise RuntimeError(f"同花顺热榜数据不完整：收到 {len(rows) if isinstance(rows, list) else 0} 条")
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code", "")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        tag = row.get("tag") if isinstance(row.get("tag"), dict) else {}
        result.append({
            "代码": code,
            "名称": str(row.get("name", "")),
            "热榜排名": int(_number(row.get("order"), 9999)),
            "热度值": _number(row.get("rate")),
            "当日涨跌幅": _number(row.get("rise_and_fall")),
            "概念": "、".join(tag.get("concept_tag") or []) if isinstance(tag.get("concept_tag"), list) else str(tag.get("concept_tag", "")),
            "人气标签": str(tag.get("popularity_tag", "")),
        })
    result.sort(key=lambda x: x["热榜排名"])
    if len(result) < 50:
        raise RuntimeError(f"同花顺热榜去重后仅剩 {len(result)} 条，拒绝冒充前100")
    return result[:100]


def fetch_auction():
    token = os.getenv("XTICK_TOKEN", "").strip()
    if not token:
        raise RuntimeError("集合竞价数据源尚未配置：需要在云端环境变量中设置 XTICK_TOKEN（XTick账号申请）")
    params = urllib.parse.urlencode({"type": 1, "code": "all", "token": token})
    payload = _get_json(
        XTICK_URL + "?" + params,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        timeout=18,
    )
    rows = payload
    if isinstance(payload, dict):
        rows = payload.get("data", payload.get("list", payload.get("result", [])))
        if isinstance(rows, dict):
            rows = rows.get("list", rows.get("data", []))
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("集合竞价数据源没有返回有效全市场数据")
    return rows


def score_auction_rows(rows, now=None):
    now = now or datetime.now(CHINA_TZ)
    candidates = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code", "")).strip()
        if not _main_board(code):
            continue
        price = _number(row.get("price"))
        preclose = _number(row.get("close"))
        amount = _number(row.get("jje"))
        unmatched = _number(row.get("noe"))
        trend = int(_number(row.get("trend")))
        pct = _number(row.get("jjzf"))
        stamp = _number(row.get("time"))
        if not code or price <= 0 or preclose <= 0 or price > 50 or amount <= 0:
            continue
        # Do not select extreme gaps or weak/negative unmatched order flow.
        if pct < 0.5 or pct > 5.0 or unmatched <= 0 or trend < 0:
            continue
        # Require meaningful participation; amount is in yuan in XTick schema.
        if amount < 3_000_000:
            continue
        amount_score = min(20, max(0, amount / 1_000_000))
        flow_ratio = min(1.0, max(0.0, unmatched / max(amount, 1)))
        gap_score = max(0, 20 - abs(pct - 2.2) * 5)
        score = round(35 + amount_score + flow_ratio * 20 + gap_score, 2)
        # Keep latest snapshot per stock.
        item = {
            "代码": code, "名称": str(row.get("name", "")),
            "竞价涨幅": round(pct, 2), "竞价价": round(price, 2),
            "竞价金额": round(amount, 2), "未匹配金额": round(unmatched, 2),
            "买卖倾向": "买方占优" if trend > 0 else "中性",
            "竞价评分": score, "数据时间戳": int(stamp) if stamp else None,
        }
        old = candidates.get(code)
        if old is None or (item["数据时间戳"] or 0) > (old["数据时间戳"] or 0):
            candidates[code] = item
    return sorted(candidates.values(), key=lambda x: (x["竞价评分"], x["竞价金额"]), reverse=True)


def technical_confirm(candidates, limit=5):
    """Use the existing V6.1 daily/weekly gates to confirm intraday candidates."""
    if not candidates:
        return []
    from concurrent.futures import ProcessPoolExecutor, as_completed
    import multiprocessing
    from config import MAX_WORKERS
    from scanner_engine import worker_init, scan_one_stock

    selected = []
    workers = max(1, min(3, int(MAX_WORKERS)))
    stocks = [(x["代码"], x["名称"]) for x in candidates[:100]]
    with ProcessPoolExecutor(
        max_workers=workers,
        initializer=worker_init,
        mp_context=multiprocessing.get_context("spawn"),
    ) as executor:
        futures = {executor.submit(scan_one_stock, stock): stock for stock in stocks}
        for future in as_completed(futures):
            try:
                result, error = future.result()
            except Exception:
                continue
            if result:
                selected.append(result)
    selected.sort(
        key=lambda x: (x.get("综合评分", 0), x.get("形态评分", 0), x.get("周线评分", 0)),
        reverse=True,
    )
    return selected[:limit]


def run_hotlist_selection(limit=5):
    limit = max(3, min(5, int(limit)))
    raw = fetch_ths_hotlist("day")
    # Only Shanghai/Shenzhen main-board names; no ChiNext, STAR or Beijing.
    universe = [x for x in raw if _main_board(x["代码"])]
    if not universe:
        raise RuntimeError("同花顺前100中没有符合沪深主板范围的股票")
    technical = technical_confirm(universe, limit=5)
    rank_map = {x["代码"]: x for x in universe}
    out = []
    for stock in technical:
        hot = rank_map.get(stock["代码"], {})
        # Technical quality dominates; hot-rank is a tie-breaker, not a buy signal.
        hot_bonus = max(0, 10 - (hot.get("热榜排名", 100) - 1) * 0.1)
        item = dict(stock)
        item.update({
            "热榜排名": hot.get("热榜排名"),
            "热度值": hot.get("热度值"),
            "当日涨跌幅": hot.get("当日涨跌幅"),
            "概念": hot.get("概念", ""),
            "热榜加权分": round(hot_bonus, 2),
            "精选依据": "同花顺热榜前100 + V6.1日线/周线形态确认",
        })
        out.append(item)
    out.sort(key=lambda x: (x["综合评分"] + x["热榜加权分"], x["形态评分"]), reverse=True)
    return {
        "source": "同花顺公开热榜（日榜）",
        "source_count": len(raw),
        "mainboard_count": len(universe),
        "selected_count": min(limit, len(out)),
        "results": out[:limit],
        "message": "只保留通过V6.1技术形态门槛的热榜股票，不为凑数降低条件",
    }


def run_auction_selection(limit=5):
    limit = max(3, min(5, int(limit)))
    now = datetime.now(CHINA_TZ)
    if (now.hour, now.minute) < (9, 15) or (now.hour, now.minute) > (9, 25):
        raise RuntimeError("集合竞价精选仅在交易日北京时间09:15—09:25开放")
    raw = fetch_auction()
    auction = score_auction_rows(raw, now=now)
    if not auction:
        raise RuntimeError("当前竞价数据中没有满足价格、竞价金额、涨幅和买方未匹配条件的主板股票")
    technical = technical_confirm(auction, limit=5)
    auc_map = {x["代码"]: x for x in auction}
    out = []
    for stock in technical:
        item = dict(stock)
        item.update(auc_map.get(stock["代码"], {}))
        item["精选依据"] = "9:15—9:25集合竞价强度 + V6.1日线/周线形态确认"
        out.append(item)
    out.sort(key=lambda x: (x.get("综合评分", 0), x.get("竞价评分", 0)), reverse=True)
    return {
        "source": "XTick实时集合竞价",
        "source_count": len(raw),
        "auction_candidates": len(auction),
        "selected_count": min(limit, len(out)),
        "results": out[:limit],
        "stage": "9:15—9:20可撤单；9:20—9:25不可撤单",
        "message": "竞价阶段候选需结合开盘后承接确认，不构成自动买入信号",
    }
