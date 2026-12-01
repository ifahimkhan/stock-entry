"""Trap rules of the TBC Zone Entry list (3LL-HH / 4LL-HH): setups to ignore.

Each rule looks at one clean HH (the Zone Entry) and the swings since the previous clean HH:

1. three or more LHs, an LH breakout, and a close between that breakout and the HH above the High of the
   third LH candle counting back from the HH (the move already took back most of the fall)
2. three or more of those LHs were HHs on the chart before the clean-up (a wide range, not a downtrend)
3. an LH breakout, and a close after it above the High of the previous HH candle, on any bar up to the
   next HH after this one (so also after this HH, while no new HH has formed)
4. two LLs next to each other more than MAX_LL_GAP_DAYS calendar days apart
5. after the HH an HL formed and a later close is below that HL's close
6. an HL sits between the last LL and the HH: the price already bounced and pulled back, so the HH is the
   top of the second leg up and comes late

Rules 1, 2, 4 and 6 are fixed once the HH is known; rules 3 and 5 can turn true on a later bar.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock_entry.swings import HH, HL, LH, LL, NONE

TRAP_LH_COUNT = 3            # rules 1 and 2: LHs needed since the previous HH
MAX_LL_GAP_DAYS = 50         # rule 4
TRAP_REASONS = {
    1: "Rule 1: closed above the 3rd LH's high before the HH",
    2: "Rule 2: 3 HHs inside the LLs (range, not a downtrend)",
    3: "Rule 3: closed above the previous HH's high after the LH breakout",
    4: f"Rule 4: more than {MAX_LL_GAP_DAYS} days between two LLs",
    5: "Rule 5: closed below the HL that followed the HH",
    6: "Rule 6: an HL between the last LL and the HH (late HH)",
}


def _breakout_before(breakout: np.ndarray, lhs: np.ndarray, pos: int) -> int | None:
    """Position of the LH breakout that led to the HH: the last one after the latest LH, up to the HH."""
    if not len(lhs):
        return None
    hits = np.flatnonzero(breakout[lhs[-1] + 1:pos + 1])
    return int(lhs[-1]) + 1 + int(hits[-1]) if len(hits) else None


def _closed_below_hl(clean: np.ndarray, close: np.ndarray, pos: int) -> bool:
    """Rule 5. Only when the first label after the HH is an HL."""
    later = np.flatnonzero(clean[pos + 1:] != NONE)
    if not len(later) or clean[pos + 1 + later[0]] != HL:
        return False
    hl = pos + 1 + int(later[0])
    return bool(np.any(close[hl + 1:] < close[hl]))


def zone_trap_rules(frame: pd.DataFrame, pos: int) -> list[int]:
    """Numbers of the trap rules the clean HH at position `pos` breaks (empty = not a trap).

    `frame`: analysed bars, oldest first (Date, High, Close, swing_label, swing_clean, lh_breakout)."""
    clean, raw = frame["swing_clean"].to_numpy(), frame["swing_label"].to_numpy()
    close, high = frame["Close"].to_numpy(dtype=float), frame["High"].to_numpy(dtype=float)
    breakout = frame["lh_breakout"].to_numpy(dtype=bool)
    earlier = np.flatnonzero(clean[:pos] == HH)
    previous = int(earlier[-1]) if len(earlier) else None
    start = 0 if previous is None else previous + 1
    lhs = start + np.flatnonzero(clean[start:pos] == LH)
    lls = start + np.flatnonzero(clean[start:pos] == LL)
    broke = _breakout_before(breakout, lhs, pos)
    run_up = close[0:0] if broke is None else close[broke + 1:pos]   # closes after the LH breakout, before the HH
    rules = []
    if len(lhs) >= TRAP_LH_COUNT and np.any(run_up > high[lhs[-TRAP_LH_COUNT]]):
        rules.append(1)
    if int(np.sum(raw[lhs] == HH)) >= TRAP_LH_COUNT:
        rules.append(2)
    later = np.flatnonzero(clean[pos + 1:] == HH)
    until = pos + 1 + int(later[0]) if len(later) else len(close)   # the next HH ends the watch of rule 3
    if previous is not None and broke is not None and np.any(close[broke + 1:until] > high[previous]):
        rules.append(3)
    if len(lls) >= 2:
        days = pd.to_datetime(frame["Date"]).to_numpy()[lls]
        if np.diff(days).max() > np.timedelta64(MAX_LL_GAP_DAYS, "D"):
            rules.append(4)
    if _closed_below_hl(clean, close, pos):
        rules.append(5)
    if len(lls) and np.any(clean[lls[-1] + 1:pos] == HL):
        rules.append(6)
    return rules


def trap_text(rules: list[int]) -> str | None:
    """The rules as one line for the page; None when there is none."""
    return "; ".join(TRAP_REASONS[rule] for rule in rules) or None
