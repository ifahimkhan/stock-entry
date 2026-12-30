"""Future line (FLD): the middle of the bar PERIOD sessions ago, drawn on today; the cross above it and the Future entry."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry import future_line
from stock_entry.future_line import ENTRY_MAX_AGE, PERIOD, apply_to_scan, empty_future_line, future_line_fields, safe_future_line_fields

FLAT = (101.0, 99.0, 99.5)   # high, low, close: the line made of these bars is 100.0, the close is under it


def bars(*latest: tuple[float, float, float], flat: int = PERIOD + 5) -> pd.DataFrame:
    rows = [FLAT] * flat + list(latest)
    return pd.DataFrame(rows, columns=["High", "Low", "Close"]).assign(
        Date=pd.date_range("2026-01-05", periods=len(rows), freq="B"))


CROSS = (103.0, 99.0, 102.0)


def day(frame: pd.DataFrame, back: int = 0) -> str:
    return frame["Date"].iloc[-1 - back].strftime("%Y-%m-%d")


def test_the_line_is_the_middle_of_the_bar_period_sessions_ago() -> None:
    frame = bars(flat=PERIOD + 3)
    frame.loc[len(frame) - 1 - PERIOD, ["High", "Low"]] = [120.0, 110.0]
    assert future_line_fields(frame)["fl_line"] == 115.0


def test_a_close_above_the_line_after_one_under_it_is_a_cross_today() -> None:
    frame = bars(CROSS)
    found = future_line_fields(frame)
    assert found["fl_cross"] is True and found["fl_entry"] is False
    assert (found["fl_line"], found["fl_cross_high"], found["fl_gap_pct"]) == (100.0, 103.0, 2.0)


def test_the_close_before_may_be_exactly_on_the_line_but_the_cross_must_be_above_it() -> None:
    assert future_line_fields(bars((101.0, 99.0, 100.0), CROSS))["fl_cross"] is True
    assert future_line_fields(bars((103.0, 99.0, 100.0)))["fl_cross"] is False           # on the line: no cross
    assert future_line_fields(bars(CROSS, (103.0, 100.0, 102.5)))["fl_cross"] is False     # already above it the day before


def test_the_next_close_above_the_high_of_the_breakout_candle_is_the_future_entry() -> None:
    frame = bars(CROSS, (105.0, 101.0, 104.0), (106.0, 103.0, 105.04))
    found = future_line_fields(frame)
    assert found["fl_entry"] is True and found["fl_cross"] is False
    assert (found["fl_entry_date"], found["fl_entry_days_ago"], found["fl_entry_price"]) == (day(frame, 1), 1, 104.0)
    assert (found["fl_entry_cross_date"], found["fl_entry_cross_high"], found["fl_entry_line"]) == (day(frame, 2), 103.0, 100.0)
    assert found["fl_since_entry_pct"] == 1.0


@pytest.mark.parametrize("after", [
    [(105.0, 101.0, 103.0)],                              # closes exactly at the high
    [(110.0, 101.0, 102.9)],                              # trades above it, closes under it
    [(103.0, 100.0, 102.5), (106.0, 102.0, 105.0)],       # only the second candle closes above it
])
def test_no_entry_when_the_next_candle_does_not_close_above_the_high(after: list[tuple[float, float, float]]) -> None:
    assert future_line_fields(bars(CROSS, *after))["fl_entry"] is False


def test_an_entry_is_listed_for_five_sessions() -> None:
    entry, later = (105.0, 101.0, 104.0), (105.0, 101.0, 104.0)
    assert future_line_fields(bars(CROSS, entry, *[later] * (ENTRY_MAX_AGE - 1)))["fl_entry_days_ago"] == ENTRY_MAX_AGE - 1
    assert future_line_fields(bars(CROSS, entry, *[later] * ENTRY_MAX_AGE))["fl_entry"] is False


def test_a_recent_entry_and_a_new_cross_today_are_both_kept() -> None:
    found = future_line_fields(bars(CROSS, (105.0, 101.0, 104.0), FLAT, CROSS))
    assert found["fl_entry"] is True and found["fl_entry_days_ago"] == 2 and found["fl_cross"] is True


def test_too_few_bars_or_missing_columns_give_empty_fields() -> None:
    assert future_line_fields(bars(flat=PERIOD + 1)) == empty_future_line()
    assert future_line_fields(bars(CROSS).drop(columns="High")) == empty_future_line()
    assert safe_future_line_fields(None) == empty_future_line()


def test_bars_without_a_price_are_skipped() -> None:
    frame = bars(CROSS, (float("nan"), 99.0, 101.0), (105.0, 101.0, 104.0))
    assert future_line_fields(frame)["fl_entry_price"] == 104.0


def test_a_failure_gives_empty_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(frame: pd.DataFrame) -> dict:
        raise RuntimeError("boom")
    monkeypatch.setattr(future_line, "future_line_fields", broken)
    assert safe_future_line_fields(bars(CROSS)) == empty_future_line()


def test_apply_to_scan_fills_every_row_and_leaves_the_input_alone() -> None:
    scan = {"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}
    updated = apply_to_scan(scan, {"A.NS": bars(CROSS).iloc[::-1]})   # any order: sorted by date first
    assert [row["fl_cross"] for row in updated["rows"]] == [True, False]
    assert scan["rows"][0] == {"ticker": "A.NS"}


def test_run_updates_the_saved_scan(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry.config import Settings
    from stock_entry.store import ScanStore

    settings = Settings(scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    assert future_line.run(settings) == 1                       # no scan yet
    ScanStore(settings.scan_path).save({"rows": [{"ticker": "A.NS"}]})
    assert future_line.run(settings) == 1                       # no bars yet
    settings.daily_bars_path.write_text("x", encoding="utf-8")
    monkeypatch.setattr(future_line, "read_store", lambda path: {"A.NS": bars(CROSS)})
    assert future_line.run(settings) == 0
    assert ScanStore(settings.scan_path).load()["rows"][0]["fl_cross"] is True


def test_the_line_of_the_chart_has_a_value_per_bar_and_the_next_period_sessions() -> None:
    frame = bars(CROSS)
    drawn = future_line.chart_line(frame)
    assert drawn["values"].iloc[:PERIOD].isna().all() and drawn["values"].iloc[-1] == 100.0
    assert len(drawn["ahead"]) == PERIOD
    assert drawn["ahead"][0] == 100.0 and drawn["ahead"][-1] == 101.0       # the last one is the middle of the latest bar


def test_the_chart_line_matches_the_fields_when_a_bar_has_no_price() -> None:
    frame = bars(CROSS)
    frame.loc[3, "High"] = float("nan")
    drawn = future_line.chart_line(frame)
    assert pd.isna(drawn["values"].iloc[3]) and len(drawn["values"]) == len(frame)
    assert drawn["values"].iloc[-1] == future_line_fields(frame)["fl_line"]


def test_no_chart_line_without_the_columns_or_on_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = future_line.safe_chart_line(bars(CROSS).drop(columns="High"))
    assert empty["values"].isna().all() and empty["ahead"] == []
    monkeypatch.setattr(future_line, "line_values", lambda clean: 1 / 0)
    assert future_line.safe_chart_line(bars(CROSS))["ahead"] == []


def test_the_stock_page_gets_the_line_per_day_and_ahead() -> None:
    from stock_entry.history import HistoryService
    from stock_entry.tickers import Ticker

    frame = bars(CROSS).assign(Open=99.5, Volume=1000.0)
    detail = HistoryService(lambda symbols: {"A.NS": frame}, 60, 252).get(Ticker("A.NS"))
    assert detail["history"][0]["future_line"] is None and detail["history"][-1]["future_line"] == 100.0
    assert len(detail["future_line_ahead"]) == PERIOD and detail["future_line_ahead"][-1] == 101.0


def test_a_close_exactly_on_the_line_is_no_cross_whatever_the_float_arithmetic_says() -> None:
    frame = bars(flat=PERIOD + 3).assign(Close=960.0, High=979.65, Low=965.55)   # the middle is 972.5999999999999 in floats
    frame.loc[len(frame) - 1, "Close"] = 972.6
    assert future_line_fields(frame)["fl_cross"] is False


def test_a_next_close_equal_to_the_high_but_for_float_noise_is_no_entry() -> None:
    assert future_line_fields(bars(CROSS, (105.0, 101.0, 103.00000305)))["fl_entry"] is False


def test_the_period_is_the_one_of_the_tradingview_chart_and_the_page_says_so() -> None:
    from pathlib import Path

    assert PERIOD == 30
    web = Path(__file__).resolve().parents[1] / "web"
    assert f"drawn {PERIOD} sessions to the right" in (web / "futureline.js").read_text(encoding="utf-8")
    assert f"candle {PERIOD} sessions before" in (web / "detail.js").read_text(encoding="utf-8")


ENTRY = (103.9, 101.0, 103.5)      # before the cross (close 102): lowest low 99, high of the last candle 101: a rise of 2, target 104


def test_the_target_repeats_the_rise_before_the_breakout_candle_from_its_close() -> None:
    found = future_line_fields(bars(CROSS, ENTRY))
    assert (found["fl_move_low"], found["fl_move_high"], found["fl_move_pct"], found["fl_target"]) == (99.0, 101.0, 2.02, 104.0)
    assert found["fl_room_pct"] == 0.48 and found["fl_state"] == "Open"       # 104 against the latest close 103.5


def test_the_breakout_candle_is_not_part_of_the_rise() -> None:
    found = future_line_fields(bars((110.0, 90.0, 102.0), (110.5, 101.0, 110.4)))
    assert (found["fl_move_low"], found["fl_move_high"]) == (99.0, 101.0)      # neither its low 90 nor its high 110


def test_the_rise_ends_at_the_high_of_the_candle_just_before_the_breakout() -> None:
    frame = bars(CROSS, ENTRY)
    cross = len(frame) - 2
    frame.loc[cross - 5, "Low"] = 97.0
    frame.loc[cross - 2, "High"] = 108.0                                       # a higher high earlier in the rise does not count
    frame.loc[cross - 1, "High"] = 101.5
    found = future_line_fields(frame)
    assert (found["fl_move_low"], found["fl_move_high"], found["fl_target"]) == (97.0, 101.5, 106.5)


def test_the_rise_starts_at_the_lowest_low_of_the_ten_sessions_before_the_breakout() -> None:
    frame = bars(CROSS, ENTRY)
    cross = len(frame) - 2
    frame.loc[cross - future_line.MOVE_DAYS, "Low"] = 95.0                     # the oldest session that counts
    frame.loc[cross - future_line.MOVE_DAYS - 1, "Low"] = 90.0                 # one older: left out
    found = future_line_fields(frame)
    assert found["fl_move_low"] == 95.0 and found["fl_target"] == 108.0


@pytest.mark.parametrize(("after", "state"), [
    ([(104.0, 102.0, 103.5)], "Target reached"),                               # touches the target
    ([(103.9, 99.0, 103.0)], "Open"),                                          # down to the start of the rise, not under it
    ([(103.5, 98.9, 103.0), (106.0, 101.0, 105.5)], "Failed"),                 # under it first: a later high does not count
    ([(106.0, 98.0, 103.0)], "Failed"),                                        # both on one day
])
def test_the_state_of_the_target_after_the_entry(after: list[tuple[float, float, float]], state: str) -> None:
    assert future_line_fields(bars(CROSS, ENTRY, *after))["fl_state"] == state


@pytest.mark.parametrize(("after", "state"), [
    ([(103.5, 99.5, 99.9)], "Back under the line"),
    ([(103.5, 99.5, 100.0)], "Open"),                                          # exactly on the line is not under it
    ([(103.5, 99.5, 100.5)], "Open"),                                          # traded under it, closed above it
    ([(103.5, 99.5, 99.9), (103.5, 99.5, 103.0)], "Back under the line"),      # closing above it again does not bring the entry back
    ([(104.5, 99.5, 99.9)], "Target reached"),                                 # the high of a day comes before its close
])
def test_a_close_back_under_the_line_ends_the_entry(after: list[tuple[float, float, float]], state: str) -> None:
    assert future_line_fields(bars(CROSS, ENTRY, *after))["fl_state"] == state


def test_the_close_is_compared_with_the_line_of_its_own_day() -> None:
    frame = bars(CROSS, ENTRY, (103.8, 101.0, 103.0))
    frame.loc[len(frame) - 1 - PERIOD, ["High", "Low"]] = [104.0, 103.0]       # the line is 103.5 on the latest day only
    assert future_line_fields(frame)["fl_state"] == "Back under the line"


def test_an_entry_candle_that_closes_under_a_risen_line_is_no_open_entry() -> None:
    frame = bars(CROSS, ENTRY)
    frame.loc[len(frame) - 1 - PERIOD, ["High", "Low"]] = [105.0, 104.0]
    assert future_line_fields(frame)["fl_state"] == "Back under the line"


def test_a_run_finished_by_the_entry_candle_itself_counts() -> None:
    assert future_line_fields(bars(CROSS, (104.0, 101.0, 103.5)))["fl_state"] == "Target reached"   # its high did the whole run


def test_an_entry_that_closed_beyond_the_target_has_no_room_left() -> None:
    found = future_line_fields(bars(CROSS, (108.0, 101.0, 107.0)))
    assert found["fl_state"] == "Target reached" and found["fl_room_pct"] < 0
