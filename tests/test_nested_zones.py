"""Daily in Weekly: which daily zones count as nested in a weekly one, live and replayed without hindsight."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from stock_entry import mri_zone_backtest as backtest
from stock_entry.analysis import analyze
from stock_entry.mri_zones import (NEAR_PCT, PREFIX_OF, PV, SPV, WEEKLY_PREFIX, empty_weekly_zones, safe_weekly_zone_fields,
                                   zone_fields)
from stock_entry.nested_zones import nested_zone, overlap_share, weekly_zone_around
from stock_entry.weekly_zone_days import weekly_zones_by_day

pytestmark = pytest.mark.unit
NEAR_KEYS = [f"{WEEKLY_PREFIX}{PREFIX_OF[kind]}_{key}" for kind in (SPV, PV) for key in ("low", "high", "date", "distance_pct")]


def weekly(**over: Any) -> dict[str, Any]:
    return {**empty_weekly_zones(), "wk_spv_near_low": 95.0, "wk_spv_near_high": 110.0, "wk_spv_near_date": "2026-04-02",
            "wk_spv_near_distance_pct": 5.0, "wk_pv_near_low": 99.0, "wk_pv_near_high": 104.0, "wk_pv_near_date": "2026-11-13",
            "wk_pv_near_distance_pct": 5.0, **over}


def walk(days: int = 420, seed: int = 1) -> pd.DataFrame:
    """Daily bars of a random walk: enough structure breaks and gaps for SPV and PV marks."""
    random = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(random.normal(0.001, 0.025, days)))
    opening = np.concatenate(([100.0], close[:-1])) * np.exp(random.normal(0, 0.008, days))
    high = np.maximum(opening, close) * (1 + random.uniform(0, 0.01, days))
    low = np.minimum(opening, close) * (1 - random.uniform(0, 0.01, days))
    return pd.DataFrame({"Date": pd.bdate_range("2025-01-06", periods=days), "Open": opening, "High": high, "Low": low,
                         "Close": close, "Volume": 1000.0})


@pytest.mark.parametrize(("low", "high", "share"), [
    (100.0, 104.0, 1.0), (94.0, 104.0, 0.9), (90.0, 100.0, 0.5), (111.0, 115.0, 0.0), (96.0, 96.0, 1.0), (94.0, 94.0, 0.0)])
def test_the_overlap_is_the_part_of_the_daily_zone_inside_the_weekly_one(low: float, high: float, share: float) -> None:
    assert overlap_share(low, high, 95.0, 110.0) == pytest.approx(share)


def test_a_daily_zone_needs_80_percent_of_its_height_inside_the_weekly_zone() -> None:
    fields = weekly()
    assert weekly_zone_around(100.0, 104.0, 0.5, fields)["kind"] == PV                    # both hold it: the narrower
    assert weekly_zone_around(97.0, 104.0, 0.5, fields)["kind"] == SPV                    # 71% in the PV zone, all in the SPV zone
    assert weekly_zone_around(94.0, 99.0, 0.5, fields) is not None                        # exactly 80%
    assert weekly_zone_around(93.9, 99.0, 0.5, fields) is None                            # just under
    assert weekly_zone_around(100.0, 104.0, 0.5, empty_weekly_zones()) is None
    assert weekly_zone_around(None, 104.0, 0.5, fields) is None


def test_the_price_must_be_near_the_daily_zone_or_near_that_weekly_zone() -> None:
    assert weekly_zone_around(100.0, 104.0, NEAR_PCT, weekly()) is not None               # near the daily zone
    assert weekly_zone_around(100.0, 104.0, 2.5, weekly()) is None                        # near neither
    wide_near = weekly_zone_around(100.0, 104.0, 2.5, weekly(wk_spv_near_distance_pct=0.07))
    assert wide_near["kind"] == SPV and wide_near["distance"] == 0.07                     # not the narrower one, which is far


def test_all_zones_takes_the_nearest_daily_zone_that_qualifies() -> None:
    row = weekly(spv_near_low=100.0, spv_near_high=104.0, spv_near_distance_pct=1.5,
                 pv_near_low=120.0, pv_near_high=125.0, pv_near_distance_pct=0.2)
    found = nested_zone(row, (SPV, PV))
    assert found["kind"] == SPV and found["around"]["kind"] == PV                         # the nearer PV zone is in no weekly zone
    assert nested_zone(row, (PV,)) is None
    both = {**row, "pv_near_low": 100.0, "pv_near_high": 104.0, "pv_near_distance_pct": 1.5}
    assert nested_zone(both, (SPV, PV))["kind"] == PV                                     # as near: PV, as in the other tabs


@pytest.mark.parametrize("seed", [2, 4, 12, 15])
def test_the_weekly_zones_of_every_day_are_those_the_live_list_would_have_seen(seed: int) -> None:
    bars = backtest._priced(analyze(walk(300, seed)))
    by_day = weekly_zones_by_day(bars)
    assert len(by_day) == len(bars)
    for day in range(60, len(bars), 4):
        live = safe_weekly_zone_fields(bars.iloc[:day + 1])
        assert {key: by_day[day].get(key) for key in NEAR_KEYS} == {key: live[key] for key in NEAR_KEYS}, day
    assert any(by_day[day].get("wk_pv_near_low") or by_day[day].get("wk_spv_near_low") for day in range(len(bars)))


@pytest.mark.parametrize("seed", [2, 4, 12])
def test_a_nested_trade_starts_on_a_day_the_live_list_shows_the_stock(seed: int) -> None:
    analysed = analyze(walk(420, seed))
    clean = backtest._priced(analysed)
    trades = backtest.stock_trades("A.NS", analysed, warmup=60)
    nested = [trade for trade in trades if trade["kind"] in backtest.NESTED_KINDS]
    assert {trade["kind"] for trade in trades} <= {*backtest.KINDS, *backtest.NESTED_KINDS}
    for trade in nested:
        upto = clean[pd.to_datetime(clean["Date"]) <= trade["signal_at"]]
        live = {**zone_fields(upto), **safe_weekly_zone_fields(upto)}
        found = nested_zone(live, backtest.NESTED_KINDS[trade["kind"]])
        assert (found["kind"], found["low"], found["high"]) == (trade["zone_kind"], trade["zone_low"], trade["zone_high"])
        assert (found["around"]["kind"], found["around"]["low"]) == (trade["weekly_kind"], trade["weekly_low"])
        assert trade["stop"] == pytest.approx(trade["zone_low"] * (1 - backtest.STOP), abs=0.02)   # under the daily zone
    assert all(trade["in_weekly"] is (trade["kind"] in backtest.NESTED_KINDS or None) for trade in trades)


def test_the_replay_finds_nested_trades_and_near_the_weekly_zone_only_counts() -> None:
    trades = [trade for trade in backtest.stock_trades("A.NS", analyze(walk(420, 2)), warmup=60) if trade["kind"] in backtest.NESTED_KINDS]
    assert {trade["kind"] for trade in trades} <= set(backtest.NESTED_KINDS)
    assert any(trade["distance_pct"] > NEAR_PCT for trade in trades)


def test_the_summary_has_a_line_for_the_nested_lists_only_when_asked() -> None:
    rows = pd.DataFrame([{"kind": "DW Any", "outcome": "win", "return_pct": 3.0}])
    assert [row["trades"] for row in backtest.summarize(rows)] == [0, 0, 0]
    assert [row["trades"] for row in backtest.summarize(rows, tuple(backtest.NESTED_KINDS))] == [1, 0, 0]


def test_a_failing_weekly_replay_keeps_the_daily_trades(monkeypatch: pytest.MonkeyPatch) -> None:
    analysed = analyze(walk(420, 2))
    daily = [trade for trade in backtest.stock_trades("A.NS", analysed, warmup=60) if trade["kind"] in backtest.KINDS]
    monkeypatch.setattr(backtest, "weekly_zones_by_day", lambda days: 1 / 0)
    assert daily and len(backtest.stock_trades("A.NS", analysed, warmup=60)) == len(daily)
