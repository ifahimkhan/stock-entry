"""Positive Gap-Up Screener: a momentum swing setup on daily bars, in four steps.

  1. Gap day: the open and the close are both more than GAP_PCT above the previous close, on a volume of
     VOLUME_X times the average of the VOLUME_DAYS sessions before it or more, and the close is in the top
     (1 - CLOSE_SHARE) of the day's range (buyers held the gap). The latest such day of the last LOOKBACK
     sessions is used.
  2. Pullback in Progress: wait until a later bar's low reaches the FAST-day or SLOW-day EMA of the close
     (the higher of the two, within TOUCH_PCT).
  3. Actionable Bounce: on the touch bar or the bar after it, a strong green candle: close above the open,
     above the previous close and above the FAST EMA, with a body of BODY_SHARE of the bar's range or more.
     Entry price = the close of that candle. Initial stop-loss = the swing low: the lowest low from the high
     of the move to the bounce candle. The bounce counts only when the market is up on that day: the
     equal-weight index of every stored stock is above its MARKET_DAYS-day average. Otherwise the status
     is "Bounce in Weak Market" and the stock is not on the Ready to Buy Today list.
  4. Trail with the FAST EMA: the first close under it after the entry is the exit alert (place the exit
     stop under that candle's low). A low under the initial stop before that is "Initial stop hit".

A close under the close of the day before the gap (the gap is filled) before the bounce ends the setup. While the pullback is in progress
the stop shown is the lowest low since the high of the move so far.

Backtest on the stored daily bars (Nov 2024 - Dec 2026, entry at the bounce close, one trade per stock at a
time, costs not counted): without the close-in-range and market rules 397 trades, 29% won, +0.4% a trade,
no edge over the average stock. With both rules 94 trades, 40% won, +3.5% a trade (profit factor 2.6, in
both halves of the period), but the median trade still lost 1.7%: a few big winners carry the result, and
the two rules were picked on this same history. Past results do not predict future ones. Not investment
advice.

Run `python -m stock_entry.gap_up` to work the fields out again for the saved scan.
"""
from __future__ import annotations

import logging
import sys
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
GAP_PCT = 5.0                      # the open and the close must both be more than this above the previous close
VOLUME_DAYS, VOLUME_X = 20, 1.5    # high volume: this many times the average of the sessions before the gap day
CLOSE_SHARE = 0.75                 # the gap day closes this far up its low-high range or higher
MARKET_DAYS = 50                   # market up: the all-stock index is above its average of this many sessions
LOOKBACK = 30                      # sessions a gap day stays on the list
FAST, SLOW = 9, 15                 # the two EMAs of the pullback
TOUCH_PCT = 0.5                    # a low within this much above the EMA counts as reaching it
BODY_SHARE = 0.5                   # strong candle: the body is this share of the high-low range or more
MIN_BARS = VOLUME_DAYS + 2
PERCENT = 100.0
PRICE_DECIMALS = 2
PULLBACK, BOUNCE, WEAK_MARKET = "Pullback in Progress", "Actionable Bounce", "Bounce in Weak Market"
MARKET_UP, MARKET_DOWN = "Up", "Down"
HOLDING, EXIT_ALERT, STOP_HIT = "Holding above 9 EMA", "Exit alert: close below 9 EMA", "Initial stop hit"
REQUIRED = ("Date", "Open", "High", "Low", "Close", "Volume")
EMPTY: dict[str, Any] = {
    "gap_up": False, "gap_status": None, "gap_ready": False, "gap_date": None, "gap_bars": None,
    "gap_open_pct": None, "gap_close_pct": None, "gap_volume_x": None,
    "gap_ema9": None, "gap_ema15": None, "gap_ema9_pct": None, "gap_ema15_pct": None, "gap_touched": False,
    "gap_entry_date": None, "gap_entry_bars": None, "gap_entry_price": None, "gap_stop": None, "gap_risk_pct": None,
    "gap_trail": None, "gap_trail_date": None, "gap_trail_stop": None, "gap_market": None,
}


def empty_gap_up() -> dict[str, Any]:
    return dict(EMPTY)


def _number(value: float) -> float:
    return round(float(value), PRICE_DECIMALS)


def _day(value: Any) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def market_up_days(frames: Mapping[str, pd.DataFrame]) -> dict[str, bool]:
    """Per day (ISO date): is the equal-weight index of every stock in `frames` above its MARKET_DAYS-day
    average? Days before that average exists are left out (not known)."""
    series = {ticker: bars.dropna(subset=["Close"]).drop_duplicates("Date").set_index("Date")["Close"].astype(float)
              for ticker, bars in frames.items() if len(bars) and {"Date", "Close"} <= set(bars.columns)}
    if not series:
        return {}
    closes = pd.DataFrame(series).sort_index()
    index = closes.pct_change(fill_method=None).mean(axis=1).fillna(0.0).add(1).cumprod()
    average = index.rolling(MARKET_DAYS).mean()
    known = average.notna()
    return {_day(day): bool(up) for day, up in (index[known] > average[known]).items()}


def _gap_day(open_: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray, volume: np.ndarray) -> int | None:
    """Index of the latest gap day of the last LOOKBACK bars; None when there is none."""
    last = len(close) - 1
    for at in range(last, max(last - LOOKBACK, VOLUME_DAYS), -1):
        floor = close[at - 1] * (1 + GAP_PCT / PERCENT)
        usual = np.nanmean(volume[at - VOLUME_DAYS:at])
        span = high[at] - low[at]
        held = span > 0 and (close[at] - low[at]) / span >= CLOSE_SHARE     # the day closed near its high
        if open_[at] > floor and close[at] > floor and held and usual > 0 and volume[at] >= VOLUME_X * usual:
            return at
    return None


def _walk(gap: int, open_: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray,
          fast: np.ndarray, slow: np.ndarray) -> dict[str, Any] | None:
    """The bars after the gap day, in order: the touch of the EMA, the bounce candle (the entry) and what
    ended the trade. None when the gap was filled (a close under the pre-gap close before the bounce)."""
    touch = entry = None
    trail: tuple[str, int, float] | None = None
    stop = None
    for at in range(gap + 1, len(close)):
        if entry is not None:
            if trail is None and close[at] < fast[at]:
                trail = (EXIT_ALERT, at, low[at])
            elif trail is None and low[at] < stop:
                trail = (STOP_HIT, at, stop)
            continue
        if close[at] < close[gap - 1]:     # the gap is filled
            return None
        if low[at] <= max(fast[at], slow[at]) * (1 + TOUCH_PCT / PERCENT):
            touch = at
        body, span = close[at] - open_[at], high[at] - low[at]
        strong = body > 0 and span > 0 and body >= BODY_SHARE * span and close[at] > close[at - 1] and close[at] > fast[at]
        if strong and touch is not None and at - touch <= 1:
            entry = at
            peak = gap + int(np.argmax(high[gap:at]))          # the high of the move before the bounce candle
            stop = float(low[peak:at + 1].min())
    if entry is None:
        peak = gap + int(np.argmax(high[gap:]))
        stop = float(low[peak:].min())
    return {"touch": touch, "entry": entry, "stop": stop, "trail": trail}


def _market_of(market: Mapping[str, bool] | None, day: str) -> str | None:
    up = None if market is None else market.get(day)
    return None if up is None else (MARKET_UP if up else MARKET_DOWN)


def gap_up_fields(bars: pd.DataFrame, market: Mapping[str, bool] | None = None) -> dict[str, Any]:
    """Gap-up fields of the latest bar of `bars` (Date, Open, High, Low, Close, Volume; oldest first); empty
    ones when the stock has no live gap-up setup or the bars are too few. `market` (market_up_days) tells
    whether the market was up on the bounce day; without it the market is not known and the bounce counts."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_gap_up()
    clean = bars.dropna(subset=["Open", "High", "Low", "Close"]).reset_index(drop=True)
    if len(clean) < MIN_BARS:
        return empty_gap_up()
    open_, high, low, close, volume = (clean[name].to_numpy(dtype=float) for name in ("Open", "High", "Low", "Close", "Volume"))
    gap = _gap_day(open_, high, low, close, volume)
    if gap is None:
        return empty_gap_up()
    closes = clean["Close"].astype(float)
    fast = closes.ewm(span=FAST, adjust=False).mean().to_numpy()
    slow = closes.ewm(span=SLOW, adjust=False).mean().to_numpy()
    walked = _walk(gap, open_, high, low, close, fast, slow)
    if walked is None:
        return empty_gap_up()
    last = len(close) - 1
    entry, trail, stop = walked["entry"], walked["trail"], walked["stop"]
    before = close[gap - 1]
    price = close[entry] if entry is not None else close[last]     # the risk is measured from the entry, else from now
    # The market of the bounce day decides; while the pullback is in progress it is the market of the latest day.
    state = _market_of(market, _day(clean["Date"].iloc[last if entry is None else entry]))
    status = PULLBACK if entry is None else (WEAK_MARKET if state == MARKET_DOWN else BOUNCE)
    return {
        "gap_up": True, "gap_status": status, "gap_ready": entry == last and status == BOUNCE, "gap_market": state,
        "gap_date": _day(clean["Date"].iloc[gap]), "gap_bars": last - gap,
        "gap_open_pct": _number((open_[gap] / before - 1) * PERCENT),
        "gap_close_pct": _number((close[gap] / before - 1) * PERCENT),
        "gap_volume_x": _number(volume[gap] / np.nanmean(volume[gap - VOLUME_DAYS:gap])),
        "gap_ema9": _number(fast[last]), "gap_ema15": _number(slow[last]),
        "gap_ema9_pct": _number((close[last] / fast[last] - 1) * PERCENT),
        "gap_ema15_pct": _number((close[last] / slow[last] - 1) * PERCENT),
        "gap_touched": walked["touch"] is not None,
        "gap_entry_date": None if entry is None else _day(clean["Date"].iloc[entry]),
        "gap_entry_bars": None if entry is None else last - entry,
        "gap_entry_price": None if entry is None else _number(close[entry]),
        "gap_stop": _number(stop), "gap_risk_pct": _number((price - stop) / price * PERCENT),
        "gap_trail": None if entry is None else (HOLDING if trail is None else trail[0]),
        "gap_trail_date": None if trail is None else _day(clean["Date"].iloc[trail[1]]),
        "gap_trail_stop": None if trail is None else _number(trail[2]),
    }


def safe_gap_up_fields(bars: pd.DataFrame | None, market: Mapping[str, bool] | None = None) -> dict[str, Any]:
    """gap_up_fields, or empty fields on any failure: a gap-up problem never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_gap_up()
    try:
        return gap_up_fields(bars, market)
    except Exception:
        logger.exception("Gap-up fields failed")
        return empty_gap_up()


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame],
                  market: Mapping[str, bool] | None = None) -> tuple[dict[str, Any], int]:
    """A new scan whose rows carry the gap-up fields from `frames`; stocks without bars get empty fields.
    The market state comes from every stock in `frames` (market_up_days) unless `market` is given."""
    market = market_up_days(frames) if market is None else market
    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"])
        rows.append({**row, **safe_gap_up_fields(None if frame is None else frame.sort_values("Date"), market)})
    return {**scan, "rows": rows}, sum(1 for row in rows if row["gap_up"])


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
    logger.info("Positive gap-up setups: %d of %d stocks", found, len(updated["rows"]))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
