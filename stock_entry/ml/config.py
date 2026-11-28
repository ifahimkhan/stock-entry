"""Every parameter of the prediction study."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from stock_entry.config import PROJECT_ROOT


@dataclass(frozen=True)
class MlConfig:
    daily_bars_path: Path = PROJECT_ROOT / "data" / "daily_bars.csv"
    output_dir: Path = PROJECT_ROOT / "analysis" / "output" / "ml"

    # Question asked of both models: is the close `horizon` bars ahead above today's close?
    horizon: int = 5
    cost_pct: float = 0.2                 # round trip, taken off every trade return (as in hh_hl_entries.py)

    # Features (per stock, from bars up to that day's close)
    feature_windows: tuple[int, ...] = (2, 5, 20, 60)   # the stored 500 bars are too few for 250 / 1000
    atr_window: int = 14
    volume_window: int = 20
    market_window: int = 5                # the market's return = median stock return over this many bars
    swing_features: bool = True           # add the app's HH / HL / LH / LL structure (stock_entry/swings.py)

    # Walk-forward test
    first_test_session: int = 250         # sessions kept for the first training set
    retrain_every: int = 20               # sessions between two trainings of the forest
    eval_every: int = 5                   # every n-th session is scored; = horizon, so outcomes do not overlap

    # Random forest
    n_estimators: int = 200
    min_samples_leaf: int = 50
    max_features: str | float = "sqrt"
    max_samples: float | None = 0.2       # share of the training rows each tree sees (speed; rows overlap anyway)
    random_state: int = 7
    n_jobs: int = -1
    forest_threshold: float = 0.6         # probability of "up" needed for a buy signal (as in the video)

    # Kronos (pretrained; nothing is trained here)
    kronos_dir: Path = PROJECT_ROOT / "vendor" / "Kronos"   # git clone of shiyu-coder/Kronos (not on PyPI)
    kronos_model: str = "NeoQuasar/Kronos-small"
    kronos_tokenizer: str = "NeoQuasar/Kronos-Tokenizer-base"
    kronos_max_context: int = 512
    kronos_lookback: int = 200            # bars given to the model; a point with fewer is skipped
    kronos_sample_count: int = 5          # forecast paths averaged per stock
    kronos_temperature: float = 1.0
    kronos_top_p: float = 0.9
    kronos_batch_size: int = 16            # 2 GB GPU: 16 is faster than 32
    kronos_threshold: float = 0.0         # forecast return above this = buy signal

    top_share: float = 0.1                # "top picks": this share of the stocks with the best score each day
    min_sample: int = 30                  # fewer signals than this: flagged as unreliable


@dataclass(frozen=True)
class SignalConfig:
    """Win probability of a Zone Entry signal (stock_entry/ml/signal_model.py)."""
    trades_path: Path = PROJECT_ROOT / "data" / "zone_entry_trades.csv"
    output_dir: Path = PROJECT_ROOT / "analysis" / "output" / "ml"
    cost_pct: float = 0.2                 # round trip, taken off every trade return

    # Walk-forward test
    min_train: int = 300                  # finished trades needed before the first model is trained
    retrain_days: int = 30                # calendar days scored by one model before the next training

    # Random forest (few trades: many trees, large leaves)
    n_estimators: int = 500
    min_samples_leaf: int = 20
    max_features: str | float = "sqrt"
    random_state: int = 7
    n_jobs: int = -1

    # Report: trades grouped by win probability. Break-even of +5 % / -3 % after cost is 40 % wins.
    probability_edges: tuple[float, ...] = (0.3, 0.4, 0.5)
    min_sample: int = 30                  # fewer trades than this in a group: flagged as unreliable
