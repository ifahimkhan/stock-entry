"""Pullback in an uptrend: a strong, liquid stock that dipped under its recent closing high.

On the latest daily bar, all of these hold:
  * uptrend: the SHORT_DAYS-day average close is above the LONG_DAYS-day one and above its own value
    SLOPE_DAYS sessions ago, and the close is above the LONG_DAYS-day average;
  * strong: the close is GAIN_PCT or more above the close GAIN_DAYS sessions ago;
  * dip: the close is MIN_DIP_PCT to MAX_DIP_PCT under the highest close of the latest HIGH_DAYS sessions;
  * liquid: the average of close x volume of the latest TURNOVER_DAYS sessions is MIN_TURNOVER_CR crore
    rupees or more.

pullback_state tells whether the dip is still on ("Dipping") or the latest two closes were both up
("Turning up"). pullback_turn_date is the day it turned up: the second up close of the run of up closes
that reaches the latest day (empty while Dipping).

In a backtest on the stored daily bars (Sep 2025 - Oct 2026, buy at the next open, hold 20 sessions) these
setups gained about a point more than the average stock, and fewer than half of them won: a list to
research, not a buy signal.

Run `python -m stock_entry.pullback` to work the fields out again for the saved scan.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
SHORT_DAYS, LONG_DAYS = 50, 200   # the two average closes of the uptrend
SLOPE_DAYS = 20                   # the short average must be above its value this many sessions ago
GAIN_DAYS, GAIN_PCT = 120, 30.0   # strong stock: up this much in this many sessions
HIGH_DAYS = 20                    # the dip is measured from the highest close of this many latest sessions
MIN_DIP_PCT, MAX_DIP_PCT = 8.0, 20.0
TURNOVER_DAYS, MIN_TURNOVER_CR = 20, 10.0
RUPEES_PER_CRORE = 1e7
MIN_BARS = LONG_DAYS + 1
ROUNDING = 1e-9                   # a dip of exactly 8% or 20% still counts
PRICE_DECIMALS = 2
DIPPING, TURNING_UP = "Dipping", "Turning up"
REQUIRED = ("Date", "Close", "Volume")
EMPTY: dict[str, Any] = {
    "pullback": False, "pullback_state": None, "pullback_turn_date": None, "pullback_dip_pct": None, "pullback_high_date": None,
    "pullback_high_close": None, "pullback_gain_pct": None, "pullback_ma50_pct": None,
    "pullback_turnover_cr": None,
}


def empty_pullback() -> dict[str, Any]:
    return dict(EMPTY)


def turn_bar(close: np.ndarray) -> int | None:
    """Position of the bar on which the stock turned up: the second up close of the run of up closes that
    reaches the latest bar. None when the latest two closes were not both up."""
    last = len(close) - 1
    if last < 2 or not close[last] > close[last - 1] > close[last - 2]:
        return None
    first_up = last
    while first_up > 1 and close[first_up - 1] > close[first_up - 2]:
        first_up -= 1
    return first_up + 1


def pullback_fields(bars: pd.DataFrame) -> dict[str, Any]:
    """Pullback fields of the latest bar of `bars` (Date, Close, Volume; oldest first); empty ones when the
    stock is not in a pullback or the bars are too few."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_pullback()
    clean = bars.dropna(subset=["Close"]).reset_index(drop=True)
    if len(clean) < MIN_BARS:
        return empty_pullback()
    close = clean["Close"].to_numpy(dtype=float)
    volume = clean["Volume"].to_numpy(dtype=float)
    last = close[-1]
    short, long_ = close[-SHORT_DAYS:].mean(), close[-LONG_DAYS:].mean()
    short_before = close[-SHORT_DAYS - SLOPE_DAYS:-SLOPE_DAYS].mean()
    recent = close[-HIGH_DAYS:]
    high_at = int(np.argmax(recent))
    dip = (last / recent[high_at] - 1) * 100
    gain = (last / close[-GAIN_DAYS - 1] - 1) * 100
    turnover = float(np.nanmean(close[-TURNOVER_DAYS:] * volume[-TURNOVER_DAYS:])) / RUPEES_PER_CRORE
    uptrend = short > long_ and short > short_before and last > long_
    dipped = -MAX_DIP_PCT - ROUNDING <= dip <= -MIN_DIP_PCT + ROUNDING
    if not (uptrend and dipped and gain >= GAIN_PCT and turnover >= MIN_TURNOVER_CR):   # NaN turnover: not liquid
        return empty_pullback()
    turned = turn_bar(close)
    turning = turned is not None
    high_day = clean["Date"].iloc[len(clean) - HIGH_DAYS + high_at]
    number = lambda value: round(float(value), PRICE_DECIMALS)   # noqa: E731
    return {
        "pullback": True, "pullback_state": TURNING_UP if turning else DIPPING,
        "pullback_turn_date": pd.Timestamp(clean["Date"].iloc[turned]).strftime("%Y-%m-%d") if turning else None,
        "pullback_dip_pct": number(dip), "pullback_high_date": pd.Timestamp(high_day).strftime("%Y-%m-%d"),
        "pullback_high_close": number(recent[high_at]), "pullback_gain_pct": number(gain),
        "pullback_ma50_pct": number((last / short - 1) * 100), "pullback_turnover_cr": number(turnover),
    }


def safe_pullback_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """pullback_fields, or empty fields on any failure: a pullback problem never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_pullback()
    try:
        return pullback_fields(bars)
    except Exception:
        logger.exception("Pullback fields failed")
        return empty_pullback()


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame]) -> tuple[dict[str, Any], int]:
    """A new scan whose rows carry the pullback fields from `frames`; stocks without bars get empty fields."""
    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"])
        rows.append({**row, **safe_pullback_fields(None if frame is None else frame.sort_values("Date"))})
    return {**scan, "rows": rows}, sum(1 for row in rows if row["pullback"])


def run(settings: Settings) -> int:
    store = ScanStore(settings.scan_path)
    scan = store.load()
    if scan is None:
        logger.error("No saved scan at %s: run a scan first", settings.scan_path)
        return 1
    if not settings.daily_bars_path.is_file():
        logger.error("%s not found", settings.daily_bars_path)
        return 1
    updated, found = apply_to_scan(scan, read_store(settings.daily_bars_path))
    store.save(updated)
    logger.info("Pullback in an uptrend: %d of %d stocks", found, len(updated["rows"]))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
