"""Latest news of one stock, for its Overview and News tab. Any stock can be asked for, near a zone or not.

Same sources and sorting as stock_entry/zone_news.py. The answer is kept in memory for a few minutes and adds
the stories zone_news saved for the stock; nothing is written to disk.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import requests

from stock_entry.clock import now_ist
from stock_entry.config import Settings
from stock_entry.store import ScanStore
from stock_entry.tickers import Ticker
from stock_entry.zone_news import (BING_URL, NSE_FEEDS, Fetch, Item, filing_items, merge, name_keys, needs_india, press_items,
                                   press_query, read_feed, read_news, short_name)

logger = logging.getLogger(__name__)
KEEP = timedelta(minutes=10)
KEEP_FAILED = timedelta(minutes=1)   # when a source did not answer: soon asked again, but not on every click
MAX_AT_ONCE = 4                      # stocks fetched at the same time, whoever asks
MAX_KEPT = 200


def no_feed(url: str, params: dict[str, str]) -> bytes:
    """The feed of the tests: never asks the network."""
    raise requests.ConnectionError("no news feed in tests")


class StockNews:
    def __init__(self, settings: Settings, fetch: Fetch) -> None:
        self._settings = settings
        self._fetch = fetch
        self._lock = threading.Lock()
        self._turns = tuple(threading.Lock() for _ in range(MAX_AT_ONCE))   # a stock always waits for the same one
        self._nse_lock = threading.Lock()
        self._nse: dict[str, tuple[datetime, bytes]] = {}             # the NSE feeds are the same for every stock
        self._kept: dict[str, tuple[datetime, dict[str, Any]]] = {}   # {ticker: (good until, answer)}, oldest first

    def get(self, ticker: Ticker) -> dict[str, Any]:
        """{fetched_at, failed, feeds, items}, newest story first. A source that fails is counted, never fatal."""
        answer = self._ready(ticker.symbol)
        if answer is not None:
            return answer
        with self._turns[hash(ticker.symbol) % MAX_AT_ONCE]:
            answer = self._ready(ticker.symbol)          # fetched by another visitor while this one waited
            if answer is not None:
                return answer
            now = now_ist()
            answer = self._load(ticker, now)
            until = now + (KEEP_FAILED if answer["failed"] else KEEP)
            with self._lock:
                others = [(symbol, kept) for symbol, kept in self._kept.items() if symbol != ticker.symbol]
                self._kept = dict([*others[-(MAX_KEPT - 1):], (ticker.symbol, (until, answer))])
            return answer

    def _ready(self, symbol: str) -> dict[str, Any] | None:
        with self._lock:
            until, answer = self._kept.get(symbol, (None, None))
        return answer if until is not None and now_ist() < until else None

    def _feed(self, url: str, params: dict[str, str]) -> bytes:
        if url not in NSE_FEEDS:
            return self._fetch(url, params)
        with self._nse_lock:
            until, feed = self._nse.get(url, (None, b""))
            if until is None or now_ist() >= until:
                feed = self._fetch(url, params)
                self._nse = {**self._nse, url: (now_ist() + KEEP, feed)}
            return feed

    def _load(self, ticker: Ticker, now: datetime) -> dict[str, Any]:
        symbol = ticker.symbol
        scan = ScanStore(self._settings.scan_path).load() or {"rows": []}
        rows = [row for row in scan["rows"] if row["ticker"] != symbol]
        name = ticker.name or next((row.get("name") for row in scan["rows"] if row["ticker"] == symbol), None) or ""
        key = name_keys([*rows, {"ticker": symbol, "name": name}])[symbol]
        filings: Callable[[bytes], list[Item]] = lambda feed: filing_items({symbol: key}, feed)
        short = short_name(name, symbol)
        press: Callable[[bytes], list[Item]] = lambda feed: press_items(symbol, key, feed, needs_india(name, key), short)
        jobs = [(BING_URL, press_query(key), press), *([(BING_URL, press_query(short, "share"), press)] if short else []),
                *((url, {}, filings) for url in NSE_FEEDS)]
        with ThreadPoolExecutor(len(jobs)) as pool:
            found = list(pool.map(lambda job: read_feed(self._feed, *job), jobs))
        fresh = [item for items in found if items for item in items]
        return {"fetched_at": now.isoformat(timespec="seconds"), "failed": sum(items is None for items in found), "feeds": len(jobs),
                "items": merge(self._saved(), fresh, [symbol], now)}

    def _saved(self) -> list[Item]:
        try:
            return read_news(self._settings.zone_news_path)["items"]
        except (OSError, ValueError) as exc:
            logger.error("Saved news could not be read: %s", exc)
            return []
