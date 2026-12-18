"""Daily context of a stock: trend from two EMAs, and support / resistance from confirmed daily swings.

Everything is read "as of" a day: only daily bars before that day are used, and a swing counts only once
the bars on its right side exist. Nothing here looks ahead.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from stock_entry.sweep.config import (BEARISH, BULLISH, REVERSING_DOWN, REVERSING_UP, SIDEWAYS, UNKNOWN,
                                      SweepConfig)
from stock_entry.sweep.events import Pivot, find_pivots


def trend_of(close: float, fast: float, slow: float, slow_before: float) -> str:
    """Bullish: close > fast EMA > slow EMA and the slow one rising. Bearish: the mirror. Reversing up: the
    close is above both EMAs while the fast is still under the slow (and the mirror). Else sideways."""
    if not all(np.isfinite(value) for value in (close, fast, slow, slow_before)):
        return UNKNOWN
    if close > fast > slow and slow > slow_before:
        return BULLISH
    if close < fast < slow and slow < slow_before:
        return BEARISH
    if fast < slow and close > slow:
        return REVERSING_UP
    if fast > slow and close < slow:
        return REVERSING_DOWN
    return SIDEWAYS


class DailyContext:
    """Built once from the daily bars of a stock; `at(day)` answers for any day without looking past it."""

    def __init__(self, daily: pd.DataFrame | None, config: SweepConfig) -> None:
        self._config = config
        frame = daily if daily is not None else pd.DataFrame(columns=["Date", "High", "Low", "Close"])
        frame = frame.dropna(subset=["Date", "High", "Low", "Close"]).drop_duplicates("Date", keep="last").sort_values("Date")
        self._days = pd.to_datetime(frame["Date"]).dt.normalize().to_numpy()
        self._close = frame["Close"].to_numpy(dtype=float)
        closes = pd.Series(self._close)
        # ewm(adjust=False) is causal: the value of day n depends on days up to n only
        self._fast = closes.ewm(span=config.ema_fast, adjust=False).mean().to_numpy()
        self._slow = closes.ewm(span=config.ema_slow, adjust=False).mean().to_numpy()
        self._pivots: list[Pivot] = find_pivots(frame["High"].to_numpy(dtype=float), frame["Low"].to_numpy(dtype=float),
                                                config.daily_swing_left, config.daily_swing_right)

    def _known(self, day: Any) -> int:
        """How many daily bars are before `day` (None: all of them)."""
        if day is None:
            return len(self._days)
        return int(np.searchsorted(self._days, np.datetime64(pd.Timestamp(day).normalize()), side="left"))

    def at(self, day: Any = None) -> dict[str, Any]:
        """Trend, EMAs, and the nearest confirmed swing low under / swing high over the last close before `day`."""
        known = self._known(day)
        config = self._config
        if known < config.ema_slow + config.ema_slope_bars:
            return {"trend": UNKNOWN, "ema_fast": None, "ema_slow": None, "support": None, "resistance": None, "close": None}
        last = known - 1
        close = float(self._close[last])
        return {"trend": trend_of(close, self._fast[last], self._slow[last], self._slow[last - config.ema_slope_bars]),
                "ema_fast": float(self._fast[last]), "ema_slow": float(self._slow[last]), "close": close,
                "support": self._nearest(known, close, high=False), "resistance": self._nearest(known, close, high=True)}

    def _nearest(self, known: int, price: float, high: bool) -> float | None:
        """Nearest confirmed swing high above (or swing low below) `price`, of the swings known by then."""
        levels = [pivot.price for pivot in self._pivots
                  if pivot.is_high == high and pivot.confirm < known and (pivot.price > price if high else pivot.price < price)]
        if not levels:
            return None
        return min(levels) if high else max(levels)

    def resistance_above(self, price: float, day: Any = None) -> float | None:
        return self._nearest(self._known(day), price, high=True)

    def last_close(self, day: Any) -> float | None:
        """The daily close of exactly `day`, when the daily bars have it."""
        at = self._known(day)
        if at < len(self._days) and self._days[at] == np.datetime64(pd.Timestamp(day).normalize()):
            return float(self._close[at])
        return None
