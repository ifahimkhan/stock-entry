"""What the daily chart draws to explain the Fake marks: the steps of the calculation, with their days and prices."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry import fake_plot
from stock_entry.fake_plot import chart_plot, safe_chart_plot
from stock_entry.fake_zones import mark_chart_zones, open_fall
from stock_entry.future_line import MOVE_DAYS, PERIOD

FLAT = (101.0, 99.0, 100.5)        # high, low, close: the line made of these bars is 100
CROSS = (101.0, 97.0, 98.0)
CONFIRM = (98.0, 96.2, 96.5)
BREAK = (97.0, 96.05, 96.4)        # trades under the zone's low 96.1, not down to the target 96
ZONE = {"kind": "SPV", "bullish": True, "date": "2026-02-02", "confirmed": "2026-02-04", "low": 96.1, "high": 96.9, "end": None}

pytestmark = pytest.mark.unit


def bars(*latest: tuple[float, float, float], flat: int = PERIOD + 5) -> pd.DataFrame:
    rows = [FLAT] * flat + list(latest)
    return pd.DataFrame(rows, columns=["High", "Low", "Close"]).assign(Date=pd.date_range("2026-01-05", periods=len(rows), freq="B"))


def plot(frame: pd.DataFrame, **changes: object) -> dict | None:
    fall = open_fall(frame)
    return chart_plot(frame, mark_chart_zones([{**ZONE, **changes}], fall), fall)


def test_the_steps_have_the_days_and_prices_of_the_calculation() -> None:
    frame = bars(CROSS, CONFIRM)
    frame.loc[len(frame) - 2 - MOVE_DAYS, "High"] = 101.5     # the start of the fall, 10 sessions before the crossover
    found, days = plot(frame), frame["Date"].dt.strftime("%Y-%m-%d").tolist()
    assert found["start"] == {"date": days[-2 - MOVE_DAYS], "price": 101.5}
    assert found["end"] == {"date": days[-3], "price": 99.0}
    assert found["cross"] == {"date": days[-2], "close": 98.0, "low": 97.0, "line": 100.0}
    assert found["confirmed"] == {"date": days[-1], "close": 96.5}
    assert (found["move"], found["target"]) == (2.5, 95.5)


def test_a_zone_is_marked_on_the_first_day_its_low_was_within_one_atr() -> None:
    frame = bars(CROSS, CONFIRM, (97.5, 96.2, 97.0))
    mark, = plot(frame)["marks"]
    assert mark["date"] == frame["Date"].iloc[-2].strftime("%Y-%m-%d")     # not the later day, near as well
    assert mark["close"] == 96.5 and mark["above"] == 0.4
    assert mark["atr"] == pytest.approx(2.13, abs=0.01)                    # 2.0 for the flat days, then 4.0 and 1.8
    assert (mark["kind"], mark["low"], mark["high"], mark["broke"]) == ("SPV", 96.1, 96.9, None)


def test_a_mark_waits_for_the_day_the_zone_was_confirmed() -> None:
    frame = bars(CROSS, CONFIRM, (97.5, 96.2, 97.0))
    latest = frame["Date"].iloc[-1].strftime("%Y-%m-%d")
    assert plot(frame, confirmed=latest)["marks"][0]["date"] == latest


def test_a_zone_that_broke_after_the_mark_has_the_day_and_the_low() -> None:
    frame = bars(CROSS, CONFIRM, BREAK)
    broke = frame["Date"].iloc[-1].strftime("%Y-%m-%d")
    assert plot(frame, end=broke)["marks"][0]["broke"] == {"date": broke, "low": 96.05}


def test_nothing_to_draw_without_a_fall_or_a_fake_zone() -> None:
    assert plot(bars(CROSS)) is None                                       # not confirmed
    assert plot(bars(CROSS, CONFIRM), low=90.0) is None                    # the target does not reach this zone
    assert plot(bars(CROSS, CONFIRM), bullish=False) is None


def test_a_failure_draws_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = bars(CROSS, CONFIRM)
    fall = open_fall(frame)
    zones = mark_chart_zones([ZONE], fall)
    assert safe_chart_plot(frame, "X.NS", zones, fall) == chart_plot(frame, zones, fall)
    assert safe_chart_plot(None, "X.NS", zones, fall) is None

    def broken(*_: object) -> None:
        raise ValueError("bad bars")
    monkeypatch.setattr(fake_plot, "chart_plot", broken)
    assert safe_chart_plot(frame, "X.NS", zones, fall) is None
