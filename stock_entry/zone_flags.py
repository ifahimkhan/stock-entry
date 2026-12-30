"""Warning flags of the Near PV / SPV Zone lists: traits more common in losing trades.

- flag_market: the market is not down. The median stock's return over RETURN_DAYS sessions is above MARKET_PCT.
- flag_slow: a slow stock. Its average true range (ATR_DAYS sessions) is under SLOW_ATR_PCT of the price.
- flag_no_dip: little or no pullback. The stock's own return over RETURN_DAYS sessions is above DIP_PCT.
- flag_fresh: a fresh zone. Its candle is FRESH_SESSIONS sessions old or less. Daily zones only: a weekly zone
  takes weeks to confirm, so none is that young, and the younger weekly zones did not lose more often.

flag_count is how many are set (0 to 4 for a daily zone, 0 to 3 for a weekly one), None when one of them is not known. Every measure of a day uses the bars up
to that day only. The live list (apply_to_scan) and the replayed trades (add_trade_flags) go through
zone_flag_values, so both use the same rules; a trade has the flags of its signal day, a listed stock those of
its latest close, which can differ once it has been listed for some days. The limits were picked on the
daily trades saved up to December 2026.

Run `python -m stock_entry.zone_flags` to work the flags of the saved scan out again.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.signals import clean_bars
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
RETURN_DAYS = 5
ATR_DAYS = 14
MARKET_PCT = -1.8
SLOW_ATR_PCT = 3.1
DIP_PCT = -2.2
FRESH_SESSIONS = 7
MIN_MARKET_STOCKS = 30          # fewer stocks on a day than this: no market return for it
PERCENT = 100.0
LABELS = {"flag_market": "Market not down", "flag_slow": "Slow stock", "flag_no_dip": "No pullback", "flag_fresh": "Fresh zone"}
FLAG_COLUMNS = (*LABELS, "flag_count")
FRESH = "flag_fresh"            # the flag weekly zones do not have
ZONE_PREFIXES = ("zone", "spv_near", "pv_near")      # the daily zones a scan row carries
WEEKLY_ZONE_PREFIXES = tuple(f"wk_{prefix}" for prefix in ZONE_PREFIXES)      # ... and the weekly ones
Frames = dict[str, pd.DataFrame]


def stock_measures(bars: pd.DataFrame) -> pd.DataFrame:
    """Per day (index, oldest first): `at` its position, `ret5` and `atr_pct`, both in %.
    Filler candles are dropped first (clean_bars), as for the zones and the trades."""
    clean = clean_bars(bars.sort_values("Date")).dropna(subset=["Open", "High", "Low", "Close"])
    close, before = clean["Close"].astype(float), clean["Close"].astype(float).shift(1)
    spans = pd.concat([clean["High"] - clean["Low"], (clean["High"] - before).abs(), (clean["Low"] - before).abs()], axis=1)
    measures = pd.DataFrame({"at": range(len(clean)), "ret5": (close / close.shift(RETURN_DAYS) - 1) * PERCENT,
                             "atr_pct": spans.max(axis=1).rolling(ATR_DAYS).mean() / close * PERCENT})
    return measures.set_axis(pd.DatetimeIndex(pd.to_datetime(clean["Date"])).normalize())


def market_returns(measures: Frames, min_stocks: int | None = None) -> pd.Series:
    """Per day, the return of the median stock; only days with at least `min_stocks` stocks."""
    if not measures:
        return pd.Series(dtype=float)
    by_day = pd.concat([frame["ret5"] for frame in measures.values()]).dropna().groupby(level=0)
    least = MIN_MARKET_STOCKS if min_stocks is None else min_stocks
    return by_day.median()[by_day.size() >= least]


def zone_flag_values(market: float | None, atr_pct: float | None, ret5: float | None, age: int | None,
                     weekly: bool = False) -> dict[str, Any]:
    """The flags (None = not known) and flag_count. `weekly`: a weekly zone, without flag_fresh."""
    def test(value: float | None, rule: Any) -> bool | None:
        return None if value is None or pd.isna(value) else bool(rule(value))

    flags = {"flag_market": test(market, lambda value: value > MARKET_PCT), "flag_slow": test(atr_pct, lambda value: value < SLOW_ATR_PCT),
             "flag_no_dip": test(ret5, lambda value: value > DIP_PCT), FRESH: None if weekly else test(age, lambda value: value <= FRESH_SESSIONS)}
    counted = [value for key, value in flags.items() if not (weekly and key == FRESH)]
    return {**flags, "flag_count": None if None in counted else sum(counted)}


def _flags_on(day: pd.Timestamp, zone_at: Any, stock: pd.DataFrame | None, market: pd.Series,
              weekly: bool = False) -> dict[str, Any]:
    if stock is None or day not in stock.index:
        return dict.fromkeys(FLAG_COLUMNS)
    today, candle = stock.loc[day], pd.to_datetime(zone_at)
    age = None if pd.isna(candle) or candle.normalize() not in stock.index else today["at"] - stock.at[candle.normalize(), "at"]
    return zone_flag_values(market.get(day), today["atr_pct"], today["ret5"], age, weekly)


def add_trade_flags(trades: pd.DataFrame, frames: Frames, min_stocks: int | None = None, weekly: bool = False) -> pd.DataFrame:
    """A new frame whose trades carry the flags of their signal day. A trade the bars no longer cover keeps
    the flags it was saved with. `weekly`: the trades are those of the weekly zones."""
    measures = {ticker: stock_measures(bars) for ticker, bars in frames.items()}
    market = market_returns(measures, min_stocks)
    rows = []
    for row in trades.to_dict("records"):
        found = _flags_on(pd.Timestamp(row["signal_at"]).normalize(), row["zone_at"], measures.get(row["ticker"]), market, weekly)
        rows.append(found if found["flag_count"] is not None else {key: row.get(key) for key in FLAG_COLUMNS})
    values = pd.DataFrame(rows, columns=list(FLAG_COLUMNS), index=trades.index, dtype=object)
    return trades.assign(**{key: values[key] for key in FLAG_COLUMNS})


def _row_flags(row: dict[str, Any], stock: pd.DataFrame | None, market: pd.Series) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for prefix in (*ZONE_PREFIXES, *WEEKLY_ZONE_PREFIXES):
        date = row.get(f"{prefix}_date")
        found = dict.fromkeys(FLAG_COLUMNS) if not date or stock is None or stock.empty else _flags_on(
            stock.index[-1], date, stock, market, prefix in WEEKLY_ZONE_PREFIXES)
        known = found["flag_count"] is not None
        fields = {**fields, f"{prefix}_flag_count": found["flag_count"],
                  f"{prefix}_flags": ", ".join(label for key, label in LABELS.items() if found[key]) if known else None}
    return fields


def apply_to_scan(scan: dict[str, Any], frames: Frames, min_stocks: int | None = None) -> dict[str, Any]:
    """A new scan whose rows carry, per daily and weekly zone, <prefix>_flag_count and <prefix>_flags (their names)."""
    measures = {ticker: stock_measures(bars) for ticker, bars in frames.items()}
    market = market_returns(measures, min_stocks)
    return {**scan, "rows": [{**row, **_row_flags(row, measures.get(row["ticker"]), market)} for row in scan["rows"]]}


def run(settings: Settings) -> int:
    store = ScanStore(settings.scan_path)
    scan = store.load()
    if scan is None:
        logger.error("No saved scan at %s: run a scan first", settings.scan_path)
        return 1
    if not settings.daily_bars_path.is_file():
        logger.error("%s not found", settings.daily_bars_path)
        return 1
    updated = apply_to_scan(scan, read_store(settings.daily_bars_path))
    store.save(updated)
    logger.info("Zone warning flags: %d stocks", sum(1 for row in updated["rows"] if row["zone_flag_count"] is not None))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
