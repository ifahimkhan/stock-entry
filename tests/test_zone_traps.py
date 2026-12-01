"""Trap rules of the Zone Entry list: which 3LL-HH / 4LL-HH setups are ignored."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry.zone_traps import TRAP_REASONS, trap_text, zone_trap_rules

pytestmark = pytest.mark.unit


WICK = 2.0   # every candle's High is this far above its close


def frame(rows: list[tuple], step_days: int = 5) -> pd.DataFrame:
    """rows: (close, clean label, raw label or None = same, breakout flag); one bar every `step_days` days."""
    dates = pd.date_range("2026-01-01", periods=len(rows), freq=f"{step_days}D")
    return pd.DataFrame({
        "Date": dates, "Close": [float(r[0]) for r in rows], "High": [float(r[0]) + WICK for r in rows],
        "swing_clean": [r[1] for r in rows],
        "swing_label": [r[1] if len(r) < 3 or r[2] is None else r[2] for r in rows],
        "lh_breakout": [len(r) > 3 and bool(r[3]) for r in rows]})


# Previous HH (120), three LH / LL pairs falling, an LH breakout, then the Zone Entry HH at the last row.
CLEAN = [(120, "HH"), (110, "LH"), (100, "LL"), (105, "LH"), (95, "LL"), (98, "LH"), (90, "LL"),
         (99, "", None, True), (101, ""), (104, "HH")]
HH_POS = len(CLEAN) - 1


def changed(position: int, row: tuple) -> list[tuple]:
    return [row if i == position else old for i, old in enumerate(CLEAN)]


def test_clean_setup_is_not_a_trap() -> None:
    assert zone_trap_rules(frame(CLEAN), HH_POS) == []
    assert trap_text([]) is None


def test_rule_1_close_above_the_high_of_the_third_lh_before_the_hh() -> None:
    rows = changed(8, (113, ""))                      # after the breakout, above the first LH's High (110 + 2)
    assert zone_trap_rules(frame(rows), HH_POS) == [1]
    assert zone_trap_rules(frame(changed(8, (112, ""))), HH_POS) == []   # above its close only: at the High, no trap
    assert zone_trap_rules(frame(changed(7, (113, "", None, True))), HH_POS) == []   # the breakout candle itself
    no_breakout = [row[:2] for row in rows]
    assert zone_trap_rules(frame(no_breakout), HH_POS) == []
    two_lh = [(120, "HH"), (100, "LL"), (105, "LH"), (95, "LL"), (98, "LH"), (90, "LL"),
              (99, "", None, True), (113, ""), (114, "HH")]
    assert zone_trap_rules(frame(two_lh), len(two_lh) - 1) == []


def test_rule_2_three_lhs_that_were_hhs_before_the_clean_up() -> None:
    rows = [(r[0], r[1], "HH" if r[1] == "LH" else None, len(r) > 3 and r[3]) for r in CLEAN]
    assert zone_trap_rules(frame(rows), HH_POS) == [2]
    only_two = [CLEAN[0], (110, "LH"), *rows[2:]]
    assert zone_trap_rules(frame(only_two), HH_POS) == []


def test_rule_3_close_above_the_high_of_the_previous_hh_after_the_breakout() -> None:
    assert zone_trap_rules(frame(changed(1, (123, "LH"))), HH_POS) == []            # before the breakout
    assert zone_trap_rules(frame(changed(8, (123, ""))), HH_POS) == [1, 3]          # between breakout and HH
    assert zone_trap_rules(frame(changed(8, (121, ""))), HH_POS) == [1]             # above its close (120), not its High (122)
    assert zone_trap_rules(frame([*CLEAN, (103, ""), (123, "")]), HH_POS) == [3]    # after this HH, no new HH yet (KFINTECH)
    assert zone_trap_rules(frame([*CLEAN, (121, "")]), HH_POS) == []                # above the previous HH's close only
    assert zone_trap_rules(frame(changed(9, (123, "HH"))), HH_POS) == [3]           # the HH candle itself
    assert zone_trap_rules(frame([*CLEAN, (110, "HH"), (123, "")]), HH_POS) == []   # a next HH formed first: no longer watched
    assert zone_trap_rules(frame([row[:2] for row in changed(8, (123, ""))]), HH_POS) == []   # no breakout
    without_previous = changed(8, (500, ""))[1:]
    assert zone_trap_rules(frame(without_previous), HH_POS - 1) == [1]


def test_rule_4_two_lls_more_than_fifty_days_apart() -> None:
    assert zone_trap_rules(frame(CLEAN, step_days=25), HH_POS) == []       # LLs two bars apart: 50 days
    assert zone_trap_rules(frame(CLEAN, step_days=26), HH_POS) == [4]      # 52 days


def test_rule_5_close_below_the_hl_after_the_hh() -> None:
    holds = [*CLEAN, (100, "HL"), (102, "")]
    assert zone_trap_rules(frame(holds), HH_POS) == []
    breaks = [*CLEAN, (100, "HL"), (99, "")]
    assert zone_trap_rules(frame(breaks), HH_POS) == [5]
    other_label_first = [*CLEAN, (103, "LH"), (100, "HL"), (99, "")]
    assert zone_trap_rules(frame(other_label_first), HH_POS) == []


def test_rule_6_an_hl_between_the_last_ll_and_the_hh() -> None:
    late = [*CLEAN[:8], (96, "HL"), CLEAN[9]]                  # LL, breakout, a pullback to an HL, then the HH
    assert zone_trap_rules(frame(late), HH_POS) == [6]
    before_the_last_ll = [*CLEAN[:5], (97, "HL"), *CLEAN[6:]]   # an HL earlier in the fall: the HH still comes off the last LL
    assert zone_trap_rules(frame(before_the_last_ll), HH_POS) == []
    no_ll = [(120, "HH"), (110, "LH"), (104, "HL"), (112, "HH")]   # nothing to count from
    assert zone_trap_rules(frame(no_ll), len(no_ll) - 1) == []


def test_only_the_swings_since_the_previous_hh_count() -> None:
    older = [(200, "HH"), (190, "LH", "HH"), (180, "LH", "HH"), (170, "LH", "HH"), *CLEAN]
    assert zone_trap_rules(frame(older), len(older) - 1) == []


def test_text_names_every_rule() -> None:
    assert trap_text([1, 5]) == f"{TRAP_REASONS[1]}; {TRAP_REASONS[5]}"


def test_summary_carries_the_trap_only_when_asked_and_only_from_3_lls_on() -> None:
    from stock_entry.swings import empty_swing_summary, ll_count_at_hh, swing_summary

    def analysed(rows: list[tuple]) -> pd.DataFrame:
        bars = frame(rows, step_days=26)
        return bars.assign(High=bars["Close"], Low=bars["Close"], before_entry=bars["swing_clean"] == "HH",
                           hh_ll_count=ll_count_at_hh(bars["swing_clean"].to_numpy()),
                           ang_ll_ll=float("nan"), ang_ll_hl=float("nan"), ll3_hh=False, ll4_hh=False,
                           lh_breakout_level=float("nan"))

    trapped = analysed(CLEAN)
    assert swing_summary(trapped, traps=True)["before_entry_trap"] == TRAP_REASONS[4]
    assert swing_summary(trapped)["before_entry_trap"] is None                      # the 2-hour list: no trap rules
    two_ll = analysed([row for i, row in enumerate(CLEAN) if i != 2])               # 2 LLs: not a Zone Entry
    assert swing_summary(two_ll, traps=True)["before_entry_trap"] is None
    five_ll = analysed([*CLEAN[:7], (96, "LH"), (88, "LL"), (95, "LH"), (86, "LL"), *CLEAN[7:]])   # 5 LLs: TBC Zone Entry 5+LL list
    summary = swing_summary(five_ll, traps=True)
    assert (summary["before_entry_ll"], summary["before_entry_pattern"]) == (5, None)
    assert summary["before_entry_trap"] == f"{TRAP_REASONS[1]}; {TRAP_REASONS[4]}"   # 101 closed above the 3rd LH back (98)
    assert empty_swing_summary()["before_entry_trap"] is None
    broken = trapped.drop(columns="swing_label")                                    # the trap rules cannot run
    summary = swing_summary(broken, traps=True)
    assert summary["before_entry_trap"] is None and summary["before_entry_pattern"] == "3LL-HH"
