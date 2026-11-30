"""Swing features for the forest: the app's HH / HL / LH / LL labels as they were known on each day."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from stock_entry.ml.dataset import build_panel, model_columns
from stock_entry.ml.swing_features import BARS_SINCE_CAP, SWING_FEATURES, swing_features
from stock_entry.swings import PIVOT_LEFT, PIVOT_RIGHT
from tests.ml_helpers import TEST_CONFIG, random_bars, random_store

pytestmark = pytest.mark.unit

LAST_LABEL = ["swing_last_hh", "swing_last_hl", "swing_last_lh", "swing_last_ll"]


def staircase(step: float, legs: int = 8) -> pd.DataFrame:
    """Legs of 8 bars with the trend and 6 against it; each leg ends `step` away from the last one."""
    closes, price = [], 100.0
    for _ in range(legs):
        for move in [2.0 * step] * 8 + [-1.0 * step] * 6:
            price += move
            closes.append(price)
    return pd.DataFrame({"Date": pd.bdate_range("2026-01-01", periods=len(closes)), "Open": closes,
                         "High": [c + 0.2 for c in closes], "Low": [c - 0.2 for c in closes],
                         "Close": closes, "Volume": 1000.0})


def test_swing_features_do_not_change_when_later_bars_are_removed() -> None:
    bars = random_bars(90, seed=3)
    full = swing_features(bars)
    for cut in (40, 65):
        pd.testing.assert_frame_equal(full.iloc[:cut], swing_features(bars.iloc[:cut]))


def test_no_swing_is_known_before_the_first_pivot_is_confirmed() -> None:
    early = swing_features(random_bars(90, seed=3)).iloc[:PIVOT_LEFT + PIVOT_RIGHT]
    assert (early[LAST_LABEL].to_numpy() == 0).all()
    assert (early["swing_bars_since"] == BARS_SINCE_CAP).all()
    assert (early[["swing_dist_high", "swing_dist_low"]].to_numpy() == 0).all()


def test_features_are_complete_numbers_with_at_most_one_last_label() -> None:
    feats = swing_features(random_bars(120, seed=5))
    assert list(feats.columns) == SWING_FEATURES
    assert np.isfinite(feats.to_numpy(dtype=float)).all()
    assert (feats[LAST_LABEL].sum(axis=1) <= 1).all()
    assert feats[LAST_LABEL].sum(axis=1).iloc[-1] == 1                 # by then a swing is known
    assert feats["swing_bars_since"].between(PIVOT_RIGHT, BARS_SINCE_CAP).all()   # never the unconfirmed bars


def test_rising_staircase_ends_in_an_uptrend_and_falling_in_a_downtrend() -> None:
    up, down = swing_features(staircase(1.0)).iloc[-1], swing_features(staircase(-1.0)).iloc[-1]
    assert up["swing_uptrend"] == 1 and up["swing_downtrend"] == 0
    assert down["swing_downtrend"] == 1 and down["swing_uptrend"] == 0
    assert up["swing_dist_low"] > 0        # the close is above the last swing low
    assert down["swing_dist_high"] < 0     # the close is below the last swing high


def test_panel_has_swing_columns_only_when_enabled() -> None:
    store = random_store(tickers=2, days=40)
    with_swings = dataclasses.replace(TEST_CONFIG, swing_features=True)
    without = dataclasses.replace(TEST_CONFIG, swing_features=False)
    assert set(SWING_FEATURES) <= set(model_columns(with_swings))
    assert not set(SWING_FEATURES) & set(model_columns(without))
    assert not build_panel(store, with_swings)[model_columns(with_swings)].isna().any().any()
    assert not set(SWING_FEATURES) & set(build_panel(store, without).columns)
