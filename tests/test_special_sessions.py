"""Muhurat sessions: kept from the 2-hour bars and counted by the future line only."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from stock_entry import special_sessions
from stock_entry.config import Settings
from stock_entry.special_sessions import weekend_sessions, with_special_sessions

SUNDAY = "2026-11-08"


def two_hour(*times: str) -> pd.DataFrame:
    prices = [(10.0 + i, 12.0 + i, 9.0 + i, 11.0 + i, 5.0) for i in range(len(times))]
    return pd.DataFrame(prices, columns=["Open", "High", "Low", "Close", "Volume"]).assign(Date=pd.to_datetime(list(times)))


def daily() -> pd.DataFrame:
    return pd.DataFrame({"Date": pd.to_datetime(["2026-11-05", "2026-11-06", "2026-11-09"]),
                         "High": [101.0, 102.0, 103.0], "Low": [99.0, 100.0, 101.0], "Close": [100.0, 101.0, 102.0]})


@pytest.fixture
def saved(tmp_path: Path) -> Path:
    path = tmp_path / "special.csv"
    path.write_text(f"Ticker,Date,Open,High,Low,Close,Volume\nA.NS,{SUNDAY},101,104,100,103,9\nSPLIT.NS,{SUNDAY},500,505,495,500,9\n", encoding="utf-8")
    return path


def test_a_weekend_session_becomes_one_daily_bar_per_stock() -> None:
    frames = {"A.NS": two_hour("2026-11-06 09:15", f"{SUNDAY} 14:20", f"{SUNDAY} 16:20"), "B.NS": two_hour(f"{SUNDAY} 14:20")}
    found = weekend_sessions(frames)
    first = found[found["Ticker"] == "A.NS"].iloc[0]
    assert (first["Date"], first["Open"], first["High"], first["Low"], first["Close"], first["Volume"]) == (SUNDAY, 11.0, 14.0, 10.0, 13.0, 10.0)
    assert len(found) == 2


def test_a_weekend_bar_of_a_few_stocks_is_no_session() -> None:
    frames = {"A.NS": two_hour("2025-02-01 09:15"), **{f"{name}.NS": two_hour("2026-11-06 09:15") for name in "BCD"}}
    assert weekend_sessions(frames).empty and weekend_sessions({}).empty


def test_the_missing_session_is_put_in_its_place(saved: Path) -> None:
    bars = daily()
    full = with_special_sessions("A.NS", bars, saved)
    assert full["Date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-11-05", "2026-11-06", SUNDAY, "2026-11-09"]
    assert full["High"].tolist() == [101.0, 102.0, 104.0, 103.0]
    assert len(bars) == 3                                                    # the input is not changed
    assert len(with_special_sessions("A.NS", full, saved)) == 4               # already there: not added twice


def test_nothing_is_added_when_it_does_not_fit(saved: Path, tmp_path: Path) -> None:
    bars = daily()
    assert with_special_sessions("OTHER.NS", bars, saved) is bars
    assert with_special_sessions("SPLIT.NS", bars, saved) is bars             # price from before a split
    assert with_special_sessions("A.NS", bars.tail(1), saved).shape[0] == 1   # listed after the session
    assert with_special_sessions("A.NS", bars, tmp_path / "none.csv") is bars
    broken = tmp_path / "broken.csv"
    broken.write_text("Ticker,Date\nA.NS,2026-11-08\n", encoding="utf-8")
    assert with_special_sessions("A.NS", bars, broken) is bars


def test_the_future_line_counts_the_session(saved: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry import future_line

    monkeypatch.setattr(special_sessions, "Settings", lambda: Settings(special_sessions_path=saved))
    monkeypatch.setattr(future_line, "PERIOD", 2)
    assert future_line.chart_line(daily())["values"].iloc[-1] == 100.0
    drawn = future_line.safe_chart_line(daily(), "A.NS")
    assert len(drawn["values"]) == 3 and drawn["values"].iloc[-1] == 101.0    # one bar per day of the chart, two candles back
    assert drawn["ahead"] == [102.0, 102.0]


def test_run_adds_the_sessions_to_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(two_hour_csv_path=tmp_path / "bars.csv", special_sessions_path=tmp_path / "data" / "special.csv")
    assert special_sessions.run(settings) == 1
    settings.two_hour_csv_path.write_text("x", encoding="utf-8")
    monkeypatch.setattr(special_sessions, "read_bars", lambda path: {"A.NS": two_hour(f"{SUNDAY} 14:20")})
    assert special_sessions.run(settings) == 0 and special_sessions.run(settings) == 0
    assert len(pd.read_csv(settings.special_sessions_path)) == 1
