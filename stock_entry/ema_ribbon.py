"""EMA Ribbon Crossover: the day the 10, 20 and 50 day EMAs of the close fall into rising order.

  Aligned     = EMA 10 > EMA 20 and EMA 20 > EMA 50 (white over green over yellow on the chart).
  Signal day  = aligned on that bar and not aligned on the bar before it.
  New         = still aligned on the latest bar, and the signal day is one of the latest NEW_SESSIONS
                sessions (the signal day counts as session 1).

A stock needs more than MIN_BARS daily bars; its first MIN_BARS bars are warm-up and give no signal. The
200 EMA is not part of this three-line signal ("Above 200 EMA" is information).

Four-line signal (the `er4_` fields, rule FOUR): the same, with the 50 EMA above the 200 EMA as well (white
over green over yellow over red). `er_full` says whether all four are in that order on the latest bar. The
stored bars are few for a 200 EMA: at bar MIN_BARS it still leans on the first stored close. An EMA uses only the bars up to its
own day, so a later bar never changes an earlier signal.

Listed are non-financial stocks (the scan's own rule: `exclude_banks` / `exclude_financials` in config.py,
`is_bank` / `is_financial` in tickers.py) with a price-to-book above MIN_PB, whose latest bar is on the
scan's `data_date`. The win rate of the signal is in stock_entry/ema_ribbon_backtest.py.

Run `python -m stock_entry.ema_ribbon` to work the fields out again for the saved scan (no downloads).
A list to research, not a buy signal. Not investment advice.
"""
from __future__ import annotations

import logging
import math
import sys
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.signals import clean_bars
from stock_entry.store import ScanStore
from stock_entry.tickers import is_bank, is_financial

logger = logging.getLogger(__name__)
FAST, MID, SLOW, TREND = 10, 20, 50, 200   # the EMAs of the close: white, green, yellow, red
SPANS = (FAST, MID, SLOW, TREND)
MIN_BARS = 200                             # warm-up: a stock needs more bars than this, and these give no signal
NEW_SESSIONS = 5                           # a crossover is "new" for this many sessions, the signal day included
MIN_PB = 2.0                               # listed only with a price-to-book above this
NEAR_PCT = 2.0                             # "close near the 10 EMA": on or above it, and at most this many % above
THREE, FOUR = "three", "four"              # the two signals: 10 > 20 > 50, and 10 > 20 > 50 > 200
SIGNAL_RULES = (THREE, FOUR)
PREFIX = {THREE: "er", FOUR: "er4"}        # field names of a signal's crossover
PERCENT = 100.0
PRICE_DECIMALS = 2
REQUIRED = ("Date", "Open", "Close")
EMPTY: dict[str, Any] = {
    "er_aligned": False, "er_new": False, "er_signal_date": None, "er_sessions": None, "er_signal_close": None,
    "er_change_pct": None, "er_ema10": None, "er_ema20": None, "er_ema50": None, "er_ema200": None,
    "er_above_200": None, "er_full": False, "er_near": False, "er_gap10_pct": None,
    "er4_new": False, "er4_signal_date": None, "er4_sessions": None, "er4_signal_close": None, "er4_change_pct": None,
}


def empty_ema_ribbon() -> dict[str, Any]:
    return dict(EMPTY)


def _number(value: float) -> float:
    return round(float(value), PRICE_DECIMALS)


def _day(value: Any) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def priced(bars: pd.DataFrame) -> pd.DataFrame:
    """The bars the signal and its trades are worked out on, oldest first: the usable bars of the scan
    (signals.clean_bars: no bad ticks, no placeholder bars Yahoo sends for a day without trading) that have
    an open. The scan row, `python -m stock_entry.ema_ribbon` and the win rate all go through here, so they
    see the same sessions."""
    return clean_bars(bars).dropna(subset=["Open"]).reset_index(drop=True)


def ribbon(close: pd.Series) -> dict[int, np.ndarray]:
    """The EMAs of the close, by length."""
    values = close.astype(float)
    return {span: values.ewm(span=span, adjust=False).mean().to_numpy() for span in SPANS}


def signal_days(close: pd.Series, emas: Mapping[int, np.ndarray] | None = None,
                rule: str = THREE) -> tuple[np.ndarray, np.ndarray]:
    """(aligned, signal) per bar. The one definition of the signal: the list and the win rate both use it.
    A signal needs the bar before it, and the first MIN_BARS bars give none. `rule` FOUR also wants the
    50 EMA above the 200 EMA."""
    emas = ribbon(close) if emas is None else emas
    aligned = (emas[FAST] > emas[MID]) & (emas[MID] > emas[SLOW])
    if rule == FOUR:
        aligned = aligned & (emas[SLOW] > emas[TREND])
    signal = aligned.copy()
    signal[1:] &= ~aligned[:-1]
    signal[:MIN_BARS] = False
    return aligned, signal


def near_fast(close: np.ndarray, fast: np.ndarray) -> np.ndarray:
    """Per bar: the close is on or above the 10 EMA and at most NEAR_PCT % above it. The one definition of
    "near the white line": the list (latest bar) and the win rate (signal day) both use it."""
    return (close >= fast) & (close <= fast * (1 + NEAR_PCT / PERCENT))


def passes_pb(pb_ratio: Any) -> bool:
    """Price-to-book above MIN_PB. Exactly MIN_PB, below it, negative or missing: left out."""
    if isinstance(pb_ratio, bool) or not isinstance(pb_ratio, (int, float)):
        return False
    return math.isfinite(pb_ratio) and pb_ratio > MIN_PB


def non_financial(row: Mapping[str, Any], settings: Settings) -> bool:
    """False for a bank, a financial or an insurance company: the scan's own rule, on a scan row."""
    name, sector = str(row.get("name") or ""), str(row.get("sector") or "")
    industry = str(row.get("industry") or "")
    if settings.exclude_banks and is_bank(industry, name):
        return False
    return not (settings.exclude_financials and is_financial(sector, industry, name))


def ema_ribbon_fields(bars: pd.DataFrame, data_date: str | None = None) -> dict[str, Any]:
    """er_ fields of the latest bar of `bars` (Date, Open, Close; oldest first). Empty with MIN_BARS bars or
    fewer, and, when `data_date` (the scan's day) is given, for a stale stock whose bars stop on another day."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_ema_ribbon()
    clean = priced(bars)
    if len(clean) <= MIN_BARS:
        return empty_ema_ribbon()
    last = len(clean) - 1
    if data_date is not None and _day(clean["Date"].iloc[last]) != data_date:
        return empty_ema_ribbon()
    close = clean["Close"].astype(float)
    emas = ribbon(close)
    aligned, _ = signal_days(close, emas)
    full, _ = signal_days(close, emas, FOUR)
    fields = {
        **empty_ema_ribbon(), "er_aligned": bool(aligned[last]), "er_full": bool(full[last]),
        "er_ema10": _number(emas[FAST][last]), "er_ema20": _number(emas[MID][last]),
        "er_ema50": _number(emas[SLOW][last]), "er_ema200": _number(emas[TREND][last]),
        "er_above_200": bool(float(close.iloc[last]) > emas[TREND][last]),
        "er_near": bool(near_fast(close.to_numpy(), emas[FAST])[last]),
        "er_gap10_pct": _number((float(close.iloc[last]) / emas[FAST][last] - 1) * PERCENT),
    }
    for rule in SIGNAL_RULES:
        fields = {**fields, **_crossover(PREFIX[rule], clean, close, *signal_days(close, emas, rule))}
    return fields


def _crossover(prefix: str, clean: pd.DataFrame, close: pd.Series, aligned: np.ndarray, signal: np.ndarray) -> dict[str, Any]:
    """The crossover the latest bar still stands in, as `prefix`_new, _signal_date, _sessions, _signal_close
    and _change_pct. Nothing when the order does not hold now, or formed inside the warm-up bars."""
    last = len(aligned) - 1
    if not aligned[last]:
        return {}
    run_length = len(aligned) if aligned.all() else int(np.argmin(aligned[::-1]))   # aligned bars up to the latest
    start = last - run_length + 1                    # the bar after the latest one that was not aligned
    if not signal[start]:                            # the order formed inside the warm-up bars
        return {}
    then, latest = float(close.iloc[start]), float(close.iloc[last])
    sessions = last - start + 1
    return {f"{prefix}_new": sessions <= NEW_SESSIONS, f"{prefix}_signal_date": _day(clean["Date"].iloc[start]),
            f"{prefix}_sessions": sessions, f"{prefix}_signal_close": _number(then),
            f"{prefix}_change_pct": _number((latest / then - 1) * PERCENT)}


def safe_ema_ribbon_fields(bars: pd.DataFrame | None, data_date: str | None = None) -> dict[str, Any]:
    """ema_ribbon_fields, or empty fields on any failure: a problem here never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_ema_ribbon()
    try:
        return ema_ribbon_fields(bars, data_date)
    except Exception:
        logger.exception("EMA ribbon fields failed")
        return empty_ema_ribbon()


def apply_to_scan(scan: dict[str, Any], frames: Mapping[str, pd.DataFrame],
                  settings: Settings) -> tuple[dict[str, Any], int]:
    """A new scan whose rows carry the er_ fields from `frames`, and er_pb_ok (price-to-book above MIN_PB).
    Financial stocks, stocks without bars and stale stocks get empty fields. Returns it with the number of
    new crossovers that pass the price-to-book filter.

    Each row also gets the buy signal of the four-line rule, as the win rate trades it
    (stock_entry/ema_ribbon_backtest.py): `er_market_up` (the market is above its 50 EMA at the latest close),
    `er_bought` (the day a trade still running was bought, else None) and `er_buy`: all four EMAs in order
    after a signal day, nothing bought yet, the latest close on or above the 10 EMA and at most NEAR_PCT %
    above it, and the market up. Such a stock is bought at the next open if that open is in the same zone."""
    from stock_entry.ema_ribbon_backtest import buy_state   # here: that module imports this one

    data_date = scan.get("data_date")
    market_up, bought = buy_state(frames, scan["rows"], settings, data_date)
    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"]) if non_financial(row, settings) else None
        fields = safe_ema_ribbon_fields(frame, data_date)
        running = bought.get(row["ticker"])
        ready = fields["er_full"] and fields["er4_signal_date"] is not None and running is None and fields["er_near"]
        rows.append({**row, **fields, "er_pb_ok": passes_pb(row.get("pb_ratio")), "er_market_up": market_up,
                     "er_bought": running, "er_buy": bool(ready and market_up is True)})
    return {**scan, "rows": rows}, sum(1 for row in rows if row["er_new"] and row["er_pb_ok"])


def run(settings: Settings) -> int:
    store = ScanStore(settings.scan_path)
    scan = store.load()
    if scan is None:
        logger.error("No saved scan at %s: run a scan first", settings.scan_path)
        return 1
    if not settings.daily_bars_path.is_file():
        logger.error("%s not found", settings.daily_bars_path)
        return 1
    updated, found = apply_to_scan(scan, read_store(settings.daily_bars_path), settings)
    store.save(updated)
    logger.info("New EMA ribbon crossovers (P/B above %g): %d of %d stocks", MIN_PB, found, len(updated["rows"]))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
