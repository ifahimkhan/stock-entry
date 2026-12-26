"""EMA Ribbon Crossover: the 10 / 20 / 50 EMA order, the day it forms, and which stocks are listed."""
from __future__ import annotations

import json
import re
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from stock_entry.config import PROJECT_ROOT, Settings
from stock_entry.analysis import analyze
from stock_entry.ema_ribbon import (MIN_BARS, MIN_PB, NEW_SESSIONS, apply_to_scan, ema_ribbon_fields, empty_ema_ribbon,
                                    non_financial, passes_pb, priced, run, safe_ema_ribbon_fields, signal_days)

pytestmark = pytest.mark.unit
FLAT = 100.0


def bars(*after: float, flat: int = MIN_BARS + 10) -> pd.DataFrame:
    """`flat` days at 100 (every EMA is 100: not aligned), then the closes in `after`; open = close."""
    closes = [FLAT] * flat + list(after)
    frame = pd.DataFrame({"Open": closes, "High": [c + 0.5 for c in closes], "Low": [c - 0.5 for c in closes],
                          "Close": closes, "Volume": 1000.0})
    return frame.assign(Date=pd.bdate_range("2026-01-01", periods=len(closes)))


def last_day(frame: pd.DataFrame) -> str:
    return frame["Date"].iloc[-1].strftime("%Y-%m-%d")


def test_the_signal_fires_only_on_the_first_aligned_day() -> None:
    frame = bars(101, 102, 103)                      # the first up day puts the 10 EMA over the 20 over the 50
    aligned, signal = signal_days(frame["Close"])
    first = len(frame) - 3
    assert not aligned[:first].any() and aligned[first:].all()
    assert np.flatnonzero(signal).tolist() == [first]
    found = ema_ribbon_fields(frame)
    assert (found["er_aligned"], found["er_new"], found["er_sessions"]) == (True, True, 3)   # the signal day is session 1
    assert found["er_signal_date"] == frame["Date"].iloc[first].strftime("%Y-%m-%d")
    assert (found["er_signal_close"], found["er_change_pct"]) == (101.0, round((103 / 101 - 1) * 100, 2))
    assert found["er_ema10"] > found["er_ema20"] > found["er_ema50"] > found["er_ema200"] and found["er_above_200"] is True
    assert set(found) == set(empty_ema_ribbon())


def test_a_crossover_stays_new_for_five_sessions_and_then_is_only_aligned() -> None:
    rising = [101 + step for step in range(NEW_SESSIONS + 1)]
    assert ema_ribbon_fields(bars(*rising[:NEW_SESSIONS]))["er_new"] is True
    older = ema_ribbon_fields(bars(*rising))
    assert (older["er_aligned"], older["er_new"], older["er_sessions"]) == (True, False, NEW_SESSIONS + 1)


def test_an_order_that_broke_is_not_listed() -> None:
    found = ema_ribbon_fields(bars(101, 102, 80))    # the fall puts the 10 EMA under the 20 EMA
    assert (found["er_aligned"], found["er_new"], found["er_signal_date"]) == (False, False, None)
    assert found["er_ema10"] < found["er_ema20"] and found["er_above_200"] is False   # the EMAs are still shown
    assert ema_ribbon_fields(bars())["er_aligned"] is False                           # flat: the EMAs are equal


def test_too_few_bars_gives_empty_fields() -> None:
    assert ema_ribbon_fields(bars(101, flat=MIN_BARS - 1)) == empty_ema_ribbon()      # exactly 200 bars: not more than 200
    assert ema_ribbon_fields(bars(101, flat=MIN_BARS))["er_new"] is True              # 201 bars
    assert ema_ribbon_fields(bars(101).drop(columns="Close")) == empty_ema_ribbon()
    assert safe_ema_ribbon_fields(None) == empty_ema_ribbon() and empty_ema_ribbon()["er_new"] is False


def test_a_signal_inside_the_warm_up_bars_is_not_a_signal() -> None:
    frame = bars(*[101 + step * 0.1 for step in range(30)], flat=MIN_BARS - 20)       # aligned from bar 180 on
    aligned, signal = signal_days(frame["Close"])
    assert aligned[-1] and not signal.any()
    found = ema_ribbon_fields(frame)
    assert (found["er_aligned"], found["er_new"], found["er_signal_date"]) == (True, False, None)


def test_a_stale_stock_is_left_out() -> None:
    frame = bars(101, 102)
    assert ema_ribbon_fields(frame, last_day(frame))["er_new"] is True
    assert ema_ribbon_fields(frame, "2027-06-01") == empty_ema_ribbon()               # its bars stop before the scan's day


def test_cutting_the_history_gives_the_same_earlier_signals() -> None:
    steps = np.random.default_rng(7).normal(0, 0.02, 520)
    frame = bars(*(FLAT * np.exp(np.cumsum(steps))), flat=1)
    aligned, signal = signal_days(frame["Close"])
    assert signal.sum() >= 3                                                           # the walk does cross
    for cut in (MIN_BARS + 1, 260, 333, 400, 519):
        part_aligned, part_signal = signal_days(frame["Close"].iloc[:cut])
        assert (part_aligned == aligned[:cut]).all() and (part_signal == signal[:cut]).all()
        found = ema_ribbon_fields(frame.iloc[:cut])
        assert found["er_aligned"] is bool(aligned[cut - 1])
        days = np.flatnonzero(signal[:cut])
        if found["er_signal_date"] is not None:
            assert found["er_signal_date"] == frame["Date"].iloc[days[-1]].strftime("%Y-%m-%d")


def test_price_to_book_must_be_above_the_limit() -> None:
    assert MIN_PB == 2.0
    assert passes_pb(2.01) is True and passes_pb(15) is True
    assert [passes_pb(value) for value in (2.0, 1.99, 0, -3.5, None, float("nan"), "3", True)] == [False] * 8


def test_banks_and_financial_companies_are_left_out_but_a_software_company_stays() -> None:
    settings = Settings()
    assert non_financial({"name": "Plain Industries Limited", "sector": "Industrials"}, settings) is True
    assert non_financial({"name": "Dhanlaxmi Bank Limited", "sector": ""}, settings) is False
    assert non_financial({"name": "Lender Limited", "sector": "Financial Services"}, settings) is False
    assert non_financial({"name": "Prime Securities Limited", "sector": ""}, settings) is False
    assert non_financial({"name": "Oracle Financial Services Software Limited", "sector": "Technology"}, settings) is True
    allowed = replace(settings, exclude_banks=False, exclude_financials=False)         # the scan's own switches decide
    assert non_financial({"name": "Dhanlaxmi Bank Limited", "sector": "Financial Services"}, allowed) is True


def scan_of(frame: pd.DataFrame, rows: list[dict]) -> dict:
    return {"data_date": last_day(frame), "rows": rows}


def test_apply_to_scan_fills_the_rows_and_marks_the_price_to_book() -> None:
    frame = bars(101, 102)
    old = bars(101, 102, flat=MIN_BARS + 5)                                             # stops five days earlier
    rows = [{"ticker": "KEEP.NS", "name": "Keep Limited", "sector": "Industrials", "pb_ratio": 2.01},
            {"ticker": "LOWPB.NS", "name": "Low Limited", "sector": "Industrials", "pb_ratio": 2.0},
            {"ticker": "NOPB.NS", "name": "No Book Limited", "sector": "Industrials", "pb_ratio": None},
            {"ticker": "BANK.NS", "name": "Some Bank Limited", "sector": "Financial Services", "pb_ratio": 5.0},
            {"ticker": "FIN.NS", "name": "Lender Limited", "sector": "Financial Services", "pb_ratio": 5.0},
            {"ticker": "STALE.NS", "name": "Stale Limited", "sector": "Industrials", "pb_ratio": 5.0},
            {"ticker": "NOBARS.NS", "name": "Gone Limited", "sector": "Industrials", "pb_ratio": 5.0}]
    frames = {row["ticker"]: frame for row in rows[:5]} | {"STALE.NS": old, "EXTRA.NS": frame}
    scan = scan_of(frame, rows)
    updated, found = apply_to_scan(scan, frames, Settings())
    by_ticker = {row["ticker"]: row for row in updated["rows"]}
    assert found == 1 and "er_new" not in rows[0]                                      # the saved scan is not changed
    assert [ticker for ticker, row in by_ticker.items() if row["er_new"] and row["er_pb_ok"]] == ["KEEP.NS"]
    assert by_ticker["LOWPB.NS"]["er_new"] is True and by_ticker["LOWPB.NS"]["er_pb_ok"] is False
    assert by_ticker["NOPB.NS"]["er_pb_ok"] is False
    for ticker in ("BANK.NS", "FIN.NS", "STALE.NS", "NOBARS.NS"):
        assert {key: by_ticker[ticker][key] for key in empty_ema_ribbon()} == empty_ema_ribbon()
    assert "EXTRA.NS" not in by_ticker                                                  # bars without a scan row: left out


def test_run_fills_the_saved_scan_without_downloads(tmp_path) -> None:
    frame = bars(101, 102)
    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "daily_bars.csv")
    assert run(settings) == 1                                                           # no saved scan yet
    settings.scan_path.write_text(json.dumps(scan_of(frame, [
        {"ticker": "KEEP.NS", "name": "Keep Limited", "sector": "Industrials", "pb_ratio": 3.0}])), encoding="utf-8")
    assert run(settings) == 1                                                           # no daily bars
    frame.assign(Ticker="KEEP.NS").to_csv(settings.daily_bars_path, index=False)
    assert run(settings) == 0
    row = json.loads(settings.scan_path.read_text(encoding="utf-8"))["rows"][0]
    assert row["er_new"] is True and row["er_pb_ok"] is True and row["pb_ratio"] == 3.0


def test_the_page_names_the_same_limits_as_the_module() -> None:
    page = (PROJECT_ROOT / "web" / "emaribbon.js").read_text(encoding="utf-8")
    assert re.search(rf"const MIN_PB = {MIN_PB:g};", page) and re.search(rf"const NEW_SESSIONS = {NEW_SESSIONS};", page)


def test_a_placeholder_bar_is_dropped_so_the_scan_row_and_the_saved_bars_give_the_same_fields() -> None:
    frame = bars(101, 102, 103)
    filler = frame.iloc[[-2]].assign(Open=102.0, High=102.0, Low=102.0, Date=frame["Date"].iloc[-1])   # flat at the close before
    last = frame.iloc[[-1]].assign(Date=frame["Date"].iloc[-1] + pd.Timedelta(days=1))
    with_filler = pd.concat([frame.iloc[:-1], filler, last], ignore_index=True)
    assert len(priced(with_filler)) == len(frame)                       # the day without trading is not a session
    from_store = ema_ribbon_fields(with_filler)                          # python -m stock_entry.ema_ribbon, and the win rate
    from_scan = ema_ribbon_fields(analyze(with_filler))                  # build_row: the bars the scan analysed
    assert from_store == from_scan and from_store["er_sessions"] == 3


def test_the_four_line_signal_waits_for_the_50_ema_to_be_above_the_200_ema() -> None:
    # a long fall puts the 200 EMA above the rest; in the recovery the three lines fall into order first
    closes = [300 - step * 0.5 for step in range(MIN_BARS + 40)] + [180 + step * 2 for step in range(60)]
    frame = pd.DataFrame({"Date": pd.bdate_range("2025-01-01", periods=len(closes)), "Open": closes,
                          "High": [c + 0.5 for c in closes], "Low": [c - 0.5 for c in closes], "Close": closes, "Volume": 1000.0})
    close = frame["Close"]
    three, three_signal = signal_days(close)
    four, four_signal = signal_days(close, rule="four")
    first_three, first_four = int(np.flatnonzero(three_signal)[0]), int(np.flatnonzero(four_signal)[0])
    assert first_three < first_four and not (four & ~three).any()         # four in order is always three in order
    early = ema_ribbon_fields(frame.iloc[:first_four])                     # the day before the red line is passed
    assert (early["er_aligned"], early["er_full"], early["er4_new"], early["er4_signal_date"]) == (True, False, False, None)
    assert early["er_ema50"] < early["er_ema200"]
    found = ema_ribbon_fields(frame.iloc[:first_four + 2])
    assert (found["er_full"], found["er4_new"], found["er4_sessions"]) == (True, True, 2)
    assert found["er4_signal_date"] == frame["Date"].iloc[first_four].strftime("%Y-%m-%d")
    assert found["er_ema10"] > found["er_ema20"] > found["er_ema50"] > found["er_ema200"]
    assert found["er_signal_date"] == frame["Date"].iloc[first_three].strftime("%Y-%m-%d")   # the three-line signal is unchanged


def test_close_near_the_white_line_is_on_or_above_the_10_ema_and_at_most_two_percent_above() -> None:
    from stock_entry.ema_ribbon import NEAR_PCT, near_fast
    fast = np.array([100.0, 100.0, 100.0, 100.0, 100.0])
    close = np.array([99.99, 100.0, 101.0, 100 + NEAR_PCT, 102.01])
    assert list(near_fast(close, fast)) == [False, True, True, True, False]      # under the line, and too far above it, are out
    calm = ema_ribbon_fields(bars(100.2, 100.4, 100.5))
    assert calm["er_near"] is True and 0 <= calm["er_gap10_pct"] <= NEAR_PCT
    jump = ema_ribbon_fields(bars(101, 102, 120))
    assert jump["er_near"] is False and jump["er_gap10_pct"] > NEAR_PCT          # extended: far above the white line
    assert empty_ema_ribbon()["er_near"] is False


def test_the_scan_rows_carry_the_buy_signal_of_the_four_line_rule() -> None:
    def frame(*closes: float) -> pd.DataFrame:
        return bars(*closes)
    scan = {"data_date": None, "rows": [{"ticker": name, "name": name, "sector": "Technology", "industry": "Software", "pb_ratio": 3.0}
                                        for name in ("SIGNAL.NS", "FAR.NS", "HELD.NS")]}
    frames = {"SIGNAL.NS": frame(101), "FAR.NS": frame(120), "HELD.NS": frame(101, 101.5, 102)}
    scan["data_date"] = last_day(frames["SIGNAL.NS"])
    frames = {name: data[data["Date"] <= scan["data_date"]] if name != "HELD.NS" else data.assign(Date=data["Date"] - pd.Timedelta(days=0)).iloc[:len(frames["SIGNAL.NS"])] for name, data in frames.items()}
    frames["HELD.NS"] = bars(101, 101.5, 102).iloc[2:].assign(Date=frames["SIGNAL.NS"]["Date"].to_numpy())   # signal two sessions earlier
    updated, _ = apply_to_scan(scan, frames, Settings())
    by = {row["ticker"]: row for row in updated["rows"]}
    assert all(row["er_market_up"] is True for row in by.values())
    assert (by["SIGNAL.NS"]["er_full"], by["SIGNAL.NS"]["er_buy"], by["SIGNAL.NS"]["er_bought"]) == (True, True, None)   # signal today, close in the zone
    assert (by["FAR.NS"]["er_full"], by["FAR.NS"]["er_near"], by["FAR.NS"]["er_buy"]) == (True, False, False)              # 20% above the line: wait
    assert by["HELD.NS"]["er_buy"] is False and by["HELD.NS"]["er_bought"] is not None                                     # already bought
    falling = {name: data.assign(Close=data["Close"][::-1].to_numpy()) for name, data in frames.items()}
    assert all(row["er_buy"] is False for row in apply_to_scan(scan, falling, Settings())[0]["rows"])
