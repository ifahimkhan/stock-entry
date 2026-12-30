"""Near PV / SPV zone: stocks whose price is inside, or just above, an active bullish SPV or PV zone.

The zones are those of the MRI marks (stock_entry/smc.py): a bullish SPV is an order block candle that
starts a fair value gap after a structure break up, a bullish PV the first fair-value-gap candle after it.
The zone is that candle's range (mri_zone_low to mri_zone_high). It is active while no later bar has
traded below its low.

Of every active bullish zone of a kind, the one nearest to the latest close is used: the close is inside
it, or above it by the smallest distance, (close - zone high) / close. A stock is "near" a zone when that
distance is NEAR_PCT or less. zone_move tells whether the price has come closer to the zone over the
latest MOVE_DAYS sessions ("Approaching"), moved away ("Leaving") or is in it ("Inside"). The noticed date
is the day the stock got near this zone: the first day of the latest unbroken run of days whose close was
within NEAR_PCT of it (not before the day the zone was confirmed).

zone_ema200 is the EMA_DAYS-day exponential average of the close and zone_above_ema200 tells whether the
latest close is above it (both empty with fewer than EMA_DAYS days of prices); the page has a checkbox
that keeps only the stocks whose listed zone lies above the average (zone low above zone_ema200).

Bullish zones only (demand under the price); bearish ones are not listed. A list to research, not a buy
signal; stock_entry/mri_zone_backtest.py replays the past days of these lists for their win rate.

Run `python -m stock_entry.mri_zones` to work the fields out again for the saved scan.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.fake_zones import fake_fields, mark_chart_zones, safe_open_fall
from stock_entry.smc import PV_BEAR, PV_BULL, SPV_BEAR, SPV_BULL
from stock_entry.store import ScanStore
from stock_entry.zone_flags import apply_to_scan as with_flags

logger = logging.getLogger(__name__)
NEAR_PCT = 1.8              # near: the close is this much above the zone's high, or less, or inside the zone
MOVE_DAYS = 5               # the approach is measured against the close this many sessions ago
EMA_DAYS = 200              # the long average of the "above 200 EMA" checkbox; it needs this many days of prices
PRICE_DECIMALS = 2
PERCENT = 100.0
SPV, PV = "SPV", "PV"
LABEL_OF = {SPV: SPV_BULL, PV: PV_BULL}
PREFIX_OF = {SPV: "spv_near", PV: "pv_near"}
ABOVE, INSIDE = "Above", "Inside"
APPROACHING, LEAVING, INSIDE_ZONE = "Approaching", "Leaving", "Inside"
REQUIRED = ("Date", "Close", "Low", "mri_signal", "mri_zone_high", "mri_zone_low", "mri_zone_bar")
ZONE_KEYS = ("date", "sessions", "high", "low", "position", "distance_pct", "move", "noticed")


def _empty_kind(prefix: str) -> dict[str, Any]:
    return {prefix: False, **{f"{prefix}_{key}": None for key in ZONE_KEYS}}


def empty_zones() -> dict[str, Any]:
    return {"zone_ema200": None, "zone_above_ema200": None, "zone_near": False, "zone_both": False, "zone_kind": None, **{f"zone_{key}": None for key in ZONE_KEYS},
            **_empty_kind(PREFIX_OF[SPV]), **_empty_kind(PREFIX_OF[PV])}


def _ema_fields(close: pd.Series) -> dict[str, Any]:
    """The EMA_DAYS-day EMA of the close and whether the latest close is above it; empty with too few days."""
    if len(close) < EMA_DAYS:
        return {}
    average = float(close.ewm(span=EMA_DAYS, adjust=False).mean().iloc[-1])
    return {"zone_ema200": round(average, PRICE_DECIMALS), "zone_above_ema200": bool(float(close.iloc[-1]) > average)}


def _distance(close: float, high: float) -> float:
    """How far `close` is above the zone's high, as a percent of the close; 0 inside the zone."""
    return max(0.0, float((close - high) / close * PERCENT))


def _nearest(frame: pd.DataFrame, label: str) -> dict[str, Any] | None:
    """The active zone of the marks `label` nearest to the latest close; None when there is none."""
    low = frame["Low"].to_numpy(dtype=float)
    close = frame["Close"].to_numpy(dtype=float)
    last = len(frame) - 1
    floor_after = np.minimum.accumulate(low[::-1])[::-1]        # lowest low from each bar to the latest one
    best = None
    for at in np.flatnonzero((frame["mri_signal"] == label).to_numpy()):
        zone_high, zone_low = float(frame["mri_zone_high"].iloc[at]), float(frame["mri_zone_low"].iloc[at])
        active = at == last or floor_after[at + 1] >= zone_low
        if not active or not (zone_low <= zone_high) or close[last] < zone_low:
            continue
        distance = _distance(close[last], zone_high)
        if best is None or distance < best["distance"] or (distance == best["distance"] and at > best["at"]):
            best = {"at": int(at), "high": zone_high, "low": zone_low, "distance": distance}
    if best is None:
        return None
    inside = bool(close[last] <= best["high"])
    before = close[max(0, last - MOVE_DAYS)]
    move = INSIDE_ZONE if inside else (APPROACHING if _distance(before, best["high"]) > best["distance"] else LEAVING)
    candle = int(frame["mri_zone_bar"].iloc[best["at"]])
    noticed = last                                             # walk back while the close was near this zone
    while noticed > best["at"] and _distance(close[noticed - 1], best["high"]) <= NEAR_PCT:
        noticed -= 1
    return {"date": pd.Timestamp(frame["Date"].iloc[candle]).strftime("%Y-%m-%d"), "sessions": last - best["at"],
            "high": round(best["high"], PRICE_DECIMALS), "low": round(best["low"], PRICE_DECIMALS),
            "position": INSIDE if inside else ABOVE, "distance_pct": round(best["distance"], PRICE_DECIMALS), "move": move,
            "noticed": pd.Timestamp(frame["Date"].iloc[noticed]).strftime("%Y-%m-%d")}


def zone_fields(bars: pd.DataFrame) -> dict[str, Any]:
    """Zone fields of the latest bar of `bars` (the analysed daily bars: Date, Close, Low and the mri_
    columns; oldest first). spv_near_* / pv_near_*: the nearest active zone of each kind; zone_*: the nearer
    of the two, when it is within NEAR_PCT. Empty fields without bars, marks or an active zone."""
    if not set(REQUIRED) <= set(bars.columns):
        return empty_zones()
    clean = bars.dropna(subset=["Close", "Low"]).reset_index(drop=True)
    if clean.empty:
        return empty_zones()
    found = {kind: _nearest(clean, LABEL_OF[kind]) for kind in (SPV, PV)}
    fields = {**empty_zones(), **_ema_fields(clean["Close"])}
    for kind, zone in found.items():
        if zone is not None:
            prefix = PREFIX_OF[kind]
            fields = {**fields, prefix: bool(zone["distance_pct"] <= NEAR_PCT), **{f"{prefix}_{key}": zone[key] for key in ZONE_KEYS}}
    near = [(zone["distance_pct"], kind) for kind, zone in found.items() if zone is not None and zone["distance_pct"] <= NEAR_PCT]
    if not near:
        return fields
    kind = min(near)[1]                                        # the nearer zone; PV when both are as near ("PV" sorts first)
    return {**fields, "zone_near": True, "zone_both": len(near) == 2, "zone_kind": kind,
            **{f"zone_{key}": found[kind][key] for key in ZONE_KEYS}}


WEEK = "W-FRI"              # a weekly bar: Monday to Friday
WEEKLY_PREFIX = "wk_"       # the weekly fields: the daily names with this in front (wk_zone_near, wk_spv_near_low ...)
PRICE_COLUMNS = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}


def weekly_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """The daily bars as weekly ones, oldest first: open of the first day, highest high, lowest low, close of
    the last day, volume added up. `Date` is the week's last trading day. The running week is the last bar,
    as far as it has got."""
    days = bars.dropna(subset=["Close"]).sort_values("Date")
    columns = {name: how for name, how in PRICE_COLUMNS.items() if name in days.columns}
    weeks = pd.to_datetime(days["Date"]).dt.to_period(WEEK)
    return days.groupby(weeks.to_numpy()).agg({"Date": "last", **columns}).reset_index(drop=True)


def weekly_zone_fields(bars: pd.DataFrame) -> dict[str, Any]:
    """The zone fields of the weekly bars of `bars` (daily: Date, Open, High, Low, Close), each name with
    WEEKLY_PREFIX in front. The same rules as the daily ones, counted in weeks: "sessions" and the move are
    weeks. The stored days are too few for a 200-week average, so there is none here: the checkbox of the
    weekly list uses the daily one (zone_ema200)."""
    from stock_entry.analysis import analyze   # here, not at the top: analysis imports this module

    fields = zone_fields(analyze(weekly_bars(bars)))
    return {f"{WEEKLY_PREFIX}{key}": value for key, value in fields.items() if "ema200" not in key}


def weekly_zone_around(low: float | None, high: float | None, weekly: dict[str, Any]) -> dict[str, Any] | None:
    """The active weekly zone that the daily zone [low, high] lies inside (its low is not under the weekly
    low, its high not above the weekly high), or None. `weekly`: the wk_ fields of the day, which carry one
    weekly zone of each kind, the active one nearest to the price; when both hold the daily zone, the
    narrower one is given. The same rule as weeklyZoneAround of web/mrizones.js."""
    if low is None or high is None or pd.isna(low) or pd.isna(high):
        return None
    around = []
    for kind in (SPV, PV):
        prefix = f"{WEEKLY_PREFIX}{PREFIX_OF[kind]}_"
        floor, top = weekly.get(f"{prefix}low"), weekly.get(f"{prefix}high")
        if floor is not None and top is not None and round(low, PRICE_DECIMALS) >= floor and round(high, PRICE_DECIMALS) <= top:
            around.append({"kind": kind, "low": floor, "high": top, "date": weekly.get(f"{prefix}date")})
    return min(around, key=lambda zone: zone["high"] - zone["low"]) if around else None


def empty_weekly_zones() -> dict[str, Any]:
    return {f"{WEEKLY_PREFIX}{key}": value for key, value in empty_zones().items() if "ema200" not in key}


def safe_weekly_zone_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """weekly_zone_fields, or empty fields on any failure: a problem here never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_weekly_zones()
    try:
        return weekly_zone_fields(bars)
    except Exception:
        logger.exception("Weekly PV / SPV zone fields failed")
        return empty_weekly_zones()


def safe_zone_fields(bars: pd.DataFrame | None) -> dict[str, Any]:
    """zone_fields, or empty fields on any failure: a zone problem never drops the stock from the scan."""
    if bars is None or bars.empty:
        return empty_zones()
    try:
        return zone_fields(bars)
    except Exception:
        logger.exception("PV / SPV zone fields failed")
        return empty_zones()


CHART_COLUMNS = ("Date", "High", "Low", "mri_signal", "mri_zone_high", "mri_zone_low", "mri_zone_bar")
KIND_OF = {SPV_BULL: (SPV, True), PV_BULL: (PV, True), SPV_BEAR: (SPV, False), PV_BEAR: (PV, False)}


def chart_zones(bars: pd.DataFrame | None) -> list[dict[str, Any]]:
    """Every SPV / PV zone of the analysed daily bars, oldest first, for the chart of the stock page.

    date: the day of the zone candle; confirmed: the day the mark was confirmed; high / low: the zone;
    end: the first later day that traded through it (a low under a bullish zone's low, a high over a bearish
    zone's high), None while the zone is active. Empty without bars, the mri_ columns or marks."""
    if bars is None or bars.empty or not set(CHART_COLUMNS) <= set(bars.columns):
        return []
    frame = bars.reset_index(drop=True)
    days = pd.to_datetime(frame["Date"]).dt.strftime("%Y-%m-%d")
    high, low = frame["High"].to_numpy(dtype=float), frame["Low"].to_numpy(dtype=float)
    zones = []
    for confirm in np.flatnonzero(frame["mri_signal"].isin(list(KIND_OF)).to_numpy()):
        row = frame.iloc[int(confirm)]
        kind, bullish = KIND_OF[row["mri_signal"]]
        top, bottom = float(row["mri_zone_high"]), float(row["mri_zone_low"])
        later = (low[confirm + 1:] < bottom) if bullish else (high[confirm + 1:] > top)
        through = np.flatnonzero(later)
        zones.append({
            "kind": kind, "bullish": bullish, "date": days.iloc[int(row["mri_zone_bar"])], "confirmed": days.iloc[int(confirm)],
            "high": round(top, PRICE_DECIMALS), "low": round(bottom, PRICE_DECIMALS),
            "end": days.iloc[int(confirm) + 1 + int(through[0])] if len(through) else None,
        })
    return zones


def safe_chart_zones(bars: pd.DataFrame | None) -> list[dict[str, Any]]:
    """chart_zones, or no zones on any failure: the stock page must still open."""
    try:
        return chart_zones(bars)
    except Exception:
        logger.exception("PV / SPV zones of the chart failed")
        return []


def safe_fake_fields(zones: dict[str, Any], analyzed: pd.DataFrame | None, symbol: str) -> dict[str, Any]:
    """The Fake marks (stock_entry/fake_zones.py) of the daily `zones` (zone_fields) of the analysed bars."""
    fall = safe_open_fall(analyzed, symbol)
    return fake_fields(zones, mark_chart_zones(safe_chart_zones(analyzed), fall) if fall else [], fall)


def apply_to_scan(scan: dict[str, Any], frames: dict[str, pd.DataFrame]) -> tuple[dict[str, Any], int]:
    """A new scan whose rows carry the zone fields of their daily bars and of their weekly bars (wk_);
    stocks without bars get empty fields."""
    from stock_entry.analysis import analyze   # here, not at the top: analysis imports this module

    rows = []
    for row in scan["rows"]:
        frame = frames.get(row["ticker"])
        try:
            analyzed = None if frame is None or frame.empty else analyze(frame.sort_values("Date"))
        except (ValueError, KeyError, TypeError):
            logger.exception("Analysis failed for %s", row["ticker"])
            analyzed = None
        zones = safe_zone_fields(analyzed)
        rows.append({**row, **zones, **safe_fake_fields(zones, analyzed, row["ticker"]), **safe_weekly_zone_fields(frame)})
    return {**scan, "rows": rows}, sum(1 for row in rows if row["zone_near"])


def run(settings: Settings) -> int:
    store = ScanStore(settings.scan_path)
    scan = store.load()
    if scan is None:
        logger.error("No saved scan at %s: run a scan first", settings.scan_path)
        return 1
    if not settings.daily_bars_path.is_file():
        logger.error("%s not found", settings.daily_bars_path)
        return 1
    frames = read_store(settings.daily_bars_path)
    updated, found = apply_to_scan(scan, frames)
    store.save(with_flags(updated, frames))                    # the flags belong to the zones just written
    logger.info("Near a PV / SPV zone: %d of %d stocks", found, len(updated["rows"]))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
