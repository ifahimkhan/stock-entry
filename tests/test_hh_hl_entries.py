"""TBC Zone Entry Sequence study: when a stock first showed its current stage."""
from __future__ import annotations

import pandas as pd
import pytest

from analysis.hh_hl_entries import STAGE_HH1, STAGE_HH2, STAGE_HL1, STAGE_NONE, bar_text, stage_since, status_text

pytestmark = pytest.mark.unit


def state(stage: str, entry_fired: bool = False) -> dict:
    return {"stage": stage, "entry_fired": entry_fired}


def test_stage_since_is_the_first_bar_of_the_current_run() -> None:
    states = [state(STAGE_NONE), state(STAGE_HH1), state(STAGE_HH1), state(STAGE_HL1), state(STAGE_HL1), state(STAGE_HL1)]
    assert stage_since(states) == 3
    assert stage_since(states[:3]) == 1
    assert stage_since(states[:1]) == 0


def test_an_earlier_run_of_the_same_stage_does_not_count() -> None:
    states = [state(STAGE_HH1), state(STAGE_NONE), state(STAGE_HH1), state(STAGE_HH1)]
    assert stage_since(states) == 2


def test_an_entry_firing_starts_a_new_status() -> None:
    """HL1 and "Entry 1 fired" are two statuses of the same stage: the date is the bar the entry fired on."""
    states = [state(STAGE_HL1), state(STAGE_HL1), state(STAGE_HL1, entry_fired=True), state(STAGE_HL1, entry_fired=True)]
    assert status_text(states[-1], None) == "Entry 1 fired"
    assert stage_since(states) == 2
    assert status_text(state(STAGE_HH2, entry_fired=True), None) == "Entry 2 fired"


def test_stage_since_of_no_bars_is_none() -> None:
    assert stage_since([]) is None


def test_bar_text_matches_the_scan_formats() -> None:
    stamp = pd.Timestamp("2026-12-04 11:15")
    assert bar_text(stamp, intraday=False) == "2026-12-04"
    assert bar_text(stamp, intraday=True) == "2026-12-04 11:15"
