"""Offline validation for the free THS hot-list selector."""
from scanner import intraday


def main():
    assert intraday._main_board("600000")
    assert intraday._main_board("000001")
    assert intraday._main_board("001979")
    assert intraday.normalize_baostock_code("600000") == "sh.600000"
    assert intraday.normalize_baostock_code("000001") == "sz.000001"
    assert intraday.normalize_baostock_code("sh600000") == "sh.600000"
    assert intraday.normalize_baostock_code("000001.SZ") == "sz.000001"
    assert not intraday._main_board("300750")
    assert not intraday._main_board("688001")
    assert not intraday._main_board("830001")
    assert not intraday.normalize_baostock_code("300750")
    assert not intraday.normalize_baostock_code("688001")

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

    assert not hasattr(intraday, "fetch_auction")
    assert not hasattr(intraday, "run_auction_selection")
    print("FREE_HOTLIST_OFFLINE_TEST_PASS board_filter=ok symbol_normalization=ok ths_top100_parser=ok no_xtick_dependency=ok")


if __name__ == "__main__":
    main()
