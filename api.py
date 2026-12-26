
# ============================================================
# 阿斌优选 V6.1
# 云端扫描 API 服务
# ============================================================

import os
import json
import threading
import traceback
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import (
    RESULT_DIR,
    JSON_FILE,
    STATUS_FILE,
)

from scanner_engine import main as run_scanner


# ============================================================
# 基础配置
# ============================================================

APP_NAME = "阿斌优选"
VERSION = "6.1"
CHINA_TZ = ZoneInfo("Asia/Shanghai")

app = FastAPI(
    title=APP_NAME,
    version=VERSION,
    description="全市场股票扫描与选股结果接口",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

scan_lock = threading.Lock()
scan_thread = None


# ============================================================
# 时间与文件工具
# ============================================================

def now_text():
    return datetime.now(CHINA_TZ).isoformat()


def read_json(path, default=None):
    path = Path(path)

    if not path.exists():
        return default

    try:
        with open(
            path,
            "r",
            encoding="utf-8"
        ) as file:
            return json.load(file)

    except Exception:
        return default


def write_status(data):
    RESULT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    data["version"] = VERSION
    data["updated_at"] = now_text()

    temp = str(STATUS_FILE) + ".api.tmp"

    with open(
        temp,
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(
        temp,
        STATUS_FILE
    )


# ============================================================
# 后台扫描任务
# ============================================================

def scan_worker():

    try:

        write_status({
            "status": "running",
            "progress": 0,
            "total": 0,
            "completed": 0,
            "selected": 0,
            "failed": 0,
            "message": "云端扫描任务已启动",
            "started_at": now_text(),
        })

        run_scanner()

        current = read_json(
            STATUS_FILE,
            {}
        )

        if current.get("status") != "success":

            current.update({
                "status": "success",
                "progress": 100,
                "message": "扫描任务执行结束",
            })

            write_status(current)

    except Exception as exc:

        error_text = (
            str(exc)
            + "\n"
            + traceback.format_exc()[-3000:]
        )

        write_status({
            "status": "failed",
            "progress": 0,
            "message": "扫描失败",
            "error": error_text,
        })

    finally:

        scan_lock.release()


# ============================================================
# 1. 服务健康检查
# GET /health
# ============================================================

@app.get("/")
def home():

    return {
        "name": APP_NAME,
        "version": VERSION,
        "message": "阿斌优选云端服务运行正常",
        "time": now_text(),
    }


@app.get("/health")
def health():

    return {
        "status": "ok",
        "version": VERSION,
        "features": {
            "ths_hotlist": True,
            "auction_selector": bool(os.getenv("XTICK_TOKEN", "").strip()),
        },
        "time": now_text(),
    }


@app.get("/auth-check")
def auth_check():
    return {
        "status": "ok",
        "authenticated": False,
        "message": "免密连接可用",
        "version": VERSION,
        "time": now_text(),
    }


# ============================================================
# 2. 启动全市场扫描
# POST /scan
# ============================================================

@app.post("/scan")
def start_scan():

    global scan_thread

    if not scan_lock.acquire(
        blocking=False
    ):

        raise HTTPException(
            status_code=409,
            detail="当前已有扫描任务正在运行，请稍后再试"
        )

    try:

        # Publish the new run state before returning from /scan. Otherwise the
        # Android client can read the previous run's "success" status in the
        # small window before the background thread writes its first update.
        write_status({
            "status": "running",
            "progress": 0,
            "total": 0,
            "completed": 0,
            "selected": 0,
            "failed": 0,
            "message": "扫描任务已排队，正在准备行情列表",
            "started_at": now_text(),
        })

        scan_thread = threading.Thread(
            target=scan_worker,
            name="stock-scan-worker",
            daemon=True,
        )

        scan_thread.start()

        return {
            "success": True,
            "status": "running",
            "message": "全市场扫描已启动",
            "time": now_text(),
        }

    except Exception as exc:

        scan_lock.release()

        raise HTTPException(
            status_code=500,
            detail=f"启动扫描失败：{str(exc)}"
        )


# ============================================================
# 3. 查询扫描进度
# GET /status
# ============================================================

@app.get("/status")
def get_status():

    status = read_json(
        STATUS_FILE,
        {
            "status": "idle",
            "progress": 0,
            "total": 0,
            "completed": 0,
            "selected": 0,
            "failed": 0,
            "message": "尚未执行扫描",
        }
    )

    status["api_version"] = VERSION

    return JSONResponse(
        content=status
    )


# ============================================================
# 4. 获取最新选股结果
# GET /results
# ============================================================

@app.get("/results")
def get_results(limit: int = 100):

    limit = max(
        1,
        min(limit, 500)
    )

    status = read_json(
        STATUS_FILE,
        {}
    )

    current_state = str(status.get("status", "idle")).lower()

    # Never present a previous run's shortlist as if it belonged to the
    # scan currently running or to a failed scan.
    if current_state in ("running", "pending"):
        return {
            "success": True,
            "count": 0,
            "returned": 0,
            "status": current_state,
            "results": [],
            "message": "全市场扫描尚未完成，暂不返回旧名单",
        }

    if current_state in ("failed", "error"):
        return {
            "success": False,
            "count": 0,
            "returned": 0,
            "status": current_state,
            "results": [],
            "message": "最近一次扫描失败，旧名单已隐藏",
            "error": status.get("error", status.get("message", "")),
        }

    if not JSON_FILE.exists():

        return {
            "success": True,
            "count": 0,
            "status": current_state,
            "results": [],
            "message": "暂时没有扫描结果",
        }

    try:

        with open(
            JSON_FILE,
            "r",
            encoding="utf-8"
        ) as file:
            results = json.load(file)

        if not isinstance(results, list):
            results = []

        results.sort(
            key=lambda item: item.get(
                "综合评分",
                0
            ) or 0,
            reverse=True,
        )

        selected = results[:limit]

        return {
            "success": True,
            "count": len(results),
            "returned": len(selected),
            "status": status.get(
                "status",
                "unknown"
            ),
            "results": selected,
            "time": now_text(),
        }

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=f"读取选股结果失败：{str(exc)}"
        )


# ============================================================
# 5. 查询单只股票详情
# GET /stock/{code}
# ============================================================

@app.post("/auction/scan")
def auction_scan(limit: int = 5):
    """Select 3-5 candidates from live 09:15-09:25 auction data."""
    try:
        from scanner.intraday import run_auction_selection
        return run_auction_selection(limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="集合竞价筛选失败：" + str(exc)[:240])


@app.post("/hotlist/scan")
def hotlist_scan(limit: int = 5):
    """Select technically confirmed candidates from THS daily top-100."""
    try:
        from scanner.intraday import run_hotlist_selection
        return run_hotlist_selection(limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="同花顺热榜精选失败：" + str(exc)[:240])


@app.get("/stock/{code}")
def get_stock_detail(code: str):

    if not JSON_FILE.exists():

        raise HTTPException(
            status_code=404,
            detail="暂无选股结果"
        )

    results = read_json(
        JSON_FILE,
        []
    )

    if not isinstance(results, list):
        results = []

    for item in results:

        if item.get("代码") == code:

            return {
                "success": True,
                "data": item,
            }

    raise HTTPException(
        status_code=404,
        detail="没有找到该股票"
    )


# ============================================================
# 启动命令：
# uvicorn api:app --host 0.0.0.0 --port 8000
# ============================================================
