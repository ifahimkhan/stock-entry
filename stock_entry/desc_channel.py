"""High Liquidity list: a descending parallel channel with L.E entries (shown as "L.E1", "L.E2", ...; the
indicator calls them P.E). A port of the TradingView indicator
"Descending Parallel Channel (P.E)" (Desc Channel v4), on daily bars.

How the indicator works, bar by bar on closed candles:
  * a swing high is a pivot high with LEFT_BARS bars on its left and RIGHT_BARS on its right, so it is
    known RIGHT_BARS bars later;
  * a channel is built from two swing highs in a row, A then B, when B is lower than A, they are MAX_SPAN
    bars apart or less, no channel is alive and A lies after the bar that ended the channel before;
  * the upper line joins A and B. The width is the largest distance from that line down to a Low between
    A and B; the lower line is the upper line minus the width. The channel is dropped when a close
    between A and B is more than UP_PCT above the upper line;
  * the entry zone is the lowest ZONE_PCT of the width. From the bar after B: a bar whose Low reaches the
    zone is a visit. The low between A and B counts as visit 1, so the first visit after B is L.E1, the
    next L.E2, and so on. After a visit the price must come back to the middle line before the next visit
    counts: a close above the middle, or (on a bar that is not the visit itself) a High at or above it;
  * the channel ends on a close more than BREAK_PCT below the lower line ("Breakdown") or more than UP_PCT
    above the upper line.

Fields (dch_*) describe the channel alive on the latest bar, or one that broke down on that bar.

    python -m stock_entry.desc_channel

recomputes these fields (and the liquidity fields) of the saved scan from data/daily_bars.csv.
"""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.liquidity import liquidity_fields
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)

LEFT_BARS = 10            # swing high: bars on its left
RIGHT_BARS = 5            # swing high: bars on its right
MAX_SPAN = 300            # most bars between swing A and swing B
ZONE_PCT = 10.0           # entry zone: this percent of the channel width, from the lower line up
BREAK_PCT = 2.0           # breakdown: a close this percent below the lower line
UP_PCT = 2.0              # cancel: a close this percent above the upper line
PERCENT = 100.0
PRICE_DECIMALS = 2
RECENT_ENTRY_BARS = 5     # an L.E this many sessions old or less is "recent"

BREAKDOWN = "Breakdown"
IN_ZONE = "In entry zone"
IN_CHANNEL = "In channel"
REQUIRED = ("Date", "High", "Low", "Close")
ENTRY, BROKE_DOWN, BROKE_UP = 1, 2, 3
KEYS = ("status", "a_date", "a_price", "b_date", "b_price", "upper", "middle", "lower", "zone_top", "width_pct",
        "position_pct", "zone_distance_pct", "entries", "entry", "entry_date", "entry_age", "entry_marks", "age")


@dataclass
class Channel:
    a_bar: int
    a_price: float
    b_bar: int
    b_price: float
    slope: float
    width: float
    visits: int = 1          # the low between A and B is visit 1
    armed: bool = True
    alive: bool = True
    ended: int | None = None             # the bar that ended it
    broke_down: bool = False
    entries: list[tuple[int, int]] = field(default_factory=list)   # (bar, L.E number)

    def upper_at(self, bar: int) -> float:
        return self.a_price + self.slope * (bar - self.a_bar)

    def levels(self, bar: int) -> tuple[float, float, float, float]:
        """(upper, middle, zone top, lower) at `bar`."""
        upper = self.upper_at(bar)
        lower = upper - self.width
        return upper, upper - self.width / 2, lower + self.width * ZONE_PCT / PERCENT, lower

    def process(self, bar: int, high: float, low: float, close: float) -> int:
        """One closed bar: 0 nothing, ENTRY, BROKE_DOWN or BROKE_UP. As the indicator's `process`."""
        upper, middle, zone_top, lower = self.levels(bar)
        if close < lower * (1 - BREAK_PCT / PERCENT):
            self.alive, self.ended, self.broke_down = False, bar, True
            return BROKE_DOWN
        if close > upper * (1 + UP_PCT / PERCENT):
            self.alive, self.ended = False, bar
            return BROKE_UP
        event, touched = 0, False
        if self.armed and low <= zone_top:
            self.visits += 1
            self.armed = False
            touched = True
            if self.visits >= 2:
                self.entries.append((bar, self.visits - 1))
                event = ENTRY
        # on the entry candle only the close counts: its high may have come before the low
        if close > middle or (not touched and high >= middle):
            self.armed = True
        return event


def pivot_highs(high: np.ndarray, left: int = LEFT_BARS, right: int = RIGHT_BARS) -> np.ndarray:
    """True on each pivot high, as ta.pivothigh: higher than the `left` bars before it and not lower than
    the `right` bars after it."""
    found = np.zeros(len(high), dtype=bool)
    for bar in range(left, len(high) - right):
        value = high[bar]
        found[bar] = bool(np.all(high[bar - left:bar] < value) and np.all(high[bar + 1:bar + 1 + right] <= value))
    return found


def _build(a_bar: int, a_price: float, b_bar: int, b_price: float, low: np.ndarray, close: np.ndarray) -> Channel | None:
    """The channel through swing highs A and B; None when a close between them is too far above the line."""
    slope = (b_price - a_price) / (b_bar - a_bar)
    bars = np.arange(a_bar, b_bar + 1)
    upper = a_price + slope * (bars - a_bar)
    if np.any(close[a_bar:b_bar + 1] > upper * (1 + UP_PCT / PERCENT)):
        return None
    width = float(np.max(upper - low[a_bar:b_bar + 1]))
    return Channel(a_bar, a_price, b_bar, b_price, slope, width) if width > 0 else None


def replay(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> list[Channel]:
    """Every channel the indicator draws on these bars, oldest first; the last one may still be alive."""
    pivots = pivot_highs(high)
    channels: list[Channel] = []
    current: Channel | None = None
    previous: tuple[int, float] | None = None       # the swing high before: (bar, price)
    last_end = -1
    for bar in range(len(high)):
        made = False
        b_bar = bar - RIGHT_BARS
        if b_bar >= 0 and pivots[b_bar]:
            b_price = float(high[b_bar])
            free = current is None or not current.alive
            if (free and previous is not None and previous[0] > last_end and b_price < previous[1]
                    and b_bar - previous[0] <= MAX_SPAN):
                built = _build(previous[0], previous[1], b_bar, b_price, low, close)
                if built is not None:
                    current, made = built, True
                    channels.append(built)
                    for later in range(b_bar + 1, bar + 1):         # the bars since B, known only now
                        if built.alive:
                            built.process(later, float(high[later]), float(low[later]), float(close[later]))
                    if not built.alive:
                        last_end = built.ended
            previous = (b_bar, b_price)
        if not made and current is not None and current.alive:
            current.process(bar, float(high[bar]), float(low[bar]), float(close[bar]))
            if not current.alive:
                last_end = bar
    return channels


def empty_desc_channel() -> dict[str, Any]:
    return {"dch": False, **{f"dch_{key}": None for key in KEYS}}


def _day(dates: pd.Series, bar: int) -> str:
    return pd.Timestamp(dates.iloc[bar]).strftime("%Y-%m-%d")


def desc_channel_fields(bars: pd.DataFrame) -> dict[str, Any]:
    """dch_* fields of the latest bar of `bars` (daily bars: Date, High, Low, Close; oldest first).
    Empty fields without a channel that is alive on the latest bar or broke down on it."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_desc_channel()
    prices = bars[["High", "Low", "Close"]].apply(pd.to_numeric, errors="coerce")
    # bars without a day or with a price that is not a positive finite number are left out: they would
    # turn the lines into inf / NaN, which is not valid JSON
    usable = (np.isfinite(prices) & (prices > 0)).all(axis=1) & bars["Date"].notna()
    clean = bars[usable].reset_index(drop=True)
    if len(clean) <= LEFT_BARS + RIGHT_BARS:
        return empty_desc_channel()
    high, low, close = (clean[column].to_numpy(dtype=float) for column in ("High", "Low", "Close"))
    channels = replay(high, low, close)
    last = len(clean) - 1
    if not channels:
        return empty_desc_channel()
    channel = channels[-1]
    broke_today = channel.broke_down and channel.ended == last
    if not channel.alive and not broke_today:
        return empty_desc_channel()
    upper, middle, zone_top, lower = channel.levels(last)
    entry = channel.entries[-1] if channel.entries else None
    status = BREAKDOWN if broke_today else (IN_ZONE if low[last] <= zone_top else IN_CHANNEL)
    price = lambda value: round(float(value), PRICE_DECIMALS)   # noqa: E731
    return {
        "dch": True, "dch_status": status,
        "dch_a_date": _day(clean["Date"], channel.a_bar), "dch_a_price": price(channel.a_price),
        "dch_b_date": _day(clean["Date"], channel.b_bar), "dch_b_price": price(channel.b_price),
        "dch_upper": price(upper), "dch_middle": price(middle), "dch_lower": price(lower), "dch_zone_top": price(zone_top),
        "dch_width_pct": round(channel.width / middle * PERCENT, 2) if middle > 0 else None,
        # 0 = on the lower line, 100 = on the upper line
        "dch_position_pct": round((close[last] - lower) / channel.width * PERCENT, 1),
        # how far the close is above the entry zone, in percent of the close (0 in the zone or under it)
        "dch_zone_distance_pct": round(max(0.0, (close[last] - zone_top) / close[last] * PERCENT), 2),
        "dch_entries": len(channel.entries),
        "dch_entry": f"L.E{entry[1]}" if entry else None,
        "dch_entry_date": _day(clean["Date"], entry[0]) if entry else None,
        "dch_entry_age": last - entry[0] if entry else None,
        "dch_entry_marks": [[_day(clean["Date"], bar), f"L.E{number}"] for bar, number in channel.entries],   # for the chart
        "dch_age": last - channel.b_bar,
    }


def safe_desc_channel_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """desc_channel_fields, or empty fields on any failure: a channel problem never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_desc_channel()
    try:
        return desc_channel_fields(bars)
    except Exception:
        logger.exception("High Liquidity channel fields failed")
        return empty_desc_channel()


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame]) -> tuple[dict[str, Any], int]:
    """A new scan whose rows carry the dch_* and liq_* fields of their daily bars."""
    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"])
        bars = None if frame is None else frame.sort_values("Date")
        rows.append({**row, **safe_desc_channel_fields(bars), **liquidity_fields(bars)})
    return {**scan, "rows": rows}, sum(1 for row in rows if row["dch"])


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
    liquid = sum(1 for row in updated["rows"] if row["dch"] and row["liq_high"])
    logger.info("High Liquidity channel: %d of %d stocks, %d of them high liquidity", found, len(updated["rows"]), liquid)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
