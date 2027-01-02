"""Nifty hourly chart with Volume Profile: how much volume traded at each price, and the price with the most (POC).

After "Nifty Hourly chart with Volume Profile" of wavesstrategy.com (31 Dec 2026). That chart is the Nifty
near-month FUTURE on 1-hour bars, not the index: the index itself is not traded, so its bars carry no volume of
their own (Yahoo sends zero). The bars here are TradingView's continuous future NIFTY1!.

- Volume of a bar is spread evenly over its high-low range, into price rows of ROW_POINTS (the article's are 20.69).
- POC (point of control) is the middle of the row with the most volume.
- The profile always covers exactly the bars that are drawn, so the POC depends on the range asked for. The
  article draws two profiles, one per leg; `split` (a date) does the same: the sessions before it, and from it on.

Check against the article: from 4 Nov 2026 the POC is 25,370 (its chart: 25,367.8). With the bars up to 17 Dec only
it is 25,790, the "near 25800" its text says was tested on 18 Dec.
"""
from __future__ import annotations

import threading
import time
from datetime import date
from typing import Any, Callable

import numpy as np
import pandas as pd

SYMBOL = "NIFTY1!.NS"
NAME = "Nifty futures (near month)"
RANGES = {"1M": 21, "2M": 40, "3M": 60, "6M": 125}   # trading sessions
DEFAULT_RANGE = "2M"
ROW_POINTS = 20.0
N_BARS = 1000   # about 140 sessions of 7 bars: the longest range and some more
WHOLE, BEFORE, AFTER = "whole", "before", "after"

FetchHourly = Callable[[str, int], "pd.DataFrame | None"]   # (symbol, number of bars) -> bars


class VolumeProfileError(Exception):
    """The chart cannot be built; the message is safe to show on the page."""


def no_hourly_bars(symbol: str, n_bars: int) -> None:
    """Stands in where there is no TradingView feed (tests)."""
    return None


def volume_rows(bars: pd.DataFrame, row_points: float = ROW_POINTS) -> list[dict[str, float]]:
    """[{low, high, volume}] from the lowest price to the highest, rows without volume included."""
    if row_points <= 0:
        raise ValueError(f"row_points must be above 0, not {row_points}")
    if bars.empty:
        return []
    lows, highs = bars["Low"].to_numpy(dtype=float), bars["High"].to_numpy(dtype=float)
    volumes = bars["Volume"].fillna(0).to_numpy(dtype=float)
    first = int(np.floor(lows.min() / row_points))
    count = int(np.floor(highs.max() / row_points)) - first + 1
    edges = (first + np.arange(count + 1)) * row_points
    totals = np.zeros(count)
    for low, high, volume in zip(lows, highs, volumes):
        overlap = np.clip(np.minimum(high, edges[1:]) - np.maximum(low, edges[:-1]), 0, None)
        if overlap.sum() > 0:
            totals = totals + volume * overlap / overlap.sum()
        else:   # one price only: all of it in that price's row
            totals = totals + volume * (np.arange(count) == int(np.floor(low / row_points)) - first)
    return [{"low": float(low), "high": float(high), "volume": round(float(volume), 2)}
            for low, high, volume in zip(edges[:-1], edges[1:], totals)]


def point_of_control(rows: list[dict[str, float]]) -> float | None:
    """Middle price of the row with the most volume (the lower one of a tie); None without volume."""
    top = max(rows, key=lambda row: row["volume"], default=None)
    return None if top is None or top["volume"] <= 0 else (top["low"] + top["high"]) / 2


def _profile(bars: pd.DataFrame, part: str) -> dict[str, Any]:
    rows = volume_rows(bars)
    poc = point_of_control(rows)
    if poc is None:
        raise VolumeProfileError("The Nifty futures prices came without volume, so there is no profile to draw.")
    days = bars["Date"].dt.strftime("%Y-%m-%d")
    return {"part": part, "from": days.iloc[0], "to": days.iloc[-1], "poc": poc, "rows": rows}


def _split_day(split: str, days: pd.Series) -> date:
    try:
        day = date.fromisoformat(split)
    except ValueError:
        raise ValueError("split must be a date such as 2026-11-04") from None
    if not days.iloc[0] < day <= days.iloc[-1]:
        raise ValueError(f"split must be after {days.iloc[0]} and not after {days.iloc[-1]}")
    return day


def _bar_records(bars: pd.DataFrame) -> list[dict[str, Any]]:
    return [{"Date": row.Date.strftime("%Y-%m-%d %H:%M"), "Open": float(row.Open), "High": float(row.High),
             "Low": float(row.Low), "Close": float(row.Close), "Volume": float(row.Volume),
             "pct_change": None if pd.isna(row.pct_change) else round(float(row.pct_change), 2)}
            for row in bars.itertuples(index=False)]


def build_profile(hourly: pd.DataFrame, range_name: str = DEFAULT_RANGE, split: str | None = None) -> dict[str, Any]:
    """Bars of the latest `range_name` sessions and their profile, or two profiles when `split` is given.
    Raises ValueError for an unknown range or an unusable split, VolumeProfileError when the bars will not do."""
    if range_name not in RANGES:
        raise ValueError(f"range must be one of: {', '.join(RANGES)}")
    bars = hourly.dropna(subset=["Open", "High", "Low", "Close"]).sort_values("Date").reset_index(drop=True)
    if bars.empty:
        raise VolumeProfileError("No Nifty futures prices came back from TradingView.")
    bars = bars.assign(pct_change=bars["Close"].pct_change() * 100, Volume=bars["Volume"].fillna(0))
    sessions = sorted(bars["Date"].dt.date.unique())[-RANGES[range_name]:]
    shown = bars[bars["Date"].dt.date >= sessions[0]].reset_index(drop=True)
    days = shown["Date"].dt.date
    if split:
        day = _split_day(split, days)
        profiles = [_profile(shown[days < day], BEFORE), _profile(shown[days >= day], AFTER)]
    else:
        profiles = [_profile(shown, WHOLE)]
    return {"name": NAME, "range": range_name, "ranges": list(RANGES), "split": split or None, "row_points": ROW_POINTS,
            "as_of": shown["Date"].iloc[-1].strftime("%Y-%m-%d %H:%M"), "bars": _bar_records(shown), "profiles": profiles}


class VolumeProfileService:
    """Keeps the hourly bars for `cache_seconds`: every range and split is worked out from the same bars.
    One download at a time; a failed one is not kept, so the next call tries again."""

    def __init__(self, fetch: FetchHourly, cache_seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._fetch, self._cache_seconds, self._clock = fetch, cache_seconds, clock
        self._lock = threading.Lock()
        self._kept: tuple[float, pd.DataFrame] | None = None

    def _bars(self) -> pd.DataFrame:
        with self._lock:
            if self._kept is not None and self._clock() - self._kept[0] < self._cache_seconds:
                return self._kept[1]
            bars = self._fetch(SYMBOL, N_BARS)
            if bars is None or bars.empty:
                raise VolumeProfileError("No Nifty futures prices came back from TradingView. "
                                         "Check the TradingView login and try again in a minute.")
            self._kept = (self._clock(), bars)
            return bars

    def get(self, range_name: str = DEFAULT_RANGE, split: str | None = None) -> dict[str, Any]:
        """See build_profile for what it returns and raises."""
        if range_name not in RANGES:   # refused before anything is downloaded
            raise ValueError(f"range must be one of: {', '.join(RANGES)}")
        return build_profile(self._bars(), range_name, split)
