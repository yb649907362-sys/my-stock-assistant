"""Run one complete live scan of the Shanghai/Shenzhen main-board universe."""

import json
import time

import scanner_engine
from config import STATUS_FILE


def main():
    started = time.monotonic()
    results = scanner_engine.main()
    elapsed = round(time.monotonic() - started, 2)

    with open(STATUS_FILE, "r", encoding="utf-8") as file:
        status = json.load(file)

    if status.get("status") != "success":
        raise RuntimeError(f"Full-market scan did not finish successfully: {status}")

    total = int(status.get("total", 0))
    completed = int(status.get("completed", 0))
    failed = int(status.get("failed", 0))
    selected = len(results)

    if total < 2500 or completed != total:
        raise RuntimeError(
            f"Incomplete full-market scan: total={total}, completed={completed}"
        )

    if selected > 10:
        raise RuntimeError(f"Shortlist exceeded 10 stocks: {selected}")

    if selected:
        if "核心形态数量" not in results.columns or (results["核心形态数量"] < 1).any():
            raise RuntimeError("候选股缺少核心形态确认")
        if "确认信号数量" not in results.columns or (results["确认信号数量"] < 1).any():
            raise RuntimeError("候选股缺少止稳/反弹确认")
        if (results["周线评分"] < 10).any():
            raise RuntimeError("候选股周线评分不足")
        invalid_price = results[
            (results["收盘价"].isna())
            | (results["收盘价"] <= 0)
            | (results["收盘价"] > 50)
        ]
        invalid_score = results[results["综合评分"] < 72]
        if not invalid_price.empty or not invalid_score.empty:
            raise RuntimeError(
                f"筛选规则校验失败：价格异常{len(invalid_price)}只，"
                f"综合评分低于72分{len(invalid_score)}只"
            )

    print(
        "FULL_MARKET_SCAN_RESULT "
        f"total={total} completed={completed} failed={failed} "
        f"selected={selected} elapsed_seconds={elapsed}"
    )

    if selected:
        columns = ["代码", "名称", "收盘价", "综合评分", "评级", "形态"]
        print("TOP_SELECTED_STOCKS")
        print(results[columns].head(10).to_string(index=False))
    else:
        print("NO_STOCKS_PASSED_CURRENT_FILTERS")


if __name__ == "__main__":
    main()
