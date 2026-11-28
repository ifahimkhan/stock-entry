"""The app's swing structure (stock_entry/swings.py) as model features, as it was known on each day.

Row t replays the app's rules on bars 0..t only: a pivot carries a label `PIVOT_RIGHT` bars after it, and
the clean-up (which can relabel an old swing later) sees closes up to t. So a row never uses hindsight.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock_entry.swings import HH, HL, LH, LL, NONE, PIVOT_RIGHT, clean_labels, swing_labels, three_rule_candle

BARS_SINCE_CAP = 60   # "bars since the last swing" stops counting here; also the value when no swing is known
SWING_FEATURES = [
    "swing_last_hh", "swing_last_hl", "swing_last_lh", "swing_last_ll",   # the latest confirmed clean label
    "swing_bars_since",      # bars from that swing's pivot to today (capped)
    "swing_uptrend",         # the last two labels are both HH / HL
    "swing_downtrend",       # the last two labels are both LL / LH
    "swing_stage_hl1",       # last labels LH, HH, HL      (the app's Entry 1 zone)
    "swing_stage_hh2",       # last labels LH, HH, HL, HH  (the app's Entry 2 zone)
    "swing_ll_count",        # LLs since the previous HH (3 / 4 = the Zone Entry patterns)
    "swing_dist_high",       # close vs the high of the last HH / LH
    "swing_dist_low",        # close vs the low of the last LL / HL
    "three_rule_candle",     # today: higher high, higher low, close above yesterday's high
]


def _last_pivot(positions: np.ndarray, labels: list[str], wanted: tuple[str, ...]) -> int | None:
    return next((int(p) for p, label in zip(positions[::-1], labels[::-1]) if label in wanted), None)


def _as_of(t: int, raw: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray, confirm: int) -> dict:
    """Swing features of bar t from the labels confirmed by its close."""
    known = raw[:t + 1].copy()
    known[max(0, t + 1 - confirm):] = NONE
    clean = clean_labels(known, high[:t + 1], close[:t + 1])
    positions = np.flatnonzero(clean != NONE)
    labels = [clean[p] for p in positions]
    out = dict.fromkeys(SWING_FEATURES[:-1], 0.0)
    out["swing_bars_since"] = float(BARS_SINCE_CAP)
    if not labels:
        return out
    out[f"swing_last_{labels[-1].lower()}"] = 1.0
    out["swing_bars_since"] = float(min(t - int(positions[-1]), BARS_SINCE_CAP))
    out["swing_uptrend"] = float(len(labels) >= 2 and all(label in (HH, HL) for label in labels[-2:]))
    out["swing_downtrend"] = float(len(labels) >= 2 and all(label in (LL, LH) for label in labels[-2:]))
    out["swing_stage_hl1"] = float(labels[-3:] == [LH, HH, HL])
    out["swing_stage_hh2"] = float(labels[-4:] == [LH, HH, HL, HH])
    since_hh = labels[len(labels) - labels[::-1].index(HH):] if HH in labels else labels
    out["swing_ll_count"] = float(since_hh.count(LL))
    top, bottom = _last_pivot(positions, labels, (HH, LH)), _last_pivot(positions, labels, (LL, HL))
    if top is not None and high[top] > 0:
        out["swing_dist_high"] = close[t] / high[top] - 1
    if bottom is not None and low[bottom] > 0:
        out["swing_dist_low"] = close[t] / low[bottom] - 1
    return out


def swing_features(bars: pd.DataFrame, confirm: int = PIVOT_RIGHT) -> pd.DataFrame:
    """One row per bar (same index), every value a number (no swing known yet = zeros and the cap)."""
    high, low, close = (bars[c].to_numpy(dtype=float) for c in ("High", "Low", "Close"))
    raw = swing_labels(high, low)
    rows = [_as_of(t, raw, high, low, close, confirm) for t in range(len(bars))]
    frame = pd.DataFrame(rows, index=bars.index, columns=SWING_FEATURES[:-1], dtype=float)
    return frame.assign(three_rule_candle=three_rule_candle(bars).astype(float))[SWING_FEATURES]
