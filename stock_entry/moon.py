"""Moon phases on daily bars: MFinal is "Red" from a new moon to the full moon and "Blue" from the full moon
to the next new moon. A port of TradingView's "Moon phases" Pine indicator, with the colours chosen by the
user (waxing = red, waning = blue).

A bar takes the colour of the latest new or full moon before its close (15:30). The first bar that closes
after a new moon carries the mark "New Moon", the first after a full moon "Full Moon".

Like the indicator, the moon time worked out by the formula (Universal Time) is compared with the bar's
close as it stands on the clock of the exchange, with no time-zone shift, so the colours match the chart.
The phase depends on the day only: every stock has the same MFinal on the same day.

    python -m stock_entry.moon

fills these fields of the saved scan from data/daily_bars.csv, in seconds and without downloads.
"""
from __future__ import annotations

import logging
import math
import sys
from collections.abc import Iterable
from datetime import datetime, time, timedelta
from typing import Any

import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
BLUE, RED = "Blue", "Red"
NEW_MOON, FULL_MOON = "New Moon", "Full Moon"
COLOUR_OF = {NEW_MOON: RED, FULL_MOON: BLUE}
MOON_OF = {colour: moon for moon, colour in COLOUR_OF.items()}
BAR_CLOSE = time(15, 30)             # close of a daily NSE bar
LUNATIONS_PER_YEAR = 12.3685
DAYS_PER_YEAR = 364.25               # the indicator's own divisor of the day of the year
LUNATIONS_PER_CENTURY = 1236.85
JULIAN_DAY_OF_UNIX_EPOCH = 2440587.5
SECONDS_PER_DAY = 86400
HALF = 0.5                           # k is whole on a new moon and ends in .5 on a full moon
STEPS_BACK = 4                       # half lunations tried before the estimate: enough for any day
UNIX_EPOCH = datetime(1970, 1, 1)
EMPTY: dict[str, Any] = {"d1_mfinal": None, "d1_mfinal_at": None, "d1_mfinal_moon": None}


def empty_moon() -> dict[str, Any]:
    return dict(EMPTY)


def phase_time(k: float) -> datetime:
    """Time (UT) of the new moon (whole `k`) or full moon (`k` ending in .5) number `k` counted from 1900."""
    t = k / LUNATIONS_PER_CENTURY
    sun = math.radians(359.2242 + 29.10535608 * k - 0.0000333 * t ** 2 - 0.00000347 * t ** 3)
    moon = math.radians(306.0253 + 385.81691806 * k + 0.0107306 * t ** 2 + 0.00001236 * t ** 3)
    latitude = math.radians(21.2964 + 390.67050646 * k - 0.0016528 * t ** 2 - 0.00000239 * t ** 3)
    deviation = ((0.1734 - 0.000393 * t) * math.sin(sun) + 0.0021 * math.sin(2 * sun)
                 - 0.4068 * math.sin(moon) + 0.0161 * math.sin(2 * moon) - 0.0004 * math.sin(3 * moon)
                 + 0.0104 * math.sin(2 * latitude) - 0.0051 * math.sin(sun + moon) - 0.0074 * math.sin(sun - moon)
                 + 0.0004 * math.sin(2 * latitude + sun) - 0.0004 * math.sin(2 * latitude - sun)
                 - 0.0006 * math.sin(2 * latitude + moon) + 0.0010 * math.sin(2 * latitude - moon)
                 + 0.0005 * math.sin(sun + 2 * moon))
    julian_day = (2415020.75933 + 29.53058868 * k + 0.0001178 * t ** 2 - 0.000000155 * t ** 3
                  + 0.00033 * math.sin(math.radians(166.56) + math.radians(132.87) * t - math.radians(0.009173) * t ** 2)
                  + deviation)
    return UNIX_EPOCH + timedelta(seconds=round((julian_day - JULIAN_DAY_OF_UNIX_EPOCH) * SECONDS_PER_DAY))


def last_event(when: datetime) -> tuple[str, datetime]:
    """The latest new or full moon before `when`: (NEW_MOON or FULL_MOON, its time)."""
    estimate = (when.timetuple().tm_yday / DAYS_PER_YEAR + when.year - 1900) * LUNATIONS_PER_YEAR
    k = math.floor(estimate / HALF) * HALF + HALF        # one half lunation past the estimate, then walk back
    for _ in range(STEPS_BACK + 1):
        at = phase_time(k)
        if at < when:
            return (NEW_MOON if float(k).is_integer() else FULL_MOON), at
        k -= HALF
    raise ValueError(f"No moon phase found before {when}")   # cannot happen: the steps cover two lunations


def _close_of(day: Any) -> datetime | None:
    """Close of the daily bar of `day`; None when `day` is not a date."""
    stamp = pd.to_datetime(day, errors="coerce")
    return None if pd.isna(stamp) else datetime.combine(stamp.date(), BAR_CLOSE)


def moon_columns(days: Iterable[Any]) -> list[tuple[str | None, str | None]]:
    """(colour, mark) per bar, oldest first. The mark is NEW_MOON / FULL_MOON on the first bar of a colour
    (never on the first bar given, whose previous bar is unknown), else None."""
    found: list[tuple[str | None, str | None]] = []
    previous = None
    for day in days:
        close = _close_of(day)
        if close is None:
            found.append((None, None))
            continue
        kind, _ = last_event(close)
        colour = COLOUR_OF[kind]
        found.append((colour, kind if previous is not None and colour != previous else None))
        previous = colour
    return found


def moon_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """MFinal of the latest daily bar of `bars` (Date; oldest first): its colour, the day that colour began
    (None when it began before the first bar) and the moon that began it. Empty fields without bars."""
    if bars is None or bars.empty or "Date" not in bars.columns:
        return empty_moon()
    days = pd.to_datetime(bars["Date"], errors="coerce").dropna()
    if days.empty:
        return empty_moon()
    columns = moon_columns(days)
    colour = columns[-1][0]
    began = next((index for index in range(len(columns) - 1, -1, -1) if columns[index][1]), None)
    return {"d1_mfinal": colour,
            "d1_mfinal_at": None if began is None else days.iloc[began].strftime("%Y-%m-%d"),
            "d1_mfinal_moon": MOON_OF.get(colour)}


def safe_moon_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """moon_fields, or empty fields on any failure: a moon problem never drops the stock from the scan."""
    try:
        return moon_fields(bars)
    except Exception:
        logger.exception("Moon fields failed")
        return empty_moon()


def with_moon(records: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """New records (bars, oldest first) that also carry `mfinal` and `moon_event` of the day in `record[key]`."""
    columns = moon_columns(record.get(key) for record in records)
    return [{**record, "mfinal": colour, "moon_event": mark} for record, (colour, mark) in zip(records, columns)]


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame]) -> tuple[dict[str, Any], int]:
    """A new scan whose rows carry the moon fields of their daily bars; stocks without bars get empty fields."""
    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"])
        rows.append({**row, **safe_moon_fields(None if frame is None else frame.sort_values("Date"))})
    return {**scan, "rows": rows}, sum(1 for row in rows if row["d1_mfinal"])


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
    logger.info("MFinal (moon phase): %d of %d stocks", found, len(updated["rows"]))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
