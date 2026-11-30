"""Random forest walk-forward and the Kronos wrapper: neither may see a bar after the day it predicts."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from stock_entry.ml.dataset import build_panel, evaluation_dates
from stock_entry.ml.forest import latest_scores, walk_forward_scores
from stock_entry.ml.kronos_model import kronos_scores
from tests.ml_helpers import TEST_CONFIG, random_store

pytestmark = pytest.mark.unit


class RecordingModel:
    """Model stand-in: remembers what it was trained on and predicts 0.5."""

    fits: list[pd.DataFrame] = []

    def fit(self, features: pd.DataFrame, target: pd.Series) -> "RecordingModel":
        RecordingModel.fits.append(features)
        return self

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        return np.full((len(features), 2), 0.5)


def test_walk_forward_scores_every_evaluation_day_once() -> None:
    panel = build_panel(random_store(), TEST_CONFIG)
    scores = walk_forward_scores(panel, TEST_CONFIG)
    assert list(scores.columns) == ["Ticker", "Date", "score"]
    assert sorted(scores["Date"].unique()) == evaluation_dates(panel, TEST_CONFIG)
    assert not scores.duplicated(["Ticker", "Date"]).any()
    assert scores["score"].between(0.0, 1.0).all()


def test_walk_forward_trains_only_on_outcomes_already_known() -> None:
    panel = build_panel(random_store(), TEST_CONFIG)
    RecordingModel.fits = []
    walk_forward_scores(panel, TEST_CONFIG, make_model=lambda cfg: RecordingModel())
    dates = evaluation_dates(panel, TEST_CONFIG)
    per_block = TEST_CONFIG.retrain_every // TEST_CONFIG.eval_every
    block_starts = dates[::per_block]
    assert len(RecordingModel.fits) == len(block_starts)
    for start, trained in zip(block_starts, RecordingModel.fits):
        assert (panel.loc[trained.index, "outcome_date"] <= start).all()
        assert len(trained) > 0


def test_walk_forward_scores_do_not_change_when_later_bars_change() -> None:
    store = random_store()
    cut = sorted(next(iter(store.values()))["Date"])[40]
    changed = {t: b.assign(Close=b["Close"].where(b["Date"] <= cut, b["Close"] * 3.0),
                           High=b["High"].where(b["Date"] <= cut, b["High"] * 3.0)) for t, b in store.items()}
    before = walk_forward_scores(build_panel(store, TEST_CONFIG), TEST_CONFIG)
    after = walk_forward_scores(build_panel(changed, TEST_CONFIG), TEST_CONFIG)
    # A day's score may use closes up to that day, so only days at or before the cut must match.
    keep = lambda s: s[s["Date"] <= cut].reset_index(drop=True)   # noqa: E731
    assert len(keep(before)) > 0
    pd.testing.assert_frame_equal(keep(before), keep(after))


def test_latest_scores_cover_the_last_bar_of_every_stock() -> None:
    store = random_store()
    panel = build_panel(store, TEST_CONFIG)
    latest = latest_scores(panel, TEST_CONFIG)
    assert set(latest["Ticker"]) == set(store)
    assert (latest["Date"] == panel["Date"].max()).all()


class FakePredictor:
    """KronosPredictor stand-in: forecasts every close 10 % above the last one it was given."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def predict_batch(self, df_list, x_timestamp_list, y_timestamp_list, pred_len, **kwargs):
        self.calls.append({"frames": df_list, "x": x_timestamp_list, "y": y_timestamp_list,
                           "pred_len": pred_len, **kwargs})
        return [pd.DataFrame({"close": [df["close"].iloc[-1] * 1.1] * pred_len}, index=y)
                for df, y in zip(df_list, y_timestamp_list)]


def test_kronos_scores_are_the_forecast_return_from_bars_up_to_the_day() -> None:
    store = random_store(tickers=3, days=30)
    day = store["T0.NS"]["Date"].iloc[20]
    points = pd.DataFrame({"Ticker": list(store), "Date": day})
    fake = FakePredictor()
    scores = kronos_scores(store, points, fake, TEST_CONFIG)
    assert scores["score"].to_numpy() == pytest.approx([0.1, 0.1, 0.1])
    assert [len(c["frames"]) for c in fake.calls] == [2, 1]              # batches of kronos_batch_size
    for call in fake.calls:
        assert call["pred_len"] == TEST_CONFIG.horizon
        for frame, x, y in zip(call["frames"], call["x"], call["y"]):
            assert len(frame) == TEST_CONFIG.kronos_lookback
            assert list(frame.columns) == ["open", "high", "low", "close", "volume"]
            assert x.max() == day and y.min() > day and len(y) == TEST_CONFIG.horizon


def test_kronos_leaves_out_a_forecast_that_is_not_a_number() -> None:
    class BrokenPredictor(FakePredictor):
        def predict_batch(self, df_list, x_timestamp_list, y_timestamp_list, pred_len, **kwargs):
            good = super().predict_batch(df_list, x_timestamp_list, y_timestamp_list, pred_len, **kwargs)
            return [good[0].assign(close=float("nan")), *good[1:]]

    store = random_store(tickers=2, days=30)
    points = pd.DataFrame({"Ticker": list(store), "Date": store["T0.NS"]["Date"].iloc[20]})
    assert kronos_scores(store, points, BrokenPredictor(), TEST_CONFIG)["Ticker"].tolist() == ["T1.NS"]


def test_kronos_skips_points_without_enough_history() -> None:
    store = random_store(tickers=2, days=30)
    early, late = store["T0.NS"]["Date"].iloc[3], store["T0.NS"]["Date"].iloc[25]
    points = pd.DataFrame({"Ticker": ["T0.NS", "T1.NS", "MISSING.NS"], "Date": [early, late, late]})
    scores = kronos_scores(store, points, FakePredictor(), TEST_CONFIG)
    assert scores[["Ticker", "Date"]].values.tolist() == [["T1.NS", late]]
