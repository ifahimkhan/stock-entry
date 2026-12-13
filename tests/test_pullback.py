"""Pullback in an uptrend: a strong, liquid stock that dipped 8-20% under its 20-session closing high."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from stock_entry.pullback import (DIPPING, MIN_BARS, TURNING_UP, apply_to_scan, empty_pullback, pullback_fields,
                                  turn_bar)

pytestmark = pytest.mark.unit

RISE_BARS = 260          # a steady rise from 100 to 300, then the dip
VOLUME = 1_000_000.0     # at a price of 250 or more: a turnover of 25 crore rupees a day


def bars(tail: list[float], volume: float = VOLUME, rise_to: float = 300.0) -> pd.DataFrame:
    """A steady rise from 100 to `rise_to` over RISE_BARS bars, then the closes of `tail`."""
    closes = [*np.geomspace(100.0, rise_to, RISE_BARS), *tail]
    return pd.DataFrame({"Date": pd.date_range("2025-01-01", periods=len(closes), freq="B"),
                         "Close": closes, "Volume": volume})


def day(frame: pd.DataFrame, position: int) -> str:
    return pd.Timestamp(frame["Date"].iloc[position]).strftime("%Y-%m-%d")


DIP = [290.0, 280.0, 272.0, 266.0]            # 11.3% under the high of 300, falling
TURN = [290.0, 275.0, 262.0, 266.0, 270.0]    # 10% under it, after two up closes


def test_a_dip_in_a_strong_uptrend_is_a_pullback() -> None:
    found = pullback_fields(bars(DIP))
    assert found["pullback"] is True and found["pullback_state"] == DIPPING
    assert found["pullback_dip_pct"] == -11.33 and found["pullback_high_close"] == 300.0
    assert found["pullback_high_date"] == pd.Timestamp(bars(DIP)["Date"].iloc[RISE_BARS - 1]).strftime("%Y-%m-%d")
    assert found["pullback_gain_pct"] > 30 and found["pullback_turnover_cr"] > 10
    assert -10 < found["pullback_ma50_pct"] < 10
    assert set(found) == set(empty_pullback())


def test_two_up_closes_in_a_row_are_turning_up() -> None:
    found = pullback_fields(bars(TURN))
    assert (found["pullback"], found["pullback_state"], found["pullback_dip_pct"]) == (True, TURNING_UP, -10.0)
    assert found["pullback_turn_date"] == day(bars(TURN), -1)                 # the second up close: the latest day
    one_up = pullback_fields(bars([290.0, 275.0, 262.0, 266.0]))
    assert one_up["pullback_state"] == DIPPING and one_up["pullback_turn_date"] is None


def test_the_turn_date_stays_on_the_second_up_close_while_the_closes_keep_rising() -> None:
    rising = bars([290.0, 262.0, 264.0, 266.0, 268.0, 270.0])                 # up closes from 264 on: turned on 266
    found = pullback_fields(rising)
    assert (found["pullback_state"], found["pullback_turn_date"]) == (TURNING_UP, day(rising, -3))
    again = bars([290.0, 262.0, 264.0, 266.0, 263.0, 265.0, 267.0])           # a down close starts the count again
    assert pullback_fields(again)["pullback_turn_date"] == day(again, -1)
    assert turn_bar(np.array([3.0, 2.0, 1.0])) is None and turn_bar(np.array([1.0, 2.0])) is None
    assert turn_bar(np.array([1.0, 2.0, 3.0, 4.0])) == 2                      # nothing before the first close: it is no up close


def test_the_dip_must_be_between_8_and_20_percent() -> None:
    assert pullback_fields(bars([290.0, 277.0])) == empty_pullback()            # 7.7%: too shallow
    assert pullback_fields(bars([290.0, 276.0]))["pullback"] is True            # exactly 8%
    assert pullback_fields(bars([280.0, 260.0, 240.0]))["pullback"] is True     # exactly 20%
    assert pullback_fields(bars([280.0, 260.0, 239.0])) == empty_pullback()     # 20.3%: a fall, not a dip


def test_no_pullback_without_the_uptrend_the_gain_or_the_turnover() -> None:
    slow = [value / 2 for value in DIP]                                         # the same dip, under a high of 150
    assert pullback_fields(bars(slow, rise_to=150.0)) == empty_pullback()       # up less than 30% in 120 sessions
    assert pullback_fields(bars(DIP, volume=100_000.0)) == empty_pullback()     # 2.5 crore a day: too thin
    falling = bars(DIP).assign(Close=lambda frame: frame["Close"].to_numpy()[::-1])
    assert pullback_fields(falling) == empty_pullback()
    under_the_200_day = [*np.linspace(300.0, 150.0, 21)]                         # 50-day average still above the 200-day one
    assert pullback_fields(bars(under_the_200_day)) == empty_pullback()


def test_too_few_bars_or_missing_columns_give_empty_fields() -> None:
    assert pullback_fields(bars(DIP).tail(MIN_BARS - 1)) == empty_pullback()
    assert pullback_fields(bars(DIP)[["Date", "Close"]]) == empty_pullback()    # no Volume: the turnover is unknown
    assert pullback_fields(pd.DataFrame()) == empty_pullback()
    assert empty_pullback()["pullback"] is False


def test_bars_without_a_close_are_left_out() -> None:
    frame = bars(DIP)
    gap = pd.concat([frame, frame.tail(1).assign(Close=float("nan"))], ignore_index=True)
    assert pullback_fields(gap) == pullback_fields(frame)


def test_apply_to_scan_fills_every_row_and_leaves_the_input_alone() -> None:
    scan = {"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}
    updated, found = apply_to_scan(scan, {"A.NS": bars(DIP)})
    assert found == 1 and updated["rows"][0]["pullback"] is True
    assert updated["rows"][1] == {"ticker": "B.NS", **empty_pullback()} and scan["rows"][0] == {"ticker": "A.NS"}


def test_build_row_carries_the_pullback_fields() -> None:
    from stock_entry.analysis import analyze, build_row
    from stock_entry.tickers import Ticker

    frame = bars(DIP)
    prices = frame.assign(Open=frame["Close"], High=frame["Close"] * 1.01, Low=frame["Close"] * 0.99)
    row = build_row(Ticker("A.NS"), analyze(prices))
    assert row["pullback"] is True and row["pullback_state"] == DIPPING


def test_a_failure_gives_empty_fields() -> None:
    from stock_entry.pullback import safe_pullback_fields

    assert safe_pullback_fields(None) == empty_pullback() and safe_pullback_fields(pd.DataFrame()) == empty_pullback()
    broken = bars(DIP).assign(Close="not a number")
    assert safe_pullback_fields(broken) == empty_pullback()
    assert safe_pullback_fields(bars(DIP))["pullback"] is True


def test_run_updates_the_saved_scan(tmp_path) -> None:
    import json
    from dataclasses import replace

    from stock_entry.config import Settings
    from stock_entry.pullback import run

    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    assert run(settings) == 1                                   # no saved scan
    settings.scan_path.write_text(json.dumps({"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}), encoding="utf-8")
    assert run(settings) == 1                                   # no daily bars
    frame = bars(DIP)
    prices = frame.assign(Ticker="A.NS", Open=frame["Close"], High=frame["Close"], Low=frame["Close"])
    prices[["Ticker", "Date", "Open", "High", "Low", "Close", "Volume"]].to_csv(settings.daily_bars_path, index=False)
    assert run(settings) == 0
    rows = json.loads(settings.scan_path.read_text(encoding="utf-8"))["rows"]
    assert [row["pullback"] for row in rows] == [True, False]
