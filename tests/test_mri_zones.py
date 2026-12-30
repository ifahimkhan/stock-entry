"""Near PV / SPV zone: stocks whose price is inside or just above an active bullish SPV or PV zone."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import pytest

from stock_entry.fake_zones import empty_fake_fields
from stock_entry.mri_zones import (APPROACHING, EMA_DAYS, chart_zones, INSIDE_ZONE, LEAVING, NEAR_PCT, PV, SPV, empty_zones, safe_zone_fields,
                                   zone_fields)
from stock_entry.smc import PV_BULL, SPV_BEAR, SPV_BULL

pytestmark = pytest.mark.unit


def frame(closes: list[float], marks: dict[int, tuple[str, float, float]], lows: dict[int, float] | None = None) -> pd.DataFrame:
    """Bars with the given closes (low = close - 1, high = close + 1); marks: confirm bar -> (label, zone high, zone low)."""
    data = pd.DataFrame({"Date": pd.bdate_range("2026-01-01", periods=len(closes)), "Close": closes})
    data["High"], data["Low"] = data["Close"] + 1, data["Close"] - 1
    for at, low in (lows or {}).items():
        data.loc[at, "Low"] = low
    data["mri_signal"], data["mri_zone_high"], data["mri_zone_low"], data["mri_zone_bar"] = "", float("nan"), float("nan"), float("nan")
    for at, (label, high, low) in marks.items():
        data.loc[at, ["mri_signal", "mri_zone_high", "mri_zone_low", "mri_zone_bar"]] = [label, high, low, at - 1]
    return data


FALL = [120.0, 118.0, 116.0, 114.0, 112.0, 110.0, 108.0, 106.0, 104.0, 102.0]


def test_a_price_just_above_an_active_zone_is_near_it() -> None:
    found = zone_fields(frame(FALL, {2: (SPV_BULL, 100.5, 96.0)}))
    assert (found["zone_near"], found["zone_kind"], found["zone_position"]) == (True, SPV, "Above")
    assert (found["zone_high"], found["zone_low"], found["zone_date"], found["zone_sessions"]) == (100.5, 96.0, "2026-01-02", 7)
    assert found["zone_distance_pct"] == round((102.0 - 100.5) / 102.0 * 100, 2) and found["zone_move"] == APPROACHING
    assert found["spv_near"] is True and found["pv_near"] is False and set(found) == set(empty_zones())
    # noticed: the first day of the latest run of days near this zone (104 was 3.37% above it, 102 is 1.47%)
    assert found["zone_noticed"] == found["spv_near_noticed"] == "2026-01-14"
    longer = zone_fields(frame(FALL + [101.5, 102.2, 102.0], {2: (SPV_BULL, 100.5, 96.0)}))
    assert longer["zone_noticed"] == "2026-01-14"                     # still the same run: every day since was near
    again = zone_fields(frame(FALL + [104.0, 102.0], {2: (SPV_BULL, 100.5, 96.0)}))
    assert again["zone_noticed"] == "2026-01-16"                      # it left (104) and came back: noticed again
    far = zone_fields(frame([value + 10 for value in FALL], {2: (SPV_BULL, 100.0, 96.0)}))
    assert far["zone_near"] is False and far["spv_near_distance_pct"] > NEAR_PCT        # the distance is still told
    assert NEAR_PCT == 1.8
    above = zone_fields(frame(FALL, {2: (SPV_BULL, 100.0, 96.0)}))                      # 1.96% above: already too far up
    assert above["zone_near"] is False and above["spv_near"] is False and above["spv_near_distance_pct"] == 1.96


def test_inside_a_zone_and_moving_away_from_it() -> None:
    inside = zone_fields(frame(FALL[:-1] + [99.0], {2: (PV_BULL, 100.0, 97.5)}))
    assert (inside["zone_kind"], inside["zone_position"], inside["zone_distance_pct"], inside["zone_move"]) == (PV, "Inside", 0.0, INSIDE_ZONE)
    rising = [100.5, 100.6, 100.8, 101.0, 101.2, 101.4, 101.6, 101.8, 102.0, 102.2]
    left = zone_fields(frame(rising, {1: (SPV_BULL, 100.4, 96.0)}))
    assert (left["zone_move"], left["zone_noticed"]) == (LEAVING, "2026-01-02")   # near since the zone was confirmed


def test_a_zone_that_was_traded_through_or_is_bearish_does_not_count() -> None:
    broken = zone_fields(frame(FALL, {2: (SPV_BULL, 100.0, 96.0)}, lows={5: 95.0}))
    assert broken == empty_zones() and broken["zone_near"] is False
    assert zone_fields(frame(FALL, {2: (SPV_BEAR, 100.0, 96.0)})) == empty_zones()
    assert zone_fields(frame(FALL, {})) == empty_zones()
    assert zone_fields(frame(FALL, {2: (SPV_BULL, 100.0, 96.0)}).drop(columns="mri_signal")) == empty_zones()


def test_the_nearest_zone_of_each_kind_is_used() -> None:
    marks = {1: (SPV_BULL, 80.0, 76.0), 2: (SPV_BULL, 100.5, 97.0), 3: (PV_BULL, 100.2, 95.0)}
    found = zone_fields(frame(FALL, marks))
    assert (found["spv_near_high"], found["pv_near_high"], found["zone_kind"], found["zone_high"]) == (100.5, 100.2, SPV, 100.5)
    assert found["spv_near"] is True and found["pv_near"] is True and found["zone_both"] is True
    assert found["pv_near_distance_pct"] == round((102.0 - 100.2) / 102.0 * 100, 2)


def test_a_failure_never_drops_the_stock_and_the_scan_gets_the_fields(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry import mri_zones
    from stock_entry.analysis import analyze, build_row
    from stock_entry.config import Settings
    from stock_entry.tickers import Ticker
    from stock_entry.zone_flags import WEEKLY_ZONE_PREFIXES, ZONE_PREFIXES

    assert safe_zone_fields(None) == empty_zones() and safe_zone_fields(pd.DataFrame()) == empty_zones()
    days = pd.bdate_range("2025-01-01", periods=260)
    prices = pd.DataFrame({"Date": days, "Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1000.0})
    assert build_row(Ticker("A.NS"), analyze(prices))["zone_near"] is False
    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    assert mri_zones.run(settings) == 1
    settings.scan_path.write_text(json.dumps({"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}), encoding="utf-8")
    assert mri_zones.run(settings) == 1
    prices.assign(Ticker="A.NS")[["Ticker", "Date", "Open", "High", "Low", "Close", "Volume"]].to_csv(settings.daily_bars_path, index=False)
    assert mri_zones.run(settings) == 0
    rows = json.loads(settings.scan_path.read_text(encoding="utf-8"))["rows"]
    assert rows[0]["zone_near"] is False and rows[1] == {"ticker": "B.NS", **empty_zones(), **empty_fake_fields(), **mri_zones.empty_weekly_zones(),
                                                                      **{f"{zone}_{key}": None for zone in (*ZONE_PREFIXES, *WEEKLY_ZONE_PREFIXES) for key in ("flag_count", "flags")}}
    monkeypatch.setattr(mri_zones, "zone_fields", lambda bars: 1 / 0)
    assert safe_zone_fields(prices) == empty_zones()


def test_the_200_day_ema_and_whether_the_close_is_above_it() -> None:
    rising = zone_fields(frame([100.0 + day * 0.5 for day in range(EMA_DAYS + 20)], {}))
    assert rising["zone_above_ema200"] is True and 100.0 < rising["zone_ema200"] < rising_close(EMA_DAYS + 20)
    falling = zone_fields(frame([300.0 - day * 0.5 for day in range(EMA_DAYS + 20)], {}))
    assert falling["zone_above_ema200"] is False and falling["zone_ema200"] > 300.0 - (EMA_DAYS + 19) * 0.5
    flat = zone_fields(frame([100.0] * EMA_DAYS, {}))
    assert flat["zone_ema200"] == 100.0 and flat["zone_above_ema200"] is False   # on the line is not above it


def rising_close(days: int) -> float:
    return 100.0 + (days - 1) * 0.5


def test_fewer_than_200_days_give_no_200_day_ema() -> None:
    short = zone_fields(frame([100.0 + day for day in range(EMA_DAYS - 1)], {}))
    assert short["zone_ema200"] is None and short["zone_above_ema200"] is None
    assert empty_zones()["zone_ema200"] is None and empty_zones()["zone_above_ema200"] is None


def test_chart_zones_list_every_zone_with_the_day_it_was_traded_through() -> None:
    #        0    1    2    3    4    5    6    7
    closes = [100, 101, 102, 110, 111, 112, 113, 114]
    bars = frame(closes, {3: (SPV_BULL, 103.0, 100.5), 5: (PV_BULL, 112.0, 110.0), 6: (SPV_BEAR, 115.0, 113.5)},
                 lows={7: 109.0})   # the last day trades under the PV zone's low, not under the SPV zone's
    spv, pv, bear = chart_zones(bars)
    day = lambda at: bars["Date"].iloc[at].strftime("%Y-%m-%d")   # noqa: E731
    assert spv == {"kind": SPV, "bullish": True, "date": day(2), "confirmed": day(3), "high": 103.0, "low": 100.5, "end": None}
    assert pv == {"kind": PV, "bullish": True, "date": day(4), "confirmed": day(5), "high": 112.0, "low": 110.0, "end": day(7)}
    assert bear["kind"] == SPV and bear["bullish"] is False and bear["end"] is None   # no later high above 115


def test_chart_zones_are_empty_without_marks_or_columns() -> None:
    assert chart_zones(frame([100.0, 101.0, 102.0], {})) == []
    assert chart_zones(pd.DataFrame({"Date": [], "Close": []})) == []
    assert chart_zones(None) == []
