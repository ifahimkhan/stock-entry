"""Liquidity of a stock: how much of it trades in a day, in rupees.

liq_value_cr is the average of Close x Volume over the latest LIQUIDITY_DAYS sessions, in crore rupees;
liq_high is True at HIGH_LIQUIDITY_CR or more. Empty with fewer sessions than that, or when one of them
has no usable close or volume.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

LIQUIDITY_DAYS = 20          # sessions the daily traded value is averaged over
HIGH_LIQUIDITY_CR = 50.0     # average daily traded value, in crore rupees, from which a stock is "high liquidity"
RUPEES_PER_CRORE = 1e7
VALUE_DECIMALS = 2


def empty_liquidity() -> dict[str, Any]:
    return {"liq_value_cr": None, "liq_volume": None, "liq_high": None}


def liquidity_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """liq_* fields of the latest LIQUIDITY_DAYS sessions of `bars` (daily bars with Close and Volume, oldest first)."""
    if bars is None or not {"Close", "Volume"} <= set(bars.columns):
        return empty_liquidity()
    # the latest sessions as they are: a session without a usable close or volume leaves the fields empty,
    # it is not replaced by an older one
    latest = bars[["Close", "Volume"]].apply(pd.to_numeric, errors="coerce").tail(LIQUIDITY_DAYS)
    if len(latest) < LIQUIDITY_DAYS or not bool((np.isfinite(latest) & (latest >= 0)).all().all()):
        return empty_liquidity()
    value = float((latest["Close"] * latest["Volume"]).mean()) / RUPEES_PER_CRORE
    return {"liq_value_cr": round(value, VALUE_DECIMALS), "liq_volume": int(round(float(latest["Volume"].mean()))),
            "liq_high": bool(value >= HIGH_LIQUIDITY_CR)}
