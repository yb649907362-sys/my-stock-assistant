"""Offline validation for intraday selectors; no live data or secrets required."""
from datetime import datetime
from zoneinfo import ZoneInfo

from scanner import intraday


def main():
    assert intraday._main_board("600000")
    assert intraday._main_board("000001")
    assert intraday._main_board("001979")
    assert not intraday._main_board("300750")
    assert not intraday._main_board("688001")
    assert not intraday._main_board("830001")

    sample = [
        {"code": "600000", "name": "浦发银行", "price": 10.2, "close": 10.0,
         "jjzf": 2.0, "jje": 12_000_000, "noe": 3_000_000, "trend": 1, "time": 1760000000000},
        {"code": "300750", "name": "宁德时代", "price": 200, "close": 195,
         "jjzf": 2.5, "jje": 90_000_000, "noe": 20_000_000, "trend": 1},
        {"code": "000002", "name": "万科A", "price": 8.0, "close": 8.0,
         "jjzf": 0.0, "jje": 15_000_000, "noe": 2_000_000, "trend": 1},
        {"code": "600001", "name": "测试股", "price": 8.0, "close": 8.0,
         "jjzf": 2.0, "jje": 1_000_000, "noe": 500_000, "trend": 1},
    ]
    scored = intraday.score_auction_rows(sample)
    assert len(scored) == 1, scored
    assert scored[0]["代码"] == "600000"

    original = intraday._get_json
    try:
        intraday._get_json = lambda *args, **kwargs: {
            "status_code": 0,
            "data": {"stock_list": [
                {"code": f"{600000+i}", "name": f"样例{i}", "order": i+1,
                 "rate": "90", "rise_and_fall": "1.2", "tag": {}}
                for i in range(100)
            ]},
        }
        rows = intraday.fetch_ths_hotlist("day")
        assert len(rows) == 100
        assert rows[0]["热榜排名"] == 1
        assert rows[-1]["热榜排名"] == 100
    finally:
        intraday._get_json = original

    print("INTRADAY_OFFLINE_TEST_PASS board_filter=ok auction_filter=ok ths_top100_parser=ok")


if __name__ == "__main__":
    main()
