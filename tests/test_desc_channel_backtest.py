"""Win rate of the High Liquidity (1D) entries: the L.E days of past channels, scored without hindsight."""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock_entry import desc_channel_backtest as backtest
from stock_entry.analysis import analyze
from stock_entry.desc_channel import RIGHT_BARS, replay as channels_of
from stock_entry.mri_zone_backtest import score


def falling(days: int = 320) -> pd.DataFrame:
    """A stock that falls in waves: swing highs that get lower, with dips to the bottom of the channel."""
    dates = pd.bdate_range("2025-01-06", periods=days)
    step = np.arange(days)
    close = 200 - step * 0.15 + 12 * np.sin(step / 9)
    return pd.DataFrame({"Date": dates, "Open": close + 0.4, "High": close + 1.5, "Low": close - 1.5, "Close": close, "Volume": 2_000_000.0})


def test_a_trade_is_a_le_day_known_that_day_and_scored_with_the_stop_under_the_lower_line() -> None:
    analysed = analyze(falling())
    trades = backtest.stock_trades("A.NS", analysed)
    assert trades and all(list(trade) == backtest.TRADE_COLUMNS for trade in trades)
    clean = backtest._usable(analysed)
    high, low, close = (clean[column].to_numpy(dtype=float) for column in ("High", "Low", "Close"))
    position = {pd.Timestamp(date): at for at, date in enumerate(pd.to_datetime(clean["Date"]))}
    entries = {day: (channel, number) for channel in channels_of(high, low, close) for day, number in channel.entries}
    for trade in trades:
        day = position[trade["signal_at"]]
        channel, number = entries[day]                                   # a L.E day of a channel
        assert trade["entry_no"] == number and day >= channel.b_bar + RIGHT_BARS      # the channel was drawn by then
        lower = channel.levels(day)[3]
        expected = score(clean, day, lower)
        assert trade["lower"] == round(lower, 2) and trade["stop"] == round(lower * 0.98, 2) == expected["stop"]
        assert (trade["entry"], trade["outcome"], trade["exit"]) == (round(float(close[day]), 2), expected["outcome"], expected["exit"])
        assert trade["liq_value_cr"] is None or trade["liq_value_cr"] > 0
    for earlier, later in zip(trades, trades[1:]):                       # one trade at a time
        assert earlier["outcome"] != "open" and later["signal_at"] >= earlier["exit_at"]


def test_the_nearest_active_zone_of_the_day() -> None:
    zones = [{"kind": "PV", "at": 5, "end": 50, "high": 100.0, "low": 96.0}, {"kind": "SPV", "at": 8, "end": 20, "high": 90.0, "low": 85.0}]
    assert backtest._zone_of_day(zones, 10, 98.0)["distance"] == 0.0                       # inside the PV zone
    assert round(backtest._zone_of_day(zones, 10, 103.0)["distance"], 2) == 2.91 and backtest._zone_of_day(zones, 10, 103.0)["kind"] == "PV"
    assert backtest._zone_of_day(zones, 10, 95.0)["kind"] == "SPV"                         # under the PV zone's low: not that one
    assert backtest._zone_of_day(zones, 30, 95.0) is None                                  # the SPV zone had ended
    assert backtest._zone_of_day(zones, 3, 98.0) is None                                   # no zone yet


def test_replay_merge_and_the_page_payload(tmp_path) -> None:
    trades, starts = backtest.replay({"A.NS": falling(), "SHORT.NS": falling(10), "EMPTY.NS": pd.DataFrame()})
    assert list(starts) == ["A.NS"] and len(trades) and list(trades.columns) == backtest.TRADE_COLUMNS
    old = pd.DataFrame([{**dict.fromkeys(backtest.TRADE_COLUMNS), "ticker": "A.NS", "signal_at": pd.Timestamp("2020-01-02"), "outcome": "win", "return_pct": 3.0},
                        {**dict.fromkeys(backtest.TRADE_COLUMNS), "ticker": "GONE.NS", "signal_at": pd.Timestamp("2025-06-02"), "outcome": "loss", "return_pct": -4.0},
                        {**dict.fromkeys(backtest.TRADE_COLUMNS), "ticker": "A.NS", "signal_at": pd.Timestamp("2025-06-02"), "outcome": "loss", "return_pct": -9.0}])
    merged = backtest.merge_trades(old, trades, starts)
    assert len(merged) == len(trades) + 2                                 # older than the store, and a stock not replayed: kept
    assert -9.0 not in set(merged["return_pct"].dropna())                 # inside the replayed days: the replay decides
    path = tmp_path / "trades.csv"
    assert backtest.results(path)["trades"] == [] and backtest.results(path)["summary"] is None
    backtest.write_trades(merged, path)
    payload = backtest.results(path)
    assert len(payload["trades"]) == len(merged) and payload["trades"][0]["signal_at"] >= payload["trades"][-1]["signal_at"]
    assert payload["summary"]["trades"] == int(merged["outcome"].isin(["win", "loss", "timeout"]).sum()) and payload["rules"]
    path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    try:
        backtest.results(path)
        raise AssertionError("a file that is not a trades file must be refused")
    except ValueError as error:
        assert "lacks the columns" in str(error)


def test_the_trade_bought_at_the_close_is_scored_on_its_levels() -> None:
    def brief(*after: tuple[float, float, float, float]) -> tuple:      # bought at 103, stop 2% under 99, target 106.09
        rows = [(103.0, 103.5, 102.5, 103.0), (103.0, 103.5, 102.5, 103.0), *after]
        bars = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"]).assign(Date=pd.bdate_range("2026-01-01", periods=len(rows)))
        trade = score(bars, 0, 99.0)
        return trade["outcome"], trade["exit"], trade["sessions"]

    assert brief((103, 109, 102.5, 103)) == ("win", 106.09, 2)
    assert brief((103, 103.5, 98, 103))[0] == "open"                    # under the zone, not under the stop
    assert brief((103, 103.5, 97, 103)) == ("loss", 97.02, 2)
    assert brief((103, 109, 97, 103))[0] == "loss"                      # both in one candle
    assert brief((108, 108.5, 107.5, 108)) == ("win", 108.0, 2)         # opens above the target
