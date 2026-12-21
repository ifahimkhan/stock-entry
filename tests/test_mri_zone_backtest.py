"""Near PV / SPV Zone win rate: signals as each past day saw them, and their trades."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry.mri_zone_backtest import (ANY, TRADE_COLUMNS, first_signal_day, merge_trades, read_trades, stock_trades,
                                           summarize, write_trades)
from stock_entry.mri_zones import PV, SPV, zone_fields
from stock_entry.smc import PV_BULL, SPV_BULL

pytestmark = pytest.mark.unit
WARMUP = 2


def frame(closes: list[float], marks: dict[int, tuple[str, float, float]], lows: dict[int, float] | None = None,
          highs: dict[int, float] | None = None) -> pd.DataFrame:
    """Daily bars with open = close, a 1-point range, and zone marks {confirm bar: (label, high, low)}."""
    days = pd.bdate_range("2026-01-01", periods=len(closes))
    bars = pd.DataFrame({"Date": days, "Open": closes, "High": [c + 0.5 for c in closes], "Low": [c - 0.5 for c in closes],
                         "Close": closes, "mri_signal": "", "mri_zone_high": float("nan"), "mri_zone_low": float("nan"),
                         "mri_zone_bar": float("nan")})
    for at, (label, high, low) in marks.items():
        bars.loc[at, ["mri_signal", "mri_zone_high", "mri_zone_low", "mri_zone_bar"]] = [label, high, low, at - 1]
    for at, value in (lows or {}).items():
        bars.loc[at, "Low"] = value
    for at, value in (highs or {}).items():
        bars.loc[at, "High"] = value
    return bars


def of_kind(trades: list[dict], kind: str) -> list[dict]:
    return [trade for trade in trades if trade["kind"] == kind]


def test_a_stock_gets_a_trade_the_day_it_comes_near_a_zone() -> None:
    # zone 100-104 confirmed on bar 3; the close is far above until bar 6 (105.5: 1.4% above the high)
    bars = frame([120, 120, 120, 120, 118, 115, 105.5, 107, 108, 108.4], {3: (SPV_BULL, 104.0, 100.0)})
    trades = of_kind(stock_trades("A.NS", bars, WARMUP), SPV)
    assert len(trades) == 1
    trade = trades[0]
    assert trade["signal_at"] == bars["Date"].iloc[6] and trade["entry_at"] == bars["Date"].iloc[6]   # bought at that close
    assert trade["entry"] == 105.5 and trade["position"] == "Above" and trade["distance_pct"] == 1.42
    assert trade["zone_at"] == bars["Date"].iloc[2] and (trade["zone_high"], trade["zone_low"]) == (104.0, 100.0)
    # target 3% above the close, stop 2% below the zone's low; the high of bar 9 (108.9) reaches the target
    assert (trade["target"], trade["stop"]) == (round(105.5 * 1.03, 2), 98.0)
    assert (trade["outcome"], trade["exit_at"], trade["exit"], trade["return_pct"], trade["sessions"]) == (
        "win", bars["Date"].iloc[9], trade["target"], 3.0, 3)
    assert trade["zone_above_ema"] is None                                        # too few days for the 200 EMA


def test_the_all_list_and_the_kind_lists_are_replayed_apart() -> None:
    bars = frame([120, 120, 120, 120, 118, 115, 105.5, 107, 108, 109], {3: (PV_BULL, 104.0, 100.0)})
    trades = stock_trades("A.NS", bars, WARMUP)
    assert [trade["kind"] for trade in trades] == [ANY, PV]
    assert all(trade["zone_kind"] == PV for trade in trades)


def test_a_zone_that_was_traded_through_gives_no_signal() -> None:
    # bar 5 trades below the zone's low: the zone is gone when the close comes back to it on bar 7
    bars = frame([120, 120, 120, 120, 118, 115, 112, 103, 104, 105], {3: (SPV_BULL, 104.0, 100.0)}, lows={5: 99.0})
    assert stock_trades("A.NS", bars, WARMUP) == []


def test_a_day_inside_the_zone_counts_and_a_listed_day_before_does_not_repeat() -> None:
    bars = frame([120, 120, 120, 120, 118, 103, 103.5, 104, 104.5, 105], {3: (SPV_BULL, 104.0, 100.0)})
    trades = of_kind(stock_trades("A.NS", bars, WARMUP), SPV)
    assert len(trades) == 1 and trades[0]["position"] == "Inside" and trades[0]["distance_pct"] == 0.0
    assert trades[0]["signal_at"] == bars["Date"].iloc[5]


def test_a_win_and_a_loss_are_scored_on_the_levels() -> None:
    win = frame([120, 120, 120, 120, 103, 103, 103, 103], {3: (SPV_BULL, 104.0, 100.0)}, highs={6: 109.0})
    trade = of_kind(stock_trades("A.NS", win, WARMUP), SPV)[0]
    assert (trade["outcome"], trade["return_pct"], trade["sessions"]) == ("win", 3.0, 2)      # +3% from the close of 103
    # the stop is 2% under the zone's low of 99 (97.02), not under the entry: a low of 98 is no loss, 97 is
    safe = frame([120, 120, 120, 120, 103, 103, 103, 103], {3: (SPV_BULL, 104.0, 99.0)}, lows={6: 98.0})
    assert of_kind(stock_trades("A.NS", safe, WARMUP), SPV)[0]["outcome"] == "open"
    loss = frame([120, 120, 120, 120, 103, 103, 103, 103], {3: (SPV_BULL, 104.0, 99.0)}, lows={6: 97.0})
    trade = of_kind(stock_trades("A.NS", loss, WARMUP), SPV)[0]
    assert (trade["outcome"], trade["stop"], trade["exit"], trade["return_pct"]) == ("loss", 97.02, 97.02, round((97.02 / 103 - 1) * 100, 2))
    both = frame([120, 120, 120, 120, 103, 103, 103, 103], {3: (SPV_BULL, 104.0, 99.0)}, lows={6: 97.0}, highs={6: 109.0})
    assert of_kind(stock_trades("A.NS", both, WARMUP), SPV)[0]["outcome"] == "loss"           # both in one candle: a loss
    gap = frame([120, 120, 120, 120, 103, 108, 108, 108], {3: (SPV_BULL, 104.0, 99.0)})        # opens above the target
    trade = of_kind(stock_trades("A.NS", gap, WARMUP), SPV)[0]
    assert (trade["outcome"], trade["exit"], trade["sessions"]) == ("win", 108.0, 1)


def test_no_second_trade_while_the_first_is_running() -> None:
    # near on bar 4, away on bar 6, near again on bar 7: the first trade is still open
    closes = [120, 120, 120, 120, 105, 105, 107.5, 105, 105, 105]
    bars = frame(closes, {3: (SPV_BULL, 104.0, 100.0)})
    assert len(of_kind(stock_trades("A.NS", bars, WARMUP), SPV)) == 1
    # the same, but the first trade wins on bar 5: the return on bar 7 starts a new one
    won = frame(closes, {3: (SPV_BULL, 104.0, 100.0)}, highs={5: 112.0})
    trades = of_kind(stock_trades("A.NS", won, WARMUP), SPV)
    assert [trade["outcome"] for trade in trades] == ["win", "open"]
    assert trades[1]["signal_at"] == won["Date"].iloc[7]


def test_summary_counts_finished_trades_per_list() -> None:
    rows = pd.DataFrame([{"kind": ANY, "outcome": "win", "return_pct": 5.0}, {"kind": ANY, "outcome": "loss", "return_pct": -3.0},
                         {"kind": ANY, "outcome": "win", "return_pct": 5.0}, {"kind": ANY, "outcome": "timeout", "return_pct": 1.0},
                         {"kind": ANY, "outcome": "open", "return_pct": None}, {"kind": SPV, "outcome": "open", "return_pct": None}])
    any_list, spv, pv = summarize(rows)
    assert (any_list["trades"], any_list["wins"], any_list["losses"], any_list["timeouts"], any_list["open"]) == (4, 2, 1, 1, 1)
    assert any_list["win_rate"] == 66.7 and any_list["avg_return"] == 2.0
    assert spv["win_rate"] is None and spv["avg_return"] is None and pv["trades"] == 0


def test_saved_trades_older_than_the_replay_are_kept_and_the_rest_replaced(tmp_path) -> None:
    def trade(ticker: str, day: str, outcome: str) -> dict:
        return {**dict.fromkeys(TRADE_COLUMNS), "kind": ANY, "ticker": ticker, "signal_at": pd.Timestamp(day), "outcome": outcome}

    saved = pd.DataFrame([trade("A.NS", "2025-01-10", "win"), trade("A.NS", "2026-03-02", "open"), trade("GONE.NS", "2025-05-05", "loss")])
    fresh = pd.DataFrame([trade("A.NS", "2026-03-02", "win"), trade("A.NS", "2026-04-01", "open")])
    merged = merge_trades(saved, fresh, {"A.NS": pd.Timestamp("2026-01-01")})
    assert [(row.ticker, str(row.signal_at.date()), row.outcome) for row in merged.itertuples()] == [
        ("A.NS", "2025-01-10", "win"), ("GONE.NS", "2025-05-05", "loss"), ("A.NS", "2026-03-02", "win"), ("A.NS", "2026-04-01", "open")]
    path = tmp_path / "trades.csv"
    write_trades(merged, path)
    assert read_trades(path)["signal_at"].tolist() == merged["signal_at"].tolist()


def test_first_signal_day_counts_the_bars_the_trades_are_found_on() -> None:
    """A bar without prices is not a bar of the replay: the warm-up ends one day later."""
    bars = frame([100.0] * 8, {})
    assert first_signal_day(bars, WARMUP) == bars["Date"].iloc[2]
    assert first_signal_day(bars.iloc[:2], WARMUP) is None
    holed = bars.copy()
    holed.loc[1, "Open"] = float("nan")
    assert first_signal_day(holed, WARMUP) == bars["Date"].iloc[3]
    assert all(trade["signal_at"] >= bars["Date"].iloc[3] for trade in stock_trades("A.NS", holed, WARMUP))


def test_a_signal_on_the_exit_day_starts_the_next_trade() -> None:
    # near on bar 4 (entry bar 5), away on bar 5 where the trade wins, near again on bar 6
    closes = [120, 120, 120, 120, 105, 109, 105, 105, 105, 105]
    bars = frame(closes, {3: (SPV_BULL, 104.0, 100.0)}, highs={5: 115.0})
    trades = of_kind(stock_trades("A.NS", bars, WARMUP), SPV)
    assert [trade["outcome"] for trade in trades] == ["win", "open"]
    assert trades[1]["signal_at"] == bars["Date"].iloc[6]


def test_a_stock_that_came_back_during_its_trade_trades_again_once_that_one_ends() -> None:
    # near on bar 4, away on bar 6, back on bar 7 and listed from then on; the first trade wins on bar 9
    closes = [120, 120, 120, 120, 105, 105, 107.5, 105, 105, 105, 105, 105]
    bars = frame(closes, {3: (SPV_BULL, 104.0, 100.0)}, highs={9: 112.0})
    trades = of_kind(stock_trades("A.NS", bars, WARMUP), SPV)
    assert [trade["outcome"] for trade in trades] == ["win", "open"]
    assert trades[1]["signal_at"] == bars["Date"].iloc[9] and trades[1]["entry_at"] == bars["Date"].iloc[9]


def test_a_stock_listed_through_its_trade_does_not_trade_again_in_the_same_run() -> None:
    closes = [120, 120, 120, 120, 105, 105, 105, 105, 105, 105]
    bars = frame(closes, {3: (SPV_BULL, 104.0, 100.0)}, highs={6: 112.0})
    assert [trade["outcome"] for trade in of_kind(stock_trades("A.NS", bars, WARMUP), SPV)] == ["win"]


def test_as_near_to_both_kinds_the_all_list_shows_the_pv_zone_as_the_live_list() -> None:
    bars = frame([120, 120, 120, 120, 120, 103, 103, 103], {3: (SPV_BULL, 104.0, 100.0), 4: (PV_BULL, 106.0, 101.0)})
    trade = of_kind(stock_trades("A.NS", bars, WARMUP), ANY)[0]
    assert trade["zone_kind"] == PV and trade["zone_low"] == 101.0
    assert zone_fields(bars.iloc[:6])["zone_kind"] == PV          # the live rule on the signal day


def test_a_file_without_the_trade_columns_is_refused(tmp_path) -> None:
    path = tmp_path / "trades.csv"
    path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lacks the columns"):
        read_trades(path)
