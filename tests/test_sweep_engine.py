"""Liquidity sweep engine: sweeps, structure shift, gaps, the state machine and its exits."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from stock_entry.sweep.config import (BEARISH, BULLISH, ENTRY_READY, FVG, INVALIDATED, MSS, STOP_LOSS_HIT, SWEEP,
                                      T1_EVENT, TARGET_REACHED, TIME_EXIT, TRADE_ACTIVE)
from stock_entry.sweep.machine import Setup, evaluate
from tests.sweep_bars import (BASE, CONFIG, ENTRY, ENTRY_INDEX, FLAT, GAP_HIGH, GAP_INDEX, GAP_LOW, LEVEL,
                              LEVEL_INDEX, MSS_INDEX, RETRACE, SHIFT, SWEEP_BAR, SWEEP_INDEX, SWEEP_LOW, SWING_HIGH, SWINGS,
                              Bar, daily, mirrored, two_hour)


def setups(bars: list[Bar], direction: str = BULLISH, config=CONFIG, daily_bars: pd.DataFrame | None = None,
           volumes: list[float] | None = None) -> list[Setup]:
    found = evaluate(daily() if daily_bars is None else daily_bars, two_hour(bars, volumes), config)
    assert found.note is None
    return [setup for setup in found.setups if setup.direction == direction]


def only(bars: list[Bar], **kwargs) -> Setup:
    found = setups(bars, **kwargs)
    assert len(found) == 1, [(setup.sweep_index, setup.state) for setup in found]
    return found[0]


# ---------------------------------------------------------------- 1, 3: the sweep candle

def test_bullish_sweep_is_detected_with_its_level_wick_and_volume() -> None:
    bars = [*FLAT, *SWINGS, SWEEP_BAR]
    volumes = [1000.0] * (len(bars) - 1) + [2500.0]
    setup = only(bars, volumes=volumes)
    assert (setup.state, setup.direction, setup.sweep_index) == (SWEEP, BULLISH, SWEEP_INDEX)
    assert (setup.level, setup.level_index, setup.sweep_price) == (LEVEL, LEVEL_INDEX, SWEEP_LOW)
    assert setup.wick_pct == pytest.approx((98 - 96) / (100.5 - 96) * 100)
    assert setup.volume_ratio == pytest.approx(2.5)           # against earlier bars of the same time of day
    assert setup.entry is None and setup.quantity is None     # a sweep alone is not a trade


@pytest.mark.parametrize("candle, why", [
    ((98, 99, 96, 96.8), "closes under the level: a breakdown, not a sweep"),
    ((98, 99, 97.2, 98.5), "never trades under the level"),
    ((98, 98.6, 96, 96.9), "closes under the level with a small wick"),
    ((98.6, 99, 96.9, 97.2), "back above the level but the wick is under 40% of the range"),
])
def test_invalid_sweeps_are_not_detected(candle: Bar, why: str) -> None:
    assert setups([*FLAT, *SWINGS, candle]) == [], why


def test_a_level_is_not_known_before_its_swing_is_confirmed() -> None:
    """The swing low of bar 10 needs two bars on its right: a dip under it on bar 11 is not a sweep."""
    early = [*FLAT, *SWINGS[:3], (98.4, 99, 96, 98.5)]
    assert setups(early) == []


def test_volume_can_be_required() -> None:
    bars = [*FLAT, *SWINGS, SWEEP_BAR]
    strict = replace(CONFIG, require_volume=True)
    assert setups(bars, config=strict) == []                                             # average volume
    assert len(setups(bars, config=strict, volumes=[1000.0] * (len(bars) - 1) + [1300.0])) == 1


# ---------------------------------------------------------------- 2: bearish

def test_bearish_sweep_shift_and_gap_stop_before_any_entry() -> None:
    found = evaluate(daily(), mirrored(two_hour([*BASE, RETRACE])), CONFIG)
    setup = next(setup for setup in found.setups if setup.direction == BEARISH)
    assert (setup.level, setup.sweep_price, setup.mss_price) == (200 - LEVEL, 200 - SWEEP_LOW, 200 - SWING_HIGH)
    assert setup.wick_pct == pytest.approx((98 - 96) / (100.5 - 96) * 100)          # the upper wick now
    assert (setup.gap_lower, setup.gap_upper) == (pytest.approx(200 - GAP_HIGH), pytest.approx(200 - GAP_LOW))
    assert setup.state == FVG and setup.entry is None and setup.quantity is None and setup.entry_index is None
    assert not [long for long in found.setups if long.direction == BULLISH and long.entry_index is not None]


# ---------------------------------------------------------------- 4, 5: structure shift

def test_a_sweep_without_a_structure_shift_expires() -> None:
    drift = [(98.5, 99.4, 98.2, 98.8)] * CONFIG.mss_max_bars
    setup = only([*FLAT, *SWINGS, SWEEP_BAR, *drift])
    assert setup.state == INVALIDATED and setup.mss_index is None and "structure shift" in setup.reason
    assert setup.state_index == SWEEP_INDEX + CONFIG.mss_max_bars


def test_a_wick_above_the_swing_high_is_not_a_structure_shift() -> None:
    wick_only = [(98.5, 100.6, 98.4, 100.5), (100.5, 104.2, 100.4, 102.9)]     # high 104.2, close under 103
    assert only([*FLAT, *SWINGS, SWEEP_BAR, *wick_only]).state == SWEEP


def test_structure_shift_is_the_first_close_above_the_minor_swing_high() -> None:
    setup = only([*FLAT, *SWINGS, SWEEP_BAR, *SHIFT[:2]])
    assert (setup.state, setup.mss_index, setup.mss_price) == (MSS, MSS_INDEX, SWING_HIGH)
    assert setup.gap_index is None


def test_price_below_the_sweep_low_invalidates_the_setup() -> None:
    setup = only([*FLAT, *SWINGS, SWEEP_BAR, (98.5, 98.6, 95.5, 96.5)])
    assert setup.state == INVALIDATED and "beyond the sweep candle" in setup.reason


# ---------------------------------------------------------------- 6, 8: fair value gap

def test_bullish_gap_after_the_shift_makes_the_entry_ready() -> None:
    setup = only(BASE)
    assert (setup.gap_index, setup.gap_lower, setup.gap_upper) == (GAP_INDEX, GAP_LOW, GAP_HIGH)
    assert setup.state == ENTRY_READY and setup.state_index == GAP_INDEX
    assert setup.entry == pytest.approx(ENTRY) and setup.stop < SWEEP_LOW
    risk = setup.entry - setup.stop
    assert (setup.target_1, setup.target_2) == (pytest.approx(setup.entry + risk), pytest.approx(setup.entry + 2 * risk))
    assert setup.trend == BULLISH and setup.quantity >= 1 and setup.capital_used <= CONFIG.capital
    assert [state for _, state in setup.events] == [SWEEP, MSS, FVG, ENTRY_READY]


def test_no_gap_after_the_shift_expires() -> None:
    no_gap = [(104, 104.5, 100.2, 104.2), *[(104.2, 104.6, 103.9, 104.3)] * CONFIG.fvg_max_bars]   # overlaps bar 20
    setup = only([*FLAT, *SWINGS, SWEEP_BAR, *SHIFT[:2], *no_gap])
    assert setup.state == INVALIDATED and "No fair value gap" in setup.reason


def test_a_gap_smaller_than_the_minimum_is_ignored() -> None:
    assert only(BASE, config=replace(CONFIG, fvg_min_atr=5.0)).state == MSS


@pytest.mark.parametrize("daily_bars, word", [(daily(rate=-0.004), "bearish"), (daily(rate=0.0), "sideways")])
def test_a_gap_against_the_daily_trend_is_not_an_entry(daily_bars: pd.DataFrame, word: str) -> None:
    setup = only(BASE, daily_bars=daily_bars)
    assert setup.state == FVG and word in setup.reason and setup.entry == pytest.approx(ENTRY)


def test_a_filled_gap_invalidates_a_setup_that_never_qualified() -> None:
    setup = only([*BASE, (104.2, 104.3, 100.5, 101)], daily_bars=daily(rate=-0.004))      # under the gap's 100.6
    assert setup.state == INVALIDATED and setup.reason == "The fair value gap was filled."
    assert setup.entry_index is None


def test_little_room_to_the_daily_resistance_blocks_the_entry() -> None:
    rising = daily()
    capped = pd.concat([rising.iloc[:-11], rising.iloc[-11:].assign(High=rising["High"].iloc[-11:] * 1.0)], ignore_index=True)
    capped.loc[len(capped) - 8, "High"] = 103.0          # a daily swing high just above the entry
    setup = only(BASE, daily_bars=capped)
    assert setup.state == FVG and "daily resistance" in setup.reason and setup.reward_risk < CONFIG.min_reward_risk


# ---------------------------------------------------------------- entry and exits

def run_after_entry(tail: list[Bar], **kwargs) -> Setup:
    return only([*BASE, RETRACE, *tail], **kwargs)


def test_entry_fills_on_the_retrace_into_the_gap() -> None:
    setup = run_after_entry([])
    assert (setup.state, setup.entry_index, setup.fill) == (TRADE_ACTIVE, ENTRY_INDEX, pytest.approx(ENTRY))


def test_entry_is_cancelled_when_price_runs_to_target_1_first() -> None:
    setup = only([*BASE, (104.2, 110, 104, 109)])
    assert setup.state == INVALIDATED and "Target 1" in setup.reason and setup.entry_index is None


def test_entry_expires_without_a_retrace() -> None:
    waiting = [(104.2, 104.6, 103.5, 104.3)] * CONFIG.entry_valid_bars
    assert "No retrace" in only([*BASE, *waiting]).reason


def test_target_2_closes_the_trade_and_target_1_is_recorded_first() -> None:
    entry = run_after_entry([])
    up = [(102, entry.target_1 + 0.2, 101.9, entry.target_1), (entry.target_1, entry.target_2 + 0.5, entry.target_1 - 0.3, entry.target_2)]
    setup = run_after_entry(up)
    assert (setup.state, setup.outcome, setup.exit_price) == (TARGET_REACHED, "Target 2", pytest.approx(entry.target_2))
    assert setup.t1_index == ENTRY_INDEX + 1 and (ENTRY_INDEX + 1, T1_EVENT) in setup.events
    assert setup.stop == entry.stop          # the first stop is never moved


def test_stop_loss_and_a_gap_through_it() -> None:
    entry = run_after_entry([])
    hit = run_after_entry([(102, 102.2, entry.stop - 0.5, entry.stop - 0.2)])
    assert (hit.state, hit.exit_price) == (STOP_LOSS_HIT, pytest.approx(entry.stop))
    gapped = run_after_entry([(entry.stop - 2, entry.stop - 1, entry.stop - 3, entry.stop - 1.5)])
    assert (gapped.state, gapped.exit_price) == (STOP_LOSS_HIT, pytest.approx(entry.stop - 2))   # filled at the open


def test_stop_and_target_in_one_candle_counts_as_the_stop() -> None:
    entry = run_after_entry([])
    assert run_after_entry([(102, entry.target_2 + 1, entry.stop - 0.1, 103)]).state == STOP_LOSS_HIT


def test_after_target_1_the_second_stop_sits_at_the_entry() -> None:
    entry = run_after_entry([])
    tail = [(102, entry.target_1 + 0.2, 101.9, entry.target_1), (entry.target_1, entry.target_1 + 0.1, ENTRY - 0.3, ENTRY)]
    trailed = run_after_entry(tail)
    assert (trailed.state, trailed.exit_price) == (TARGET_REACHED, pytest.approx(ENTRY)) and "stopped at the entry" in trailed.outcome
    held = run_after_entry(tail, config=replace(CONFIG, trail_after_target_1=False))
    assert held.state == TRADE_ACTIVE and held.stop == entry.stop


def test_time_exit_at_the_open_of_the_first_bar_after_five_sessions() -> None:
    flat = [(102, 102.6, 101.8, 102.2)] * 30
    setup = run_after_entry(flat)
    frame = two_hour([*BASE, RETRACE, *flat])
    sessions = frame["Date"].dt.normalize().iloc[ENTRY_INDEX:setup.exit_index + 1].nunique()
    assert setup.state == TIME_EXIT and sessions == CONFIG.max_hold_sessions + 1
    assert setup.exit_price == 102 and frame["Date"].iloc[setup.exit_index].strftime("%H:%M") == "09:15"


def test_a_bearish_structure_shift_during_a_long_trade_is_a_warning() -> None:
    entry = run_after_entry([])
    # a swing low at 102.2, then the 104.5 swing high is swept and price closes under that swing low
    tail = [(102.4, 103.6, 102.3, 103.4), (103.4, 104, 102.8, 103), (103, 103.2, 102.2, 102.6), (102.6, 103.8, 102.5, 103.6),
            (103.6, 104.2, 103.4, 104), (104, 105, 103.8, 104.2), (104.2, 104.3, 102, 102.1)]
    assert tail[-1][2] > entry.fill and max(bar[1] for bar in tail) < entry.target_1     # the long trade stays open
    found = evaluate(daily(), two_hour([*BASE, RETRACE, *tail]), CONFIG)
    long = next(setup for setup in found.setups if setup.direction == BULLISH)
    short = next(setup for setup in found.setups if setup.direction == BEARISH and setup.mss_index is not None)
    assert long.state == TRADE_ACTIVE and long.warning_index == short.mss_index == len(BASE) + len(tail)


# ---------------------------------------------------------------- 9: one signal a level

def test_a_swept_level_never_signals_twice() -> None:
    again = [(98.5, 99.4, 98.2, 98.8)] * CONFIG.mss_max_bars + [(98.8, 99.2, 96.5, 98.6), (98.6, 99.3, 96.2, 98.7)]
    found = setups([*FLAT, *SWINGS, SWEEP_BAR, *again])
    assert [setup.level for setup in found].count(LEVEL) == 1
    assert all(setup.level_index != LEVEL_INDEX for setup in found[1:])


def test_a_level_broken_by_a_close_is_dropped() -> None:
    broken = [(98, 98.2, 96.2, 96.5), (96.5, 97.6, 96.3, 97.4), (97.4, 97.6, 96.4, 97.5)]   # closes under 97, then back
    assert all(setup.level != LEVEL for setup in setups([*FLAT, *SWINGS, *broken]))


# ---------------------------------------------------------------- 13: no look-ahead

def random_walk(seed: int, count: int = 420) -> list[Bar]:
    rng = np.random.default_rng(seed)
    close, bars = 100.0, []
    for _ in range(count):
        open_ = close
        close = open_ * (1 + rng.normal(0, 0.012))
        bars.append((open_, max(open_, close) * (1 + abs(rng.normal(0, 0.006))), min(open_, close) * (1 - abs(rng.normal(0, 0.006))), close))
    return bars


@pytest.mark.parametrize("seed", [6, 16, 18])
def test_history_cut_at_any_bar_gives_the_same_events_up_to_that_bar(seed: int) -> None:
    """What the engine said at bar N does not change when later bars arrive: no repainting."""
    bars = random_walk(seed)
    flat_daily = daily(rate=0.002)

    def events(count: int) -> list[tuple]:
        found = evaluate(flat_daily, two_hour(bars[:count]), CONFIG)
        return sorted((setup.direction, setup.sweep_index, setup.level, tuple(event for event in setup.events if event[0] < cut))
                      for setup in found.setups if setup.sweep_index < cut)

    full_run = evaluate(flat_daily, two_hour(bars), CONFIG)
    assert len(full_run.setups) > 10 and any(setup.entry_index is not None for setup in full_run.setups)
    for cut in (60, 133, 200, 287, 351, 419):
        assert events(cut) == events(len(bars)), f"cut at {cut}"


def test_the_same_bars_always_give_the_same_setups() -> None:
    bars = random_walk(5)
    assert evaluate(daily(), two_hour(bars), CONFIG).setups == evaluate(daily(), two_hour(bars), CONFIG).setups


def test_a_decision_uses_only_daily_bars_before_that_day() -> None:
    """Daily bars dated after the setup, however bearish, do not change it."""
    later = pd.DataFrame({"Date": pd.bdate_range("2026-04-01", periods=60), "Open": 20.0, "High": 21.0, "Low": 19.0,
                          "Close": 20.0, "Volume": 1.0})
    with_future = pd.concat([daily(), later], ignore_index=True)
    assert only(BASE, daily_bars=with_future) == only(BASE)


def test_an_entry_price_that_already_traded_is_not_offered() -> None:
    """The gap forms before the structure shift and the shift bar itself dips to the entry: no entry after that."""
    late = [(98.5, 100.6, 98.4, 100.5), (100.5, 102.8, 101, 102.5), (102.5, 103.2, 100.7, 103.1), (103, 104, 102.5, 103.5)]
    setup = only([*FLAT, *SWINGS, SWEEP_BAR, *late])
    assert setup.mss_index == 22 and setup.state != ENTRY_READY and setup.entry_index is None


def test_a_gap_below_the_entry_after_target_1_is_a_loss_not_a_target() -> None:
    entry = run_after_entry([])
    tail = [(102, entry.target_1 + 0.2, 101.9, entry.target_1), (ENTRY - 2, ENTRY - 1, ENTRY - 3, ENTRY - 1.5)]
    setup = run_after_entry(tail)
    assert (setup.state, setup.exit_price) == (STOP_LOSS_HIT, pytest.approx(ENTRY - 2)) and "gap below the entry" in setup.outcome
