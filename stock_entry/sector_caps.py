"""Market cap of the sector member stocks, for the Large / Mid / Small filter of the sector stocks graph.

Many members of the NSE sector indices are not in the scan universe, so data/fundamentals.json does not
have them. Their market cap comes from Yahoo (one light request a stock) and is kept in
data/sector_caps.json for a week.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from stock_entry.clock import now_ist

logger = logging.getLogger(__name__)
RUPEES_PER_CRORE = 1e7
FetchCap = Callable[[str], "float | None"]


def fetch_market_cap_cr(symbol: str) -> float | None:
    """Market cap in crore rupees from Yahoo; None when Yahoo has none."""
    import yfinance as yf  # imported here so the rest of the app (and the tests) work offline

    return _crore(yf.Ticker(symbol).fast_info["marketCap"])


def _crore(rupees: Any) -> float | None:
    try:
        value = float(rupees)
    except (TypeError, ValueError):
        return None
    return round(value / RUPEES_PER_CRORE) if math.isfinite(value) and value > 0 else None


def _positive(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0 else None


class MarketCapStore:
    """Market caps by symbol from a JSON file, asking `fetch_one` for those missing or older than
    `max_age_days`. A stock Yahoo gives nothing for is not saved, so it is asked for again next time."""

    def __init__(self, path: Path, fetch_one: FetchCap, max_age_days: int, workers: int,
                 now: Callable[[], datetime] = now_ist) -> None:
        self._path = path
        self._fetch_one = fetch_one
        self._max_age = timedelta(days=max_age_days)
        self._workers = workers
        self._now = now
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        if not self._path.exists():
            return {}
        try:
            with self._path.open(encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            logger.error("Market cap file %s could not be read: %s", self._path, exc)
            return {}
        return kept if isinstance(kept, dict) else {}

    def _save(self, kept: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self._path.with_suffix(".tmp")
        with temp_path.open("w", encoding="utf-8") as handle:
            json.dump(kept, handle, allow_nan=False)
        os.replace(temp_path, self._path)

    def _fresh_cap(self, entry: Any) -> float | None:
        try:
            fresh = self._now() - datetime.fromisoformat(entry["fetched_at"]) < self._max_age
        except (KeyError, TypeError, ValueError):
            return None
        return _positive(entry.get("market_cap_cr")) if fresh else None

    def _safe_fetch(self, symbol: str) -> float | None:
        try:
            return _positive(self._fetch_one(symbol))
        except Exception as exc:  # Yahoo fails in many ways; a missing cap only leaves the stock unclassified
            logger.warning("No market cap for %s: %s", symbol, exc)
            return None

    def get(self, symbols: list[str]) -> dict[str, float | None]:
        """Market cap in crore rupees for each symbol; None where it is not known."""
        with self._lock:
            kept = self._load()
            caps = {symbol: self._fresh_cap(kept.get(symbol)) for symbol in symbols}
            needed = [symbol for symbol, cap in caps.items() if cap is None]
            if not needed:
                return caps
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                fetched = {symbol: cap for symbol, cap in zip(needed, pool.map(self._safe_fetch, needed)) if cap is not None}
            if fetched:
                stamp = self._now().isoformat(timespec="seconds")
                try:
                    self._save({**kept, **{symbol: {"market_cap_cr": cap, "fetched_at": stamp} for symbol, cap in fetched.items()}})
                except OSError as exc:
                    logger.error("Market cap file %s could not be written: %s", self._path, exc)
            return {**caps, **fetched}
