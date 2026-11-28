"""Zone Entry signals against random stocks of the same day."""
from __future__ import annotations

import pandas as pd
import pytest

from analysis.zone_target_stop import NO_LEVEL, Rule
from analysis.zone_vs_market import baseline_trades, compare, evaluate

pytestmark = pytest.mark.unit

DAYS = pd.bdate_range("2026-01-01", periods=12)
HOLD = Rule(NO_LEVEL, NO_LEVEL, 5)


def bars(step: float, days: pd.DatetimeIndex = DAYS) -> pd.DataFrame:
    close = [100.0 + step * i for i in range(len(days))]
    return pd.DataFrame({"Date": days, "Open": [c - step for c in close], "High": [c + 0.1 for c in close],
                         "Low": [c - abs(step) - 0.1 for c in close], "Close": close, "Volume": 1000.0})


def store() -> dict[str, pd.DataFrame]:
    """SIG gains 2 a day, the three others 1 a day; LATE only starts trading on day 6."""
    return {"SIG.NS": bars(2.0), "A.NS": bars(1.0), "B.NS": bars(1.0), "C.NS": bars(1.0), "LATE.NS": bars(1.0, DAYS[6:])}


def signals(positions: list[int]) -> pd.DataFrame:
    return pd.DataFrame({"timeframe": "1d", "ticker": "SIG.NS", "hh_at": [DAYS[p] for p in positions],
                         "signal_at": [DAYS[p] for p in positions], "pattern": "3LL-HH", "hh_close": 100.0})


def test_baseline_draws_other_stocks_that_traded_that_day() -> None:
    random_trades = baseline_trades(signals([0, 1]), store(), per_day=10, seed=1)
    assert set(random_trades["ticker"]) == {"A.NS", "B.NS", "C.NS"}       # never SIG, never LATE (not trading yet)
    assert random_trades.groupby("signal_at").size().tolist() == [3, 3]
    limited = baseline_trades(signals([0, 1]), store(), per_day=2, seed=1)
    assert limited.groupby("signal_at").size().tolist() == [2, 2]
    pd.testing.assert_frame_equal(limited, baseline_trades(signals([0, 1]), store(), per_day=2, seed=1))


def test_signal_that_rises_twice_as_fast_has_a_positive_excess() -> None:
    results = evaluate(signals([0, 1, 2, 3]), store(), [HOLD], per_day=3, seed=1)
    assert results["part"].tolist() == ["all", "early", "late"]
    whole = results.iloc[0]
    assert whole["days"] == 4 and whole["signal_trades"] == 4
    assert whole["excess_ret_pct"] == pytest.approx(whole["signal_net_ret_pct"] - whole["market_net_ret_pct"])
    assert whole["signal_net_ret_pct"] > whole["market_net_ret_pct"] > 0
    assert whole["t_stat"] is None and whole["signal_win_pct"] is None       # too few days; a hold has no wins
    assert results["days"].tolist() == [4, 2, 2]


def test_target_rule_reports_win_rates_and_no_data_gives_an_empty_row() -> None:
    results = evaluate(signals([0, 1]), store(), [Rule(0.03, 0.02, 10)], per_day=3, seed=1)
    assert results.iloc[0]["signal_win_pct"] == pytest.approx(100.0)
    empty = compare(pd.DataFrame(), pd.DataFrame(), HOLD, "all")
    assert empty["days"] == 0 and empty["excess_ret_pct"] is None
