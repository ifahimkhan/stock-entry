"""Daily in Weekly: the stocks whose daily SPV / PV zone sits in an active weekly SPV or PV zone.

A daily zone counts when MIN_OVERLAP of its height or more lies inside an active weekly zone, and the latest
close is near (inside, or NEAR_PCT or less above the high of) the daily zone or that weekly zone. The same
rules as nestedZone of web/nestedzones.js. Both read the zone fields of stock_entry/mri_zones.py, which carry one
daily and one weekly zone of each kind: the active one nearest to the price.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from stock_entry.mri_zones import NEAR_PCT, PREFIX_OF, PV, SPV, WEEKLY_PREFIX

MIN_OVERLAP = 0.8           # this part of the daily zone's height, or more, lies inside the weekly zone
ROUNDING = 1e-9             # so that exactly MIN_OVERLAP is not lost to floating point


def _missing(*values: Any) -> bool:
    return any(value is None or pd.isna(value) for value in values)


def overlap_share(low: float, high: float, floor: float, top: float) -> float:
    """The part (0 to 1) of the daily zone [low, high] that lies inside the weekly zone [floor, top]."""
    if high <= low:                                            # a candle without a range: in it or not
        return 1.0 if floor <= low <= top else 0.0
    return max(0.0, min(high, top) - max(low, floor)) / (high - low)


def weekly_zone_around(low: float | None, high: float | None, distance: float | None,
                       weekly: dict[str, Any]) -> dict[str, Any] | None:
    """The active weekly zone the daily zone [low, high] sits in, or None. `distance`: the close above the daily
    zone's high in %; when that is not near, only a weekly zone the close is near to counts. `weekly`: the wk_
    fields of the day. When both weekly zones count, the narrower one is given."""
    if _missing(low, high, distance):
        return None
    around = []
    for kind in (SPV, PV):
        prefix = f"{WEEKLY_PREFIX}{PREFIX_OF[kind]}_"
        floor, top, away = (weekly.get(f"{prefix}{key}") for key in ("low", "high", "distance_pct"))
        if _missing(floor, top, away) or min(distance, away) > NEAR_PCT:
            continue
        share = overlap_share(low, high, floor, top)
        if share + ROUNDING >= MIN_OVERLAP:
            around.append({"kind": kind, "low": floor, "high": top, "date": weekly.get(f"{prefix}date"),
                           "distance": away, "overlap": share})
    return min(around, key=lambda zone: zone["high"] - zone["low"]) if around else None


def nested_zone(fields: dict[str, Any], kinds: tuple[str, ...]) -> dict[str, Any] | None:
    """The daily zone of `kinds` the Daily in Weekly list shows: of the ones that sit in a weekly zone, the
    nearest to the close (PV when both are as near), with that weekly zone as `around`. `fields`: the daily and
    weekly zone fields of the day. None when the stock is not listed."""
    found = []
    for kind in kinds:
        low, high, distance = (fields.get(f"{PREFIX_OF[kind]}_{key}") for key in ("low", "high", "distance_pct"))
        around = weekly_zone_around(low, high, distance, fields)
        if around is not None:
            found.append({"kind": kind, "low": low, "high": high, "distance": distance, "around": around})
    return min(found, key=lambda zone: (zone["distance"], zone["kind"])) if found else None
