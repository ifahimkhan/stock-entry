"""Rotation graph of the member stocks of one NSE sector index.

The sector graph (stock_entry.rrg) shows where each sector index stands against the Nifty 50. This is the
same graph one level down: every member stock of one index, against the Nifty 50 (who leads the market) or
against the sector index itself (who leads the sector). Members come from data/sector_members.csv
(stock_entry.sector_breadth).
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping

import pandas as pd

from stock_entry.rrg import BENCHMARK, FORMULAS, RATIO, SECTOR_INDICES, TIMEFRAMES, WEEKLY, Index, build_rotation
from stock_entry.sector_breadth import SUFFIX, BreadthError, read_members
from stock_entry.strategy import cap_category

logger = logging.getLogger(__name__)

NIFTY = "nifty"       # every stock against the Nifty 50, like the sector graph
SECTOR = "sector"     # every stock against its own sector index
AGAINST: tuple[str, ...] = (SECTOR, NIFTY)   # the default first: every sector of the graph has its own index
Caps = Callable[[list[str]], Mapping[str, "float | None"]]
DEGRADED_CACHE_SECONDS = 60   # prices with stocks missing are asked for again soon
Fetch = Callable[[list[str]], dict[str, pd.DataFrame]]


def sector_index(symbol: str) -> Index:
    """The index of the sector graph with this Yahoo symbol. Raises ValueError for any other symbol."""
    for index in SECTOR_INDICES:
        if index.symbol == symbol:
            return index
    raise ValueError(f"sector must be one of {', '.join(index.symbol for index in SECTOR_INDICES)}, not {symbol!r}")


def stock_label(symbol: str) -> str:
    """The name drawn next to a stock's point: its NSE symbol, short enough for a crowded graph."""
    return symbol[: -len(SUFFIX)] if symbol.endswith(SUFFIX) else symbol


def build_sector_stocks(sector: Index, members: tuple[str, ...], frames: dict[str, pd.DataFrame],
                        timeframe: str = WEEKLY, formula: str = RATIO, against: str = SECTOR,
                        caps: Mapping[str, float | None] | None = None) -> dict[str, Any]:
    """The member stocks of `sector` against the sector index or the Nifty 50. `caps` gives the market cap
    (crore rupees) by symbol: each stock gets "market_cap_cr" and "cap" ("Large", "Mid", "Small", or ""
    when not known). Raises RrgError when the benchmark or every stock lacks prices."""
    if against not in AGAINST:
        raise ValueError(f"against must be one of {', '.join(AGAINST)}, not {against!r}")
    benchmark = BENCHMARK if against == NIFTY else Index(sector.symbol, f"Nifty {sector.name} index")
    items = [Index(symbol, stock_label(symbol)) for symbol in members]
    result = build_rotation(frames, benchmark, items, timeframe=timeframe, formula=formula, what=f"{sector.name} stock")
    caps = caps or {}
    stocks = [{**stock, "market_cap_cr": caps.get(stock["symbol"]), "cap": cap_category(caps.get(stock["symbol"]))}
              for stock in result["sectors"]]
    return {**result, "sectors": stocks, "sector": {"symbol": sector.symbol, "name": sector.name}, "against": against}


class SectorStocksService:
    """Downloads the prices of one sector's stocks (with the Nifty 50 and the sector index) and keeps them
    for `cache_seconds`, per sector. One download serves every time unit, formula and benchmark of that
    sector. Prices with stocks missing are kept for a minute only. One download at a time."""

    def __init__(self, fetch: Fetch, members_path: Path, cache_seconds: int,
                 clock: Callable[[], float] = time.monotonic, caps: Caps | None = None) -> None:
        self._caps = caps
        self._fetch = fetch
        self._members_path = members_path
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._frames: dict[str, tuple[float, tuple[str, ...], dict[str, pd.DataFrame], Mapping[str, float | None]]] = {}
        self._built: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def _market_caps(self, members: tuple[str, ...]) -> Mapping[str, float | None]:
        """Without market caps the graph still shows: only the cap filter has nothing to go by."""
        if self._caps is None:
            return {}
        try:
            return self._caps(list(members))
        except Exception as exc:
            logger.error("Market caps of the sector stocks could not be loaded: %s", exc)
            return {}

    def get(self, sector_symbol: str, timeframe: str = WEEKLY, formula: str = RATIO, against: str = SECTOR) -> dict[str, Any]:
        """Raises ValueError for an unknown sector, time unit, formula or benchmark, BreadthError without a
        member list, MarketDataError when Yahoo cannot be reached and RrgError when too little came back."""
        sector = sector_index(sector_symbol)
        for value, allowed, name in ((timeframe, TIMEFRAMES, "timeframe"), (formula, FORMULAS, "formula"), (against, AGAINST, "against")):
            if value not in allowed:
                raise ValueError(f"{name} must be one of {', '.join(allowed)}, not {value!r}")
        key = (sector.symbol, timeframe, formula, against)
        with self._lock:
            kept_frames = self._frames.get(sector.symbol)
            if kept_frames is not None:
                kept_at, members, frames, caps = kept_frames
                age = self._clock() - kept_at
                if age < self._cache_seconds:
                    kept = self._built.get(key)
                    if kept is None:
                        kept = build_sector_stocks(sector, members, frames, timeframe, formula, against, caps)
                        self._built = {**self._built, key: kept}
                    if not kept["missing"] or age < DEGRADED_CACHE_SECONDS:
                        return kept
            members = read_members(self._members_path).get(sector.symbol)
            if not members:
                raise BreadthError(f"No member list for {sector.name}. Run: python -m stock_entry.sector_breadth")
            frames = self._fetch(list(dict.fromkeys([BENCHMARK.symbol, sector.symbol, *members])))
            caps = self._market_caps(members)
            result = build_sector_stocks(sector, members, frames, timeframe, formula, against, caps)
            self._frames = {**self._frames, sector.symbol: (self._clock(), members, frames, caps)}
            self._built = {**{k: v for k, v in self._built.items() if k[0] != sector.symbol}, key: result}
            return result
