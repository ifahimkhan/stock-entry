"""Features of one stock's daily bars. Row t uses bars 0..t only, so it is known at the close of bar t."""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock_entry.ml.config import MlConfig


def feature_columns(cfg: MlConfig) -> list[str]:
    per_window = [f"{name}_{w}" for w in cfg.feature_windows for name in ("close_ratio", "trend", "ret")]
    return per_window + ["ret_1", "gap", "volume_ratio", "atr_pct", "range_pos", "dist_high"]


def ticker_features(bars: pd.DataFrame, cfg: MlConfig) -> pd.DataFrame:
    """One row per bar (same index). The first rows are NaN until the longest window is filled.

    close_ratio_w: close / average close of the last w bars.   trend_w: share of up closes in the last w bars.
    ret_w: return over w bars.   gap: open vs the previous close.   volume_ratio: volume / its average.
    atr_pct: average true range / close.   range_pos: where the close sits in the recent high-low range (0-1).
    dist_high: close vs the highest high of the longest window."""
    open_, high, low, close, volume = (bars[c].astype(float) for c in ("Open", "High", "Low", "Close", "Volume"))
    previous = close.shift(1)
    up = (close > previous).astype(float).where(previous.notna())
    out: dict[str, pd.Series] = {}
    for w in cfg.feature_windows:
        out[f"close_ratio_{w}"] = close / close.rolling(w).mean()
        out[f"trend_{w}"] = up.rolling(w).mean()
        out[f"ret_{w}"] = close / close.shift(w) - 1
    out["ret_1"] = close / previous - 1
    out["gap"] = open_ / previous - 1
    out["volume_ratio"] = volume / volume.rolling(cfg.volume_window).mean()
    true_range = pd.concat([high - low, (high - previous).abs(), (low - previous).abs()], axis=1).max(axis=1)
    out["atr_pct"] = true_range.where(previous.notna()).rolling(cfg.atr_window).mean() / close
    span = cfg.volume_window
    lowest, highest = low.rolling(span).min(), high.rolling(span).max()
    out["range_pos"] = (close - lowest) / (highest - lowest)
    out["dist_high"] = close / high.rolling(max(cfg.feature_windows)).max() - 1
    frame = pd.DataFrame(out, index=bars.index)[feature_columns(cfg)]
    return frame.replace([np.inf, -np.inf], np.nan)
