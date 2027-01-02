"""The weekly SPV / PV zones as every past day saw them, for the replay of the Daily in Weekly list.

The live list builds the weekly bars from the days up to today, the running week as far as it has got
(mri_zones.weekly_zone_fields). Doing that for every past day takes hours. The marks never change with later
bars, so one analysis of the whole weeks gives every zone confirmed in a closed week; only a mark that the
running week itself confirms needs an analysis of its own, and only on the few days its bar could confirm one.
tests/test_nested_zones.py checks the result against the live fields day by day.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from stock_entry.mri_zones import LABEL_OF, PERCENT, PREFIX_OF, PRICE_DECIMALS, PV, SPV, WEEK, WEEKLY_PREFIX, weekly_bars
from stock_entry.signals import clean_bars
from stock_entry.smc import BULLISH, GAP_CONFIRM_BARS, INTERNAL_LENGTH, NONE, _level_series, _pivots, smc_columns

MIN_WEEKS = 3               # smc_columns gives no marks with fewer bars
GAP_BARS = 2                # from the first candle of a gap to its third
KIND_OF_LABEL = {label: kind for kind, label in LABEL_OF.items()}


def _zone(row: Any, kind: str, at: int, dates: list[str]) -> dict[str, Any]:
    return {"kind": kind, "at": at, "high": float(row.mri_zone_high), "low": float(row.mri_zone_low),
            "date": dates[int(row.mri_zone_bar)]}


def _running_week(days: pd.DataFrame, weeks: np.ndarray) -> pd.DataFrame:
    """Per day, the bar of its week as it stood at that day's close."""
    grouped = days.groupby(weeks)
    return pd.DataFrame({"Open": grouped["Open"].transform("first"), "High": grouped["High"].cummax(),
                         "Low": grouped["Low"].cummin(), "Close": days["Close"]})


def _can_confirm(bar: Any, closed: pd.DataFrame, level: float, gap_since: bool, broke_lately: bool) -> bool:
    """Whether `bar`, the running week after the `closed` ones, could confirm a bullish mark. A mark needs a
    break of a pivot high and a bullish gap (smc._marks), and the running week must bring one of them: its close
    crosses the last pivot high (`level`, or the one this very bar confirms) with a gap now or since that high
    (`gap_since`), or it completes a gap after a break of the last weeks (`broke_lately`). Never False for a bar
    that does confirm one; True for some that do not."""
    first_high, before = float(closed["High"].iloc[-2]), closed.iloc[-1]
    gap = bar.Low > first_high and before["Close"] > first_high and before["Close"] > before["Open"]
    pivot = float(closed["High"].iloc[-INTERNAL_LENGTH]) if len(closed) >= INTERNAL_LENGTH else np.nan
    crosses = before["Close"] <= level and bar.Close > np.fmin(level, pivot)         # a comparison with NaN is False
    return bool((crosses and (gap or gap_since)) or (gap and broke_lately))


def _confirmed_by(bar: Any, closed: pd.DataFrame, dates: list[str]) -> list[dict[str, Any]]:
    """The bullish zone that the running week `bar` confirms, if any."""
    running = pd.DataFrame([{name: getattr(bar, name) for name in ("Open", "High", "Low", "Close")}])
    last = smc_columns(pd.concat([closed, running], ignore_index=True)).iloc[-1]
    kind = KIND_OF_LABEL.get(last["mri_signal"])
    return [_zone(last, kind, len(closed), dates)] if kind and last["mri_zone_low"] <= last["mri_zone_high"] else []


def _nearest_fields(zones: list[dict[str, Any]], close: float) -> dict[str, Any]:
    """The wk_ fields of the nearest of the active `zones` of each kind (the newer one when as near)."""
    fields: dict[str, Any] = {}
    for kind in (SPV, PV):
        near = [(max(0.0, (close - zone["high"]) / close * PERCENT), -zone["at"], zone) for zone in zones if zone["kind"] == kind]
        if not near:
            continue
        distance, _, zone = min(near, key=lambda item: item[:2])
        prefix = f"{WEEKLY_PREFIX}{PREFIX_OF[kind]}_"
        fields = {**fields, f"{prefix}low": round(zone["low"], PRICE_DECIMALS), f"{prefix}high": round(zone["high"], PRICE_DECIMALS),
                  f"{prefix}date": zone["date"], f"{prefix}distance_pct": round(distance, PRICE_DECIMALS)}
    return fields


def weekly_zones_by_day(days: pd.DataFrame) -> list[dict[str, Any]]:
    """Per row of `days` (daily bars with prices, oldest first): low, high, date and distance_pct of the nearest
    active weekly zone of each kind under the names of the live fields (wk_spv_near_low ...), without hindsight.
    A kind without an active zone has no fields."""
    if days.empty:
        return []
    weeks = clean_bars(weekly_bars(days))
    prices = weeks[["Open", "High", "Low", "Close"]].astype(float)
    week_of_day = pd.to_datetime(days["Date"]).dt.to_period(WEEK).to_numpy()
    week_of_bar = pd.to_datetime(weeks["Date"]).dt.to_period(WEEK).to_numpy()
    dates = [day.strftime("%Y-%m-%d") for day in pd.to_datetime(weeks["Date"])]
    marks = smc_columns(prices)
    closed_zones = [_zone(row, KIND_OF_LABEL[row.mri_signal], at, dates) for at, row in enumerate(marks.itertuples(index=False))
                    if row.mri_signal in KIND_OF_LABEL and row.mri_zone_low <= row.mri_zone_high]
    high, low, close = (prices[name].to_numpy() for name in ("High", "Low", "Close"))
    levels, pivot_bars = _level_series(_pivots(high, low, INTERNAL_LENGTH), len(prices), True)
    gaps = np.flatnonzero((marks["smc_fvg"] == BULLISH).to_numpy())      # the third candle of each bullish gap
    breaks = np.flatnonzero((marks["smc_event"] != NONE).to_numpy())

    found = []
    for bar, week in zip(_running_week(days, week_of_day).itertuples(index=False), week_of_day, strict=True):
        count = int(np.searchsorted(week_of_bar, week))        # the weeks closed before this day's
        # a flat bar at the last close is a filler: clean_bars drops it, as the live list does
        filler = count > 0 and bar.Open == bar.High == bar.Low == bar.Close == close[count - 1]
        floor = np.inf if filler else bar.Low
        active = [zone for zone in closed_zones if zone["at"] < count and bar.Close >= zone["low"]
                  and min(floor, low[zone["at"] + 1:count].min(initial=np.inf)) >= zone["low"]]
        if not filler and count + 1 >= MIN_WEEKS:
            closed = prices.iloc[:count]
            gap_since = bool(((gaps < count) & (gaps >= pivot_bars[count - 1] + GAP_BARS)).any())
            broke_lately = bool(((breaks < count) & (breaks >= count - GAP_CONFIRM_BARS)).any())
            if _can_confirm(bar, closed, levels[count - 1], gap_since, broke_lately):
                active = [*active, *(zone for zone in _confirmed_by(bar, closed, dates) if bar.Close >= zone["low"])]
        found.append(_nearest_fields(active, float(bar.Close)))
    return found
