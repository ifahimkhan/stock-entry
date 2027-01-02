"""Two entries in the zone: half at its high, half at its middle."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry.zone_entries import score_entries

pytestmark = pytest.mark.unit
# zone 100-104: entry 1 at 104, entry 2 at 102, stop 98; average of both 102.99 -> target 106.08, entry 1 alone 107.12
HIGH, LOW = 104.0, 100.0


def run(*bars: tuple[float, float, float, float], **rules: int) -> dict:
    rows = [(106.0, 106.0, 103.0, 106.0), *bars]               # the signal day: its own low does not count
    frame = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"]).assign(Date=pd.bdate_range("2026-01-01", periods=len(rows)))
    return score_entries(frame, 0, HIGH, LOW, **rules)


def brief(trade: dict) -> tuple:
    return trade["outcome"], trade["entry_1"], trade["entry_2"], trade["exit"], trade["return_pct"], trade["closed_on"]


def test_only_entry_1_earns_half_of_the_target() -> None:
    assert brief(run((105, 105, 103, 104), (104, 108, 103, 107))) == ("win", 104.0, None, 107.12, 1.5, 2)


def test_both_entries_sell_3_percent_above_their_average() -> None:
    trade = run((105, 105, 103, 104), (104, 104, 101, 102), (102, 106.5, 102, 106))
    assert brief(trade) == ("win", 104.0, 102.0, 106.08, 3.0, 3)
    assert (trade["entry"], trade["target"], trade["stop"], trade["sessions"]) == (102.99, 106.08, 98.0, 2)
    assert trade["entry_at"] == pd.Timestamp("2026-01-02")


def test_the_stop_is_2_percent_below_the_zone_low_and_comes_first_in_a_candle_with_both() -> None:
    assert brief(run((105, 105, 103, 104), (104, 109, 97, 98))) == ("loss", 104.0, 102.0, 98.0, -4.85, 2)
    assert run((105, 105, 103, 104), (104, 104, 98.1, 99))["outcome"] == "open"


def test_a_day_that_buys_below_its_open_cannot_win_on_that_day() -> None:
    assert run((105, 110, 103, 104))["outcome"] == "open"
    assert brief(run((101, 106, 100.5, 105))) == ("win", 101.0, 101.0, 104.03, 3.0, 1)          # both bought at the open


def test_gaps_fill_at_the_open() -> None:
    assert brief(run((105, 105, 103, 104), (110, 111, 109, 110))) == ("win", 104.0, None, 110.0, 2.88, 2)
    assert brief(run((105, 105, 103, 104), (95, 96, 94, 95))) == ("loss", 104.0, None, 95.0, -4.33, 2)
    assert brief(run((97, 99, 96, 98))) == ("loss", 104.0, 102.0, 97.0, -5.82, 1)               # never better than the orders


def test_a_signal_whose_low_never_reaches_the_zone_is_not_bought() -> None:
    above = (106.0, 107.0, 104.5, 106.0)
    waiting, ended = run(*[above] * 19), run(*[above] * 20, (104, 104, 103, 104))
    assert (waiting["outcome"], waiting["return_pct"], waiting["closed_on"]) == ("waiting", None, 20)
    assert (ended["outcome"], ended["entry"], ended["closed_on"]) == ("unfilled", None, 20)


def test_a_trade_is_sold_20_sessions_after_entry_1() -> None:
    flat = (103.5, 104.0, 103.0, 103.5)
    assert run((105, 105, 103, 104), *[flat] * 19)["outcome"] == "open"
    assert brief(run((105, 105, 103, 104), *[flat] * 25)) == ("timeout", 104.0, None, 103.5, -0.24, 21)
