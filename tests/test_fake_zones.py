"""Fake PV / SPV zones: the future-line calculation mirrored downwards."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry import fake_zones
from stock_entry.fake_zones import FAKE, empty_fake_fields, fake_fields, mark_chart_zones, mark_past_fakes, open_fall, safe_open_fall
from stock_entry.future_line import MOVE_DAYS, PERIOD

FLAT = (101.0, 99.0, 100.5)        # high, low, close: the line made of these bars is 100, the close is above it
CROSS = (101.0, 97.0, 98.0)        # closes under the line; the fall before: 101 to 99 = 2, so the target is 96
CONFIRM = (98.0, 96.2, 96.5)       # closes under the crossover candle's low 97
FALL = {"cross": "2026-02-23", "start": 101.0, "end": 99.0, "target": 96.0}


def bars(*latest: tuple[float, float, float], flat: int = PERIOD + 5) -> pd.DataFrame:
    rows = [FLAT] * flat + list(latest)
    return pd.DataFrame(rows, columns=["High", "Low", "Close"]).assign(Date=pd.date_range("2026-01-05", periods=len(rows), freq="B"))


def without_reach(frame: pd.DataFrame) -> dict:
    return {key: value for key, value in open_fall(frame).items() if key != "reach"}


def test_the_target_repeats_the_fall_before_the_crossover_candle_from_its_close() -> None:
    assert without_reach(bars(CROSS, CONFIRM)) == FALL


def test_the_fall_runs_from_the_highest_high_of_ten_sessions_to_the_low_of_the_candle_before() -> None:
    frame = bars(CROSS, CONFIRM)
    cross = len(frame) - 2
    frame.loc[cross - MOVE_DAYS, "High"] = 105.0          # the oldest session that counts
    frame.loc[cross - MOVE_DAYS - 1, "High"] = 120.0      # one older: left out
    frame.loc[cross - 3, "Low"] = 90.0                    # a lower low earlier does not count
    found = open_fall(frame)
    assert (found["start"], found["end"], found["target"]) == (105.0, 99.0, 92.0)


@pytest.mark.parametrize("latest", [
    [],                                                   # no cross
    [CROSS],                                              # not confirmed yet
    [CROSS, (98.0, 96.5, 97.0)],                          # closes exactly on the low: no confirmation
    [CROSS, (98.0, 96.5, 97.5), CONFIRM],                 # only the second candle closes under it
    [CROSS, (98.0, 96.0, 96.5)],                          # the target was touched: the fall is done
    [CROSS, CONFIRM, (100.5, 97.0, 100.2)],               # closed back above the line
    [CROSS, CONFIRM, (101.1, 97.0, 98.0)],                # traded over the start of the fall
])
def test_no_open_fall(latest: list[tuple[float, float, float]]) -> None:
    assert open_fall(bars(*latest)) is None


def test_the_fall_stays_open_while_nothing_ends_it() -> None:
    assert open_fall(bars(CROSS, CONFIRM, (101.0, 96.1, 100.0)))["target"] == 96.0   # on the line and on the start: not over them


def test_a_close_exactly_on_the_line_does_not_hide_the_open_fall() -> None:
    touch = (100.5, 97.0, 100.0)
    assert without_reach(bars(CROSS, CONFIRM, touch, (100.0, 97.0, 98.0))) == FALL   # the last bar is a new cross, not confirmed


REACH = {"2026-02-24": 97.0, "2026-02-25": 96.5, "2026-02-26": 98.0}      # close - ATR of the days since the confirmation
OPEN_FALL = {**FALL, "reach": REACH}
ZONE = {"kind": "SPV", "bullish": True, "date": "2026-02-02", "confirmed": "2026-02-04", "low": 97.0, "high": 98.0, "end": None}


def marked(**changes: object) -> bool:
    return mark_chart_zones([{**ZONE, **changes}], OPEN_FALL)[0]["fake"]


def test_reach_is_the_close_less_the_average_true_range_of_each_day_since_the_confirmation() -> None:
    frame = bars(CROSS, CONFIRM, (98.0, 96.2, 97.0))
    reach = open_fall(frame)["reach"]
    assert list(reach) == [day.strftime("%Y-%m-%d") for day in frame["Date"].iloc[-2:]]
    ranges = [2.0] * (len(frame) - 3) + [4.0, 1.8, 1.8]                   # CROSS: 101 to 97; then high to low
    atr = ranges[0]
    for value in ranges[1:]:
        atr += (value - atr) / 14
    assert reach[frame["Date"].iloc[-1].strftime("%Y-%m-%d")] == pytest.approx(97.0 - atr, abs=1e-3)


def test_a_zone_is_fake_once_a_close_came_within_one_atr_of_its_low() -> None:
    assert marked(low=96.5) and not marked(low=96.4)                      # 96.5 is reached on the 25th, 96.4 never
    assert marked(low=96.5) is True                                       # it stays marked although the 26th is further away


def test_a_zone_the_target_does_not_pass_is_not_fake_however_near() -> None:
    fall = {**OPEN_FALL, "target": 96.5}
    assert mark_chart_zones([{**ZONE, "low": 96.5}], fall)[0]["fake"] is False
    assert mark_chart_zones([{**ZONE, "low": 96.51}], fall)[0]["fake"] is True


def test_only_the_days_on_which_the_zone_was_known_and_unbroken_count() -> None:
    assert marked(end="2026-02-25")                                       # near on the 24th, broken on the 25th: stays marked
    assert not marked(end="2026-02-24")                                   # broken before any near close
    assert not marked(confirmed="2026-02-26") and marked(confirmed="2026-02-26", low=98.0)
    assert not marked(bullish=False)
    assert not any(zone["fake"] for zone in mark_chart_zones([ZONE], None))
    assert "fake" not in ZONE


def test_the_scan_fields_follow_the_chart_mark_of_the_same_zone() -> None:
    chart = [{**ZONE, "fake": True}, {**ZONE, "kind": "PV", "fake": False}]
    row = {"zone_kind": "SPV", "zone_date": ZONE["date"], "zone_low": 97.0, "spv_near_date": ZONE["date"], "spv_near_low": 97.0,
           "pv_near_date": ZONE["date"], "pv_near_low": 97.0}
    found = fake_fields(row, chart, OPEN_FALL)
    assert (found["zone_fake"], found["spv_near_fake"], found["pv_near_fake"]) == (FAKE, FAKE, None)
    assert (found["zone_fall_cross"], found["zone_fall_target"]) == (FALL["cross"], 96.0)
    assert fake_fields({**row, "zone_date": "2026-01-01"}, chart, OPEN_FALL)["zone_fake"] is None
    assert fake_fields(row, chart, None) == empty_fake_fields()


def test_too_few_bars_missing_columns_or_a_failure_give_no_fall(monkeypatch: pytest.MonkeyPatch) -> None:
    assert open_fall(bars(flat=PERIOD)) is None and open_fall(pd.DataFrame({"Close": [1.0]})) is None
    assert safe_open_fall(None, "A.NS") is None
    monkeypatch.setattr(fake_zones, "open_fall", lambda frame: 1 / 0)
    assert safe_open_fall(bars(CROSS, CONFIRM), "A.NS") is None


def past(frame: pd.DataFrame, **changes: object) -> bool:
    zones = mark_chart_zones([{**ZONE, "low": 96.1, **changes}], open_fall(frame))
    return mark_past_fakes(zones, frame, "X.NS")[0]["was_fake"]


def test_a_zone_that_broke_while_marked_is_kept_after_the_fall_is_over() -> None:
    frame = bars(CROSS, CONFIRM, (97.0, 95.0, 96.4))                      # goes through the zone and touches the target 96
    broke = frame["Date"].iloc[-1].strftime("%Y-%m-%d")
    assert open_fall(frame) is None                                       # the fall is over: no mark any more
    assert past(frame, end=broke)
    assert not past(frame, end=None)                                      # still active: a normal zone again
    assert not past(frame, end=frame["Date"].iloc[-2].strftime("%Y-%m-%d"))   # broke before it was marked
    assert not past(frame, end=broke, bullish=False)


def test_a_zone_marked_now_is_not_a_past_one_and_failures_keep_the_zones(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = bars(CROSS, CONFIRM, (97.0, 96.05, 96.4))
    zones = mark_chart_zones([{**ZONE, "low": 96.1, "end": frame["Date"].iloc[-1].strftime("%Y-%m-%d")}], open_fall(frame))
    assert zones[0]["fake"] and mark_past_fakes(zones, frame, "X.NS") == [{**zones[0], "was_fake": False}]
    assert mark_past_fakes(zones, None, "X.NS")[0]["was_fake"] is False

    def broken(*_: object) -> None:
        raise ValueError("bad bars")
    monkeypatch.setattr(fake_zones, "with_special_sessions", broken)
    assert mark_past_fakes(zones, frame, "X.NS") == [{**zones[0], "was_fake": False}]
