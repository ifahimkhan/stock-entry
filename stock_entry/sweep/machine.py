"""The liquidity sweep state machine: one pass over the 2-hour bars of a stock, oldest to newest.

    sweep of a confirmed swing low  ->  close above the minor swing high (structure shift)
    ->  a fair value gap left by that move  ->  entry on a retrace into the gap  ->  trade and its exits

A decision at bar i reads bars up to i only, so the setups of a history are the same whether more bars
follow or not: the daily scan and the backtest call this one function. Bearish setups run through the same
code on mirrored prices and stop at the gap: shares cannot be held short overnight, so they are shown as
information and never become a trade.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.smc import wilder_atr
from stock_entry.sweep.config import (BEARISH, BULLISH, CLOSED_STATES, ENTRY_READY, FVG, INVALIDATED, MSS,
                                      STOP_LOSS_HIT, SWEEP, T1_EVENT, TARGET_REACHED, TIME_EXIT, TRADE_ACTIVE,
                                      SweepConfig)
from stock_entry.sweep.context import DailyContext
from stock_entry.sweep.events import (Gap, Pivot, clean_bars, find_gaps, find_pivots, jump_pct, volume_ratio,
                                      wick_pct)
from stock_entry.sweep.risk import entry_price, position_size, trade_plan


@dataclass(frozen=True)
class Setup:
    direction: str
    level: float                 # the swing low (high) that was swept
    level_index: int
    sweep_index: int
    sweep_price: float           # the low (high) of the sweep candle
    wick_pct: float
    volume_ratio: float | None
    state: str
    state_index: int             # bar of the latest state change
    events: tuple[tuple[int, str], ...]
    mss_index: int | None = None
    mss_price: float | None = None
    gap_index: int | None = None
    gap_lower: float | None = None
    gap_upper: float | None = None
    entry: float | None = None
    stop: float | None = None
    target_1: float | None = None
    target_2: float | None = None
    trend: str | None = None             # daily trend when the entry was last judged
    reward_risk: float | None = None     # room to the nearest daily resistance, in R
    quantity: int | None = None
    capital_used: float | None = None
    planned_loss: float | None = None
    reason: str | None = None            # why it is not (or no longer) a trade
    entry_index: int | None = None
    fill: float | None = None
    t1_index: int | None = None
    exit_index: int | None = None
    exit_price: float | None = None
    outcome: str | None = None
    warning_index: int | None = None     # a bearish structure shift while the long trade ran


@dataclass(frozen=True)
class Evaluation:
    setups: tuple[Setup, ...]    # every setup of the history, both directions, in the order they started
    bars: pd.DataFrame           # the cleaned 2-hour bars the indexes point into
    context: DailyContext
    note: str | None = None      # why nothing was evaluated (too few bars, suspect prices)


@dataclass(frozen=True)
class _Bars:
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    slots: np.ndarray      # time of day of each bar
    days: np.ndarray       # trading day of each bar
    atr: np.ndarray


def _move(setup: Setup, state: str, i: int, **changes: Any) -> Setup:
    return replace(setup, state=state, state_index=i, events=(*setup.events, (i, state)), **changes)


def _invalid(setup: Setup, i: int, reason: str) -> Setup:
    return _move(setup, INVALIDATED, i, reason=reason)


class _Pass:
    """One direction. Prices are those of a long setup; the bearish pass gets mirrored bars."""

    def __init__(self, bars: _Bars, config: SweepConfig, context: DailyContext | None, direction: str) -> None:
        self.b, self.config, self.context, self.direction = bars, config, context, direction
        pivots = find_pivots(bars.high, bars.low, config.swing_left, config.swing_right)
        self.lows = [pivot for pivot in pivots if not pivot.is_high]
        self.highs = [pivot for pivot in pivots if pivot.is_high]
        self.gaps: list[Gap] = find_gaps(bars.high, bars.low)

    def run(self) -> list[Setup]:
        b, config = self.b, self.config
        live: dict[int, float] = {}      # confirmed swing lows not yet swept or broken: bar -> price
        known_highs: list[Pivot] = []
        next_low = next_high = 0
        current: Setup | None = None
        done: list[Setup] = []
        for i in range(len(b.close)):
            # a swing confirmed by bar i-1 is known from bar i on
            while next_low < len(self.lows) and self.lows[next_low].confirm < i:
                live[self.lows[next_low].index] = self.lows[next_low].price
                next_low += 1
            while next_high < len(self.highs) and self.highs[next_high].confirm < i:
                known_highs.append(self.highs[next_high])
                next_high += 1
            swept: list[tuple[float, int]] = []
            for index, price in list(live.items()):
                if i - index > config.level_max_age:
                    del live[index]
                elif b.low[i] < price:
                    del live[index]          # used once: swept, or broken by a close below it
                    if b.close[i] > price:
                        swept.append((price, index))
            if current is None:
                current = self._sweep(i, swept) if swept else None
                continue
            current = self._advance(current, i, known_highs)
            if current.state in CLOSED_STATES:
                done.append(current)
                current = None
        return done if current is None else [*done, current]

    def _sweep(self, i: int, swept: list[tuple[float, int]]) -> Setup | None:
        b, config = self.b, self.config
        level, index = min(swept)        # several levels taken in one candle: the lowest one
        wick = wick_pct(b.open[i], b.high[i], b.low[i], b.close[i])
        if wick is None or wick < config.min_wick_pct:
            return None
        ratio = volume_ratio(b.volume, b.slots, i, config.volume_window, config.volume_min_samples)
        if config.require_volume and (ratio is None or ratio < config.volume_ratio_min):
            return None
        return Setup(direction=self.direction, level=level, level_index=index, sweep_index=i,
                     sweep_price=float(b.low[i]), wick_pct=wick, volume_ratio=ratio, state=SWEEP, state_index=i,
                     events=((i, SWEEP),))

    def _advance(self, setup: Setup, i: int, known_highs: list[Pivot]) -> Setup:
        b, config = self.b, self.config
        if setup.state == ENTRY_READY:
            return self._entry(setup, i)
        if setup.state == TRADE_ACTIVE:
            return self._manage(setup, i)
        if b.low[i] < setup.sweep_price:
            return _invalid(setup, i, "Price traded beyond the sweep candle.")
        if setup.state == SWEEP:
            above = [pivot for pivot in known_highs if pivot.price > b.close[setup.sweep_index]]
            minor = max(above, key=lambda pivot: pivot.index) if above else None
            if minor is not None and b.close[i] > minor.price:      # a close, never a wick
                setup = _move(setup, MSS, i, mss_index=i, mss_price=minor.price)
            elif i - setup.sweep_index >= config.mss_max_bars:
                return _invalid(setup, i, f"No structure shift within {config.mss_max_bars} bars of the sweep.")
            else:
                return setup
        if setup.state == MSS:
            gap = self._gap(setup, i)
            if gap is None:
                if i - setup.mss_index >= config.fvg_max_bars:
                    return _invalid(setup, i, f"No fair value gap within {config.fvg_max_bars} bars of the structure shift.")
                return setup
            setup = _move(setup, FVG, i, gap_index=gap.index, gap_lower=gap.lower, gap_upper=gap.upper)
            return self._qualify(self._plan(setup), i) if self.context is not None else setup
        # FVG identified, not (yet) an entry
        if b.low[i] <= setup.gap_lower:
            return _invalid(setup, i, "The fair value gap was filled.")
        if self.context is not None and b.low[i] <= setup.entry:
            return _invalid(setup, i, "Price retraced into the gap before the setup qualified.")
        if i - setup.state_index >= config.entry_valid_bars:
            return _invalid(setup, i, f"No entry within {config.entry_valid_bars} bars of the gap.")
        return self._qualify(setup, i) if self.context is not None else setup

    def _gap(self, setup: Setup, i: int) -> Gap | None:
        """The latest gap left by the move since the sweep that is large enough and, by bar i, not filled.
        For a long setup the entry price inside the gap must not have traded either: an entry that price
        already came back to is not offered afterwards."""
        b, config = self.b, self.config
        for gap in reversed(self.gaps):
            if gap.index > i or gap.index - 2 < setup.sweep_index:
                continue
            atr = b.atr[gap.index]
            large = (gap.upper - gap.lower) >= config.fvg_min_atr * atr if np.isfinite(atr) else gap.upper > gap.lower
            untouched = gap.lower if self.context is None else entry_price(gap.lower, gap.upper, config)
            if large and (gap.index == i or b.low[gap.index + 1:i + 1].min() > untouched):
                return gap
        return None

    def _plan(self, setup: Setup) -> Setup:
        plan = trade_plan(setup.gap_lower, setup.gap_upper, setup.sweep_price, self.b.atr[setup.sweep_index], self.config)
        return replace(setup, entry=plan["entry"], stop=plan["stop"], target_1=plan["target_1"], target_2=plan["target_2"])

    def _qualify(self, setup: Setup, i: int) -> Setup:
        """ENTRY_READY when the daily trend allows a long, there is room to the daily resistance and at
        least one share fits the risk budget. Judged on the daily bars before the day of bar i."""
        config, day = self.config, self.b.days[i]
        trend = self.context.at(day)["trend"]
        resistance = self.context.resistance_above(setup.entry, day)
        risk = setup.entry - setup.stop
        reward_risk = None if resistance is None or risk <= 0 else (resistance - setup.entry) / risk
        size = position_size(setup.entry, setup.stop, config)
        reason = None
        if trend not in config.long_trends:
            reason = f"Daily trend is {trend.lower()}: no long entry."
        elif reward_risk is not None and reward_risk < config.min_reward_risk:
            reason = f"Only {reward_risk:.1f} R to the daily resistance (needs {config.min_reward_risk:g})."
        elif size["quantity"] < 1:
            reason = size["note"]
        judged = replace(setup, trend=trend, reward_risk=reward_risk, quantity=size["quantity"],
                         capital_used=size["capital_used"], planned_loss=size["planned_loss"], reason=reason)
        return judged if reason else _move(judged, ENTRY_READY, i)

    def _entry(self, setup: Setup, i: int) -> Setup:
        """A resting buy order at the entry price, from the bar after the setup qualified."""
        b, config = self.b, self.config
        if b.open[i] <= setup.stop:
            return _invalid(setup, i, "Price opened below the stop before the entry.")
        if b.low[i] <= setup.entry:
            filled = _move(setup, TRADE_ACTIVE, i, entry_index=i, fill=float(min(setup.entry, b.open[i])))
            if b.low[i] <= setup.stop:       # entry and stop in one candle: the stop is assumed
                return _move(filled, STOP_LOSS_HIT, i, exit_index=i, exit_price=setup.stop, outcome="Stop-loss")
            return filled
        if b.high[i] >= setup.target_1:
            return _invalid(setup, i, "Price reached Target 1 without a retrace to the entry.")
        if i - setup.state_index >= config.entry_valid_bars:
            return _invalid(setup, i, f"No retrace to the entry within {config.entry_valid_bars} bars.")
        return setup

    def _manage(self, setup: Setup, i: int) -> Setup:
        """A running long trade. The first stop is never moved; after Target 1 a second stop sits at the entry."""
        b, config = self.b, self.config
        sessions = len(np.unique(b.days[setup.entry_index:i + 1]))
        if sessions > config.max_hold_sessions:
            return _move(setup, TIME_EXIT, i, exit_index=i, exit_price=float(b.open[i]),
                         outcome=f"Time exit after {config.max_hold_sessions} sessions")
        trailing = setup.t1_index is not None and config.trail_after_target_1
        stop = setup.fill if trailing else setup.stop
        if b.low[i] <= stop:                 # stop and target in one candle: the stop is assumed
            price = float(min(stop, b.open[i]))      # a gap through the stop fills at the open
            if trailing and price >= setup.fill:
                return _move(setup, TARGET_REACHED, i, exit_index=i, exit_price=price, outcome="Target 1, then stopped at the entry")
            if trailing:     # opened under the entry: a loss, whatever happened before
                return _move(setup, STOP_LOSS_HIT, i, exit_index=i, exit_price=price, outcome="Target 1, then a gap below the entry")
            return _move(setup, STOP_LOSS_HIT, i, exit_index=i, exit_price=price, outcome="Stop-loss")
        if b.high[i] >= setup.target_2:
            return _move(setup, TARGET_REACHED, i, exit_index=i, exit_price=setup.target_2, outcome="Target 2",
                         t1_index=setup.t1_index if setup.t1_index is not None else i)
        if setup.t1_index is None and b.high[i] >= setup.target_1:
            return replace(setup, t1_index=i, events=(*setup.events, (i, T1_EVENT)))
        return setup


def _bars(frame: pd.DataFrame, config: SweepConfig, mirrored: bool) -> _Bars:
    open_, high, low, close = (frame[column].to_numpy(dtype=float) for column in ("Open", "High", "Low", "Close"))
    atr = wilder_atr(high, low, close, config.atr_length)
    if mirrored:     # a bearish setup is a bullish one on negated prices: highs and lows trade places
        open_, high, low, close = -open_, -low, -high, -close
    times = pd.to_datetime(frame["Date"])
    return _Bars(open_, high, low, close, frame["Volume"].to_numpy(dtype=float),
                 times.dt.strftime("%H:%M").to_numpy(), times.dt.normalize().to_numpy(), atr)


def _unmirror(setup: Setup) -> Setup:
    return replace(setup, level=-setup.level, sweep_price=-setup.sweep_price,
                   mss_price=None if setup.mss_price is None else -setup.mss_price,
                   gap_lower=None if setup.gap_upper is None else -setup.gap_upper,
                   gap_upper=None if setup.gap_lower is None else -setup.gap_lower)


def _with_warnings(longs: list[Setup], shorts: list[Setup]) -> list[Setup]:
    """A long trade gets the bar of the first bearish structure shift that happened while it ran."""
    shifts = sorted(short.mss_index for short in shorts if short.mss_index is not None)

    def warned(setup: Setup) -> Setup:
        if setup.entry_index is None:
            return setup
        last = setup.exit_index if setup.exit_index is not None else float("inf")
        during = [index for index in shifts if setup.entry_index < index <= last]
        return replace(setup, warning_index=during[0]) if during else setup

    return [warned(setup) for setup in longs]


def _data_note(frame: pd.DataFrame, context: DailyContext, config: SweepConfig) -> str | None:
    needed = config.swing_left + config.swing_right + config.atr_length + 3
    if len(frame) < needed:
        return f"Too few 2-hour bars ({len(frame)}, needs {needed})."
    jump = jump_pct(frame["Close"].to_numpy(dtype=float))
    if jump > config.max_bar_jump_pct:
        return f"A 2-hour close moved {jump:.0f}% in one bar: split or bonus suspected, bars not adjusted."
    days = pd.to_datetime(frame["Date"]).dt.normalize()
    earlier = frame[days < days.iloc[-1]]
    if len(earlier):       # the latest finished day both sources have
        daily_close = context.last_close(earlier["Date"].iloc[-1])
        two_hour_close = float(earlier["Close"].iloc[-1])
        if daily_close and abs(two_hour_close / daily_close - 1.0) * 100.0 > config.max_daily_mismatch_pct:
            return "Daily and 2-hour prices disagree: one of them is adjusted for a split or bonus, the other is not."
    return None


def evaluate(daily: pd.DataFrame | None, two_hour: pd.DataFrame | None, config: SweepConfig) -> Evaluation:
    """Every setup in the 2-hour bars given (pass finished bars only), judged with the daily bars before each
    bar's day. Deterministic: the same bars always give the same setups."""
    frame = clean_bars(two_hour)
    context = DailyContext(daily, config)
    note = _data_note(frame, context, config)
    if note:
        return Evaluation((), frame, context, note)
    longs = _Pass(_bars(frame, config, mirrored=False), config, context, BULLISH).run()
    shorts = [_unmirror(setup) for setup in _Pass(_bars(frame, config, mirrored=True), config, None, BEARISH).run()]
    setups = sorted([*_with_warnings(longs, shorts), *shorts], key=lambda setup: (setup.sweep_index, setup.direction))
    return Evaluation(tuple(setups), frame, context)
