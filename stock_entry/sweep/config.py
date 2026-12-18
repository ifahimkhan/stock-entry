"""Every parameter of the liquidity sweep engine, in one place. Change a value here, nowhere else."""
from __future__ import annotations

from dataclasses import dataclass

# Signal states. Events (a sweep, a structure shift, a gap) are not trade signals: only ENTRY_READY is.
NO_SETUP = "NO_SETUP"
SWEEP = "LIQUIDITY_SWEEP_DETECTED"
MSS = "MSS_CONFIRMED"
FVG = "FVG_IDENTIFIED"
ENTRY_READY = "ENTRY_READY"
INVALIDATED = "SETUP_INVALIDATED"
TRADE_ACTIVE = "TRADE_ACTIVE"
TARGET_REACHED = "TARGET_REACHED"
STOP_LOSS_HIT = "STOP_LOSS_HIT"
TIME_EXIT = "TIME_EXIT"
CLOSED_STATES = frozenset({INVALIDATED, TARGET_REACHED, STOP_LOSS_HIT, TIME_EXIT})
T1_EVENT = "TARGET_1"          # an event of a running trade, not a state

BULLISH, BEARISH = "Bullish", "Bearish"
SIDEWAYS, REVERSING_UP, REVERSING_DOWN, UNKNOWN = "Sideways", "Reversing up", "Reversing down", "Unknown"


@dataclass(frozen=True)
class SweepConfig:
    # --- swings
    swing_left: int = 3             # 2-hour bars on each side of a minor swing high / low
    swing_right: int = 3            # a swing is known only this many bars after it (no look-ahead)
    daily_swing_left: int = 5       # the same for the daily swings (support and resistance)
    daily_swing_right: int = 5
    level_max_age: int = 120        # a swing level older than this many 2-hour bars is not watched any more
    # --- the sweep candle
    min_wick_pct: float = 40.0      # rejection wick as % of the candle's range, at least
    volume_window: int = 20         # earlier bars of the same time of day the volume is compared with
    volume_min_samples: int = 5     # fewer than this: the volume is "not known", not "low"
    volume_ratio_min: float = 1.2   # volume / that average counts as confirmed from here
    require_volume: bool = False    # True: a sweep without confirmed volume is not a sweep
    # --- market structure shift
    mss_max_bars: int = 12          # 2-hour bars after the sweep to close beyond the minor swing, else invalid
    # --- fair value gap
    fvg_min_atr: float = 0.1        # smallest gap, as a share of the 2-hour ATR
    fvg_max_bars: int = 6           # bars after the structure shift a gap may still form
    # --- daily context
    ema_fast: int = 20
    ema_slow: int = 50
    ema_slope_bars: int = 5         # the slow EMA is "rising" when above its value this many days ago
    long_trends: tuple[str, ...] = (BULLISH, REVERSING_UP)   # daily trends a long entry is allowed in
    # --- entry, stop, targets
    atr_length: int = 14
    entry_retrace_pct: float = 50.0     # 0 = top of the gap, 100 = bottom of the gap
    entry_valid_bars: int = 12          # bars the entry waits for the retrace, else invalid
    stop_buffer_atr: float = 0.25       # stop = sweep low minus this share of the ATR
    stop_buffer_pct: float = 0.2        # used instead when the ATR is not known yet: % of the price
    target_1_r: float = 1.0
    target_2_r: float = 2.0
    min_reward_risk: float = 1.5        # room to the nearest daily resistance, in R; no resistance above = passes
    trail_after_target_1: bool = True   # after Target 1 a second stop sits at the entry; the first is never moved
    max_hold_sessions: int = 5
    # --- money
    capital: float = 50_000.0
    risk_pct: float = 1.0               # of the capital, a trade
    charges_pct_side: float = 0.1       # brokerage and statutory charges, % of the traded value, each side
    slippage_pct_side: float = 0.05     # % of the price, each side
    gap_risk_pct: float = 0.25          # % of the entry added to the risk of a share: a stop can be jumped overnight
    # --- data checks and display
    max_bar_jump_pct: float = 40.0      # a close this far from the one before: split / bonus suspected, stock skipped
    max_daily_mismatch_pct: float = 5.0   # last daily close against the 2-hour close of that day
    show_closed_bars: int = 8           # a finished setup stays on the page for this many 2-hour bars
    session_close: str = "15:30"        # the latest 2-hour bar counts as finished from this time of its day

    @property
    def max_risk(self) -> float:
        return self.capital * self.risk_pct / 100.0
