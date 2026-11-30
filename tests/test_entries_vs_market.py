"""Entry 1 / Entry 2 signals against random stocks of the same day."""
from __future__ import annotations

import pandas as pd
import pytest

from analysis.entries_vs_market import GROUPS, evaluate_groups, group_signals
from analysis.zone_target_stop import NO_LEVEL, Rule
from tests.test_zone_vs_market import DAYS, store

pytestmark = pytest.mark.unit


def signals() -> pd.DataFrame:
    return pd.DataFrame({
        "stock": ["SIG.NS", "SIG.NS", "SIG.NS", "A.NS", "SIG.NS"],
        "timeframe": ["Daily", "Daily", "Daily", "2h", "Weekly"],
        "entry_type": [1, 2, 2, 1, 1],
        "after_entry1": [None, True, False, None, None],
        "signal_date": [str(DAYS[0].date()), str(DAYS[1].date()), str(DAYS[2].date()),
                        f"{DAYS[1].date()} 11:15", str(DAYS[0].date())]})


def test_groups_pick_the_right_signals() -> None:
    assert len(group_signals(signals(), "Daily", GROUPS[0])) == 1
    assert group_signals(signals(), "Daily", GROUPS[1])["signal_at"].tolist() == [DAYS[1]]
    assert len(group_signals(signals(), "Daily", GROUPS[2])) == 2          # (b) holds every Entry 2
    two_hour = group_signals(signals(), "2h", GROUPS[0])
    assert two_hour["ticker"].tolist() == ["A.NS"] and two_hour["signal_at"].iloc[0].hour == 11
    assert group_signals(signals(), "2h", GROUPS[2]).empty


def test_every_group_with_signals_gets_one_row_per_rule() -> None:
    results = evaluate_groups(signals(), store(), [Rule(NO_LEVEL, NO_LEVEL, 5)], per_day=3)
    assert results[["timeframe", "group"]].values.tolist() == [
        ["Daily", GROUPS[0]], ["Daily", GROUPS[1]], ["Daily", GROUPS[2]], ["2h", GROUPS[0]]]
    assert results["signals"].tolist() == [1, 1, 2, 1]
    daily = results.iloc[0]                 # SIG gains 2 a day, the random stocks 1 a day
    assert daily["excess_ret_pct"] > 0 and daily["signal_trades"] == 1
    assert results.iloc[3]["days"] == 1     # the 2-hour signal is traded from its calendar day


def test_no_matching_signal_gives_an_empty_table() -> None:
    weekly_only = signals()[signals()["timeframe"] == "Weekly"]
    assert evaluate_groups(weekly_only, store(), [Rule(NO_LEVEL, NO_LEVEL, 5)], per_day=3).empty
