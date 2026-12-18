"""Building blocks of the sweep engine: clean bars, confirmed swings, three-candle gaps, volume ratio.

Every function answers from the bars it is given, left to right. A swing at bar c is "confirmed" at bar
c + right: before that bar has closed, the swing does not exist for the engine.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

import numpy as np
import pandas as pd

from stock_entry.swings import _pivot   # the app's pivot rule (TradingView ta.pivothigh / ta.pivotlow)

PRICE_COLUMNS = ("Open", "High", "Low", "Close")


@dataclass(frozen=True)
class Pivot:
    index: int       # bar of the swing
    confirm: int     # bar whose close makes it known: usable from the bar after
    price: float
    is_high: bool


@dataclass(frozen=True)
class Gap:
    index: int       # third candle: the gap exists once this bar has closed
    lower: float
    upper: float


def clean_bars(bars: pd.DataFrame | None) -> pd.DataFrame:
    """Bars oldest first, one per time, without rows that lack a price or have a high under the low.
    A missing volume stays missing (the volume check then says "not known")."""
    if bars is None or len(bars) == 0:
        return pd.DataFrame(columns=["Date", *PRICE_COLUMNS, "Volume"])
    frame = bars.copy()
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    for column in PRICE_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["Volume"] = pd.to_numeric(frame["Volume"], errors="coerce") if "Volume" in frame.columns else np.nan
    frame = frame.dropna(subset=["Date", *PRICE_COLUMNS])
    frame = frame[(frame["High"] >= frame["Low"]) & (frame["Low"] > 0)]
    return frame.drop_duplicates("Date", keep="last").sort_values("Date").reset_index(drop=True)


def completed_bars(bars: pd.DataFrame, now: datetime, session_close: str) -> pd.DataFrame:
    """Without the latest bar while it may still be forming. A bar is finished when a later bar exists, or
    when the session of its day has closed. The length of a bar is never assumed (the last bar of a day is
    short, a half-day session has odd bars)."""
    if len(bars) == 0:
        return bars
    last = pd.Timestamp(bars["Date"].iloc[-1])
    hour, minute = (int(part) for part in session_close.split(":"))
    finished = now.date() > last.date() or (now.date() == last.date() and now.time() >= time(hour, minute))
    return bars if finished else bars.iloc[:-1].reset_index(drop=True)


def find_pivots(high: np.ndarray, low: np.ndarray, left: int, right: int) -> list[Pivot]:
    """Every swing high and low, in the order they become known."""
    pivots: list[Pivot] = []
    for i in range(left + right, len(high)):
        swing_high, swing_low = _pivot(high, low, i, left, right)
        if not np.isnan(swing_high):
            pivots.append(Pivot(i - right, i, float(swing_high), True))
        if not np.isnan(swing_low):
            pivots.append(Pivot(i - right, i, float(swing_low), False))
    return pivots


def find_gaps(high: np.ndarray, low: np.ndarray) -> list[Gap]:
    """Bullish three-candle gaps: the low of candle 3 is above the high of candle 1."""
    return [Gap(i, float(high[i - 2]), float(low[i])) for i in range(2, len(high)) if low[i] > high[i - 2]]


def volume_ratio(volume: np.ndarray, slots: np.ndarray, i: int, window: int, min_samples: int) -> float | None:
    """Volume of bar i against the average of the latest `window` earlier bars that start at the same time
    of day (the last bar of a session is short: comparing it with full bars would always look weak).
    None when the volume is missing or there are too few such bars."""
    if not np.isfinite(volume[i]) or volume[i] <= 0:
        return None
    same = np.flatnonzero((slots[:i] == slots[i]) & np.isfinite(volume[:i]) & (volume[:i] > 0))[-window:]
    if len(same) < min_samples:
        return None
    return float(volume[i] / volume[same].mean())


def wick_pct(open_: float, high: float, low: float, close: float) -> float | None:
    """Lower wick as % of the candle's range; None for a candle without a range."""
    spread = high - low
    return None if spread <= 0 else float((min(open_, close) - low) / spread * 100.0)


def jump_pct(close: np.ndarray) -> float:
    """Largest close-to-close move in %, to spot bars that were not corrected for a split or bonus."""
    if len(close) < 2:
        return 0.0
    return float(np.nanmax(np.abs(close[1:] / close[:-1] - 1.0)) * 100.0)
