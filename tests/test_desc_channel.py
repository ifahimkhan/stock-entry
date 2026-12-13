"""Descending channel with P.E entries: the port of the TradingView indicator."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from stock_entry.desc_channel import (BREAKDOWN, IN_CHANNEL, IN_ZONE, LEFT_BARS, RIGHT_BARS, apply_to_scan, desc_channel_fields,
                                      empty_desc_channel, pivot_highs, replay, safe_desc_channel_fields)
from stock_entry.liquidity import HIGH_LIQUIDITY_CR, LIQUIDITY_DAYS, empty_liquidity, liquidity_fields

pytestmark = pytest.mark.unit
A_BAR, B_BAR = 12, 30            # swing highs: 120 on bar 12, 111 on bar 30 -> slope -0.5 a bar
BASE = 100.0


def series(extra: dict[int, tuple[float, float, float]] | None = None, bars: int = 50) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Flat bars (High 101, Low 99, Close 100) with swing highs A and B; `extra`: {bar: (high, low, close)}."""
    high, low, close = np.full(bars, 101.0), np.full(bars, 99.0), np.full(bars, BASE)
    high[A_BAR], high[B_BAR] = 120.0, 111.0
    for bar, (h, l, c) in (extra or {}).items():
        high[bar], low[bar], close[bar] = h, l, c
    return high, low, close


def frame(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame({"Date": pd.bdate_range("2026-01-01", periods=len(high)), "High": high, "Low": low, "Close": close})


def test_pivot_high_needs_the_bars_on_both_sides() -> None:
    high, _, _ = series()
    found = np.flatnonzero(pivot_highs(high))
    assert found.tolist() == [A_BAR, B_BAR]
    assert not pivot_highs(high[:B_BAR + RIGHT_BARS])[B_BAR]          # one bar short on the right: not known yet
    assert LEFT_BARS == 10 and RIGHT_BARS == 5


def test_channel_is_built_from_two_falling_swing_highs() -> None:
    channel = replay(*series())[0]
    assert (channel.a_bar, channel.b_bar, channel.slope) == (A_BAR, B_BAR, -0.5)
    # widest gap from the upper line to a Low between A and B: on A itself the line is at 120, the Low at 99
    assert channel.width == pytest.approx(21.0)
    upper, middle, zone_top, lower = channel.levels(B_BAR)
    assert (upper, lower) == (111.0, 90.0) and middle == pytest.approx(100.5) and zone_top == pytest.approx(92.1)


def test_no_channel_when_b_is_higher_than_a_or_a_close_is_far_above_the_line() -> None:
    high, low, close = series()
    high[B_BAR] = 125.0
    assert replay(high, low, close) == []
    high, low, close = series({20: (125.0, 99.0, 124.0)})            # line at 116 on bar 20: 124 is over 2% above
    high[20] = 101.0
    assert replay(high, low, close) == []


def test_first_low_in_the_zone_after_b_is_pe1_and_the_next_needs_the_middle_first() -> None:
    # bar 40: line 106, lower 85, zone top 87.1, middle 95.5
    extra = {40: (90.0, 87.0, 89.0), 41: (90.0, 86.5, 89.0)}          # two days in the zone, no return to the middle
    channel = replay(*series(extra))[0]
    assert channel.entries == [(40, 1)]
    back = {**extra, 43: (97.0, 90.0, 92.0), 45: (90.0, 84.0, 88.0)}  # a High at the middle re-arms: P.E2
    assert replay(*series(back))[0].entries == [(40, 1), (45, 2)]


def test_on_the_entry_candle_only_a_close_above_the_middle_rearms() -> None:
    wick = {40: (99.0, 87.0, 89.0), 41: (90.0, 86.5, 89.0)}           # High above the middle on the entry day itself
    assert replay(*series(wick))[0].entries == [(40, 1)]
    close_above = {40: (99.0, 87.0, 97.0), 41: (90.0, 86.5, 89.0)}
    assert replay(*series(close_above))[0].entries == [(40, 1), (41, 2)]


def test_breakdown_and_upside_close_end_the_channel() -> None:
    down = replay(*series({40: (90.0, 80.0, 83.0)}))[0]                # lower 85: 83 is over 2% below
    assert (down.alive, down.broke_down, down.ended, down.entries) == (False, True, 40, [])
    up = replay(*series({40: (112.0, 99.0, 109.0)}))[0]                # upper 106: 109 is over 2% above
    assert (up.alive, up.broke_down, up.ended) == (False, False, 40)


def test_bars_between_b_and_its_confirmation_are_processed_when_the_channel_is_built() -> None:
    channel = replay(*series({B_BAR + 2: (95.0, 91.0, 92.0)}))[0]     # zone top on bar 32: 91.1
    assert channel.entries == [(B_BAR + 2, 1)]


def test_fields_describe_the_live_channel_on_the_latest_bar() -> None:
    fields = desc_channel_fields(frame(*series({40: (90.0, 87.0, 89.0)})))
    assert fields["dch"] is True and fields["dch_status"] == IN_CHANNEL
    assert (fields["dch_entry"], fields["dch_entries"], fields["dch_entry_age"]) == ("P.E1", 1, 9)
    assert fields["dch_entry_date"] == "2026-02-26" and fields["dch_age"] == 19
    assert fields["dch_entry_marks"] == [["2026-02-26", "P.E1"]]                # every P.E of the channel, for the chart
    assert (fields["dch_upper"], fields["dch_lower"]) == (101.5, 80.5)          # bar 49
    assert fields["dch_position_pct"] == pytest.approx(92.9) and fields["dch_zone_distance_pct"] == pytest.approx(17.4)
    assert set(fields) == set(empty_desc_channel())


def test_status_of_the_latest_bar() -> None:
    assert desc_channel_fields(frame(*series({49: (88.0, 82.0, 84.0)})))["dch_status"] == IN_ZONE
    assert desc_channel_fields(frame(*series({49: (88.0, 76.0, 78.0)})))["dch_status"] == BREAKDOWN
    assert desc_channel_fields(frame(*series({45: (88.0, 76.0, 78.0)}))) == empty_desc_channel()     # broke down earlier
    assert desc_channel_fields(frame(*series({45: (112.0, 99.0, 109.0)}))) == empty_desc_channel()   # ended upward


def test_bars_with_a_price_that_is_not_a_positive_number_are_left_out() -> None:
    high, low, close = series({40: (90.0, 85.0, 89.0)})
    good = desc_channel_fields(frame(high, low, close))
    low[20] = float("-inf")                                          # dropped with bar 3: the bars after them move up
    bad = frame(high, low, close)
    bad.loc[3, "Date"] = pd.NaT
    fields = desc_channel_fields(bad)
    assert fields["dch"] is True and fields["dch_entry"] == good["dch_entry"]
    assert all(value is None or isinstance(value, (str, bool, list)) or np.isfinite(value) for value in fields.values())
    assert all(isinstance(day, str) and isinstance(text, str) for day, text in fields["dch_entry_marks"])


def test_empty_without_a_channel_or_usable_bars() -> None:
    flat = frame(np.full(40, 101.0), np.full(40, 99.0), np.full(40, 100.0))
    assert desc_channel_fields(flat) == empty_desc_channel()
    assert desc_channel_fields(flat.drop(columns=["Low"])) == empty_desc_channel()
    assert safe_desc_channel_fields(None) == empty_desc_channel()
    assert safe_desc_channel_fields(flat.assign(High="x")) == empty_desc_channel()


def test_liquidity_is_the_average_traded_value_in_crore() -> None:
    bars = pd.DataFrame({"Close": [200.0] * 25, "Volume": [3_000_000.0] * 25})
    assert liquidity_fields(bars) == {"liq_value_cr": 60.0, "liq_volume": 3_000_000, "liq_high": True}
    assert liquidity_fields(bars.assign(Volume=1_000_000.0))["liq_high"] is False       # 20 crore
    assert HIGH_LIQUIDITY_CR == 50.0
    assert liquidity_fields(bars.head(LIQUIDITY_DAYS - 1)) == empty_liquidity()
    assert liquidity_fields(bars.drop(columns=["Volume"])) == empty_liquidity()
    assert liquidity_fields(None) == empty_liquidity()
    holed = bars.copy()
    holed.loc[holed.index[-3], "Volume"] = float("nan")              # a latest session without volume: not replaced by an older one
    assert liquidity_fields(holed) == empty_liquidity()
    assert liquidity_fields(bars.assign(Volume=float("inf"))) == empty_liquidity()


def test_apply_to_scan_fills_every_row() -> None:
    bars = frame(*series()).assign(Volume=5_000_000.0)
    scan = {"rows": [{"ticker": "A.NS"}, {"ticker": "NOBARS.NS"}]}
    updated, found = apply_to_scan(scan, {"A.NS": bars})
    assert found == 1 and updated["rows"][0]["dch"] is True and updated["rows"][0]["liq_high"] is True
    assert updated["rows"][1]["dch"] is False and updated["rows"][1]["liq_value_cr"] is None
    assert "dch" not in scan["rows"][0]                              # the saved scan is not changed in place
