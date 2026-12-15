"""Sector breadth: how many member stocks of each NSE sector index trade above their moving average.

    breadth = 100 * (members with close > SMA(N)) / (members with enough history for SMA(N))

An index is weighted by market value, so one heavy stock can lift it while most members fall. Breadth
counts the members instead: a rising index with a low breadth rests on few stocks.

The members come from data/sector_members.csv (columns index, sector, symbol), written from the lists the
NSE publishes:

    python -m stock_entry.sector_breadth        # download the lists again (the NSE changes them twice a year)
"""
from __future__ import annotations

import argparse
import io
import logging
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from stock_entry.rrg import SECTOR_INDICES

logger = logging.getLogger(__name__)

AVERAGE_DAYS: tuple[int, ...] = (50, 200)   # simple moving averages of the close
DEGRADED_CACHE_SECONDS = 60                 # an answer with members missing is asked for again soon
MEMBER_COLUMNS = ["index", "sector", "symbol"]
SUFFIX = ".NS"
Fetch = Callable[[list[str]], dict[str, pd.DataFrame]]

NSE_LIST_URL = "https://nsearchives.nseindia.com/content/indices/{name}.csv"
# The NSE's member list of each index of the rotation graph (stock_entry.rrg.SECTOR_INDICES), by Yahoo symbol.
NSE_LISTS: dict[str, str] = {
    "^CNXIT": "ind_niftyitlist", "^CNXAUTO": "ind_niftyautolist", "^CNXFMCG": "ind_niftyfmcglist",
    "^CNXPHARMA": "ind_niftypharmalist", "^CNXMETAL": "ind_niftymetallist", "^CNXREALTY": "ind_niftyrealtylist",
    "^CNXENERGY": "ind_niftyenergylist", "^CNXINFRA": "ind_niftyinfralist", "^CNXPSE": "ind_niftypselist",
}
DOWNLOAD_TIMEOUT_SECONDS = 30
BROWSER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36"


class BreadthError(RuntimeError):
    """Raised when the member lists or their prices are not enough to work out the breadth."""


def read_members(path: Path) -> dict[str, tuple[str, ...]]:
    """Yahoo symbols of the members of each index, by the index's Yahoo symbol."""
    try:
        frame = pd.read_csv(path, dtype=str).fillna("")
    except (OSError, ValueError) as exc:
        raise BreadthError(f"No sector member lists ({path.name}). Run: python -m stock_entry.sector_breadth") from exc
    if not set(MEMBER_COLUMNS) <= set(frame.columns):
        raise BreadthError(f"{path.name} needs the columns {', '.join(MEMBER_COLUMNS)}.")
    members: dict[str, tuple[str, ...]] = {}
    for index, rows in frame.groupby("index", sort=False):
        symbols = tuple(dict.fromkeys(symbol.strip() for symbol in rows["symbol"] if symbol.strip()))
        if symbols:
            members[str(index)] = symbols
    return members


def _closes(frame: pd.DataFrame) -> pd.Series:
    """Daily closes that are positive finite numbers, oldest first, one per day."""
    closes = frame.set_index(pd.to_datetime(frame["Date"]).dt.normalize())["Close"].astype(float)
    closes = closes[np.isfinite(closes) & (closes > 0)]
    return closes[~closes.index.duplicated(keep="last")].sort_index()


def _above(closes: pd.Series, days: int) -> bool | None:
    """Whether the last close is above its `days` average; None without `days` closes."""
    if len(closes) < days:
        return None
    return bool(closes.iloc[-1] > closes.iloc[-days:].mean())


def _count(states: list[bool | None]) -> dict[str, Any]:
    known = [state for state in states if state is not None]
    above = sum(known)
    return {"above": above, "counted": len(known), "pct": round(100 * above / len(known), 1) if known else None}


def build_breadth(members: dict[str, tuple[str, ...]], frames: dict[str, pd.DataFrame],
                  average_days: tuple[int, ...] = AVERAGE_DAYS) -> dict[str, Any]:
    """Breadth of each index of the rotation graph that has a member list.

    A member counts for an average when it has that many closes; `counted` can so be lower than `members`
    (a new listing, or a stock Yahoo sent nothing for). `missing` names the sectors with no member priced.
    """
    closes = {symbol: _closes(frame) for symbol, frame in frames.items()}
    closes = {symbol: series for symbol, series in closes.items() if not series.empty}
    sectors: list[dict[str, Any]] = []
    missing: list[str] = []
    for index in SECTOR_INDICES:
        symbols = members.get(index.symbol)
        if not symbols:
            continue
        priced = [closes[symbol] for symbol in symbols if symbol in closes]
        if not priced:
            missing.append(index.name)
            continue
        sectors.append({
            "symbol": index.symbol, "name": index.name, "members": len(symbols), "priced": len(priced),
            "averages": {str(days): _count([_above(series, days) for series in priced]) for days in average_days},
        })
    if not sectors:
        raise BreadthError("No prices came back for the member stocks of any sector index.")
    as_of = max(series.index[-1] for series in closes.values()).strftime("%Y-%m-%d")
    return {"as_of": as_of, "average_days": list(average_days), "sectors": sectors, "missing": missing}


class SectorBreadthService:
    """Downloads the members' daily closes and keeps the answer for `cache_seconds`. An answer with a sector
    missing, or with members Yahoo sent nothing for, is kept for a minute only. One download at a time."""

    def __init__(self, fetch: Fetch, members_path: Path, cache_seconds: int,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._fetch = fetch
        self._members_path = members_path
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._cached: tuple[float, dict[str, Any], bool] | None = None

    def get(self) -> dict[str, Any]:
        """Raises BreadthError without member lists or prices, and MarketDataError when Yahoo cannot be reached.
        A failure is not kept: the next call tries again."""
        with self._lock:
            if self._cached is not None:
                kept_at, kept, complete = self._cached
                keep_for = self._cache_seconds if complete else min(self._cache_seconds, DEGRADED_CACHE_SECONDS)
                if self._clock() - kept_at < keep_for:
                    return kept
            members = read_members(self._members_path)
            symbols = list(dict.fromkeys(symbol for group in members.values() for symbol in group))
            result = build_breadth(members, self._fetch(symbols))
            complete = not result["missing"] and all(sector["priced"] == sector["members"] for sector in result["sectors"])
            self._cached = (self._clock(), result, complete)
            return result


# ---------- member lists from the NSE ----------

def _download_list(name: str) -> str:
    request = urllib.request.Request(NSE_LIST_URL.format(name=name), headers={"User-Agent": BROWSER_AGENT, "Accept": "text/csv,*/*"})
    with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as reply:   # noqa: S310 (fixed https address)
        return reply.read().decode("utf-8-sig")


def parse_nse_list(text: str) -> list[str]:
    """Yahoo symbols of one NSE member list (a CSV with a Symbol column)."""
    frame = pd.read_csv(io.StringIO(text), dtype=str)
    frame.columns = [str(column).strip() for column in frame.columns]
    if "Symbol" not in frame.columns:
        raise BreadthError("The NSE list has no Symbol column.")
    return [f"{symbol.strip()}{SUFFIX}" for symbol in frame["Symbol"].dropna() if symbol.strip()]


def fetch_members(download: Callable[[str], str] = _download_list) -> pd.DataFrame:
    """The member lists of every index of the rotation graph, as the rows of sector_members.csv."""
    rows: list[dict[str, str]] = []
    for index in SECTOR_INDICES:
        if index.symbol not in NSE_LISTS:
            raise BreadthError(f"No NSE member list is known for {index.name} ({index.symbol}).")
        symbols = parse_nse_list(download(NSE_LISTS[index.symbol]))
        if not symbols:
            raise BreadthError(f"The NSE list of {index.name} came back empty.")
        rows.extend({"index": index.symbol, "sector": index.name, "symbol": symbol} for symbol in symbols)
    return pd.DataFrame(rows, columns=MEMBER_COLUMNS)


def main() -> int:
    from stock_entry.config import load_settings

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Download the member lists of the NSE sector indices")
    parser.add_argument("--out", type=Path, default=load_settings().sector_members_path)
    args = parser.parse_args()
    try:
        frame = fetch_members()
    except (OSError, ValueError, BreadthError) as exc:
        logger.error("Member lists not updated, %s is kept: %s", args.out.name, exc)
        return 1
    frame.to_csv(args.out, index=False, lineterminator="\n")
    counts = frame.groupby("sector", sort=False)["symbol"].count()
    logger.info("Saved %d members of %d indices to %s: %s", len(frame), len(counts), args.out.name,
                ", ".join(f"{name} {count}" for name, count in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
