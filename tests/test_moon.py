"""Moon phases (the "Moon phases" Pine indicator): Red from a new moon to the full moon, Blue after it."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from stock_entry.moon import (BLUE, FULL_MOON, NEW_MOON, RED, apply_to_scan, empty_moon, last_event, moon_columns,
                              moon_fields, phase_time, with_moon)

pytestmark = pytest.mark.unit

# Published times (UT): new moon 11 Jan 2024 11:57, full moon 25 Jan 2024 17:54, new moon 9 Feb 2024 22:59.
NEW_JAN, FULL_JAN, NEW_FEB = datetime(2024, 1, 11, 11, 57), datetime(2024, 1, 25, 17, 54), datetime(2024, 2, 9, 22, 59)
HOUR = 3600


def test_the_formula_gives_the_published_moon_times() -> None:
    for when, kind in ((NEW_JAN, NEW_MOON), (FULL_JAN, FULL_MOON), (NEW_FEB, NEW_MOON)):
        found_kind, found_at = last_event(when + pd.Timedelta(hours=6))
        assert found_kind == kind and abs((found_at - when).total_seconds()) < HOUR
    assert phase_time(1535.0) < phase_time(1535.5) < phase_time(1536.0)      # new, full, new: 14.8 days apart
    assert 14 < (phase_time(1535.5) - phase_time(1535.0)).total_seconds() / 86400 < 16


def test_a_bar_is_red_from_the_new_moon_and_blue_from_the_full_moon() -> None:
    days = pd.bdate_range("2024-01-08", "2024-02-12")
    found = dict(zip(days.strftime("%Y-%m-%d"), moon_columns(days)))
    assert found["2024-01-10"] == (BLUE, None)                 # still the waning moon of December
    assert found["2024-01-11"] == (RED, NEW_MOON)            # new moon at 11:57, before the 15:30 close
    assert found["2024-01-12"] == (RED, None)
    assert found["2024-01-25"] == (RED, None)                # full moon at 17:54, after the close
    assert found["2024-01-26"] == (BLUE, FULL_MOON)            # the first bar that closed after it
    assert found["2024-02-09"] == (BLUE, None)                 # new moon at 22:59, after the close
    assert found["2024-02-12"] == (RED, NEW_MOON)            # Monday: the first bar after it
    assert found["2024-01-08"][1] is None                     # the first bar never carries a mark


def test_the_latest_bar_gives_mfinal_and_the_day_it_began() -> None:
    bars = pd.DataFrame({"Date": pd.bdate_range("2024-01-02", "2024-01-31")})
    assert moon_fields(bars) == {"d1_mfinal": BLUE, "d1_mfinal_at": "2024-01-26", "d1_mfinal_moon": FULL_MOON}
    assert moon_fields(bars.head(12)) == {"d1_mfinal": RED, "d1_mfinal_at": "2024-01-11", "d1_mfinal_moon": NEW_MOON}
    short = moon_fields(bars.tail(2))                         # the phase began before the first bar
    assert short == {"d1_mfinal": BLUE, "d1_mfinal_at": None, "d1_mfinal_moon": FULL_MOON}
    assert moon_fields(pd.DataFrame()) == empty_moon() and moon_fields(None) == empty_moon()
    assert moon_fields(pd.DataFrame({"Date": ["not a day"]})) == empty_moon()
    assert set(empty_moon()) == set(short) and empty_moon()["d1_mfinal"] is None


def test_records_get_the_colour_and_the_mark_of_their_day() -> None:
    records = [{"time": "2024-01-10", "close": 1.0}, {"time": "2024-01-11", "close": 2.0}, {"time": None}]
    marked = with_moon(records, "time")
    assert marked[0] == {"time": "2024-01-10", "close": 1.0, "mfinal": BLUE, "moon_event": None}
    assert (marked[1]["mfinal"], marked[1]["moon_event"]) == (RED, NEW_MOON)
    assert (marked[2]["mfinal"], marked[2]["moon_event"]) == (None, None) and "mfinal" not in records[0]
    assert with_moon([], "time") == []


def test_apply_to_scan_fills_every_row_from_its_daily_bars() -> None:
    bars = pd.DataFrame({"Date": pd.bdate_range("2024-01-02", "2024-01-31")})
    scan = {"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}
    updated, found = apply_to_scan(scan, {"A.NS": bars})
    assert found == 1 and updated["rows"][0]["d1_mfinal"] == BLUE
    assert updated["rows"][1] == {"ticker": "B.NS", **empty_moon()} and scan["rows"][0] == {"ticker": "A.NS"}


def test_build_row_and_the_stock_page_carry_the_moon() -> None:
    from stock_entry.analysis import analyze, build_row
    from stock_entry.summary import history_records
    from stock_entry.tickers import Ticker

    days = pd.bdate_range("2023-06-01", "2024-01-31")
    prices = pd.DataFrame({"Date": days, "Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1000.0})
    analyzed = analyze(prices)
    assert build_row(Ticker("A.NS"), analyzed)["d1_mfinal"] == BLUE
    records = with_moon(history_records(analyzed, 5), "Date")
    assert [record["mfinal"] for record in records] == [RED, BLUE, BLUE, BLUE, BLUE]
    assert records[1]["moon_event"] == FULL_MOON


def test_run_updates_the_saved_scan(tmp_path) -> None:
    import json
    from dataclasses import replace

    from stock_entry.config import Settings
    from stock_entry.moon import run

    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    assert run(settings) == 1                                   # no saved scan
    settings.scan_path.write_text(json.dumps({"rows": [{"ticker": "A.NS"}]}), encoding="utf-8")
    assert run(settings) == 1                                   # no daily bars
    days = pd.bdate_range("2024-01-02", "2024-01-31")
    pd.DataFrame({"Ticker": "A.NS", "Date": days, "Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0,
                  "Volume": 1.0}).to_csv(settings.daily_bars_path, index=False)
    assert run(settings) == 0
    assert json.loads(settings.scan_path.read_text(encoding="utf-8"))["rows"][0]["d1_mfinal"] == BLUE
