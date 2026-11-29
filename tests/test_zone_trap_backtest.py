"""Zone Entry trades split by trap rule."""
from __future__ import annotations

import pandas as pd
import pytest

from analysis.zone_trap_backtest import COST_PCT, kept_vs_ignored_p, tag_trades, win_table
from stock_entry.zone_backtest import TRADE_COLUMNS
from stock_entry.zone_traps import TRAP_REASONS

pytestmark = pytest.mark.unit


def tagged() -> pd.DataFrame:
    """Kept: 3 wins, 1 loss. Rule 1: 1 win, 2 losses (one of them also rule 4). Rule 5: 1 timeout."""
    outcomes = ["win", "win", "win", "loss", "win", "loss", "loss", "timeout"]
    rules = [[], [], [], [], [1], [1], [1, 4], [5]]
    returns = {"win": 5.0, "loss": -3.0, "timeout": 1.0}
    return pd.DataFrame({"outcome": outcomes, "rules": rules, "return_pct": [returns[o] for o in outcomes]})


def test_table_splits_kept_ignored_and_each_rule() -> None:
    table = win_table(tagged()).set_index("group")
    assert table["trades"].tolist()[:3] == [8, 4, 4]
    assert table.loc["Kept (no trap rule)", "win_rate_pct"] == pytest.approx(75.0)
    assert table.loc["Ignored (any trap rule)", "win_rate_pct"] == pytest.approx(100 / 3)   # the timeout is not counted
    assert table.loc["Kept (no trap rule)", "avg_net_ret_pct"] == pytest.approx(3.0 - COST_PCT)
    assert table.loc[TRAP_REASONS[1], "trades"] == 3 and table.loc[TRAP_REASONS[4], "trades"] == 1
    assert table.loc[TRAP_REASONS[2], "trades"] == 0 and pd.isna(table.loc[TRAP_REASONS[2], "win_rate_pct"])
    assert table.loc[TRAP_REASONS[5], "timeouts"] == 1 and pd.isna(table.loc[TRAP_REASONS[5], "win_rate_pct"])


def test_p_value_is_a_probability_and_missing_without_both_groups() -> None:
    assert 0 < kept_vs_ignored_p(win_table(tagged())) < 1
    only_kept = tagged()[tagged()["rules"].map(len) == 0]
    assert kept_vs_ignored_p(win_table(only_kept)) is None


def test_trades_that_cannot_be_replayed_are_left_out() -> None:
    day = pd.Timestamp("2026-01-05")
    trade = dict.fromkeys(TRADE_COLUMNS) | {"timeframe": "1d", "ticker": "MISSING.NS", "hh_at": day,
                                             "signal_at": day, "outcome": "win", "return_pct": 5.0}
    two_hour = trade | {"timeframe": "2h"}
    still_open = trade | {"outcome": "open"}
    result = tag_trades(pd.DataFrame([trade, two_hour, still_open], columns=TRADE_COLUMNS), {})
    assert result.empty and "rules" in result.columns
