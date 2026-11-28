"""Scoring a model's predictions: precision, return after cost, rank correlation, top picks."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry.ml.config import MlConfig
from stock_entry.ml.evaluate import join_outcomes, summarize

pytestmark = pytest.mark.unit

CONFIG = MlConfig(cost_pct=0.2, top_share=0.25)


def joined_table() -> pd.DataFrame:
    days = pd.to_datetime(["2026-01-05"] * 4 + ["2026-01-12"] * 4)
    return pd.DataFrame({
        "Ticker": ["A", "B", "C", "D"] * 2, "Date": days,
        "score": [0.9, 0.7, 0.4, 0.1, 0.8, 0.65, 0.3, 0.2],
        "target": [1.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 0.0],
        "fwd_ret_pct": [4.0, 3.0, 2.0, 1.0, 8.0, 6.0, 4.0, 2.0],
        "trade_ret_pct": [4.2, -0.8, 1.2, -1.8, 6.2, 2.2, -2.8, -0.8],
    })


def test_summary_of_a_hand_built_table() -> None:
    result = summarize(joined_table(), threshold=0.6, cfg=CONFIG)
    assert result["rows"] == 8 and result["dates"] == 2
    assert result["base_rate_pct"] == pytest.approx(50.0)
    assert result["signals"] == 4
    assert result["precision_pct"] == pytest.approx(75.0)                # A, A, B hit; B on day 1 missed
    assert result["signal_net_ret_pct"] == pytest.approx((4.0 - 1.0 + 6.0 + 2.0) / 4)
    assert result["universe_net_ret_pct"] == pytest.approx(7.6 / 8 - 0.2)
    assert result["rank_ic"] == pytest.approx(1.0)                       # scores order the returns exactly
    assert result["top_net_ret_pct"] == pytest.approx((4.0 + 6.0) / 2)   # best 25 % = 1 stock per day
    assert result["top_precision_pct"] == pytest.approx(100.0)
    # against the average stock of the same day (day averages 0.7 and 1.2 before cost)
    assert result["signal_excess_ret_pct"] == pytest.approx((3.5 - 1.5 + 5.0 + 1.0) / 4)
    assert result["top_excess_ret_pct"] == pytest.approx((3.5 + 5.0) / 2)


def test_summary_with_no_signal_reports_none_not_zero() -> None:
    result = summarize(joined_table(), threshold=0.99, cfg=CONFIG)
    assert result["signals"] == 0
    assert result["precision_pct"] is None and result["signal_net_ret_pct"] is None


def test_join_keeps_only_scored_rows_with_a_known_outcome() -> None:
    days = pd.to_datetime(["2026-01-05", "2026-01-06"])
    panel = pd.DataFrame({"Ticker": ["A", "A"], "Date": days, "target": [1.0, float("nan")],
                          "fwd_ret_pct": [2.0, float("nan")], "trade_ret_pct": [1.5, float("nan")]})
    scores = pd.DataFrame({"Ticker": ["A", "A"], "Date": days, "score": [0.7, 0.8]})
    joined = join_outcomes(scores, panel)
    assert joined["Date"].tolist() == [days[0]] and joined["score"].tolist() == [0.7]


def test_join_drops_rows_without_a_usable_score() -> None:
    days = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"])
    panel = pd.DataFrame({"Ticker": ["A"] * 3, "Date": days, "target": [1.0, 0.0, 1.0],
                          "fwd_ret_pct": [2.0, -1.0, 3.0], "trade_ret_pct": [1.5, -1.0, 2.0]})
    scores = pd.DataFrame({"Ticker": ["A"] * 3, "Date": days, "score": [0.7, float("nan"), float("inf")]})
    assert join_outcomes(scores, panel)["Date"].tolist() == [days[0]]
