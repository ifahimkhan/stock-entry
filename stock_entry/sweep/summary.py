"""What the page shows for a stock: the fields of its latest liquidity sweep setup, and a quality score."""
from __future__ import annotations

from typing import Any

from stock_entry.sweep.config import (BEARISH, BULLISH, CLOSED_STATES, ENTRY_READY, FVG, INVALIDATED, MSS,
                                      NO_SETUP, REVERSING_DOWN, REVERSING_UP, SIDEWAYS, STOP_LOSS_HIT, SWEEP, TARGET_REACHED,
                                      TIME_EXIT, TRADE_ACTIVE, SweepConfig)
from stock_entry.sweep.machine import Evaluation, Setup
from stock_entry.swings import bar_time

# The four groups of the page. A sweep, a structure shift and a gap are all "Setup detected": none is a buy.
SETUP_DETECTED, ENTRY_IS_READY, ACTIVE, INVALID, CLOSED = "Setup detected", "Entry ready", "Trade active", "Invalidated", "Closed"
STATUS_OF = {SWEEP: SETUP_DETECTED, MSS: SETUP_DETECTED, FVG: SETUP_DETECTED, ENTRY_READY: ENTRY_IS_READY,
             TRADE_ACTIVE: ACTIVE, INVALIDATED: INVALID, TARGET_REACHED: CLOSED, STOP_LOSS_HIT: CLOSED, TIME_EXIT: CLOSED}
# The step a setup is at, in words: the state names stay in the data, the page shows these.
STEP_OF = {SWEEP: "1 · Sweep", MSS: "2 · Structure shift", FVG: "3 · Gap found", ENTRY_READY: "4 · Entry ready",
           TRADE_ACTIVE: "5 · Trade active", INVALIDATED: "Invalidated", TARGET_REACHED: "Target reached",
           STOP_LOSS_HIT: "Stop-loss hit", TIME_EXIT: "Time exit"}
# Points of the quality score (100 in all). A step not reached yet gives no points, so the score rises as a
# setup moves on; a volume that is not known counts half.
WICK_POINTS, VOLUME_POINTS, TREND_POINTS, GAP_POINTS, REWARD_POINTS = 25, 20, 25, 15, 15
FULL_WICK_PCT, FULL_VOLUME_RATIO, FULL_GAP_ATR, FULL_REWARD_R = 70.0, 2.0, 1.0, 3.0
TREND_SHARE = {BULLISH: 1.0, REVERSING_UP: 0.6, SIDEWAYS: 0.3}
UNKNOWN_VOLUME_SHARE = 0.5
MIRRORED_TREND = {BEARISH: BULLISH, REVERSING_DOWN: REVERSING_UP, SIDEWAYS: SIDEWAYS}   # a bearish setup with its trend
PRICE_DECIMALS = 2

FIELDS = ("sw_state", "sw_status", "sw_step", "sw_direction", "sw_trend", "sw_level", "sw_sweep_price", "sw_sweep_at",
          "sw_wick_pct", "sw_volume_ratio", "sw_mss", "sw_mss_at", "sw_mss_price", "sw_fvg_low", "sw_fvg_high",
          "sw_fvg_at", "sw_entry", "sw_stop", "sw_t1", "sw_t2", "sw_rr", "sw_qty", "sw_capital", "sw_planned_loss",
          "sw_signal_at", "sw_score", "sw_reason", "sw_fill", "sw_entry_at", "sw_t1_hit", "sw_exit_price",
          "sw_outcome", "sw_warning", "sw_note")


def empty_fields(note: str | None = None, trend: str | None = None) -> dict[str, Any]:
    return {**{field: None for field in FIELDS}, "sw_state": NO_SETUP, "sw_trend": trend, "sw_note": note}


def _share(value: float | None, full: float) -> float | None:
    return None if value is None else max(0.0, min(value / full, 1.0))


def quality_score(setup: Setup, trend: str | None, atr: float | None) -> int:
    """0 to 100 from the wick, the volume, the daily trend (with the setup's direction), the gap size and
    the room to the daily resistance. A bearish setup has no entry, so it never gets the last part."""
    with_trend = trend if setup.direction == BULLISH else MIRRORED_TREND.get(trend or "", "")
    gap = None if setup.gap_upper is None or not atr else (setup.gap_upper - setup.gap_lower) / atr
    # no daily resistance above the entry is the best case, not an unknown one
    reward = 0.0 if setup.entry is None else 1.0 if setup.reward_risk is None else _share(setup.reward_risk, FULL_REWARD_R)
    parts = [
        (_share(setup.wick_pct, FULL_WICK_PCT), WICK_POINTS),
        (UNKNOWN_VOLUME_SHARE if setup.volume_ratio is None else _share(setup.volume_ratio - 1.0, FULL_VOLUME_RATIO - 1.0), VOLUME_POINTS),
        (TREND_SHARE.get(with_trend, 0.0), TREND_POINTS),
        (_share(gap, FULL_GAP_ATR) or 0.0, GAP_POINTS),
        (reward, REWARD_POINTS),
    ]
    return round(sum(share * points for share, points in parts))


def shown_setup(evaluation: Evaluation, config: SweepConfig) -> Setup | None:
    """The setup of the stock's row: a bullish one that is still open first, else the one that changed
    last. A finished setup is shown for `show_closed_bars` bars, then the stock has no setup."""
    last_bar = len(evaluation.bars) - 1
    latest = {}
    for setup in evaluation.setups:
        latest[setup.direction] = setup       # setups are in time order: the last of each direction stays
    fresh = [setup for setup in latest.values()
             if setup.state not in CLOSED_STATES or last_bar - setup.state_index <= config.show_closed_bars]
    if not fresh:
        return None
    open_longs = [setup for setup in fresh if setup.direction == BULLISH and setup.state not in CLOSED_STATES]
    return open_longs[0] if open_longs else max(fresh, key=lambda setup: setup.state_index)


def _price(value: float | None) -> float | None:
    return None if value is None else round(float(value), PRICE_DECIMALS)


def scan_fields(evaluation: Evaluation, config: SweepConfig) -> dict[str, Any]:
    """The `sw_` fields of a scan row."""
    trend = evaluation.context.at(None)["trend"]
    if evaluation.note:
        return empty_fields(evaluation.note, trend)
    setup = shown_setup(evaluation, config)
    if setup is None:
        return empty_fields(None, trend)
    when = lambda index: None if index is None else bar_time(evaluation.bars["Date"].iloc[index])   # noqa: E731
    atr = None
    if setup.gap_index is not None:
        from stock_entry.smc import wilder_atr   # here: only a setup with a gap needs it

        frame = evaluation.bars
        value = wilder_atr(frame["High"].to_numpy(dtype=float), frame["Low"].to_numpy(dtype=float),
                           frame["Close"].to_numpy(dtype=float), config.atr_length)[setup.gap_index]
        atr = float(value) if value == value else None
    # entry, stop, targets and quantity are shown only for an entry that is ready or a trade that was taken:
    # a setup that did not qualify must not read like one that did
    long_plan = setup.direction == BULLISH and (setup.state == ENTRY_READY or setup.entry_index is not None)
    return {
        "sw_state": setup.state, "sw_status": STATUS_OF[setup.state], "sw_step": STEP_OF[setup.state], "sw_direction": setup.direction, "sw_trend": trend,
        "sw_level": _price(setup.level), "sw_sweep_price": _price(setup.sweep_price), "sw_sweep_at": when(setup.sweep_index),
        "sw_wick_pct": round(setup.wick_pct, 1),
        "sw_volume_ratio": None if setup.volume_ratio is None else round(setup.volume_ratio, 2),
        "sw_mss": setup.mss_index is not None, "sw_mss_at": when(setup.mss_index), "sw_mss_price": _price(setup.mss_price),
        "sw_fvg_low": _price(setup.gap_lower), "sw_fvg_high": _price(setup.gap_upper), "sw_fvg_at": when(setup.gap_index),
        "sw_entry": _price(setup.entry) if long_plan else None, "sw_stop": _price(setup.stop) if long_plan else None,
        "sw_t1": _price(setup.target_1) if long_plan else None, "sw_t2": _price(setup.target_2) if long_plan else None,
        "sw_rr": None if setup.reward_risk is None else round(setup.reward_risk, 2),
        "sw_qty": setup.quantity if long_plan else None, "sw_capital": setup.capital_used if long_plan else None,
        "sw_planned_loss": setup.planned_loss if long_plan else None,
        "sw_signal_at": when(setup.state_index), "sw_score": quality_score(setup, trend, atr),
        "sw_reason": setup.reason, "sw_fill": _price(setup.fill), "sw_entry_at": when(setup.entry_index),
        "sw_t1_hit": setup.t1_index is not None if setup.entry_index is not None else None,
        "sw_exit_price": _price(setup.exit_price), "sw_outcome": setup.outcome,
        "sw_warning": None if setup.warning_index is None else f"Bearish structure shift on {when(setup.warning_index)}",
        "sw_note": None,
    }
