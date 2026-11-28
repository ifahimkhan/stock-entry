"""Win probability of a Zone Entry signal: the table, the walk-forward test and its measures."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from stock_entry.ml.config import SignalConfig
from stock_entry.ml.dataset import build_panel
from stock_entry.ml.signal_evaluate import auc, bucket_table, signal_summary, bucket_rate
from stock_entry.ml.signal_model import (SIGNAL_FEATURES, latest_signals, signal_columns, signal_table,
                                         walk_forward_signals)
from tests.ml_helpers import TEST_CONFIG, random_store

pytestmark = pytest.mark.unit

PRICE_CONFIG = dataclasses.replace(TEST_CONFIG, swing_features=False)
SIGNAL_CONFIG = SignalConfig(min_train=10, retrain_days=7, n_estimators=10, min_samples_leaf=2, n_jobs=1,
                             probability_edges=(0.4,), min_sample=1)
HOLD_DAYS = 5   # calendar days from a test signal to its exit


def make_trades(store: dict[str, pd.DataFrame], every: int = 3, open_last: int = 2) -> pd.DataFrame:
    """A signal on every `every`-th bar of every stock (after 12 bars); the last `open_last` days stay open."""
    rng = np.random.default_rng(0)
    rows = []
    for number, (ticker, bars) in enumerate(store.items()):
        dates = bars["Date"].reset_index(drop=True)
        for pos in range(12 + number % every, len(dates), every):
            day = dates.iloc[pos]
            is_open = pos >= len(dates) - open_last
            outcome = "open" if is_open else str(rng.choice(["win", "loss", "loss", "timeout"]))
            two_hour = pos % 2 == 0
            rows.append({
                "timeframe": "2h" if two_hour else "1d", "ticker": ticker,
                "hh_at": dates.iloc[pos - 6], "signal_at": day + pd.Timedelta(hours=13 if two_hour else 0),
                "pattern": "4LL-HH" if pos % 4 == 0 else "3LL-HH", "hh_close": float(bars["Close"].iloc[pos - 6]),
                "change_pct": None if pos == 12 else 2.5, "entry_at": day, "entry": 100.0, "outcome": outcome,
                "exit_at": day + pd.Timedelta(days=HOLD_DAYS),   # open trades carry a provisional exit too
                "exit": 101.0, "return_pct": {"win": 5.0, "loss": -3.0}.get(outcome, 1.0), "sessions": 3})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    store = random_store(tickers=6, days=80)
    return signal_table(make_trades(store), build_panel(store, PRICE_CONFIG), PRICE_CONFIG)


class RecordingModel:
    fits: list[pd.DataFrame] = []

    def fit(self, features: pd.DataFrame, target: pd.Series) -> "RecordingModel":
        RecordingModel.fits.append(features)
        return self

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        return np.full((len(features), 2), 0.5)


def test_table_has_one_row_per_trade_with_complete_features(table: pd.DataFrame) -> None:
    store = random_store(tickers=6, days=80)
    assert len(table) == len(make_trades(store))
    columns = signal_columns(PRICE_CONFIG)
    assert set(SIGNAL_FEATURES) <= set(columns)
    assert not table[columns].isna().any().any()
    assert table["signal_day"].is_monotonic_increasing


def test_table_target_is_a_win_and_open_trades_have_no_outcome(table: pd.DataFrame) -> None:
    done = table[table["outcome"] != "open"]
    assert (done["target"] == (done["outcome"] == "win")).all()
    still_open = table[table["outcome"] == "open"]
    assert len(still_open) > 0
    assert still_open["target"].isna().all() and still_open["exit_day"].isna().all()


def test_table_signal_features_come_from_the_signal_day(table: pd.DataFrame) -> None:
    store = random_store(tickers=6, days=80)
    row = table[table["timeframe"] == "2h"].iloc[0]
    bars = store[row["ticker"]]
    close = float(bars.loc[bars["Date"] == row["signal_day"], "Close"].iloc[0])
    assert row["is_2h"] == 1 and row["signal_day"] == row["signal_at"].normalize()
    assert row["close_vs_hh"] == pytest.approx(close / row["hh_close"] - 1)
    assert row["days_since_hh"] == (row["signal_day"] - row["hh_at"].normalize()).days
    assert row["signals_that_day"] == (table["signal_day"] == row["signal_day"]).sum()


def test_table_leaves_out_a_trade_without_bars_that_day(table: pd.DataFrame) -> None:
    store = random_store(tickers=6, days=80)
    trades = make_trades(store)
    extra = trades.iloc[[0]].assign(ticker="MISSING.NS")
    wider = signal_table(pd.concat([trades, extra]), build_panel(store, PRICE_CONFIG), PRICE_CONFIG)
    assert len(wider) == len(table)


def test_walk_forward_trains_only_on_trades_that_had_ended(table: pd.DataFrame) -> None:
    RecordingModel.fits = []
    scored = walk_forward_signals(table, SIGNAL_CONFIG, PRICE_CONFIG, make_model=lambda cfg: RecordingModel())
    assert len(RecordingModel.fits) > 1
    assert not scored.duplicated(["timeframe", "ticker", "hh_at"]).any()
    assert scored["target"].notna().all() and (scored["win_probability"] == 0.5).all()
    first_test_days = scored.groupby("block")["signal_day"].min()
    assert len(first_test_days) == len(RecordingModel.fits)
    for block_start, trained in zip(sorted(scored["block"].unique()), RecordingModel.fits):
        assert len(trained) >= SIGNAL_CONFIG.min_train
        assert (table.loc[trained.index, "exit_day"] <= block_start).all()
        assert first_test_days[block_start] >= block_start


def test_walk_forward_scores_do_not_change_when_later_trades_change(table: pd.DataFrame) -> None:
    cut = table["signal_day"].iloc[len(table) * 2 // 3]
    late = table["signal_day"] > cut
    changed = table.assign(target=table["target"].where(~late, 1 - table["target"]),
                           close_vs_hh=table["close_vs_hh"].where(~late, 9.0))
    before = walk_forward_signals(table, SIGNAL_CONFIG, PRICE_CONFIG)
    after = walk_forward_signals(changed, SIGNAL_CONFIG, PRICE_CONFIG)
    # A trade that ends after the cut may train later models, so only blocks that start by then must match.
    keep = lambda s: s.loc[s["signal_day"] <= cut - pd.Timedelta(days=HOLD_DAYS + SIGNAL_CONFIG.retrain_days),  # noqa: E731
                           ["ticker", "signal_day", "win_probability"]].reset_index(drop=True)
    assert len(keep(before)) > 0
    pd.testing.assert_frame_equal(keep(before), keep(after))


def test_walk_forward_is_empty_without_enough_finished_trades(table: pd.DataFrame) -> None:
    strict = dataclasses.replace(SIGNAL_CONFIG, min_train=10_000)
    assert walk_forward_signals(table, strict, PRICE_CONFIG).empty


def test_latest_scores_the_open_trades_only(table: pd.DataFrame) -> None:
    RecordingModel.fits = []
    latest = latest_signals(table, SIGNAL_CONFIG, PRICE_CONFIG, make_model=lambda cfg: RecordingModel())
    assert len(latest) == (table["outcome"] == "open").sum()
    assert (latest["outcome"] == "open").all()
    assert len(RecordingModel.fits) == 1
    assert table.loc[RecordingModel.fits[0].index, "target"].notna().all()


def test_latest_fails_clearly_without_enough_finished_trades(table: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="finished trades"):
        latest_signals(table, dataclasses.replace(SIGNAL_CONFIG, min_train=10_000), PRICE_CONFIG)


def test_auc_of_perfect_reversed_and_tied_scores() -> None:
    target = pd.Series([0.0, 0.0, 1.0, 1.0])
    assert auc(pd.Series([0.1, 0.2, 0.8, 0.9]), target) == pytest.approx(1.0)
    assert auc(pd.Series([0.9, 0.8, 0.2, 0.1]), target) == pytest.approx(0.0)
    assert auc(pd.Series([0.5, 0.5, 0.5, 0.5]), target) == pytest.approx(0.5)
    assert auc(pd.Series([0.5, 0.6]), pd.Series([1.0, 1.0])) is None


def hand_built() -> pd.DataFrame:
    return pd.DataFrame({
        "signal_day": pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]),
        "win_probability": [0.2, 0.3, 0.5, 0.6], "target": [0.0, 1.0, 1.0, 1.0],
        "return_pct": [-3.0, 5.0, 5.0, 5.0]})


def test_buckets_of_a_hand_built_table() -> None:
    buckets = bucket_table(hand_built(), SIGNAL_CONFIG)
    assert buckets["trades"].tolist() == [2, 2]
    assert buckets["win_rate_pct"].tolist() == pytest.approx([50.0, 100.0])
    assert buckets["avg_net_ret_pct"].tolist() == pytest.approx([1.0 - 0.2, 5.0 - 0.2])
    assert bucket_rate(0.45, buckets) == (pytest.approx(100.0), 2)
    assert bucket_rate(0.10, buckets) == (pytest.approx(50.0), 2)


def test_summary_of_a_hand_built_table() -> None:
    summary = signal_summary(hand_built(), SIGNAL_CONFIG)
    assert summary["trades"] == 4
    assert summary["win_rate_pct"] == pytest.approx(75.0)
    assert summary["avg_net_ret_pct"] == pytest.approx(3.0 - 0.2)
    assert summary["auc"] == pytest.approx(1.0)
    assert summary["auc_p_value"] is not None and 0 < summary["auc_p_value"] < 1
    assert summary["first_day"] == pd.Timestamp("2026-01-05")


def test_summary_of_no_trades_has_no_rates() -> None:
    empty = hand_built().iloc[:0]
    summary = signal_summary(empty, SIGNAL_CONFIG)
    assert summary["trades"] == 0 and summary["win_rate_pct"] is None and summary["auc"] is None
    assert bucket_table(empty, SIGNAL_CONFIG)["trades"].tolist() == [0, 0]
