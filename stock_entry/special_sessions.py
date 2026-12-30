"""Weekend trading sessions (Diwali Muhurat) that TradingView has as a daily candle and Yahoo does not.

The future line counts candles, so one missing candle puts it a day off. data/special_sessions.csv keeps the
prices of these sessions, taken from the 2-hour TradingView bars; only stock_entry/future_line.py uses them,
the other lists stay on the Yahoo bars.

    python -m stock_entry.special_sessions

adds the weekend sessions found in TBC_all_stocks_bars.csv to the file. Run it once after each Muhurat session
(that file keeps about 125 sessions).
"""
from __future__ import annotations

import logging
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

from stock_entry.config import Settings
from stock_entry.two_hour_csv import read_bars

logger = logging.getLogger(__name__)
PRICES = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
COLUMNS = ("Ticker", "Date", *PRICES)
SATURDAY = 5
MIN_STOCKS_SHARE = 0.5   # a weekend day is a market session when at least this share of the stocks traded on it
MAX_JUMP = 0.2           # further than this from the close before: not adjusted for a later split / bonus, left out


def weekend_sessions(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One daily bar per stock and weekend session, from {symbol: 2-hour bars}."""
    found = []
    for symbol, frame in frames.items():
        weekend = frame[frame["Date"].dt.day_of_week >= SATURDAY]
        if len(weekend):
            daily = weekend.groupby(weekend["Date"].dt.strftime("%Y-%m-%d")).agg(PRICES)
            found.append(daily.rename_axis("Date").reset_index().assign(Ticker=symbol))
    if not found:
        return pd.DataFrame(columns=list(COLUMNS))
    days = pd.concat(found, ignore_index=True)[list(COLUMNS)]
    return days[days.groupby("Date")["Ticker"].transform("nunique") >= MIN_STOCKS_SHARE * len(frames)]


@lru_cache(maxsize=4)
def _read(path: Path, stamp: float) -> dict[str, pd.DataFrame]:   # `stamp`: read again when the file changes
    rows = pd.read_csv(path, parse_dates=["Date"])
    missing = set(COLUMNS) - set(rows.columns)
    if missing:
        raise ValueError(f"{path.name} is missing columns: {', '.join(sorted(missing))}")
    return {str(ticker): group.drop(columns="Ticker") for ticker, group in rows.groupby("Ticker")}


def with_special_sessions(symbol: str, bars: pd.DataFrame, path: Path | None = None) -> pd.DataFrame:
    """`bars` (daily, oldest first) plus the special sessions of `symbol` inside their period that they lack.
    The added bars carry only Date and prices. `bars` itself comes back when there is nothing to add."""
    path = path or Settings().special_sessions_path
    if not path.is_file() or not {"Date", "Close"} <= set(bars.columns) or bars.empty:
        return bars
    try:
        extra = _read(path, path.stat().st_mtime).get(symbol)
    except (OSError, ValueError) as exc:
        logger.error("Could not read %s: %s", path.name, exc)
        return bars
    if extra is None:
        return bars
    dates = pd.to_datetime(bars["Date"])
    keep = []
    for index, session in extra.iterrows():
        before = bars.loc[(dates < session["Date"]).to_numpy(), "Close"].dropna()
        if session["Date"] >= dates.max() or before.empty or (dates == session["Date"]).any():
            continue
        if abs(session["Close"] / before.iloc[-1] - 1) <= MAX_JUMP:
            keep.append(index)
    if not keep:
        return bars
    added = extra.loc[keep, [column for column in extra.columns if column in bars.columns]]
    return pd.concat([bars.assign(Date=dates), added], ignore_index=True).sort_values("Date").reset_index(drop=True)


def run(settings: Settings) -> int:
    if not settings.two_hour_csv_path.is_file():
        logger.error("%s not found", settings.two_hour_csv_path)
        return 1
    path = settings.special_sessions_path
    found = weekend_sessions(read_bars(settings.two_hour_csv_path))
    old = pd.read_csv(path) if path.is_file() else pd.DataFrame(columns=list(COLUMNS))
    merged = pd.concat([part for part in (old, found) if len(part)] or [found], ignore_index=True)
    merged = merged.drop_duplicates(["Ticker", "Date"], keep="last").sort_values(["Date", "Ticker"])
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(path, index=False)
    logger.info("Special sessions: %s", merged.groupby("Date")["Ticker"].nunique().to_dict())
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
