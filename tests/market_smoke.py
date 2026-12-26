"""Live smoke test for the Baostock data source and spawned scanner worker."""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor

from scanner.market import get_stock_list, get_daily_data, login_baostock, logout_baostock
from scanner_engine import scan_one_stock, worker_init


def worker_smoke(stock):
    if not login_baostock():
        raise RuntimeError("Baostock worker login failed")
    try:
        df = get_daily_data(stock[0])
        if df is None or len(df) < 60:
            raise RuntimeError(f"No usable daily bars for {stock[0]}")
        # Exercise the same calculation path used by the full-market scanner.
        result, error = scan_one_stock(stock)
        return {"bars": len(df), "scan_return_valid": result is None or isinstance(result, dict), "error": error}
    finally:
        logout_baostock()


def main():
    stocks = get_stock_list()
    if len(stocks) < 1000:
        raise RuntimeError(f"Unexpectedly small main-board universe: {len(stocks)}")

    sample = next((item for item in stocks if item[0] == "sh.600000"), stocks[0])
    print(f"Main-board universe loaded: {len(stocks)} stocks; sample={sample}")

    # Running from a real module file makes the spawn context behave like Render.
    with ProcessPoolExecutor(
        max_workers=1,
        initializer=worker_init,
        mp_context=multiprocessing.get_context("spawn"),
    ) as pool:
        result = pool.submit(worker_smoke, sample).result(timeout=150)

    if not result["scan_return_valid"]:
        raise RuntimeError("Scanner worker returned an invalid result")
    print(f"Baostock + spawned worker smoke test passed: {result}")


if __name__ == "__main__":
    main()
