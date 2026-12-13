"""Parallel channel: two parallel trendlines that enclose the price, as the TradingView drawing tool.

How it is built, on daily bars:
  * swing points are pivots with PIVOT_BARS bars on each side (a pivot is known PIVOT_BARS days later);
  * the base line joins the last two swing lows (rising or flat channel) or the last two swing highs
    (falling or flat channel);
  * the parallel line has the same slope and passes through the swing point on the other side that lies
    farthest from the base line, from the first base point on. That is the third anchor;
  * a second swing point on that side must come within TOUCH_SHARE of the channel width of the parallel
    line, so each line is touched at least twice;
  * the channel holds when no bar between the first and the last anchor reaches outside the lines by more
    than TOLERANCE of the channel width.

Type, from the slope of the lines in percent of the price per day: Ascending above FLAT_SLOPE_PCT,
Descending below -FLAT_SLOPE_PCT, Horizontal in between.

A channel stays once it is found: later swing points do not redraw it. The bars are walked oldest first;
while no channel is alive, the one that the swing points known on that day give is taken, when it holds and
is not broken yet. It then lives until its break:
  * "Breakdown": a close more than BREAKDOWN_PCT percent below the lower line. A close under the line by
    less than that keeps the channel. Listed on its own day only (BREAKDOWN_MAX_AGE);
  * "Breakout up": a close above the upper line. Listed for BREAK_MAX_AGE trading days.
Only after a broken channel has left the list a new one is looked for.

A Descending channel has its own "Breakout up": the latest close is above the highest High of the
LL_HIGH_BARS candles just before the latest LL (the cleaned daily swing label, as in the Swings 1D table).
It shows for as long as the close stays above that level; its date is the first day of that run of closes.
A close above the upper line of a falling channel is no breakout any more ("Above upper line"), though it
still ends the channel after BREAK_MAX_AGE trading days.

Touches of the lower line (the P-Final column), counted from the first anchor to the break of the channel
(or the latest day):
  * a bar touches when its Low is within TOUCH_SHARE of the channel width of the lower line; touch 2
    (Entry 1) must come closer, within ENTRY_1_TOUCH_SHARE;
  * after a touch the price must cross the middle (a later bar's High at or above the middle line) before
    the next touch counts;
  * touch 2 is "Entry 1", touch 3 "Entry 2", touch 4 "Entry 3" and so on, for as long as the channel lives.
    The rising 2-hour channel uses the same rules (channel_2h.py).

Hint (channel_hint), while the channel is not broken: "E1 near", "E2 near", ... when the next touch would be
that entry (the middle was crossed since the last touch) and the latest bar's Low has come within
HINT_EXTRA of the channel width of the level where that touch counts, without reaching it yet.

    python -m stock_entry.channel

recomputes these fields of the saved scan from data/daily_bars.csv, in seconds and without downloads.
"""
from __future__ import annotations

import logging
import sys
from collections import Counter
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.store import ScanStore
from stock_entry.swings import LL, swing_columns

logger = logging.getLogger(__name__)
PIVOT_BARS = 5            # bars on each side of a swing point (same as the swing labels)
LOOKBACK = 250            # the channel is looked for in this many latest daily bars
MIN_DAYS = 30             # shortest channel: trading days from the first anchor to the latest day
MIN_WIDTH_PCT = 3.0       # narrowest channel, in percent of its middle line
MAX_WIDTH_PCT = 20.0      # widest channel: beyond this the lines say little
TOUCH_SHARE = 0.25        # a second swing point within this share of the width of the parallel line: a touch
MIDDLE_SHARE = 0.5        # High at or above this share of the width: the middle is crossed (between two touches)
ENTRY_1, ENTRY_2 = "Entry 1", "Entry 2"
FIRST_ENTRY_TOUCH = 2                       # P-Final: touch 2 of the lower line is Entry 1, touch 3 Entry 2, ...
ENTRY_1_TOUCH_SHARE = 0.10                  # Entry 1 asks for a closer touch: Low within this share of the width
TOUCH_SHARE_OF = {2: ENTRY_1_TOUCH_SHARE}   # touch number -> its share of the width; every other touch: TOUCH_SHARE
TOLERANCE = 0.10          # a bar may reach outside the lines by this share of the channel width
HINT_EXTRA = 0.15         # hint: the latest Low is within this share of the width above the touch level of the next entry
E1_NEAR, E2_NEAR = "E1 near", "E2 near"
BREAKDOWN_PCT = 2.0       # Breakdown: a close this percent below the lower line (a smaller dip keeps the channel)
PERCENT = 100.0
FLAT_SLOPE_PCT = 0.30     # slope within +/- this percent of the price per day: horizontal
BREAK_MAX_AGE = 5         # a break above is listed while it is fewer than this many trading days old
BREAKDOWN_MAX_AGE = 1      # a Breakdown is listed on the day of the break only
NEAR_LINE_PCT = 25.0      # position within this percent of a line: "near" that line
LL_HIGH_BARS = 4          # Descending breakout: close above the highest High of this many candles before the latest LL
SWING_BARS = 500          # the swing labels are worked out on this many latest daily bars, as the Swings 1D table
PRICE_DECIMALS = 2
SLOPE_DECIMALS = 3
ASCENDING, DESCENDING, HORIZONTAL = "Ascending", "Descending", "Horizontal"
INSIDE, BREAKOUT_UP, BREAKDOWN = "Inside", "Breakout up", "Breakdown"
ABOVE_UPPER = "Above upper line"   # a falling channel whose close is over its upper line, without the LL breakout
REQUIRED = ("Date", "High", "Low", "Close")


def entry_name(touch: int) -> str | None:
    """P-Final of the `touch`-th touch of the lower line: "Entry 1" for touch 2, "Entry 2" for touch 3, ...;
    None for the first touch."""
    return f"Entry {touch - FIRST_ENTRY_TOUCH + 1}" if touch >= FIRST_ENTRY_TOUCH else None


def hint_name(touches: int) -> str | None:
    """The hint when the next touch would be an entry: "E1 near" after one touch, "E2 near" after two, ..."""
    return f"E{touches} near" if touches >= 1 else None


def empty_channel() -> dict[str, Any]:
    return {"channel": False, "channel_type": None, "channel_status": None, "channel_zone": None,
            "channel_since": None, "channel_days": None, "channel_slope_pct": None, "channel_width_pct": None,
            "channel_lower": None, "channel_upper": None, "channel_position_pct": None,
            "channel_break_date": None, "channel_start_lower": None, "channel_start_upper": None,
            "channel_breakout_level": None,
            "channel_touches": None, "channel_final": None, "channel_final_at": None, "channel_final_days": None,
            "channel_hint": None,
            "channel_entry1_at": None, "channel_entry2_at": None, "channel_entry_dates": None}


def pivots(values: np.ndarray, bars: int = PIVOT_BARS, high: bool = True) -> np.ndarray:
    """Indexes of the swing highs (or lows) of `values`: the extreme of the `bars` bars on each side."""
    found = []
    for i in range(bars, len(values) - bars):
        window = values[i - bars:i + bars + 1]
        if values[i] == (window.max() if high else window.min()) and (window == values[i]).sum() == 1:
            found.append(i)
    return np.array(found, dtype=int)


def _candidate(base: np.ndarray, other: np.ndarray, base_values: np.ndarray, other_values: np.ndarray,
               base_is_low: bool) -> dict[str, Any] | None:
    """Channel from the last two `base` pivots and the farthest `other` pivot, or None when there is none.

    Returns the slope per bar, the first anchor, the last anchor and the lower-line value at bar 0."""
    if len(base) < 2:
        return None
    first, second = int(base[-2]), int(base[-1])
    slope = (base_values[second] - base_values[first]) / (second - first)
    intercept = base_values[first] - slope * first
    across = other[other >= first]
    if not len(across):
        return None
    distance = other_values[across] - (slope * across + intercept)
    third = int(across[np.argmax(distance if base_is_low else -distance)])
    offset = float(other_values[third] - (slope * third + intercept))
    if (offset <= 0) if base_is_low else (offset >= 0):
        return None
    gaps = np.abs(np.delete(distance, int(np.argmax(distance if base_is_low else -distance))) - offset)
    if not len(gaps) or gaps.min() > TOUCH_SHARE * abs(offset):
        return None   # the parallel line is touched once only
    lower = intercept if base_is_low else intercept + offset
    return {"slope": float(slope), "lower": float(lower), "width": abs(offset),
            "first": first, "last": max(second, third)}


def _holds(found: dict[str, Any], high: np.ndarray, low: np.ndarray) -> bool:
    """No bar between the first and the last anchor reaches outside the lines beyond the tolerance."""
    index = np.arange(found["first"], found["last"] + 1)
    lower = found["slope"] * index + found["lower"]
    slack = TOLERANCE * found["width"]
    return bool(np.all(low[index] >= lower - slack) and np.all(high[index] <= lower + found["width"] + slack))


def lower_touches(slope: float, lower: float, width: float, first: int, stop: int,
                  high: np.ndarray, low: np.ndarray) -> list[int]:
    """Bars first .. stop - 1 that touch the lower line (`lower` = its value at bar 0), in order: touch 1,
    touch 2, ... Between two touches a bar's High must reach the middle line. Touch 2 (Entry 1) needs a Low
    within ENTRY_1_TOUCH_SHARE of the width; a bar that only comes within TOUCH_SHARE is passed over."""
    return _touch_state(slope, lower, width, first, stop, high, low)[0]


def _touch_state(slope: float, lower: float, width: float, first: int, stop: int,
                 high: np.ndarray, low: np.ndarray) -> tuple[list[int], bool]:
    """(the touching bars, armed): armed = the next bar that comes close enough counts as a touch (no touch
    yet, or the middle was crossed since the last one)."""
    found: list[int] = []
    armed = True
    for bar in range(first, stop):
        line = slope * bar + lower
        share = TOUCH_SHARE_OF.get(len(found) + 1, TOUCH_SHARE)
        if armed and low[bar] <= line + share * width:
            found.append(bar)
            armed = False
        elif not armed and high[bar] >= line + MIDDLE_SHARE * width:
            armed = True
    return found, armed


def entry_hint(slope: float, lower: float, width: float, first: int, stop: int,
               high: np.ndarray, low: np.ndarray) -> str | None:
    """"E1 near", "E2 near", ... when the next touch of the lower line would be that entry and the Low of the
    latest bar (stop - 1) is within HINT_EXTRA of the width of the level where that touch counts; else None."""
    found, armed = _touch_state(slope, lower, width, first, stop, high, low)
    hint = hint_name(len(found))
    if hint is None or not armed or stop <= first:
        return None
    bar = stop - 1
    share = TOUCH_SHARE_OF.get(len(found) + 1, TOUCH_SHARE) + HINT_EXTRA
    return hint if low[bar] <= slope * bar + lower + share * width else None


def _kind(slope_pct: float) -> str:
    if slope_pct > FLAT_SLOPE_PCT:
        return ASCENDING
    return DESCENDING if slope_pct < -FLAT_SLOPE_PCT else HORIZONTAL


def ll_breakout(high: np.ndarray, close: np.ndarray, labels: np.ndarray) -> tuple[float | None, int | None]:
    """The Descending breakout: (level, bar). Level = the highest High of the LL_HIGH_BARS candles just
    before the latest LL of `labels`. Bar = None unless the latest close is above the level; then the first
    bar of the run of closes above it that reaches the latest bar. (None, None) without an LL or with fewer
    candles before it."""
    marked = np.flatnonzero(labels == LL)
    if not len(marked) or marked[-1] < LL_HIGH_BARS:
        return None, None
    at = int(marked[-1])
    level = float(high[at - LL_HIGH_BARS:at].max())
    above = close[at + 1:] > level
    if not len(above) or not above[-1]:
        return level, None
    below = np.flatnonzero(~above)   # the run starts right after the last close at or under the level
    return level, at + 1 + (int(below[-1]) + 1 if len(below) else 0)


def break_side(slope: float, lower: float, width: float, close: float, bar: int) -> int:
    """How the close of `bar` leaves the channel (`lower` = the lower line at bar 0): 1 above the upper line,
    -1 more than BREAKDOWN_PCT below the lower line, 0 when it stays in."""
    line = slope * bar + lower
    if close > line + width:
        return 1
    return -1 if close < line * (1 - BREAKDOWN_PCT / PERCENT) else 0


def follow(close: np.ndarray, propose, up_age: int, down_age: int) -> tuple[dict[str, Any], int | None, bool] | None:
    """The channel to show on the latest bar: (channel, break bar or None, broke upward), or None.

    The bars are walked oldest first. While no channel is alive, `propose(bar)` gives the channel that the
    swing points known on that bar make (or None); it is taken when no close since its last anchor has left
    it. A live channel is kept, whatever swing points come later, until a close leaves it (break_side).
    A broken channel is shown for `up_age` bars after a break above, `down_age` after a Breakdown; only
    then a new one is looked for."""
    live: dict[str, Any] | None = None
    ended: tuple[dict[str, Any], int, bool] | None = None
    wait_until = -1
    last = len(close) - 1
    for bar in range(last + 1):
        if live is None:
            if bar < wait_until:
                continue
            found = propose(bar)
            if found is not None and not any(break_side(found["slope"], found["lower"], found["width"], close[at], at)
                                             for at in range(found["last"] + 1, bar + 1)):
                live, ended = found, None
            continue
        side = break_side(live["slope"], live["lower"], live["width"], close[bar], bar)
        if side:
            ended, live = (live, bar, side > 0), None
            wait_until = bar + (up_age if side > 0 else down_age)
    if live is not None:
        return live, None, False
    if ended is not None and last - ended[1] < (up_age if ended[2] else down_age):
        return ended
    return None


def _valid(found: dict[str, Any], bar: int, wanted: tuple[str, ...]) -> dict[str, Any] | None:
    """`found` with its type, when on `bar` it is long enough, not too narrow or wide and of a `wanted` type."""
    lower = found["slope"] * bar + found["lower"]
    middle = lower + found["width"] / 2
    if bar - found["first"] + 1 < MIN_DAYS or lower <= 0:
        return None
    if not MIN_WIDTH_PCT <= found["width"] / middle * PERCENT <= MAX_WIDTH_PCT:
        return None
    kind = _kind(found["slope"] / middle * PERCENT)
    return {**found, "kind": kind, "width_pct": found["width"] / middle * PERCENT} if kind in wanted else None


def _describe(found: dict[str, Any], dates: pd.Series, close: np.ndarray, left_bar: int | None, left_up: bool,
              ll_level: float | None = None, ll_bar: int | None = None,
              high: np.ndarray | None = None, low: np.ndarray | None = None) -> dict[str, Any] | None:
    """Scan fields of the channel `found` (with its "kind") on the latest bar. `left_bar` / `left_up`: its
    break (see follow), None while it is alive.
    `ll_level` / `ll_bar` are the Descending breakout (see ll_breakout); other channels ignore them.
    `high` / `low`: the bars' prices, for the touches of the lower line (P-Final); without them none is counted."""
    last = len(close) - 1
    line = lambda bar: found["slope"] * bar + found["lower"]   # noqa: E731  the lower line
    lower, width = line(last), found["width"]
    middle = lower + width / 2
    if lower <= 0:
        return None
    days = last - found["first"] + 1
    slope_pct = found["slope"] / middle * PERCENT
    kind = found["kind"]   # as it was when the channel was found: a channel does not change its type
    status, break_bar = INSIDE, None
    if left_bar is not None and not left_up:
        status, break_bar = BREAKDOWN, left_bar
    elif left_bar is not None and kind != DESCENDING:
        status, break_bar = BREAKOUT_UP, left_bar
    if kind == DESCENDING:   # its breakout is the close above the candles before the latest LL, not the line
        if ll_bar is not None:   # the latest close is above the level: that is the state now
            status, break_bar = BREAKOUT_UP, ll_bar
    else:
        ll_level = None
    position = (close[last] - lower) / width * 100
    zone = ("Near lower line" if position <= NEAR_LINE_PCT else ABOVE_UPPER if position > 100
            else "Near upper line" if position >= 100 - NEAR_LINE_PCT else "Middle")
    day = lambda bar: pd.Timestamp(dates.iloc[bar]).strftime("%Y-%m-%d")   # noqa: E731
    price = lambda value: round(float(value), PRICE_DECIMALS)             # noqa: E731
    stop = last + 1 if left_bar is None else left_bar   # touches end at the break of the channel
    touched = [] if high is None or low is None else lower_touches(
        found["slope"], found["lower"], width, found["first"], stop, high, low)
    entry_bar = {entry_name(number): bar for number, bar in enumerate(touched, start=1) if entry_name(number)}
    final = entry_name(len(touched))                    # the latest entry: Entry 1, Entry 2, Entry 3, ...
    unbroken = left_bar is None and high is not None and low is not None   # a hint only while the price is in the channel
    hint = entry_hint(found["slope"], found["lower"], width, found["first"], stop, high, low) if unbroken else None
    return {
        "channel": True, "channel_type": kind, "channel_status": status, "channel_hint": hint,
        "channel_zone": zone if status == INSIDE else status,
        "channel_since": day(found["first"]), "channel_days": days,
        "channel_slope_pct": round(float(slope_pct), SLOPE_DECIMALS),
        "channel_width_pct": price(width / middle * 100),
        "channel_lower": price(lower), "channel_upper": price(lower + width),
        "channel_position_pct": round(float(position), 1),
        "channel_break_date": None if break_bar is None else day(break_bar),
        "channel_start_lower": price(line(found["first"])), "channel_start_upper": price(line(found["first"]) + width),
        "channel_breakout_level": None if ll_level is None else price(ll_level),
        "channel_touches": len(touched), "channel_final": final,
        "channel_final_at": None if final is None else day(entry_bar[final]),
        "channel_final_days": None if final is None else last - entry_bar[final],
        "channel_entry1_at": day(entry_bar[ENTRY_1]) if ENTRY_1 in entry_bar else None,
        "channel_entry2_at": day(entry_bar[ENTRY_2]) if ENTRY_2 in entry_bar else None,
        "channel_entry_dates": [day(bar) for bar in entry_bar.values()],   # of Entry 1, Entry 2, ... in order
    }


def _clean_labels(bars: pd.DataFrame) -> np.ndarray:
    """The cleaned swing label (HH / HL / LH / LL / "") of each bar, from the latest SWING_BARS bars so
    they match the Swings 1D table; all empty when the swing analysis fails."""
    labels = np.full(len(bars), "", dtype=object)
    try:
        recent = bars.tail(SWING_BARS)
        labels[len(bars) - len(recent):] = swing_columns(recent)["swing_clean"].to_numpy()
    except Exception:   # a swing problem only leaves the Descending breakout empty
        logger.exception("Swing labels for the channel breakout failed")
    return labels


def parallel_channel(bars: pd.DataFrame, labels: np.ndarray | None = None) -> dict[str, Any]:
    """Channel fields of the latest bar of `bars` (Date, High, Low, Close; oldest first).
    `labels`: the cleaned swing label of each bar that has High, Low and Close (worked out when not given)."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_channel()
    priced = bars.dropna(subset=list(REQUIRED[1:]))
    labels = _clean_labels(priced) if labels is None else np.asarray(labels, dtype=object)
    labels = labels[-LOOKBACK:]
    clean = priced.tail(LOOKBACK).reset_index(drop=True)
    high, low = clean["High"].to_numpy(dtype=float), clean["Low"].to_numpy(dtype=float)
    close = clean["Close"].to_numpy(dtype=float)
    ll_level, ll_bar = ll_breakout(high, close, labels)
    highs, lows = pivots(high, high=True), pivots(low, high=False)

    def propose(bar: int) -> dict[str, Any] | None:
        """The channel of the swing points known on `bar` (a pivot is known PIVOT_BARS bars later)."""
        if bar + 1 < MIN_DAYS:
            return None
        known_highs, known_lows = highs[highs <= bar - PIVOT_BARS], lows[lows <= bar - PIVOT_BARS]
        options = []
        for found, wanted in ((_candidate(known_lows, known_highs, low, high, True), (ASCENDING, HORIZONTAL)),
                              (_candidate(known_highs, known_lows, high, low, False), (DESCENDING, HORIZONTAL))):
            if found is None or not _holds(found, high, low):
                continue
            valid = _valid(found, bar, wanted)   # rising: from lows; falling: from highs
            if valid is not None:
                options.append(valid)
        return min(options, key=lambda option: option["width_pct"]) if options else None   # two flat ones: the narrower

    shown = follow(close, propose, BREAK_MAX_AGE, BREAKDOWN_MAX_AGE)
    if shown is None:
        return empty_channel()
    found, left_bar, left_up = shown
    fields = _describe(found, clean["Date"], close, left_bar, left_up, ll_level, ll_bar, high, low)
    return empty_channel() if fields is None else fields


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame]) -> tuple[dict[str, Any], Counter]:
    """A new scan whose rows carry the channel fields from `frames`; stocks without bars get empty fields."""
    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"])
        rows.append({**row, **(empty_channel() if frame is None else parallel_channel(frame.sort_values("Date")))})
    return {**scan, "rows": rows}, Counter(row["channel_type"] for row in rows if row["channel"])


def run(settings: Settings) -> int:
    store = ScanStore(settings.scan_path)
    scan = store.load()
    if scan is None:
        logger.error("No saved scan at %s: run a scan first", settings.scan_path)
        return 1
    if not settings.daily_bars_path.is_file():
        logger.error("%s not found", settings.daily_bars_path)
        return 1
    updated, counts = apply_to_scan(scan, read_store(settings.daily_bars_path))
    store.save(updated)
    logger.info("Parallel channels: %s of %d stocks", dict(counts), len(updated["rows"]))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
