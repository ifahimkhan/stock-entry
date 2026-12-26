"""EMA Ribbon Crossover win rate: the trades of the signal, their costs and the comparison."""
from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from stock_entry.config import Settings
from stock_entry.ema_ribbon import MIN_BARS
from stock_entry.ema_ribbon_backtest import (COST_PCT, FEW_TRADES, HORIZON, TRADE_COLUMNS, main, merge_trades, per_stock,
                                             read_trades, replay, results, stock_trades, summarize, trade_spans,
                                             write_trades)

pytestmark = pytest.mark.unit
FLAT = 100.0
START = MIN_BARS + 10          # bar of the first close after the flat days


def bars(closes: list[float], opens: dict[int, float] | None = None, flat: int = START) -> pd.DataFrame:
    """`flat` days at 100, then `closes`; open = the close before, except the bars in `opens` (counted from START)."""
    close = [FLAT] * flat + list(closes)
    open_ = [FLAT, *close[:-1]]
    for at, value in (opens or {}).items():
        open_[flat + at] = value
    frame = pd.DataFrame({"Open": open_, "High": [max(pair) + 0.5 for pair in zip(open_, close)],
                          "Low": [min(pair) - 0.5 for pair in zip(open_, close)], "Close": close, "Volume": 1000.0})
    return frame.assign(Date=pd.bdate_range("2026-01-01", periods=len(close)))


def flags(length: int, *on: int) -> np.ndarray:
    out = np.zeros(length, dtype=bool)
    out[list(on)] = True
    return out


def test_a_hand_worked_trade_buys_and_sells_at_the_next_open_and_pays_the_costs() -> None:
    # bar 0: close 101, the signal. bar 1: bought at its open, 102. bar 3: close 90, the 10 EMA goes under the
    # 20 EMA. bar 4: sold at its open, 107.1. Return = 107.1 / 102 - 1 = +5.00%, minus 0.64 = +4.36%.
    frame = bars([101, 102, 103, 90, 90], opens={1: 102.0, 4: 107.1})
    trades = stock_trades("A.NS", frame)
    assert len(trades) == 1 and COST_PCT == 0.64
    trade = trades[0]
    day = lambda at: frame["Date"].iloc[START + at]
    assert (trade["signal_at"], trade["signal_close"]) == (day(0), 101.0)
    assert (trade["entry_at"], trade["entry"]) == (day(1), 102.0)
    assert (trade["cross_at"], trade["exit_at"], trade["exit"]) == (day(3), day(4), 107.1)
    assert (trade["outcome"], trade["return_pct"], trade["sessions"]) == ("win", 4.36, 3)
    assert trade["fwd20_pct"] is None                       # no open 20 sessions after the buy yet
    assert set(trade) == set(TRADE_COLUMNS)


def test_a_gain_smaller_than_the_costs_is_a_loss() -> None:
    frame = bars([101, 102, 103, 90, 90], opens={1: 100.2, 4: 100.701})   # +0.50% before costs
    trade = stock_trades("A.NS", frame)[0]
    assert (trade["outcome"], trade["return_pct"]) == ("loss", -0.14)


def test_a_trade_without_a_sell_day_yet_is_open() -> None:
    running = stock_trades("A.NS", bars([101, 102, 103]))[0]
    assert (running["outcome"], running["exit_at"], running["exit"], running["return_pct"]) == ("open", None, None, None)
    assert running["entry"] == 101.0 and running["cross_at"] is None
    crossed = stock_trades("A.NS", bars([101, 102, 90]))[0]               # crossed on the latest bar: sold tomorrow
    assert crossed["outcome"] == "open" and crossed["cross_at"] is not None and crossed["exit"] is None
    assert stock_trades("A.NS", bars([101])) == []                         # signal on the latest bar: nothing bought yet
    assert stock_trades("A.NS", bars([101, 102], flat=MIN_BARS - 5)) == []  # too few bars


def test_the_return_twenty_sessions_later_is_from_open_to_open_before_costs() -> None:
    frame = bars([101 + step for step in range(HORIZON + 3)], opens={1: 100.2, HORIZON + 1: 110.22})
    trade = stock_trades("A.NS", frame)[0]
    assert trade["fwd20_at"] == frame["Date"].iloc[START + HORIZON + 1] and trade["fwd20_pct"] == 10.0
    assert trade["outcome"] == "open"


def test_signals_during_a_running_trade_are_skipped_and_one_on_the_exit_day_starts_the_next() -> None:
    signal, below = flags(12, 2, 4, 7, 9), flags(12, 6, 10)
    # signal 2 is taken; it crosses on 6 and is sold on 7. Signal 4 is inside it: skipped. Signal 7 is on the
    # exit day: taken; crosses on 10, sold on 11. Signal 9 is inside that one.
    assert trade_spans(signal, below, start=0) == [(2, 3, 6), (7, 8, 10)]
    assert trade_spans(signal, below, start=3) == [(4, 5, 6), (7, 8, 10)]     # the warm-up bars give no signal
    assert trade_spans(signal, below, start=0, busy=8) == [(9, 10, 10)]       # an earlier trade ran until bar 8
    assert trade_spans(flags(8, 1, 5), flags(8), start=0) == [(1, 2, None)]    # never crossed: still open, nothing after it
    assert trade_spans(flags(8, 1, 7), flags(8, 3), start=0) == [(1, 2, 3)]    # a signal on the latest bar buys nothing yet
    assert trade_spans(flags(8, 1, 5), flags(8, 7), start=0) == [(1, 2, 7)]    # crossed on the latest bar: open


def test_the_buy_waits_for_an_open_near_the_10_ema_and_gives_up_when_the_order_breaks() -> None:
    signal, below = flags(12, 2, 7), flags(12, 6, 10)
    assert trade_spans(signal, below, start=0, ready=flags(12, 5, 8)) == [(2, 5, 6), (7, 8, 10)]   # waited three sessions
    assert trade_spans(signal, below, start=0, ready=flags(12, 6, 8)) == [(2, 6, 6), (7, 8, 10)]   # bought on the cross day's open
    # no open near the line before the cross: no trade, and the stock is free for the signal on bar 4
    assert trade_spans(flags(12, 2, 4), flags(12, 3, 10), start=0, ready=flags(12, 5)) == [(4, 5, 10)]
    assert trade_spans(flags(12, 2), flags(12), start=0, ready=flags(12)) == []                    # still waiting
    assert trade_spans(flags(12, 2), flags(12), start=0, ready=flags(12, 2)) == []                 # the signal day itself is not a buy day
    # prices: the session after the signal opens 5% above the 10 EMA (too far), the one after it 1% above: bought there
    frame = bars([101, 106, 104, 104, 104], opens={1: 105.2, 2: 102.0})
    found = stock_trades("A.NS", frame)[0]
    assert (found["signal_at"], found["entry_at"], found["entry"]) == (frame["Date"].iloc[START], frame["Date"].iloc[START + 2], 102.0)
    under = bars([101, 102, 103], opens={1: 100.0, 2: 100.0})               # opens under the 10 EMA: not bought
    assert stock_trades("A.NS", under) == []


def trade(**over: object) -> dict:
    base = {"ticker": "A.NS", "signal_at": pd.Timestamp("2026-11-02"), "signal_close": 100.0,
            "entry_at": pd.Timestamp("2026-11-03"), "entry": 100.0, "outcome": "win", "cross_at": pd.Timestamp("2026-11-10"),
            "exit_at": pd.Timestamp("2026-11-11"), "exit": 110.0, "return_pct": 9.36, "sessions": 6,
            "fwd20_at": pd.Timestamp("2026-12-01"), "fwd20_pct": 4.0, "market20_pct": 1.0, "market20_all_pct": 0.5}
    return {**base, **over}


def table(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=TRADE_COLUMNS)


OPEN = {"outcome": "open", "cross_at": None, "exit_at": None, "exit": None, "return_pct": None, "sessions": None}


def test_the_summary_counts_closed_trades_and_keeps_open_ones_out_of_the_win_rate() -> None:
    trades = table(trade(), trade(outcome="loss", return_pct=-5.0, fwd20_pct=-2.0), trade(outcome="loss", return_pct=-1.0),
                   trade(**OPEN, fwd20_pct=10.0), trade(**OPEN, fwd20_pct=None, market20_pct=None))
    stats = summarize(trades, "market20_pct")
    assert (stats["trades"], stats["wins"], stats["losses"], stats["open"], stats["win_rate"]) == (3, 1, 2, 2, 33.3)
    assert (stats["avg_return"], stats["median_return"], stats["avg_win"], stats["avg_loss"]) == (1.12, -1.0, 9.36, -3.0)
    assert (stats["fwd20_trades"], stats["fwd20"], stats["market20"]) == (4, 4.0, 1.0)             # every trade with 20 sessions
    assert (stats["fwd20_closed_trades"], stats["fwd20_closed"], stats["market20_closed"]) == (3, 2.0, 1.0)
    empty = summarize(table(), "market20_pct")
    assert (empty["trades"], empty["win_rate"], empty["avg_return"], empty["fwd20"]) == (0, None, None, None)


def test_a_stock_with_fewer_than_ten_closed_trades_gets_a_label_instead_of_a_percentage() -> None:
    few = [trade(signal_at=pd.Timestamp("2026-01-01") + pd.Timedelta(days=at), outcome="win" if at < 3 else "loss",
                 return_pct=2.0 if at < 3 else -2.0) for at in range(4)]
    many = [trade(ticker="B.NS", signal_at=pd.Timestamp("2026-01-01") + pd.Timedelta(days=at),
                  outcome="win" if at < 4 else "loss", return_pct=3.0 if at < 4 else -1.0) for at in range(FEW_TRADES)]
    rows = {row["ticker"]: row for row in per_stock(table(*few, *many, trade(ticker="C.NS", **OPEN)))}
    assert list(rows) == ["A.NS", "B.NS", "C.NS"]                           # by name, never by win rate
    assert (rows["A.NS"]["trades"], rows["A.NS"]["wins"], rows["A.NS"]["win_rate"]) == (4, 3, None)
    assert (rows["A.NS"]["few"], rows["A.NS"]["label"]) == (True, "3 of 4 won · too few trades")
    assert (rows["B.NS"]["win_rate"], rows["B.NS"]["few"], rows["B.NS"]["avg_return"]) == (40.0, False, 0.6)
    assert (rows["C.NS"]["trades"], rows["C.NS"]["open"], rows["C.NS"]["label"]) == (0, 1, "No closed trade · too few trades")


SCAN_ROWS = [{"ticker": "UP.NS", "name": "Up Limited", "sector": "Industrials", "pb_ratio": 2.01},
             {"ticker": "LOW.NS", "name": "Low Limited", "sector": "Industrials", "pb_ratio": 2.0},
             {"ticker": "BANK.NS", "name": "Some Bank Limited", "sector": "Financial Services", "pb_ratio": 5.0}]


def frames_for_replay() -> dict[str, pd.DataFrame]:
    rising = [101 + step for step in range(HORIZON + 3)]
    up = bars(rising, opens={1: 100.2, HORIZON + 1: 110.22})               # +10% over the 20 sessions
    low = bars(rising, opens={1: 100.2, HORIZON + 1: 104.208})             # +4%
    return {"UP.NS": up, "LOW.NS": low, "BANK.NS": up, "NOSCAN.NS": up}


def test_replay_leaves_out_financials_and_stocks_without_a_scan_row_and_adds_the_market_average() -> None:
    both, starts = replay(frames_for_replay(), SCAN_ROWS, Settings())
    assert sorted(both["rule"].unique()) == ["four", "three"] and both["full_order"].all()   # each signal has its own trades
    trades = both[both["rule"] == "three"]
    assert sorted(trades["ticker"]) == ["LOW.NS", "UP.NS"] and sorted(starts) == ["LOW.NS", "UP.NS"]
    up = trades.set_index("ticker").loc["UP.NS"]
    assert (up["fwd20_pct"], up["market20_pct"], up["market20_all_pct"]) == (10.0, 10.0, 7.0)   # P/B above 2: UP only


def test_results_apply_the_price_to_book_filter_when_shown(tmp_path) -> None:
    settings = Settings()
    path = tmp_path / "trades.csv"
    scan = {"data_date": "2026-12-24", "rows": SCAN_ROWS}
    missing = results(path, scan, settings)
    assert missing["trades"] == [] and missing["rules"] and missing["summary"][0]["trades"] == 0
    assert results(path, None, settings)["trades"] == []                   # no scan yet
    trades, _ = replay(frames_for_replay(), SCAN_ROWS, settings)
    extra = table(trade(ticker="BANK.NS"), trade(ticker="GONE.NS"))         # saved earlier, not listed any more
    write_trades(pd.concat([trades, extra], ignore_index=True), path)
    data = results(path, scan, settings)
    assert sorted(item["ticker"] for item in data["trades"] if item["rule"] == "three") == ["LOW.NS", "UP.NS"]
    assert {item["ticker"] for item in data["trades"]} == {"LOW.NS", "UP.NS"}
    assert {item["ticker"]: item["pb_ok"] for item in data["trades"]} == {"UP.NS": True, "LOW.NS": False}
    listed, before, full, four, four_before = data["summary"]
    assert all(isinstance(item["near"], bool) for item in data["trades"])
    assert (listed["group"], listed["open"], before["group"], before["open"]) == ("P/B above 2", 1, "Before the P/B filter", 2)
    assert full["group"] == "P/B above 2, all four lines in order on the signal day" and full["open"] == 1
    assert (four["group"], four["open"], four_before["open"]) == ("Four-line signal · P/B above 2", 1, 2)
    assert (listed["fwd20"], listed["market20"], before["fwd20"], before["market20"]) == (10.0, 10.0, 7.0, 7.0)
    assert [row["ticker"] for row in data["stocks"]] == ["LOW.NS", "UP.NS"]
    assert (data["min_pb"], data["cost_pct"], data["few_trades"], data["horizon"]) == (2.0, COST_PCT, FEW_TRADES, HORIZON)
    json.dumps(data, allow_nan=False)                                       # strict JSON: no NaN, days as text
    assert data["trades"][0]["exit"] is None and isinstance(data["trades"][0]["signal_at"], str)


def test_saved_trades_older_than_the_stored_bars_are_kept() -> None:
    old = trade(signal_at=pd.Timestamp("2020-01-01"))
    replayed = trade(signal_at=pd.Timestamp("2026-06-01"), outcome="open")       # the replay sees this one again
    gone = trade(ticker="GONE.NS")
    fresh = table(trade(signal_at=pd.Timestamp("2026-06-01")))
    merged = merge_trades(table(old, replayed, gone), fresh, {"A.NS": pd.Timestamp("2026-03-01")})
    assert list(merged["ticker"]) == ["A.NS", "A.NS", "GONE.NS"] and list(merged["outcome"]) == ["win", "win", "win"]
    assert merged["signal_at"].iloc[0] == pd.Timestamp("2020-01-01")
    alone = merge_trades(table(), fresh, {})
    assert len(alone) == 1 and alone["rule"].iloc[0] == "three"              # a trade without a rule is a three-line trade
    four = table(trade(signal_at=pd.Timestamp("2026-06-01"), rule="four"))
    assert len(merge_trades(fresh, four, {"A.NS": pd.Timestamp("2026-03-01")})) == 1   # replayed: only the fresh one stays
    assert len(merge_trades(table(old), pd.concat([fresh, four]), {"A.NS": pd.Timestamp("2026-03-01")})) == 3


def test_an_open_trade_that_left_the_replayed_bars_is_closed_from_the_new_bars() -> None:
    frame = bars([101, 102, 103, 90, 90], opens={4: 107.1})
    first_day = frame["Date"].iloc[MIN_BARS]
    earlier = trade(signal_at=frame["Date"].iloc[MIN_BARS - 3], entry_at=frame["Date"].iloc[MIN_BARS - 2], entry=102.0,
                    **OPEN, fwd20_pct=1.5)
    trades = stock_trades("A.NS", frame, earlier)
    assert len(trades) == 1                                                  # the signal at START is inside the old trade
    closed = trades[0]
    assert closed["signal_at"] == earlier["signal_at"] and closed["signal_at"] < first_day
    # the buy day is still among the bars: its open there (100.0) is used, not the saved price
    assert (closed["outcome"], closed["entry"], closed["exit"], closed["return_pct"], closed["fwd20_pct"]) == ("win", 100.0, 107.1, 6.46, 1.5)
    assert closed["sessions"] == START + 4 - (MIN_BARS - 2)
    still = stock_trades("A.NS", bars([101, 102, 103]), earlier)             # no cross yet: nothing new, nothing else starts
    assert still == []
    done = trade(signal_at=earlier["signal_at"], exit_at=frame["Date"].iloc[START + 1])   # closed, sold on bar START + 1
    assert [item["signal_at"] for item in stock_trades("A.NS", bars([101, 102, 103]), done)] == []
    ended = trade(signal_at=earlier["signal_at"], exit_at=frame["Date"].iloc[START])       # sold on the signal day itself
    assert [item["signal_at"] for item in stock_trades("A.NS", bars([101, 102, 103]), ended)] == [frame["Date"].iloc[START]]


def test_main_writes_the_trades_and_keeps_them_on_the_next_run(tmp_path, monkeypatch) -> None:
    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "daily_bars.csv",
                       ema_ribbon_trades_path=tmp_path / "ema_ribbon_trades.csv")
    monkeypatch.setattr("stock_entry.ema_ribbon_backtest.Settings", lambda: settings)
    assert main([]) == 1                                                     # no daily bars
    frames = frames_for_replay()
    pd.concat([frame.assign(Ticker=ticker) for ticker, frame in frames.items()]).to_csv(settings.daily_bars_path, index=False)
    assert main([]) == 1                                                     # no saved scan
    settings.scan_path.write_text(json.dumps({"data_date": "2026-12-24", "rows": SCAN_ROWS}), encoding="utf-8")
    assert main([]) == 0
    saved = read_trades(settings.ema_ribbon_trades_path)
    assert sorted(saved["ticker"]) == ["LOW.NS", "LOW.NS", "UP.NS", "UP.NS"] and list(saved.columns) == TRADE_COLUMNS
    assert main([]) == 0 and len(read_trades(settings.ema_ribbon_trades_path)) == 4      # one per stock and signal
    assert main(["--rebuild"]) == 0 and len(read_trades(settings.ema_ribbon_trades_path)) == 4
    settings.ema_ribbon_trades_path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_trades(settings.ema_ribbon_trades_path)


def test_a_saved_open_trade_read_back_from_the_file_is_closed_and_nothing_older_is_lost(tmp_path) -> None:
    frame = bars([101, 102, 103, 90, 90], opens={4: 107.1})
    entry_day = frame["Date"].iloc[MIN_BARS - 2]
    saved_open = trade(ticker="UP.NS", signal_at=frame["Date"].iloc[MIN_BARS - 3], entry_at=entry_day, entry=55.0, **OPEN,
                       fwd20_at=None, fwd20_pct=None, market20_pct=None, market20_all_pct=None)
    ancient = trade(ticker="UP.NS", signal_at=pd.Timestamp("2019-05-01"))
    path = tmp_path / "trades.csv"
    write_trades(table(ancient, saved_open), path)
    saved = read_trades(path)                                               # NaN / NaT where the trade has nothing yet
    fresh, starts = replay({"UP.NS": frame}, SCAN_ROWS, Settings(), saved)
    everything = merge_trades(saved, fresh, starts)
    assert list(everything[everything["rule"] == "four"]["signal_at"]) == [frame["Date"].iloc[START]]   # its own trade
    merged = everything[everything["rule"] == "three"].reset_index(drop=True)
    assert list(merged["signal_at"]) == [pd.Timestamp("2019-05-01"), saved_open["signal_at"]]   # no second trade inside it
    closed = merged.iloc[1]
    # the buy price is read from the bars again (100.0, the open of that day), not the saved 55.0: a split rescales them
    assert (closed["outcome"], closed["entry"], closed["exit"], closed["return_pct"]) == ("win", 100.0, 107.1, 6.46)
    kept = merge_trades(saved, table(), {})                                 # nothing was replayed: every saved trade stays
    assert list(kept["signal_at"]) == list(saved["signal_at"]) and list(kept["outcome"]) == ["win", "open"]


def test_the_entry_ideas_use_only_the_bars_up_to_their_day() -> None:
    from stock_entry.ema_ribbon import ribbon
    from stock_entry.ema_ribbon_ideas import market_up, slope_up, volume_up, weekly_up
    rng = np.random.default_rng(7)
    close = pd.Series(100 + rng.normal(0, 1, 320).cumsum())
    dates = pd.Series(pd.bdate_range("2025-01-01", periods=len(close)))
    volume = pd.Series(rng.uniform(1000, 2000, len(close)))
    whole = (weekly_up(dates, close), slope_up(ribbon(close)), volume_up(volume))
    for cut in (120, 233, 319):                                              # a later bar never changes an earlier answer
        part = (weekly_up(dates[:cut], close[:cut]), slope_up(ribbon(close[:cut])), volume_up(volume[:cut]))
        assert all((full[:cut] == short).all() for full, short in zip(whole, part))
    week = pd.Series([10.0] * 100 + [11.0])                                  # the running week counts up to that day
    days = pd.Series(pd.bdate_range("2025-01-01", periods=len(week)))
    assert weekly_up(days, week)[-1] and not weekly_up(days, week)[-2]
    assert list(volume_up(pd.Series([5.0] * 20 + [6.0, 5.0]))[-2:]) == [True, False] and not volume_up(pd.Series([5.0] * 20))[-1]
    rising = pd.DataFrame({"A": np.linspace(100, 150, 80), "B": np.linspace(50, 60, 80)})
    assert market_up(rising).iloc[-1] and not market_up(rising.iloc[::-1].reset_index(drop=True)).iloc[-1]


def test_the_exit_ideas_sell_the_same_buy_by_another_rule() -> None:
    # signal at START (close 101), bought at 101; the close of 99 is under the 20 EMA and the signal day's 50 EMA: sold at 95
    frame = bars([101, 102, 103, 99, 98, 97, 96, 90, 90], opens={4: 95.0})
    found = stock_trades("A.NS", frame)[0]
    assert found["trail20_return_pct"] == round((95.0 / 101 - 1) * 100 - COST_PCT, 2) == found["stop50_return_pct"]
    assert (found["exit"], found["return_pct"]) == (98.0, round((98.0 / 101 - 1) * 100 - COST_PCT, 2))   # the usual rule sells later
    assert (found["weekly"], found["volume"], found["market"]) == (True, False, None)   # volume never changes; one stock: no market here
    still = stock_trades("A.NS", bars([101, 102, 103]))[0]                   # nothing under a line yet
    assert (still["outcome"], still["trail20_return_pct"], still["stop50_return_pct"]) == ("open", None, None)
    trades, _ = replay(frames_for_replay(), SCAN_ROWS, Settings())
    assert trades["market"].isin([True, False]).all()                        # filled from the average of the replayed stocks


def test_the_buy_waits_for_the_market_to_be_up_at_the_close_before() -> None:
    frame = bars([101, 101.5, 102, 102.5, 103])
    day = lambda at: frame["Date"].iloc[START + at]
    assert stock_trades("A.NS", frame)[0]["entry_at"] == day(1)             # no market rule: the session after the signal
    up = pd.Series(True, index=frame["Date"])
    assert stock_trades("A.NS", frame, market=up)[0]["entry_at"] == day(1)
    weak = up.copy()
    weak.loc[day(0)] = weak.loc[day(1)] = False                            # up again at the close of bar 2: bought on bar 3
    waited = stock_trades("A.NS", frame, market=weak)[0]
    assert (waited["signal_at"], waited["entry_at"]) == (day(0), day(3))
    assert stock_trades("A.NS", frame, market=~up) == []                   # the market never turned up: no trade
    assert stock_trades("A.NS", frame, market=up.iloc[:5]) == []           # a day the market has no value for is not up


def test_a_stock_whose_order_broke_while_waiting_is_not_bought() -> None:
    signal, below = flags(12, 2), flags(12, 9)
    aligned = ~flags(12, 0, 1, 5, 9, 10, 11)                               # the order is broken on bar 5 (not a 10/20 cross)
    assert trade_spans(signal, below, start=0, ready=flags(12, 7), aligned=aligned) == []          # ready only after the break
    assert trade_spans(signal, below, start=0, ready=flags(12, 5, 7), aligned=aligned) == [(2, 5, 9)]   # bar 5 opened before it broke
    assert trade_spans(signal, below, start=0, ready=flags(12, 7)) == [(2, 7, 9)]                  # without the rule it would buy
    # the order forms again on bar 6: a new signal day, a new wait
    assert trade_spans(flags(12, 2, 6), below, start=0, ready=flags(12, 7), aligned=aligned) == [(6, 7, 9)]
