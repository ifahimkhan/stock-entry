"""Relative Rotation Graph (RRG): NSE sector indices against the Nifty 50.

Each sector gets two numbers per bar (a week, or a day when asked for), both centred on 100:

- RS-Ratio: how strong the sector is against the benchmark, compared with its own recent average.
- RS-Momentum: whether that strength is growing or fading.

Plotted against each other they put a sector in one of four quadrants, which sectors tend to pass through
clockwise: Leading -> Weakening -> Lagging -> Improving -> Leading.

The exact JdK RS-Ratio and RS-Momentum formulas are not published. This module uses the usual open
approximation, so the picture matches a licensed RRG chart in shape but not to the decimal:

    RS          = sector close / benchmark close, smoothed with a short EMA
    RS-Ratio    = 100 * RS / its moving average over `window` bars
    RS-Momentum = 100 * RS-Ratio / its moving average over `window` bars

The same look-back, smoothing and trail length are used for both time units: weekly counts them in weeks,
daily in trading days.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd

WINDOW_WEEKS = 14     # the usual RRG look-back
SMOOTH_WEEKS = 3      # short EMA on the raw relative strength, so one odd week does not jerk the trail
TRAIL_WEEKS = 26      # points returned per sector: the page shows a short tail and can step back through these
CENTRE = 100.0
WEEK_END = "W-FRI"
WEEKLY = "weekly"
DAILY = "daily"
TIMEFRAMES: tuple[str, ...] = (WEEKLY, DAILY)   # the time units the page offers, the default first
MAX_CARRIED_WEEKS = 1   # a sector with no bar in a week (or day) keeps its last close for this many bars
DEGRADED_CACHE_SECONDS = 60   # an answer with sectors missing is asked for again soon
Fetch = Callable[[list[str]], dict[str, pd.DataFrame]]


class RrgError(RuntimeError):
    """Raised when the prices that came back are not enough to draw the graph."""


@dataclass(frozen=True)
class Index:
    symbol: str   # Yahoo Finance symbol
    name: str


BENCHMARK = Index("^NSEI", "Nifty 50")
# Nifty Media is left out: Yahoo Finance has no price history for it.
# Bank, PSU Bank and Financial Services are left out on purpose: they are not wanted in the graph.
SECTOR_INDICES: tuple[Index, ...] = (
    Index("^CNXIT", "IT"),
    Index("^CNXAUTO", "Auto"),
    Index("^CNXFMCG", "FMCG"),
    Index("^CNXPHARMA", "Pharma"),
    Index("^CNXMETAL", "Metal"),
    Index("^CNXREALTY", "Realty"),
    Index("^CNXENERGY", "Energy"),
    Index("^CNXINFRA", "Infrastructure"),
    Index("^CNXPSE", "PSE"),
)


def quadrant(ratio: float, momentum: float) -> str:
    """Where a point sits. A value exactly on a line counts as the stronger side."""
    if ratio >= CENTRE:
        return "Leading" if momentum >= CENTRE else "Weakening"
    return "Improving" if momentum >= CENTRE else "Lagging"


def relative_rotation(sector: pd.Series, benchmark: pd.Series, window: int = WINDOW_WEEKS,
                      smooth: int = SMOOTH_WEEKS) -> pd.DataFrame:
    """RS-Ratio and RS-Momentum per bar (columns `ratio`, `momentum`), NaN until there is enough history.

    `sector` and `benchmark` are closes on the same index.
    """
    raw = sector / benchmark
    # ewm carries its last value over a gap; a week without a price must stay empty, not look measured
    strength = raw.ewm(span=smooth, adjust=False).mean().where(raw.notna())
    ratio = CENTRE * strength / strength.rolling(window).mean()
    momentum = CENTRE * ratio / ratio.rolling(window).mean()
    return pd.DataFrame({"ratio": ratio, "momentum": momentum})


def _weekly_closes(frame: pd.DataFrame) -> pd.Series:
    """Last close of each week, indexed by the Friday that ends the week (also when the Friday did not trade).
    Closes that are not positive finite numbers are dropped: they would turn the ratios into inf / NaN."""
    closes = frame.set_index(pd.to_datetime(frame["Date"]))["Close"].astype(float)
    closes = closes[np.isfinite(closes) & (closes > 0)]
    return closes.resample(WEEK_END).last().dropna()


def _last_traded_days(frame: pd.DataFrame) -> pd.Series:
    """The last day with a bar in each week, indexed like _weekly_closes: the date shown for the week."""
    days = pd.to_datetime(frame["Date"]).dropna()
    return pd.Series(days.values, index=pd.DatetimeIndex(days.values)).resample(WEEK_END).last().dropna()


def _daily_closes(frame: pd.DataFrame) -> pd.Series:
    """Close of each trading day, indexed by the day. Closes that are not positive finite numbers are dropped."""
    closes = frame.set_index(pd.to_datetime(frame["Date"]).dt.normalize())["Close"].astype(float)
    closes = closes[np.isfinite(closes) & (closes > 0)]
    return closes[~closes.index.duplicated(keep="last")].sort_index()


def _closes(frame: pd.DataFrame, timeframe: str) -> pd.Series:
    return _daily_closes(frame) if timeframe == DAILY else _weekly_closes(frame)


def _shown_days(frame: pd.DataFrame, timeframe: str) -> pd.Series:
    """The date shown for each bar: the day itself, or the last traded day of the week."""
    if timeframe == DAILY:
        days = _daily_closes(frame).index
        return pd.Series(days, index=days)
    return _last_traded_days(frame)


def _points(rotation: pd.DataFrame, shown: pd.Series) -> list[dict[str, Any]]:
    return [{"date": shown[week].strftime("%Y-%m-%d"), "ratio": round(float(row.ratio), 2),
             "momentum": round(float(row.momentum), 2)} for week, row in rotation.iterrows()]


def build_rrg(frames: dict[str, pd.DataFrame], trail: int = TRAIL_WEEKS, window: int = WINDOW_WEEKS,
              timeframe: str = WEEKLY) -> dict[str, Any]:
    """The graph's data from daily (or weekly) bars per symbol, as download_history returns them.

    `timeframe` is the time unit of one point: "weekly" (the last close of each week) or "daily" (every
    trading day, which needs daily bars). `trail` and `window` count that unit.

    The benchmark's weeks (days) are those of the graph: every sector is lined up on them, so one index that
    Yahoo serves a day late does not shift or drop the others. A sector without a bar in a week (day) carries
    its last close over for that one bar. A sector that came back without bars, or without enough of them for
    a full trail, is named in `missing`.
    """
    if timeframe not in TIMEFRAMES:
        raise ValueError(f"timeframe must be one of {', '.join(TIMEFRAMES)}, not {timeframe!r}")
    if BENCHMARK.symbol not in frames:
        raise RrgError(f"No prices came back for the {BENCHMARK.name}, the benchmark of the graph.")
    benchmark = _closes(frames[BENCHMARK.symbol], timeframe)
    weeks = benchmark.index[-trail:]
    if len(weeks) < trail:
        raise RrgError(f"Not enough price history came back for the {BENCHMARK.name}.")
    shown = _shown_days(frames[BENCHMARK.symbol], timeframe)
    sectors: list[dict[str, Any]] = []
    missing: list[str] = []
    for index in SECTOR_INDICES:
        if index.symbol not in frames:
            missing.append(index.name)
            continue
        closes = _closes(frames[index.symbol], timeframe).reindex(benchmark.index).ffill(limit=MAX_CARRIED_WEEKS)
        rotation = relative_rotation(closes, benchmark, window).reindex(weeks)
        if rotation.isna().any().any():
            missing.append(index.name)
            continue
        points = _points(rotation, shown)
        sectors.append({"symbol": index.symbol, "name": index.name, "points": points,
                        "quadrant": quadrant(points[-1]["ratio"], points[-1]["momentum"])})
    if not sectors:
        raise RrgError("Not enough price history came back for any sector index.")
    dates = [shown[week].strftime("%Y-%m-%d") for week in weeks]
    return {"benchmark": BENCHMARK.name, "timeframe": timeframe, "window": window, "as_of": dates[-1],
            "dates": dates, "sectors": sectors, "missing": missing}


class RrgService:
    """Downloads the index prices and keeps the answer for `cache_seconds`: index prices change once a day,
    and every open dashboard asks for the same graph. Each time unit has its own kept answer. An answer with
    sectors missing (Yahoo sent only part) is kept for a minute only. One download at a time: callers that
    arrive during it wait for its answer."""

    def __init__(self, fetch: Fetch, cache_seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._fetch = fetch
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._cached: dict[str, tuple[float, dict[str, Any]]] = {}

    def get(self, timeframe: str = WEEKLY) -> dict[str, Any]:
        """Raises MarketDataError when Yahoo cannot be reached, RrgError when too little came back and
        ValueError for an unknown `timeframe`. A failure is not kept: the next call tries again."""
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"timeframe must be one of {', '.join(TIMEFRAMES)}, not {timeframe!r}")
        with self._lock:
            if timeframe in self._cached:
                kept_at, kept = self._cached[timeframe]
                keep_for = min(self._cache_seconds, DEGRADED_CACHE_SECONDS) if kept["missing"] else self._cache_seconds
                if self._clock() - kept_at < keep_for:
                    return kept
            symbols = [BENCHMARK.symbol, *(index.symbol for index in SECTOR_INDICES)]
            result = build_rrg(self._fetch(symbols), timeframe=timeframe)
            self._cached = {**self._cached, timeframe: (self._clock(), result)}
            return result
