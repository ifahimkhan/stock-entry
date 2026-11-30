"""Synthetic daily bars for the ML tests: seeded random walks, one frame per ticker."""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock_entry.ml.config import MlConfig

# Small windows so a test needs few bars; the production defaults are in MlConfig.
TEST_CONFIG = MlConfig(horizon=2, feature_windows=(2, 3, 5), atr_window=3, volume_window=3,
                       first_test_session=20, retrain_every=4, eval_every=2, n_estimators=10,
                       min_samples_leaf=2, kronos_lookback=8, kronos_batch_size=2, n_jobs=1)


def random_bars(days: int, seed: int, start: str = "2026-01-01") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.02, days)))
    open_ = close * (1 + rng.normal(0.0, 0.005, days))
    high = np.maximum(open_, close) * (1 + rng.uniform(0.0, 0.01, days))
    low = np.minimum(open_, close) * (1 - rng.uniform(0.0, 0.01, days))
    return pd.DataFrame({"Date": pd.bdate_range(start, periods=days), "Open": open_, "High": high,
                         "Low": low, "Close": close, "Volume": rng.uniform(1e4, 1e5, days)})


def random_store(tickers: int = 6, days: int = 60) -> dict[str, pd.DataFrame]:
    return {f"T{i}.NS": random_bars(days, seed=i) for i in range(tickers)}
