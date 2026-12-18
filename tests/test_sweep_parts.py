"""Liquidity sweep: position sizing, bar cleaning and session handling, daily context, scan fields, job."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from stock_entry.config import Settings
from stock_entry.sweep import job
from stock_entry.sweep.backtest import TRADE_COLUMNS, totals, trades_of
from stock_entry.sweep.config import (BEARISH, BULLISH, ENTRY_READY, INVALIDATED, NO_SETUP, REVERSING_DOWN, REVERSING_UP,
                                      SIDEWAYS, STOP_LOSS_HIT, TARGET_REACHED, TRADE_ACTIVE, UNKNOWN, SweepConfig)
from stock_entry.sweep.context import DailyContext, trend_of
from stock_entry.sweep.events import clean_bars, completed_bars, find_gaps, find_pivots, volume_ratio, wick_pct
from stock_entry.sweep.machine import evaluate
from stock_entry.sweep.risk import net_result, position_size, stop_price, trade_plan
from stock_entry.sweep.summary import ACTIVE, CLOSED, ENTRY_IS_READY, INVALID, SETUP_DETECTED, FIELDS, scan_fields
from tests.sweep_bars import BASE, CONFIG, ENTRY, FLAT, GAP_HIGH, GAP_LOW, LEVEL, RETRACE, SWEEP_BAR, SWEEP_LOW, SWINGS, daily, mirrored, two_hour

DEFAULT = SweepConfig()


# ---------------------------------------------------------------- 10, 11: stop and position size

def test_position_size_counts_charges_slippage_and_gap_risk() -> None:
    size = position_size(500.0, 490.0, DEFAULT)
    per_share = 10 + (500 + 490) * 0.0015 + 500 * 0.0025            # risk + costs of both sides + gap allowance
    assert size["quantity"] == int(500 // per_share) == 39
    assert size["planned_loss"] <= DEFAULT.max_risk == 500 and size["capital_used"] <= DEFAULT.capital
    assert (size["risk_per_share"], size["note"]) == (10.0, None)


def test_quantity_is_capped_by_the_capital() -> None:
    size = position_size(2000.0, 1998.0, DEFAULT)                    # tiny risk a share: the risk budget allows hundreds
    assert size["quantity"] == 24 and size["capital_used"] <= 50_000 and "capital" in size["note"]


@pytest.mark.parametrize("entry, stop, word", [(60_000.0, 59_990.0, "costs more than the capital"),
                                               (1000.0, 400.0, "above the risk budget"), (100.0, 100.0, "not below"), (100.0, 105.0, "not below")])
def test_no_position_when_it_does_not_fit(entry: float, stop: float, word: str) -> None:
    size = position_size(entry, stop, DEFAULT)
    assert size["quantity"] == 0 and word in size["note"] and size["capital_used"] == 0


def test_stop_sits_under_the_sweep_low_by_the_buffer() -> None:
    assert stop_price(100.0, 4.0, DEFAULT) == pytest.approx(100 - 0.25 * 4)
    assert stop_price(100.0, float("nan"), DEFAULT) == pytest.approx(100 - 0.2)        # no ATR yet: % of the price
    plan = trade_plan(100.6, 102.5, 96.0, 2.0, DEFAULT)
    assert (plan["entry"], plan["stop"]) == (pytest.approx(101.55), pytest.approx(95.5))
    assert (plan["target_1"], plan["target_2"]) == (pytest.approx(101.55 + 6.05), pytest.approx(101.55 + 12.1))
    assert trade_plan(100.6, 102.5, 96.0, 2.0, replace(DEFAULT, entry_retrace_pct=0))["entry"] == 102.5


def test_net_result_takes_costs_from_both_sides() -> None:
    assert net_result(100.0, 110.0, 10, DEFAULT) == pytest.approx(10 * (10 - 210 * 0.0015))
    assert net_result(100.0, 100.0, 10, DEFAULT) < 0


# ---------------------------------------------------------------- 12, 14: bars and sessions

def test_clean_bars_drops_bad_rows_and_duplicates_and_sorts() -> None:
    raw = pd.DataFrame({
        "Date": ["2026-03-02 11:15", "2026-03-02 09:15", "2026-03-02 11:15", "bad", "2026-03-02 13:15", "2026-03-02 15:15"],
        "Open": [2, 1, 3, 1, None, 5], "High": [2.5, 1.5, 3.5, 1, 4, 4], "Low": [1.5, 0.5, 2.5, 1, 4, 5],
        "Close": [2, 1, 3, 1, 4, 5], "Volume": [10, 10, None, 10, 10, 10]})
    clean = clean_bars(raw)
    assert clean["Date"].dt.strftime("%H:%M").tolist() == ["09:15", "11:15"]          # no price, high under low: dropped
    assert clean["Open"].tolist() == [1, 3] and np.isnan(clean["Volume"].iloc[1])      # the later duplicate is kept
    assert len(clean_bars(None)) == 0 and len(clean_bars(raw.iloc[:0])) == 0


def test_the_latest_bar_counts_only_once_its_session_has_closed() -> None:
    bars = two_hour(FLAT)                                    # two days: the last bar starts 2026-03-03 15:15
    assert len(completed_bars(bars, datetime(2026, 3, 3, 15, 20), "15:30")) == len(bars) - 1     # still forming
    assert len(completed_bars(bars, datetime(2026, 3, 3, 15, 30), "15:30")) == len(bars)
    assert len(completed_bars(bars, datetime(2026, 3, 4, 9, 0), "15:30")) == len(bars)
    midday = bars.iloc[:6]                                   # last bar 2026-03-03 11:15, no later bar yet
    assert len(completed_bars(midday, datetime(2026, 3, 3, 12, 0), "15:30")) == 5
    assert len(completed_bars(bars.iloc[:0], datetime(2026, 3, 3, 12, 0), "15:30")) == 0


def test_volume_is_compared_with_bars_of_the_same_time_of_day() -> None:
    """The 15:15 bar is 15 minutes long: against full bars it would always look weak."""
    slots = np.array(["09:15", "11:15", "13:15", "15:15"] * 4)
    volume = np.array([1000.0, 1000, 1000, 100] * 3 + [1000, 1000, 1000, 150])
    assert volume_ratio(volume, slots, 15, window=20, min_samples=2) == pytest.approx(1.5)
    assert volume_ratio(volume, slots, 7, window=20, min_samples=2) is None            # one earlier 15:15 bar only
    assert volume_ratio(np.array([1.0, float("nan")]), np.array(["09:15", "09:15"]), 1, 20, 1) is None


def test_a_half_day_session_is_one_session_whatever_its_bars() -> None:
    """A trade is held for trading days, not clock hours: a day with a single odd bar still counts as one."""
    flat = [(102, 102.6, 101.8, 102.2)] * 30
    frame = two_hour([*BASE, RETRACE, *flat])
    days = frame["Date"].dt.normalize()
    half_day = days.unique()[7]
    odd = frame[(days != half_day) | (frame["Date"].dt.strftime("%H:%M") == "09:15")].reset_index(drop=True)
    odd.loc[odd["Date"].dt.normalize() == half_day, "Date"] = half_day + pd.Timedelta("14:20:00")
    setup = next(s for s in evaluate(daily(), odd, CONFIG).setups if s.entry_index is not None)
    held = odd["Date"].dt.normalize().iloc[setup.entry_index:setup.exit_index + 1].nunique()
    assert held == CONFIG.max_hold_sessions + 1 and odd["Date"].iloc[setup.exit_index].strftime("%H:%M") == "09:15"


def test_too_few_bars_and_unadjusted_prices_are_reported_not_scanned() -> None:
    assert "Too few" in evaluate(daily(), two_hour(FLAT), CONFIG).note
    assert evaluate(daily(), None, CONFIG).setups == ()
    split = two_hour([*BASE, *[(o / 2, h / 2, l / 2, c / 2) for o, h, l, c in FLAT]])
    assert "split or bonus" in evaluate(daily(), split, CONFIG).note
    same_days = daily(end=str(two_hour(BASE)["Date"].iloc[-1].date()), last=250.0)     # daily closes far from the 2-hour ones
    assert "disagree" in evaluate(same_days, two_hour(BASE), CONFIG).note


def test_pivots_gaps_and_wick() -> None:
    high = np.array([1, 2, 5, 2, 1, 2, 3.0]); low = high - 1
    assert [(p.index, p.confirm, p.price, p.is_high) for p in find_pivots(high, low, 2, 2)] == [(2, 4, 5.0, True), (4, 6, 0.0, False)]
    gaps = find_gaps(np.array([10, 12, 14, 13.0]), np.array([9, 10.5, 11, 12.5]))
    assert [(gap.index, gap.lower, gap.upper) for gap in gaps] == [(2, 10.0, 11.0), (3, 12.0, 12.5)]
    assert wick_pct(10, 11, 8, 10.5) == pytest.approx(2 / 3 * 100) and wick_pct(5, 5, 5, 5) is None


# ---------------------------------------------------------------- daily context

def test_daily_trend_rules() -> None:
    assert trend_of(110, 105, 100, 99) == BULLISH and trend_of(90, 95, 100, 101) == BEARISH
    assert trend_of(102, 98, 100, 100) == REVERSING_UP and trend_of(98, 102, 100, 100) == REVERSING_DOWN
    assert trend_of(104, 105, 100, 99) == SIDEWAYS and trend_of(110, 105, 100, float("nan")) == UNKNOWN


def test_context_is_read_as_of_a_day_and_needs_enough_history() -> None:
    bars = daily()
    context = DailyContext(bars, DEFAULT)
    assert context.at(None)["trend"] == BULLISH and context.at(bars["Date"].iloc[30])["trend"] == UNKNOWN
    assert DailyContext(None, DEFAULT).at(None)["trend"] == UNKNOWN
    assert DailyContext(daily(rate=-0.004), DEFAULT).at(None)["trend"] == BEARISH
    early = context.at(bars["Date"].iloc[70])
    assert early["close"] == pytest.approx(bars["Close"].iloc[69])            # the day itself is not read


def test_resistance_is_a_confirmed_daily_swing_high_above_the_price() -> None:
    bars = daily()
    peak = len(bars) - 20
    bars.loc[peak, "High"] = 150.0
    context = DailyContext(bars, DEFAULT)
    assert context.resistance_above(100.0) == 150.0 and context.resistance_above(160.0) is None
    assert context.resistance_above(100.0, bars["Date"].iloc[peak + DEFAULT.daily_swing_right]) is None   # not confirmed yet
    assert context.resistance_above(100.0, bars["Date"].iloc[peak + DEFAULT.daily_swing_right + 1]) == 150.0


# ---------------------------------------------------------------- scan fields

def fields(bars: list, **kwargs) -> dict:
    return scan_fields(evaluate(kwargs.pop("daily_bars", daily()), two_hour(bars), CONFIG), CONFIG)


def test_fields_of_an_entry_that_is_ready() -> None:
    row = fields(BASE)
    assert set(row) == set(FIELDS)
    assert (row["sw_state"], row["sw_status"], row["sw_direction"], row["sw_trend"]) == (ENTRY_READY, ENTRY_IS_READY, BULLISH, BULLISH)
    assert (row["sw_level"], row["sw_sweep_price"], row["sw_fvg_low"], row["sw_fvg_high"], row["sw_entry"]) == (LEVEL, SWEEP_LOW, GAP_LOW, GAP_HIGH, ENTRY)
    assert row["sw_mss"] is True and row["sw_qty"] >= 1 and row["sw_stop"] < SWEEP_LOW < row["sw_entry"] < row["sw_t1"] < row["sw_t2"]
    assert (row["sw_sweep_at"], row["sw_signal_at"]) == ("2026-03-06 15:15", "2026-03-09 13:15")
    assert 0 <= row["sw_score"] <= 100 and row["sw_reason"] is None and row["sw_note"] is None
    assert row["sw_step"] == "4 · Entry ready"
    sweep_only = fields([*FLAT, *SWINGS, SWEEP_BAR])["sw_score"]
    assert sweep_only < fields([*FLAT, *SWINGS, SWEEP_BAR, *BASE[20:22]])["sw_score"] + 1 and sweep_only < row["sw_score"]   # rises with each step
    assert fields(BASE, daily_bars=daily(rate=-0.004))["sw_score"] < row["sw_score"]                                       # against the daily trend
    json.dumps(row, allow_nan=False)                                           # every value can be saved


def test_a_sweep_alone_is_a_detected_setup_without_quantity_or_prices() -> None:
    row = fields([*FLAT, *SWINGS, SWEEP_BAR])
    assert (row["sw_status"], row["sw_mss"]) == (SETUP_DETECTED, False)
    assert all(row[key] is None for key in ("sw_entry", "sw_stop", "sw_t1", "sw_t2", "sw_qty", "sw_fvg_low"))


def test_a_setup_that_does_not_qualify_shows_its_levels_but_no_quantity() -> None:
    row = fields(BASE, daily_bars=daily(rate=-0.004))
    assert row["sw_status"] == SETUP_DETECTED and "bearish" in row["sw_reason"] and (row["sw_fvg_low"], row["sw_fvg_high"]) == (GAP_LOW, GAP_HIGH)
    assert all(row[key] is None for key in ("sw_entry", "sw_stop", "sw_t1", "sw_t2", "sw_qty"))      # no plan for a setup that is not one


def test_fields_of_a_trade_and_of_closed_setups() -> None:
    active = fields([*BASE, RETRACE])
    assert (active["sw_state"], active["sw_status"], active["sw_fill"], active["sw_t1_hit"]) == (TRADE_ACTIVE, ACTIVE, ENTRY, False)
    stopped = fields([*BASE, RETRACE, (102, 102.2, 94, 94.5)])
    assert (stopped["sw_state"], stopped["sw_status"], stopped["sw_outcome"]) == (STOP_LOSS_HIT, CLOSED, "Stop-loss")
    invalid = fields([*FLAT, *SWINGS, SWEEP_BAR, (98.5, 98.6, 95.5, 96.5)])
    assert (invalid["sw_state"], invalid["sw_status"]) == (INVALIDATED, INVALID) and invalid["sw_reason"]


def test_a_finished_setup_leaves_the_page_after_a_few_bars() -> None:
    quiet = [(96.5, 96.9, 96.2, 96.6)] * (CONFIG.show_closed_bars + 1)
    row = fields([*FLAT, *SWINGS, SWEEP_BAR, (98.5, 98.6, 95.5, 96.5), *quiet])
    assert row["sw_state"] == NO_SETUP and row["sw_status"] is None and row["sw_trend"] == BULLISH


def test_bearish_setups_are_information_only() -> None:
    row = scan_fields(evaluate(daily(), mirrored(two_hour([*BASE, RETRACE])), CONFIG), CONFIG)
    assert (row["sw_direction"], row["sw_status"]) == (BEARISH, SETUP_DETECTED)
    assert row["sw_level"] == 200 - LEVEL and row["sw_fvg_high"] == pytest.approx(200 - GAP_LOW)
    assert all(row[key] is None for key in ("sw_entry", "sw_stop", "sw_t1", "sw_t2", "sw_qty", "sw_fill"))


def test_a_stock_with_suspect_prices_has_no_setup_and_says_why() -> None:
    row = scan_fields(evaluate(daily(), two_hour(FLAT), CONFIG), CONFIG)
    assert row["sw_state"] == NO_SETUP and "Too few" in row["sw_note"]


# ---------------------------------------------------------------- trades and the job

def test_trades_and_totals() -> None:
    won = trades_of("WIN.NS", evaluate(daily(), two_hour([*BASE, RETRACE, (102, 120, 101.9, 119)]), CONFIG), CONFIG)
    lost = trades_of("LOSS.NS", evaluate(daily(), two_hour([*BASE, RETRACE, (102, 102.2, 94, 94.5)]), CONFIG), CONFIG)
    still = trades_of("OPEN.NS", evaluate(daily(), two_hour([*BASE, RETRACE]), CONFIG), CONFIG)
    assert trades_of("NONE.NS", evaluate(daily(), two_hour(BASE), CONFIG), CONFIG) == []       # ready, not filled: no trade
    assert (won[0]["state"], won[0]["result_r"]) == (TARGET_REACHED, 2.0) and won[0]["net_rupees"] > 0
    assert lost[0]["result_r"] == -1.0 and lost[0]["net_rupees"] < 0 and still[0]["exit_price"] is None
    table = pd.DataFrame([*won, *lost, *still], columns=TRADE_COLUMNS)
    assert totals(table) == {"trades": 3, "open": 1, "closed": 2, "wins": 1, "losses": 1, "win_pct": 50.0,
                             "avg_r": 0.5, "net_rupees": round(won[0]["net_rupees"] + lost[0]["net_rupees"], 2),
                             "targets": 1, "stops": 1, "time_exits": 0}
    assert totals(table.iloc[:0])["win_pct"] is None


def test_job_writes_the_fields_and_the_trades_next_to_the_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    scan_path, bars_path, daily_path = tmp_path / "scan.json", tmp_path / "bars.csv", tmp_path / "daily.csv"
    scan_path.write_text(json.dumps({"data_date": "2026-03-10", "rows": [{"ticker": "AAA.NS"}, {"ticker": "BBB.NS"}, {"ticker": "CCC.NS"}]}), encoding="utf-8")
    aaa = two_hour([*BASE, RETRACE]).assign(Ticker="AAA")
    ccc = two_hour(FLAT).assign(Ticker="CCC")
    both = pd.concat([aaa, ccc]).rename(columns={"Date": "datetime", "Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
    both.to_csv(bars_path, index=False)
    daily().assign(Ticker="AAA.NS").to_csv(daily_path, index=False)
    settings = replace(Settings(), scan_path=scan_path, two_hour_csv_path=bars_path, daily_bars_path=daily_path)
    monkeypatch.setattr(job, "SweepConfig", lambda: CONFIG)
    assert job.run(settings, now=datetime(2026, 3, 20, 18, 0)) == 0
    rows = {row["ticker"]: row for row in json.loads(scan_path.read_text(encoding="utf-8"))["rows"]}
    assert rows["AAA.NS"]["sw_state"] == TRADE_ACTIVE and rows["BBB.NS"]["sw_note"] == job.NO_BARS
    assert rows["CCC.NS"]["sw_state"] == NO_SETUP and "Too few" in rows["CCC.NS"]["sw_note"]
    trades = pd.read_csv(tmp_path / job.TRADES_FILE)
    assert trades["ticker"].tolist() == ["AAA.NS"] and trades.columns.tolist() == TRADE_COLUMNS
    # the bar that is still forming is not read: before the close of the last day the entry bar does not count
    assert job.run(settings, now=datetime(2026, 3, 9, 15, 20)) == 0
    assert json.loads(scan_path.read_text(encoding="utf-8"))["rows"][0]["sw_state"] == ENTRY_READY


def test_job_needs_a_scan_and_the_bars_and_survives_a_failing_stock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = replace(Settings(), scan_path=tmp_path / "scan.json", two_hour_csv_path=tmp_path / "bars.csv", daily_bars_path=tmp_path / "d.csv")
    assert job.run(settings) == 1
    settings.scan_path.write_text(json.dumps({"rows": [{"ticker": "AAA.NS"}]}), encoding="utf-8")
    assert job.run(settings) == 1
    monkeypatch.setattr(job, "evaluate", lambda *args: 1 / 0)
    scan, trades = job.apply_to_scan({"rows": [{"ticker": "AAA.NS"}]}, {}, {"AAA.NS": two_hour(BASE)}, CONFIG, datetime(2026, 3, 20))
    assert scan["rows"][0]["sw_state"] == NO_SETUP and "failed" in scan["rows"][0]["sw_note"] and len(trades) == 0
    job.safe_run(replace(settings, scan_path=tmp_path / "absent.json"))          # logs, never raises
