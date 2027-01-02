"""Win rate of the weekly PV / SPV zones: signals at a week's close, scored on the daily bars."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry import mri_zone_weekly_backtest as weekly
from stock_entry.analysis import analyze
from stock_entry.mri_zone_backtest import TRADE_COLUMNS, _nearest_by_day, _priced
from stock_entry.zone_entries import score_entries
from tests.test_mri_zones_weekly import daily


def test_only_closed_weeks_give_a_signal() -> None:
    whole = analyze(daily(400))                                  # 400 business days from a Monday: ends on a Friday
    days, weeks = weekly._weeks_of(whole)
    assert len(weeks) == 80 and weeks["Date"].iloc[-1] == days["Date"].iloc[-1]
    _, running = weekly._weeks_of(analyze(daily(398)))           # ends on a Wednesday: that week is left out
    assert len(running) == 79 and pd.Timestamp(running["Date"].iloc[-1]).day_of_week == 4


def test_a_weekly_signal_is_bought_in_the_weekly_zone_on_the_days_after() -> None:
    analysed = analyze(daily(400))
    trades = weekly.stock_trades("A.NS", analysed, warmup=10)
    assert trades and all(set(trade) == set(TRADE_COLUMNS) for trade in trades)
    days, weeks = weekly._weeks_of(analysed)
    week_ends = set(pd.to_datetime(weeks["Date"]))
    position = {pd.Timestamp(date): at for at, date in enumerate(pd.to_datetime(days["Date"]))}
    for trade in trades:
        assert trade["signal_at"] in week_ends and trade["in_weekly"] is None
        day = position[trade["signal_at"]]
        expected = score_entries(days, day, trade["zone_high"], trade["zone_low"])     # the daily bars, the daily rules
        assert all(trade[key] == pytest.approx(expected[key], abs=0.02) for key in ("entry_1", "entry_2", "exit", "sessions"))
        assert trade["outcome"] == expected["outcome"]
    listed = _nearest_by_day(weeks, ("SPV", "PV"))               # each trade's week was listed, with that zone
    week_at = {pd.Timestamp(date): at for at, date in enumerate(pd.to_datetime(weeks["Date"]))}
    for trade in (item for item in trades if item["kind"] == "Any"):
        assert round(listed[week_at[trade["signal_at"]]]["low"], 2) == trade["zone_low"]
    first = [trade for trade in trades if trade["kind"] == "Any"]
    for earlier, later in zip(first, first[1:]):                 # one trade at a time
        assert earlier["outcome"] not in ("open", "waiting") and later["signal_at"] >= (earlier["exit_at"] or earlier["signal_at"])


def test_too_few_weeks_give_no_trades_and_the_replay_skips_the_stock() -> None:
    short = analyze(daily(100))                                  # 20 weeks: under the warm-up
    assert weekly.stock_trades("A.NS", short) == [] and weekly.first_signal_day(short) is None
    trades, starts = weekly.replay({"A.NS": daily(400), "SHORT.NS": daily(100), "EMPTY.NS": pd.DataFrame()})
    assert list(starts) == ["A.NS"] and set(trades["ticker"]) <= {"A.NS"} and list(trades.columns) == TRADE_COLUMNS
    assert starts["A.NS"] == pd.Timestamp(_priced(analyze(daily(400)))["Date"].iloc[26 * 5 + 4])   # the Friday of week 27


def test_the_page_payload_carries_the_weekly_rules(tmp_path) -> None:
    payload = weekly.results(tmp_path / "none.csv")
    assert payload["trades"] == [] and payload["rules"].startswith("Weekly zones.") and payload["max_sessions"] == 20
