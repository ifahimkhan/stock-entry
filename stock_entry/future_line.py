"""Future line (FLD, Future Line of Demarcation) and the Future entry, on the daily bars.

The line is the middle of the bar, (high + low) / 2, drawn PERIOD bars to the right: its value on a day is the
middle of the bar PERIOD sessions earlier.

Cross (the breakout candle): the close is above the line and the close of the day before was on or under it.
Future entry: the very next candle closes above the high of the breakout candle; the entry price is that
close. When the next candle does not, that cross gives no entry: later candles do not count.

Target of an entry: the rise before the breakout candle, repeated. The rise runs from the lowest low of the
MOVE_DAYS sessions before the breakout candle to the high of the candle just before it; the breakout candle
itself is not part of it. The target is the close of the breakout candle plus the same distance.
State of an entry, decided by the first of these after the breakout candle, else "Open":
  "Target reached"       a high touched the target (the entry candle included)
  "Failed"               a later low went under the start of the rise, even on the day the target was touched
  "Back under the line"  a close under that day's line (the entry candle included); closing above it again
                         does not bring the entry back, it takes a new cross

Weekend Muhurat sessions missing from the daily bars are counted too, as TradingView does
(stock_entry/special_sessions.py).

fl_cross is about the latest bar only (its next candle is still to come); fl_entry is the latest entry less
than ENTRY_MAX_AGE sessions old. A stock can have both. A list to research, not a buy signal.

    python -m stock_entry.future_line

recomputes these fields of the saved scan from data/daily_bars.csv, in seconds and without downloads.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.special_sessions import with_special_sessions
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
PERIOD = 30             # the line is drawn this many bars to the right (the Period set in the TradingView chart it is compared with)
ENTRY_MAX_AGE = 5       # an entry is listed while it is fewer than this many sessions old
MOVE_DAYS = 10          # the rise starts at the lowest low of this many sessions before the breakout candle
OPEN, REACHED, FAILED, BELOW = "Open", "Target reached", "Failed", "Back under the line"
PRICE_DECIMALS = 2
COMPARE_DECIMALS = 4    # prices are compared at the precision the store keeps, so float noise is no cross
REQUIRED = ("Date", "High", "Low", "Close")


def empty_future_line() -> dict[str, Any]:
    return {"fl_line": None, "fl_gap_pct": None, "fl_cross": False, "fl_cross_high": None,
            "fl_entry": False, "fl_entry_date": None, "fl_entry_days_ago": None, "fl_entry_price": None,
            "fl_entry_cross_date": None, "fl_entry_cross_high": None, "fl_entry_line": None, "fl_since_entry_pct": None,
            "fl_move_low": None, "fl_move_high": None, "fl_move_pct": None, "fl_target": None, "fl_room_pct": None, "fl_state": None}


def _price(value: float) -> float:
    return round(float(value), PRICE_DECIMALS)


def _percent(value: float, base: float) -> float | None:
    return round(float(value / base - 1) * 100, PRICE_DECIMALS) if base > 0 else None


def line_values(clean: pd.DataFrame) -> pd.Series:
    """The line on every bar of `clean` (bars with a High and a Low); empty on the first PERIOD of them."""
    return ((clean["High"] + clean["Low"]) / 2).shift(PERIOD)


def _priced(bars: pd.DataFrame) -> pd.DataFrame:
    return bars.dropna(subset=["High", "Low", "Close"])


def chart_line(bars: pd.DataFrame) -> dict[str, Any]:
    """The line for the chart. values: one per bar of `bars`, NaN where it has none; ahead: its values on the
    next PERIOD sessions, nearest first. They are known already: the middles of the latest PERIOD bars."""
    if not {"High", "Low", "Close"} <= set(bars.columns):
        return {"values": pd.Series(np.nan, index=bars.index), "ahead": []}
    clean = _priced(bars)
    middles = ((clean["High"] + clean["Low"]) / 2).tail(PERIOD)
    return {"values": line_values(clean).round(PRICE_DECIMALS).reindex(bars.index),
            "ahead": [_price(value) for value in middles] if len(middles) == PERIOD else []}


def safe_chart_line(bars: pd.DataFrame, symbol: str = "") -> dict[str, Any]:
    """chart_line, or no line on any failure: the stock page must still open. With a `symbol` its special
    sessions are counted; the values are still one per bar of `bars`."""
    try:
        full = with_special_sessions(symbol, bars)
        if full is bars:
            return chart_line(bars)
        drawn = chart_line(full)
        by_day = pd.Series(drawn["values"].to_numpy(), index=pd.to_datetime(full["Date"]))
        return {**drawn, "values": pd.Series(by_day.reindex(pd.to_datetime(bars["Date"])).to_numpy(), index=bars.index)}
    except Exception:
        logger.exception("Future line of the chart failed")
        return {"values": pd.Series(np.nan, index=bars.index), "ahead": []}


def _target_fields(high: np.ndarray, low: np.ndarray, close: np.ndarray, line: np.ndarray, entry: int) -> dict[str, Any]:
    """The rise before the breakout candle (the bar before `entry`), its target and what came of it since.
    fl_room_pct: from the latest close up to the target."""
    cross = entry - 1
    start, end = float(low[max(0, cross - MOVE_DAYS):cross].min()), float(high[cross - 1])
    target = round(float(close[cross]) + end - start, COMPARE_DECIMALS)
    state = OPEN
    for day in range(entry, len(close)):   # the entry candle can finish the run itself
        if day > entry and low[day] < start:
            state = FAILED
        elif high[day] >= target:
            state = REACHED
        elif close[day] < line[day]:
            state = BELOW
        if state != OPEN:
            break
    return {"fl_move_low": _price(start), "fl_move_high": _price(end), "fl_move_pct": _percent(end, start), "fl_target": _price(target),
            "fl_room_pct": _percent(target, close[-1]), "fl_state": state}


def future_line_fields(bars: pd.DataFrame) -> dict[str, Any]:
    """Future-line fields of the latest bar of `bars` (Date, High, Low, Close; oldest first).

    fl_line / fl_gap_pct: today's value of the line and the latest close against it; fl_cross: the latest bar
    crossed above it, and fl_cross_high is the high the next close has to beat; fl_entry_*: the latest entry."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_future_line()
    clean = _priced(bars)
    if len(clean) < PERIOD + 2:   # the cross needs the line on two days
        return empty_future_line()
    high, low, close, line = (np.round(values.to_numpy(dtype=float), COMPARE_DECIMALS)
                              for values in (clean["High"], clean["Low"], clean["Close"], line_values(clean)))
    crossed = np.zeros(len(clean), dtype=bool)
    crossed[1:] = (close[1:] > line[1:]) & (close[:-1] <= line[:-1])   # False while the line has no value yet
    entered = np.zeros(len(clean), dtype=bool)
    entered[1:] = crossed[:-1] & (close[1:] > high[:-1])
    now = {**empty_future_line(), "fl_line": _price(line[-1]), "fl_gap_pct": _percent(close[-1], line[-1]),
           "fl_cross": bool(crossed[-1]), "fl_cross_high": _price(high[-1]) if crossed[-1] else None}
    recent = np.flatnonzero(entered[-ENTRY_MAX_AGE:])
    if not len(recent):
        return now
    at = len(clean) - ENTRY_MAX_AGE + int(recent[-1])
    day = lambda index: pd.Timestamp(clean["Date"].iloc[index]).strftime("%Y-%m-%d")  # noqa: E731
    return {**now, "fl_entry": True, "fl_entry_date": day(at), "fl_entry_days_ago": len(clean) - 1 - at,
            "fl_entry_price": _price(close[at]), "fl_entry_cross_date": day(at - 1),
            "fl_entry_cross_high": _price(high[at - 1]), "fl_entry_line": _price(line[at - 1]),
            "fl_since_entry_pct": _percent(close[-1], close[at]), **_target_fields(high, low, close, line, at)}


def safe_future_line_fields(bars: pd.DataFrame | None, symbol: str = "") -> dict[str, Any]:
    """future_line_fields (with the special sessions of `symbol`), or empty fields on any failure: a problem
    here never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_future_line()
    try:
        return future_line_fields(with_special_sessions(symbol, bars))
    except Exception:
        logger.exception("Future line fields failed")
        return empty_future_line()


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """A new scan whose rows carry the future-line fields from `frames`; stocks without bars get empty fields."""
    def fields(ticker: str) -> dict[str, Any]:
        frame = frames.get(ticker)
        return safe_future_line_fields(None if frame is None else frame.sort_values("Date"), ticker)
    return {**scan, "rows": [{**row, **fields(row["ticker"])} for row in scan["rows"]]}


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
    logger.info("Future line: %d of %d stocks crossed above it on their latest day; %d Future entries in the last %d sessions",
                sum(row["fl_cross"] for row in updated["rows"]), len(updated["rows"]),
                sum(row["fl_entry"] for row in updated["rows"]), ENTRY_MAX_AGE)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
