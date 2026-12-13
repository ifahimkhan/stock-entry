"""Parallel channel: two parallel lines through swing points that enclose the price."""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock_entry.channel import (ABOVE_UPPER, ASCENDING, BREAKDOWN, BREAKOUT_UP, DESCENDING, HORIZONTAL, INSIDE,
                                 apply_to_scan, empty_channel, ll_breakout, parallel_channel, pivots)

WAVE = 16   # bars per swing: a low every 16 bars, a high in between


def zigzag(count: int, slope: float, start: float = 100.0, width: float = 10.0) -> pd.DataFrame:
    """Bars that bounce between two parallel lines `width` apart, rising `slope` per bar."""
    bar = np.arange(count)
    phase = (bar % WAVE) / WAVE
    swing = np.where(phase < 0.5, phase * 2, 2 - phase * 2)   # 0 at a low, 1 at a high
    middle = start + slope * bar + (swing - 0.5) * (width - 1.0)
    return pd.DataFrame({"Date": pd.date_range("2026-01-05", periods=count, freq="B"),
                         "High": middle + 0.5, "Low": middle - 0.5, "Close": middle})


def with_last_close(bars: pd.DataFrame, close: float) -> pd.DataFrame:
    last = bars.index[-1]
    return bars.assign(Close=bars["Close"].where(bars.index != last, close),
                       High=bars["High"].where(bars.index != last, close + 0.5),
                       Low=bars["Low"].where(bars.index != last, close - 0.5))


def test_pivots_are_the_extreme_of_five_bars_on_each_side() -> None:
    bars = zigzag(60, 0.0)
    assert list(pivots(bars["Low"].to_numpy(), high=False)) == [16, 32, 48]
    assert list(pivots(bars["High"].to_numpy(), high=True)) == [8, 24, 40]


def test_rising_falling_and_flat_channels_are_told_apart() -> None:
    rising = parallel_channel(zigzag(84, 1.0))
    assert rising["channel"] is True and rising["channel_type"] == ASCENDING and rising["channel_status"] == INSIDE
    assert rising["channel_slope_pct"] > 0.5 and rising["channel_upper"] > rising["channel_lower"]
    assert parallel_channel(zigzag(90, -1.0, start=200.0))["channel_type"] == DESCENDING
    flat = parallel_channel(zigzag(84, 0.0))
    assert flat["channel_type"] == HORIZONTAL and flat["channel_slope_pct"] == 0.0
    assert (flat["channel_lower"], flat["channel_upper"]) == (95.0, 105.0)   # lows at 95, highs at 105
    assert flat["channel_width_pct"] == 10.0 and 0 <= flat["channel_position_pct"] <= 100


def test_a_close_outside_the_lines_is_a_breakout_or_a_breakdown() -> None:
    bars = zigzag(84, 0.0)
    up = parallel_channel(with_last_close(bars, 108.0))
    assert up["channel_status"] == BREAKOUT_UP and up["channel_zone"] == BREAKOUT_UP
    assert up["channel_break_date"] == pd.Timestamp(bars["Date"].iloc[-1]).strftime("%Y-%m-%d")
    assert parallel_channel(with_last_close(bars, 92.0))["channel_status"] == BREAKDOWN


def test_touches_of_the_lower_line_need_a_cross_of_the_middle_in_between() -> None:
    from stock_entry.channel import lower_touches

    low = np.array([1.0, 2.0, 1.5, 6.0, 0.8, 9.0, 2.4, 2.6])
    high = np.array([3.0, 4.0, 3.0, 7.0, 4.9, 9.5, 4.0, 4.0])
    # width 10: a touch is a Low at or under 2.5 (touch 2: 1.0), the middle a High at or above 5
    assert lower_touches(0.0, 0.0, 10.0, 0, len(low), high, low) == [0, 4, 6]   # bars 1, 2: no cross of the middle yet
    assert lower_touches(0.0, 0.0, 10.0, 0, 5, high, low) == [0, 4]            # `stop` leaves out the later bars
    assert lower_touches(0.0, 0.0, 10.0, 5, len(low), high, low) == [6]        # counted from the first anchor


def test_the_touch_of_entry_1_must_come_within_a_tenth_of_the_width() -> None:
    from stock_entry.channel import lower_touches

    low = np.array([1.0, 6.0, 2.0, 0.9, 6.0, 2.0])
    high = np.array([3.0, 7.0, 4.0, 3.0, 7.0, 4.0])
    # width 10: touch 2 (Entry 1) is a Low at or under 1.0; touches 1 and 3 a Low at or under 2.5
    assert lower_touches(0.0, 0.0, 10.0, 0, len(low), high, low) == [0, 3, 5]   # bar 2 (Low 2.0) is too far for Entry 1
    assert lower_touches(0.0, 0.0, 10.0, 0, 3, high, low) == [0]


def test_p_final_counts_the_entries_for_as_long_as_the_channel_lives() -> None:
    bars = zigzag(84, 0.0)                      # highs at 8, 24, ...; lows at 16, 32, 48, 64, 80
    day = lambda bar: pd.Timestamp(bars["Date"].iloc[bar]).strftime("%Y-%m-%d")   # noqa: E731
    flat = parallel_channel(bars)
    # the channel found first is kept: it still starts at the swing high of bar 8, whatever swing points came later
    assert flat["channel_since"] == day(8)
    # a touch is the first bar whose Low is in the lowest quarter: two bars before each swing low;
    # touch 2 (Entry 1) needs the lowest tenth: the swing low itself. Touch 1 is the low of bar 16.
    assert (flat["channel_touches"], flat["channel_final"]) == (5, "Entry 4")
    assert flat["channel_entry_dates"] == [day(32), day(46), day(62), day(78)]
    assert (flat["channel_entry1_at"], flat["channel_entry2_at"]) == (day(32), day(46))
    assert (flat["channel_final_at"], flat["channel_final_days"]) == (day(78), 83 - 78)
    shorter = parallel_channel(bars.iloc[:70])   # the fifth touch has not come yet
    assert (shorter["channel_touches"], shorter["channel_final"], shorter["channel_final_at"]) == (4, "Entry 3", day(62))
    early = parallel_channel(bars.iloc[:46])     # two touches so far
    assert (early["channel_final"], early["channel_entry2_at"], early["channel_entry_dates"]) == ("Entry 1", None, [day(32)])
    one = parallel_channel(zigzag(90, -1.0, start=200.0))
    assert one["channel_touches"] >= 1 and set(empty_channel()) == set(one)
    broken = parallel_channel(with_last_close(bars, 92.0))   # the breakdown bar itself is not a touch
    assert broken["channel_touches"] == 5 and empty_channel()["channel_final"] is None


def test_a_close_less_than_two_percent_under_the_lower_line_keeps_the_channel() -> None:
    bars = zigzag(84, 0.0)                       # lower line at 95: the Breakdown level is 93.1
    dipped = parallel_channel(with_last_close(bars, 94.0))
    assert (dipped["channel_status"], dipped["channel_zone"], dipped["channel_break_date"]) == (INSIDE, "Near lower line", None)
    assert dipped["channel_position_pct"] < 0
    broken = parallel_channel(with_last_close(bars, 93.0))
    assert broken["channel_status"] == BREAKDOWN
    # a dip on an earlier day does not end it either: it is one more touch, and the entries go on after it
    middle = bars.copy()
    middle.loc[70, ["High", "Low", "Close"]] = [94.5, 93.5, 94.0]
    assert (parallel_channel(bars)["channel_final"], parallel_channel(middle)["channel_final"]) == ("Entry 4", "Entry 5")
    assert parallel_channel(middle)["channel_since"] == parallel_channel(bars)["channel_since"]


def test_a_broken_channel_is_followed_by_a_new_one_only_after_it_left_the_list() -> None:
    from stock_entry.channel import follow

    channel = {"slope": 0.0, "lower": 100.0, "width": 10.0, "first": 0, "last": 0}
    other = {**channel, "lower": 80.0, "first": 3, "last": 3}
    closes = np.array([105.0, 105.0, 97.0, 85.0, 85.0, 85.0])     # bar 2: Breakdown (under 98)
    offers = iter([channel, other, other, other])
    asked: list[int] = []

    def propose(bar: int) -> dict:
        asked.append(bar)
        return next(offers)

    found, break_bar, up = follow(closes[:3], propose, up_age=5, down_age=1)
    assert (found, break_bar, up, asked) == (channel, 2, False, [0])           # listed on the day of the Breakdown
    offers, asked = iter([channel, other, other, other]), []
    found, break_bar, up = follow(closes, propose, up_age=5, down_age=1)
    assert (found, break_bar, asked) == (other, None, [0, 3])                  # the next day a new one is taken
    assert follow(closes, lambda bar: None, 5, 1) is None


def test_no_channel_without_swings_or_price_columns() -> None:
    line = pd.DataFrame({"Date": pd.date_range("2026-01-05", periods=84, freq="B"),
                         "High": np.arange(84) + 101.0, "Low": np.arange(84) + 99.0, "Close": np.arange(84) + 100.0})
    assert parallel_channel(line) == empty_channel()                      # a straight rise has no swing points
    assert parallel_channel(zigzag(84, 0.0)[["Date", "Close"]]) == empty_channel()
    assert parallel_channel(zigzag(84, 0.0, width=2.0)) == empty_channel()   # narrower than the minimum width


def test_apply_to_scan_fills_every_row_and_leaves_the_input_alone() -> None:
    scan = {"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}
    updated, counts = apply_to_scan(scan, {"A.NS": zigzag(84, 0.0)})
    assert counts == {HORIZONTAL: 1} and updated["rows"][0]["channel"] is True
    assert updated["rows"][1] == {"ticker": "B.NS", **empty_channel()} and scan["rows"][0] == {"ticker": "A.NS"}


def test_ll_breakout_is_the_latest_close_above_the_high_of_the_four_candles_before_the_latest_ll() -> None:
    high = np.array([10.0, 12.0, 11.0, 9.0, 8.0, 7.0, 8.0, 9.0, 13.0, 14.0])
    labels = np.array(["", "", "", "", "", "LL", "", "", "", ""], dtype=object)
    quiet = np.array([9.5, 11.5, 10.5, 8.5, 7.5, 6.5, 7.5, 8.5, 12.0, 11.0])   # 12.0 only equals the level
    assert ll_breakout(high, quiet, labels) == (12.0, None)                      # level = max(12, 11, 9, 8)
    broke = np.array([9.5, 11.5, 10.5, 8.5, 7.5, 6.5, 7.5, 8.5, 12.5, 13.5])
    assert ll_breakout(high, broke, labels) == (12.0, 8)                         # dated on the first close of the run
    fell_back = np.array([9.5, 11.5, 10.5, 8.5, 7.5, 6.5, 7.5, 8.5, 12.5, 11.0])
    assert ll_breakout(high, fell_back, labels) == (12.0, None)                  # the latest close is not above it
    again = np.array([9.5, 11.5, 10.5, 8.5, 7.5, 6.5, 12.5, 8.5, 12.5, 13.5])
    assert ll_breakout(high, again, labels) == (12.0, 8)                         # an earlier run does not count
    two = np.array(["LL", "", "", "", "", "", "LL", "", "", ""], dtype=object)   # the latest LL counts
    assert ll_breakout(high, broke, two) == (11.0, 8)                            # max(11, 9, 8, 7)
    early = np.array(["", "", "LL", "", "", "", "", "", "", ""], dtype=object)   # fewer than 4 candles before it
    assert ll_breakout(high, broke, early) == (None, None)
    assert ll_breakout(high, broke, np.full(10, "", dtype=object)) == (None, None)


def falling_with_ll() -> tuple[pd.DataFrame, np.ndarray]:
    """A falling channel (upper line at 116 on the last bar) with an LL on the swing low of bar 80."""
    bars = zigzag(90, -1.0, start=200.0)
    labels = np.full(len(bars), "", dtype=object)
    labels[80] = "LL"
    return bars, labels


def test_descending_breakout_needs_a_close_above_the_candles_before_the_latest_ll() -> None:
    bars, labels = falling_with_ll()
    level = float(bars["High"].iloc[76:80].max())
    assert level == 124.5
    last_day = pd.Timestamp(bars["Date"].iloc[-1]).strftime("%Y-%m-%d")

    broke = parallel_channel(with_last_close(bars, 125.0), labels)
    assert broke["channel_type"] == DESCENDING and broke["channel_breakout_level"] == 124.5
    assert broke["channel_status"] == BREAKOUT_UP and broke["channel_zone"] == BREAKOUT_UP
    assert broke["channel_break_date"] == last_day

    # above the upper line (116) but not above 124.5: no longer a breakout in a falling channel
    over_line = parallel_channel(with_last_close(bars, 118.0), labels)
    assert over_line["channel_status"] == INSIDE and over_line["channel_zone"] == ABOVE_UPPER
    assert over_line["channel_break_date"] is None and over_line["channel_breakout_level"] == 124.5

    no_ll = parallel_channel(with_last_close(bars, 125.0), np.full(len(bars), "", dtype=object))
    assert no_ll["channel_status"] == INSIDE and no_ll["channel_breakout_level"] is None


def test_descending_breakdown_and_the_other_channels_keep_the_line_rule() -> None:
    bars, labels = falling_with_ll()
    assert parallel_channel(with_last_close(bars, 100.0), labels)["channel_status"] == BREAKDOWN
    flat = parallel_channel(with_last_close(zigzag(84, 0.0), 108.0))
    assert flat["channel_status"] == BREAKOUT_UP and flat["channel_breakout_level"] is None


def test_swing_labels_are_worked_out_when_not_given() -> None:
    assert parallel_channel(zigzag(90, -1.0, start=200.0))["channel_type"] == DESCENDING


def with_close_at(bars: pd.DataFrame, back: int, close: float) -> pd.DataFrame:
    """The bar `back` bars before the latest one closes at `close`."""
    at = bars.index[-1 - back]
    return bars.assign(Close=bars["Close"].where(bars.index != at, close),
                       High=bars["High"].where(bars.index != at, close + 0.5),
                       Low=bars["Low"].where(bars.index != at, close - 0.5))


def test_a_breakdown_is_listed_on_its_own_day_only() -> None:
    bars = zigzag(84, 0.0)
    assert parallel_channel(with_close_at(bars, 0, 92.0))["channel_status"] == BREAKDOWN
    assert parallel_channel(with_close_at(bars, 1, 92.0)) == empty_channel()   # the next day: not listed


def test_a_breakout_is_still_listed_for_five_days() -> None:
    bars = zigzag(84, 0.0)
    assert parallel_channel(with_close_at(bars, 4, 108.0))["channel_status"] == BREAKOUT_UP
    assert parallel_channel(with_close_at(bars, 5, 108.0)) == empty_channel()


def test_a_hint_says_which_entry_the_price_is_coming_close_to() -> None:
    from stock_entry.channel import E1_NEAR, E2_NEAR, entry_hint

    # width 10, lower line at 0. Entry 1 (touch 2) needs a Low at or under 1.0, Entry 2 (touch 3) at or under 2.5;
    # the hint comes 15% of the width earlier: a latest Low at or under 2.5 (E1) / 4.0 (E2), once the middle was crossed
    def hint(lows: list[float], highs: list[float]) -> str | None:
        return entry_hint(0.0, 0.0, 10.0, 0, len(lows), np.array(highs), np.array(lows))

    assert hint([1.0, 6.0, 2.4], [3.0, 7.0, 4.0]) == E1_NEAR             # one touch, middle crossed, Low 2.4
    assert hint([1.0, 6.0, 2.6], [3.0, 7.0, 4.0]) is None                # Low 2.6: not close enough yet
    assert hint([1.0, 2.0, 2.4], [3.0, 4.0, 4.0]) is None                # the middle was not crossed after touch 1
    assert hint([1.0, 6.0, 0.9], [3.0, 7.0, 3.0]) is None                # it touched: that is Entry 1 itself, no hint
    assert hint([1.0, 6.0, 0.9, 6.0, 3.9], [3.0, 7.0, 3.0, 7.0, 6.0]) == E2_NEAR
    assert hint([1.0, 6.0, 0.9, 6.0, 4.1], [3.0, 7.0, 3.0, 7.0, 6.0]) is None
    assert hint([1.0, 6.0, 0.9, 6.0, 2.0, 6.0, 2.0], [3.0, 7.0, 3.0, 7.0, 4.0, 7.0, 4.0]) is None   # it touched: Entry 3 itself
    assert hint([1.0, 6.0, 0.9, 6.0, 2.0, 6.0, 3.9], [3.0, 7.0, 3.0, 7.0, 4.0, 7.0, 6.0]) == "E3 near"   # entries go on after Entry 2
    assert hint([6.0, 2.0], [7.0, 4.0]) is None and hint([], []) is None   # no touch yet / no bars


def test_the_channel_fields_carry_the_hint_and_a_broken_channel_has_none() -> None:
    bars = zigzag(84, 0.0)   # lows at 16, 32, 48, 64, 80: touch 1, Entry 1 .. Entry 4; without the last low Entry 3
    assert parallel_channel(bars)["channel_hint"] is None and empty_channel()["channel_hint"] is None
    lower = parallel_channel(bars.iloc[:76])["channel_lower"]
    near = bars.iloc[:76].copy()
    at = near.index[-1]
    near.loc[at, ["High", "Low", "Close"]] = [lower + 4.5, lower + 3.5, lower + 4.0]   # Low 35% of the width above the line
    fields = parallel_channel(near)
    assert (fields["channel_final"], fields["channel_hint"]) == ("Entry 3", "E4 near")
    assert parallel_channel(with_last_close(bars.iloc[:76], 92.0))["channel_hint"] is None   # Breakdown: no hint
