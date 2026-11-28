"""ML features and outcomes: a bar's features use only bars up to its close; outcomes look forward."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from stock_entry.ml.dataset import add_outcomes, build_panel, evaluation_dates
from stock_entry.ml.features import feature_columns, ticker_features
from tests.ml_helpers import TEST_CONFIG, random_bars, random_store

pytestmark = pytest.mark.unit


def flat_bars(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"Date": pd.bdate_range("2026-01-01", periods=len(closes)), "Open": closes,
                         "High": [c + 1 for c in closes], "Low": [c - 1 for c in closes],
                         "Close": closes, "Volume": 1000.0})


def test_features_do_not_change_when_later_bars_are_removed() -> None:
    bars = random_bars(40, seed=1)
    full = ticker_features(bars, TEST_CONFIG)
    cut = ticker_features(bars.iloc[:25], TEST_CONFIG)
    pd.testing.assert_frame_equal(full.iloc[:25], cut)


def test_close_ratio_trend_and_return_values() -> None:
    feats = ticker_features(flat_bars([10.0, 11.0, 12.0, 11.0, 13.0, 14.0]), TEST_CONFIG)
    last = feats.iloc[-1]
    assert last["close_ratio_2"] == pytest.approx(14.0 / 13.5)
    assert last["trend_3"] == pytest.approx(2 / 3)          # 12->11 down, 11->13 up, 13->14 up
    assert last["ret_2"] == pytest.approx(14.0 / 11.0 - 1)
    assert list(feats.columns) == feature_columns(TEST_CONFIG)


def test_zero_volume_gives_no_infinite_feature() -> None:
    bars = flat_bars([10.0] * 8).assign(Volume=0.0)
    assert not np.isinf(ticker_features(bars, TEST_CONFIG).to_numpy(dtype=float)).any()


def test_outcomes_look_forward_by_the_horizon() -> None:
    bars = flat_bars([10.0, 20.0, 11.0, 30.0, 9.0])
    out = add_outcomes(bars, horizon=2)
    assert out["fwd_ret_pct"].iloc[0] == pytest.approx(10.0)       # close 10 -> close 11
    assert out["trade_ret_pct"].iloc[0] == pytest.approx(-45.0)    # next open 20 -> close 11
    assert out["target"].tolist()[:3] == [1.0, 1.0, 0.0]
    assert out["outcome_date"].iloc[0] == bars["Date"].iloc[2]
    assert out[["fwd_ret_pct", "trade_ret_pct", "target"]].iloc[-2:].isna().all().all()
    assert out["outcome_date"].iloc[-2:].isna().all()


def test_panel_has_one_row_per_bar_with_complete_features() -> None:
    store = random_store(tickers=3, days=30)
    panel = build_panel(store, TEST_CONFIG)
    columns = feature_columns(TEST_CONFIG) + ["mkt_ret", "rel_ret"]
    assert not panel[columns].isna().any().any()
    assert set(panel["Ticker"]) == set(store)
    assert panel["target"].isna().sum() == 3 * TEST_CONFIG.horizon   # the latest bars have no outcome yet
    day = panel[panel["Date"] == panel["Date"].max()]
    assert day["mkt_ret"].nunique() == 1                              # same market value for every stock
    assert (day["rel_ret"] + day["mkt_ret"]).to_numpy() == pytest.approx(
        day[f"ret_{TEST_CONFIG.market_window}"].to_numpy())


def test_panel_skips_stocks_with_too_few_bars() -> None:
    store = {**random_store(tickers=2, days=30), "NEW.NS": random_bars(3, seed=9)}
    assert "NEW.NS" not in set(build_panel(store, TEST_CONFIG)["Ticker"])


def test_evaluation_dates_start_after_the_warm_up_and_step_by_eval_every() -> None:
    panel = build_panel(random_store(tickers=2, days=40), TEST_CONFIG)
    calendar = sorted(panel["Date"].unique())
    dates = evaluation_dates(panel, TEST_CONFIG)
    assert dates[0] == calendar[TEST_CONFIG.first_test_session]
    assert dates[1] == calendar[TEST_CONFIG.first_test_session + TEST_CONFIG.eval_every]
    assert dates[-1] <= calendar[-1 - TEST_CONFIG.horizon]            # every evaluated day has an outcome
