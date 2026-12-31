"""Fake PV / SPV zones: bullish zones that the open fall under the future line is expected to trade through.

The mirror of the Future entry (stock_entry/future_line.py), downwards:
  cross          the close is under the future line, the close of the day before was on or above it
  confirmation   the very next candle closes under the low of that crossover candle; without it there is no fall
  fall before    from the highest high of the MOVE_DAYS sessions before the crossover candle to the low of the
                 candle just before it; the crossover candle itself is not part of it
  target         the close of the crossover candle minus the same distance

A bullish zone is fake when the target lies under its low (price is expected to go through it) and, since the
confirmation, a close came within NEAR_ATR average true ranges (ATR 14, Wilder's average as on TradingView) of that low. It then stays marked until
the fall is over: a low has touched the target, a high went over the start of the fall, or a close was back above
that day's line. A zone still far from the price is not marked.

Why the distance: of the past zones the target passed, 61% were traded through within 20 sessions; of those marked
with this limit 81% (2025: 79%, 2026: 82%). Zones as near to the price without such a fall broke as often, so the
mark says that a zone is about to be tested and will probably break, not that the future line found it.

An expectation, not a certainty: a zone marked fake can hold, and one without the mark can break.
"""
from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.future_line import COMPARE_DECIMALS, MOVE_DAYS, PERIOD, line_values
from stock_entry.special_sessions import with_special_sessions

logger = logging.getLogger(__name__)
FAKE = "Fake"
NEAR_ATR = 1.0          # a zone is marked once a close is this many ATRs above its low, or less
ATR_DAYS = 14
PRICE_DECIMALS = 2
REQUIRED = ("Date", "High", "Low", "Close")
ZONE_PREFIXES = ("zone", "spv_near", "pv_near")   # the daily zones of a scan row (stock_entry/mri_zones.py)


def empty_fake_fields() -> dict[str, Any]:
    return {**{f"{prefix}_fake": None for prefix in ZONE_PREFIXES}, "zone_fall_cross": None, "zone_fall_target": None}


def _average_true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    before = np.concatenate([close[:1], close[:-1]])
    ranges = np.maximum(high - low, np.maximum(np.abs(high - before), np.abs(low - before)))
    return pd.Series(ranges).ewm(alpha=1 / ATR_DAYS, adjust=False).mean().to_numpy()


def _fall_from(cross: int, high: np.ndarray, low: np.ndarray, close: np.ndarray, line: np.ndarray) -> dict[str, Any] | None:
    """The fall of the crossover candle at `cross`, or None when it was not confirmed or is over."""
    if cross + 1 >= len(close) or close[cross + 1] >= low[cross]:
        return None
    start, end = float(high[max(0, cross - MOVE_DAYS):cross].max()), float(low[cross - 1])
    target = round(float(close[cross]) - (start - end), COMPARE_DECIMALS)
    since = slice(cross + 1, None)
    if (low[since] <= target).any() or (high[since] > start).any() or (close[since] > line[since]).any():
        return None
    return {"cross": cross, "start": start, "end": end, "target": target}


def open_fall(bars: pd.DataFrame) -> dict[str, Any] | None:
    """The confirmed fall that is still open on the latest bar of `bars` (oldest first): cross (day of the
    crossover candle), start, end and target; reach: for each day since the confirmation the lowest zone low
    that is near its close (close - NEAR_ATR ATRs). None when there is none."""
    if not set(REQUIRED) <= set(bars.columns):
        return None
    clean = bars.dropna(subset=["High", "Low", "Close"])
    if len(clean) < PERIOD + 3:   # the cross needs the line on two days, the confirmation one more
        return None
    high, low, close, line = (np.round(values.to_numpy(dtype=float), COMPARE_DECIMALS)
                              for values in (clean["High"], clean["Low"], clean["Close"], line_values(clean)))
    crosses = np.flatnonzero((close[1:] < line[1:]) & (close[:-1] >= line[:-1])) + 1
    found = next((fall for fall in (_fall_from(int(cross), high, low, close, line) for cross in crosses[::-1]) if fall), None)
    if found is None:
        return None
    days = pd.to_datetime(clean["Date"]).dt.strftime("%Y-%m-%d").tolist()
    atr = _average_true_range(high, low, close)
    reach = {days[at]: round(float(close[at] - NEAR_ATR * atr[at]), COMPARE_DECIMALS) for at in range(found["cross"] + 1, len(days))}
    return {"cross": days[found["cross"]], "reach": reach,
            **{key: round(found[key], PRICE_DECIMALS) for key in ("start", "end", "target")}}


def is_fake(zone: dict[str, Any], fall: dict[str, Any] | None) -> bool:
    """Whether `zone` (one of chart_zones) is fake under `fall` (open_fall). Only the days count on which the zone
    was confirmed and not yet traded through; one that broke after it was marked stays marked."""
    if fall is None or not zone["bullish"] or fall["target"] >= zone["low"]:
        return False
    return any(lowest <= zone["low"] for day, lowest in fall["reach"].items()
               if day >= zone["confirmed"] and (zone["end"] is None or day < zone["end"]))


def safe_open_fall(bars: pd.DataFrame | None, symbol: str) -> dict[str, Any] | None:
    """open_fall with the special sessions of `symbol`, or None on any failure: it never drops a stock."""
    if bars is None or bars.empty:
        return None
    try:
        return open_fall(with_special_sessions(symbol, bars))
    except Exception:
        logger.exception("Open fall of %s failed", symbol)
        return None


def mark_chart_zones(zones: list[dict[str, Any]], fall: dict[str, Any] | None) -> list[dict[str, Any]]:
    """`zones` (chart_zones), each with `fake`: is_fake under the open fall."""
    return [{**zone, "fake": is_fake(zone, fall)} for zone in zones]


def _was_fake(zone: dict[str, Any], bars: pd.DataFrame, days: pd.Series) -> bool:
    if zone.get("fake") or not zone["bullish"] or zone["end"] is None:
        return False
    return is_fake(zone, open_fall(bars[days < zone["end"]]))


def mark_past_fakes(zones: list[dict[str, Any]], bars: pd.DataFrame | None, symbol: str) -> list[dict[str, Any]]:
    """`zones` (mark_chart_zones), each with `was_fake`: it carried the mark on the day before it broke, by a fall
    that is over now. For the chart only, so that a broken fake zone does not disappear from it. False on any failure."""
    unmarked = [{**zone, "was_fake": False} for zone in zones]
    if bars is None or bars.empty:
        return unmarked
    try:
        full = with_special_sessions(symbol, bars)
        days = pd.to_datetime(full["Date"]).dt.strftime("%Y-%m-%d")
        return [{**zone, "was_fake": _was_fake(zone, full, days)} for zone in zones]
    except Exception:
        logger.exception("Past fake zones of %s failed", symbol)
        return unmarked


def fake_fields(row: dict[str, Any], chart: list[dict[str, Any]], fall: dict[str, Any] | None) -> dict[str, Any]:
    """Scan fields: <zone>_fake ("Fake" or None) for each daily zone of `row` (zone_fields), taken from the same zone
    in `chart` (mark_chart_zones), and the fall."""
    if fall is None:
        return empty_fake_fields()
    marked = {(zone["kind"], zone["date"], zone["low"]) for zone in chart if zone["fake"]}
    kinds = {"zone": row.get("zone_kind"), "spv_near": "SPV", "pv_near": "PV"}
    marks = {f"{prefix}_fake": FAKE if (kinds[prefix], row.get(f"{prefix}_date"), row.get(f"{prefix}_low")) in marked else None
             for prefix in ZONE_PREFIXES}
    return {**marks, "zone_fall_cross": fall["cross"], "zone_fall_target": fall["target"]}
