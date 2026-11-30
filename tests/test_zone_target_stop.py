"""Zone Entry signals scored under other target / stop / holding rules."""
from __future__ import annotations

import pandas as pd
import pytest

from analysis.zone_target_stop import COST_PCT, NO_LEVEL, Rule, evaluate, grid, measure, rescore, split_day

pytestmark = pytest.mark.unit

DAYS = pd.bdate_range("2026-01-01", periods=12)


def rising_store() -> dict[str, pd.DataFrame]:
    """One stock: opens at 100 after the signal day and gains 1 a day; highs / lows 0.5 around the close."""
    close = [100.0 + i for i in range(len(DAYS))]
    return {"UP.NS": pd.DataFrame({"Date": DAYS, "Open": [c - 1 for c in close], "High": [c + 0.5 for c in close],
                                   "Low": [c - 1.5 for c in close], "Close": close, "Volume": 1000.0})}


def trades(signal_positions: list[int]) -> pd.DataFrame:
    return pd.DataFrame({"timeframe": "1d", "ticker": "UP.NS", "hh_at": [DAYS[p] for p in signal_positions],
                         "signal_at": [DAYS[p] for p in signal_positions], "pattern": "3LL-HH", "hh_close": 100.0})


def test_grid_has_every_combination_once_and_the_plain_holds() -> None:
    names = [rule.name for rule in grid()]
    assert len(names) == len(set(names))
    assert "+5% / -3% / 20 sessions" in names and "hold 5 sessions" in names


def test_target_rule_wins_on_a_rising_stock() -> None:
    scored = rescore(trades([0]), rising_store(), Rule(0.03, 0.02, 10))
    assert scored["outcome"].tolist() == ["win"]            # entry 100 (open of day 1); 103 reached on day 3
    assert scored["return_pct"].iloc[0] == pytest.approx(3.0)
    assert scored["sessions"].iloc[0] == 3


def test_hold_rule_sells_at_the_close_of_the_last_session() -> None:
    scored = rescore(trades([0]), rising_store(), Rule(NO_LEVEL, NO_LEVEL, 5))
    assert scored["outcome"].tolist() == ["timeout"]
    assert scored["return_pct"].iloc[0] == pytest.approx(5.0)     # entry 100, close of the 5th session 105


def test_trades_without_enough_sessions_or_bars_are_left_out() -> None:
    late = trades([0, 9]).assign(ticker=["UP.NS", "UP.NS"])
    assert len(rescore(late, rising_store(), Rule(NO_LEVEL, NO_LEVEL, 5))) == 1     # 2 sessions after day 9
    assert rescore(trades([0]).assign(ticker="MISSING.NS"), rising_store(), Rule(0.03, 0.02, 10)).empty


def test_measure_takes_the_cost_off_and_handles_no_trades() -> None:
    rule = Rule(NO_LEVEL, NO_LEVEL, 5)
    result = measure(rescore(trades([0, 1]), rising_store(), rule), rule, "all")
    assert result["trades"] == 2 and result["days"] == 2 and result["timeout_pct"] == pytest.approx(100.0)
    assert result["avg_net_ret_pct"] == pytest.approx((5.0 + 5 / 101 * 100) / 2 - COST_PCT, abs=0.01)   # score rounds returns
    assert result["t_stat"] is None                                 # too few days
    empty = measure(pd.DataFrame(), rule, "all")
    assert empty["trades"] == 0 and empty["avg_net_ret_pct"] is None


def test_evaluate_splits_the_signals_at_the_median_day() -> None:
    signals = trades([0, 1, 2, 3])
    assert split_day(signals) == DAYS[2]
    results = evaluate(signals, rising_store(), [Rule(0.03, 0.02, 10)])
    assert results["part"].tolist() == ["all", "early", "late"]
    assert results["trades"].tolist() == [4, 2, 2]
