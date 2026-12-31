"""The calculation behind the Fake marks (stock_entry/fake_zones.py) as days and prices, for the daily chart.

Only numbers: web/fakeplot.js draws them. tradingview/kzf.pine draws the same steps on TradingView.
"""
from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.fake_zones import PRICE_DECIMALS, _average_true_range
from stock_entry.future_line import COMPARE_DECIMALS, MOVE_DAYS, line_values
from stock_entry.special_sessions import with_special_sessions

logger = logging.getLogger(__name__)


def _price(value: float) -> float:
    return round(float(value), PRICE_DECIMALS)


def _marked_on(zone: dict[str, Any], fall: dict[str, Any]) -> str:
    """The first day `zone` was marked fake: the day rule of fake_zones.is_fake."""
    return next(day for day, lowest in fall["reach"].items()
                if day >= zone["confirmed"] and (zone["end"] is None or day < zone["end"]) and lowest <= zone["low"])


def chart_plot(bars: pd.DataFrame, zones: list[dict[str, Any]], fall: dict[str, Any] | None) -> dict[str, Any] | None:
    """The steps for the chart, or None when no zone is fake. `zones`: mark_chart_zones; `fall`: open_fall of `bars`.

    start, end: the fall before the crossover candle; cross, confirmed: the two candles; move: the length of the
    fall; target: that length under the crossover close; marks: one per fake zone, with the day it was marked, how
    far that close was above its low, the ATR of that day, and the day it broke (None while it holds)."""
    fakes = [zone for zone in zones if zone.get("fake")]
    if fall is None or not fakes:
        return None
    clean = bars.dropna(subset=["High", "Low", "Close"])
    days = pd.to_datetime(clean["Date"]).dt.strftime("%Y-%m-%d").tolist()
    high, low, close = (np.round(clean[name].to_numpy(dtype=float), COMPARE_DECIMALS) for name in ("High", "Low", "Close"))
    line, atr, at = line_values(clean).to_numpy(dtype=float), _average_true_range(high, low, close), {day: i for i, day in enumerate(days)}
    cross = at[fall["cross"]]
    first = max(0, cross - MOVE_DAYS)
    start = first + int(high[first:cross].argmax())

    def mark(zone: dict[str, Any]) -> dict[str, Any]:
        day = _marked_on(zone, fall)
        broke = at.get(zone["end"])
        return {"kind": zone["kind"], "low": zone["low"], "high": zone["high"], "date": day,
                "close": _price(close[at[day]]), "above": _price(close[at[day]] - zone["low"]), "atr": _price(atr[at[day]]),
                "broke": None if broke is None else {"date": zone["end"], "low": _price(low[broke])}}

    return {"start": {"date": days[start], "price": _price(high[start])},
            "end": {"date": days[cross - 1], "price": _price(low[cross - 1])},
            "cross": {"date": days[cross], "close": _price(close[cross]), "low": _price(low[cross]), "line": _price(line[cross])},
            "confirmed": {"date": days[cross + 1], "close": _price(close[cross + 1])},
            "move": _price(high[start] - low[cross - 1]), "target": fall["target"], "marks": [mark(zone) for zone in fakes]}


def safe_chart_plot(bars: pd.DataFrame | None, symbol: str, zones: list[dict[str, Any]], fall: dict[str, Any] | None) -> dict[str, Any] | None:
    """chart_plot with the special sessions of `symbol`, or None on any failure: the stock page must still open."""
    if bars is None or bars.empty:
        return None
    try:
        return chart_plot(with_special_sessions(symbol, bars), zones, fall)
    except Exception:
        logger.exception("Fake plot of %s failed", symbol)
        return None
