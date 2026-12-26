"""Free-data selector: technically confirmed candidates from the THS daily hot list.
The public endpoint is undocumented and may change; failures are reported explicitly.
"""
import json
import re
import urllib.parse
import urllib.request

THS_URL = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock"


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



def normalize_baostock_code(code):
    """Convert THS A-share codes to Baostock's sh.XXXXXX / sz.XXXXXX form."""
    value = str(code or "").strip().lower().replace(" ", "")
    match = re.fullmatch(r"(?:sh\.|sz\.)?(\d{6})(?:\.(?:sh|sz))?", value)
    if not match:
        match = re.fullmatch(r"(sh|sz)(\d{6})", value)
        if not match:
            return ""
        value = match.group(2)
    else:
        value = match.group(1)
    if value.startswith("60"):
        return "sh." + value
    if value.startswith("00"):
        return "sz." + value
    return ""


def _main_board(code):
    return bool(normalize_baostock_code(code))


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
    if not isinstance(rows, list) or len(rows) < 100:
        raise RuntimeError(f"同花顺接口当前仅返回 {len(rows) if isinstance(rows, list) else 0} 条，未达到完整前100条；本次不进行精选，避免把不完整榜单冒充前100")
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = normalize_baostock_code(row.get("code", ""))
        if not code or code in seen:
            continue
        seen.add(code)
        tag = row.get("tag") if isinstance(row.get("tag"), dict) else {}
        result.append({
            "榜单原始条数": len(rows),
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
        raise RuntimeError(f"同花顺前100中可识别的沪深主板股票仅 {len(result)} 只，数据不足，停止精选")
    return result[:100]


def technical_confirm(candidates, limit=5):
    """Use the existing V6.1 daily/weekly gates to confirm intraday candidates."""
    if not candidates:
        return []
    from concurrent.futures import ProcessPoolExecutor, as_completed
    import multiprocessing
    from config import MAX_WORKERS
    from scanner_engine import worker_init, scan_one_stock

    selected = []
    worker_errors = []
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
            except Exception as exc:
                worker_errors.append(str(exc))
                continue
            if result:
                selected.append(result)
    if worker_errors and not selected:
        raise RuntimeError(
            "技术复核工作进程未能正常运行：" + worker_errors[0][:180]
        )
    selected.sort(
        key=lambda x: (x.get("综合评分", 0), x.get("形态评分", 0), x.get("周线评分", 0)),
        reverse=True,
    )
    return selected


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
            "精选依据": "同花顺热榜前100 + V6.2日线/周线形态确认",
        })
        out.append(item)
    out.sort(key=lambda x: (x["综合评分"] + x["热榜加权分"], x["形态评分"]), reverse=True)
    return {
        "source": "同花顺公开热榜（日榜）",
        "source_count": raw[0].get("榜单原始条数", len(raw)),
        "mainboard_count": len(universe),
        "selected_count": min(limit, len(out)),
        "results": out[:limit],
        "message": "先取同花顺完整前100，再仅保留沪深主板并通过V6.2技术形态门槛的股票；不为凑数降低条件",
    }


