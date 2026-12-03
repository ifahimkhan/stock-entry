"""ML Prediction accuracy: each day's listed stocks are kept and checked against the closes that followed."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import pytest

from stock_entry.config import Settings
from stock_entry.ml.live_record import (HISTORY_COLUMNS, LIST_TOP, add_day, listed, live_record, read_history, run)

pytestmark = pytest.mark.unit

DAYS = pd.bdate_range("2026-01-05", periods=4)   # Mon 5 Jan to Thu 8 Jan


def bars(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"Date": DAYS[:len(closes)], "Close": closes})


# UP rises every day, DOWN falls, FLAT ends where it began; OTHER is a stock that was never listed.
DAILY = {"UP.NS": bars([100, 102, 104, 110]), "DOWN.NS": bars([100, 99, 98, 95]),
         "FLAT.NS": bars([100, 101, 100, 100]), "OTHER.NS": bars([100, 100, 103, 106])}


def predictions(day: str = "2026-01-05", tickers: tuple[str, ...] = ("UP.NS", "DOWN.NS", "FLAT.NS")) -> dict:
    return {"data_date": day, "generated_at": f"{day}T18:00:00", "horizon": 3,
            "predictions": [{"ticker": ticker, "score": 0.6 - place / 100, "rank": place + 1}
                            for place, ticker in enumerate(tickers)]}


def scan_row(ticker: str, rsi: float = 50.0, cap: str = "Large", pb: float | None = 5.0) -> dict:
    return {"ticker": ticker, "rsi": rsi, "cap_category": cap, "pb_ratio": pb}


def test_listed_follows_the_rule_of_the_page() -> None:
    rows = [scan_row("UP.NS"), scan_row("DOWN.NS", rsi=45.0),              # RSI must be above 45
            scan_row("FLAT.NS", cap="Small", pb=1.9), scan_row("OTHER.NS", cap="Large", pb=1.0)]
    picks = predictions(tickers=("DOWN.NS", "FLAT.NS", "UP.NS", "OTHER.NS", "NOSCAN.NS"))["predictions"]
    assert [pick["ticker"] for pick in listed(picks, rows)] == ["UP.NS", "OTHER.NS"]
    many = [{"ticker": f"S{number}.NS", "score": 0.5, "rank": number + 1} for number in range(LIST_TOP + 5)]
    assert len(listed(many, [scan_row(pick["ticker"]) for pick in many])) == LIST_TOP


def test_add_day_replaces_the_same_day_and_keeps_the_others() -> None:
    empty = pd.DataFrame(columns=HISTORY_COLUMNS)
    first = add_day(empty, predictions(), predictions()["predictions"])
    assert list(first.columns) == HISTORY_COLUMNS and len(first) == 3 and empty.empty
    again = add_day(first, predictions(), predictions()["predictions"][:1])       # the job ran again that day
    assert again["ticker"].tolist() == ["UP.NS"]
    both = add_day(again, predictions("2026-01-06"), predictions()["predictions"][:2])
    assert both["data_date"].tolist() == ["2026-01-05", "2026-01-06", "2026-01-06"]


def test_live_record_scores_the_next_day_and_the_horizon_against_all_stocks() -> None:
    history = add_day(pd.DataFrame(columns=HISTORY_COLUMNS), predictions(), predictions()["predictions"])
    record = live_record(history, DAILY, horizon=3)
    [day] = record["days"]
    assert (day["data_date"], day["predicted_at"], day["picks"]) == ("2026-01-05", "2026-01-05T18:00:00", 3)
    # next day: UP +2%, DOWN -1%, FLAT +1% -> 2 of 3 up; all four stocks: +2, -1, +1, 0 -> 2 of 4 up
    assert day["next_day"] == {"date": "2026-01-06", "known": 3, "up": 2, "hit_pct": 66.7, "avg_ret_pct": 0.67,
                               "market_ret_pct": 0.5, "market_up_pct": 50.0}
    # 3 sessions on: UP +10%, DOWN -5%, FLAT 0% (not higher: a miss)
    assert day["horizon"] == {"date": "2026-01-08", "known": 3, "up": 1, "hit_pct": 33.3, "avg_ret_pct": 1.67,
                              "market_ret_pct": 2.75, "market_up_pct": 50.0}
    assert day["stocks"][0] == {"ticker": "UP.NS", "place": 1, "rank": 1, "score": 0.6, "close": 100.0,
                                "next_ret_pct": 2.0, "horizon_ret_pct": 10.0}
    assert record["horizon"] == 3
    assert record["total"]["next_day"] == {"days": 1, "known": 3, "up": 2, "hit_pct": 66.7, "avg_ret_pct": 0.67,
                                           "market_ret_pct": 0.5}


def test_only_the_best_of_a_kept_day_count(monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry.ml import live_record as module

    history = add_day(pd.DataFrame(columns=HISTORY_COLUMNS), predictions(), predictions()["predictions"])
    monkeypatch.setattr(module, "LIST_TOP", 2)          # a day kept when the list was longer
    [day] = live_record(history, DAILY, horizon=3)["days"]
    assert day["picks"] == 2 and [stock["ticker"] for stock in day["stocks"]] == ["UP.NS", "DOWN.NS"]
    assert day["next_day"]["known"] == 2


def test_a_day_whose_outcome_is_not_known_yet_is_pending() -> None:
    history = add_day(pd.DataFrame(columns=HISTORY_COLUMNS), predictions("2026-01-07"), predictions()["predictions"])
    history = add_day(history, predictions("2026-01-08"), predictions()["predictions"])
    record = live_record(history, DAILY, horizon=3)
    newest, older = record["days"]                       # newest first
    assert (newest["data_date"], newest["next_day"], newest["horizon"]) == ("2026-01-08", None, None)
    assert older["next_day"]["date"] == "2026-01-08" and older["horizon"] is None
    assert older["stocks"][0]["horizon_ret_pct"] is None
    assert record["total"]["horizon"] == {"days": 0, "known": 0, "up": 0, "hit_pct": None, "avg_ret_pct": None,
                                          "market_ret_pct": None}
    assert record["total"]["next_day"]["days"] == 1


def test_a_stock_without_bars_and_a_day_outside_the_bars_are_left_out() -> None:
    picks = predictions(tickers=("UP.NS", "GONE.NS"))
    history = add_day(pd.DataFrame(columns=HISTORY_COLUMNS), picks, picks["predictions"])
    history = add_day(history, predictions("2025-01-01"), picks["predictions"])     # before the stored bars
    record = live_record(history, DAILY, horizon=3)
    assert [day["data_date"] for day in record["days"]] == ["2026-01-05"]
    assert record["days"][0]["next_day"]["known"] == 1 and record["days"][0]["stocks"][1]["close"] is None
    filtered = [{"ticker": "UP.NS", "score": 0.5, "rank": 7}, {"ticker": "DOWN.NS", "score": 0.4, "rank": 12}]
    ranked = live_record(add_day(pd.DataFrame(columns=HISTORY_COLUMNS), predictions(), filtered), DAILY, horizon=3)
    # place = the rank inside the list, counted after the RSI and P/B filters; rank = among every scored stock
    assert [(stock["place"], stock["rank"]) for stock in ranked["days"][0]["stocks"]] == [(1, 7), (2, 12)]
    assert live_record(pd.DataFrame(columns=HISTORY_COLUMNS), DAILY, horizon=3)["days"] == []
    assert live_record(history, {}, horizon=3)["days"] == []


def test_run_keeps_the_day_and_writes_the_record(tmp_path) -> None:
    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv",
                       ml_predictions_path=tmp_path / "ml.json", ml_history_path=tmp_path / "history.csv",
                       ml_live_path=tmp_path / "live.json")
    assert run(settings) == 1                                                   # no predictions yet
    settings.ml_predictions_path.write_text(json.dumps(predictions()), encoding="utf-8")
    assert run(settings) == 1                                                   # no daily bars
    frame = pd.concat([bars.assign(Ticker=ticker, Open=bars["Close"], High=bars["Close"], Low=bars["Close"], Volume=1.0)
                       for ticker, bars in DAILY.items()])
    frame[["Ticker", "Date", "Open", "High", "Low", "Close", "Volume"]].to_csv(settings.daily_bars_path, index=False)
    assert run(settings) == 0 and read_history(settings.ml_history_path).empty   # no scan of that day: nothing kept
    scan = {"data_date": "2026-01-05", "rows": [scan_row("UP.NS"), scan_row("DOWN.NS"), scan_row("FLAT.NS", rsi=40.0)]}
    settings.scan_path.write_text(json.dumps(scan), encoding="utf-8")
    assert run(settings) == 0
    assert read_history(settings.ml_history_path)["ticker"].tolist() == ["UP.NS", "DOWN.NS"]
    live = json.loads(settings.ml_live_path.read_text(encoding="utf-8"))
    assert live["days"][0]["next_day"]["up"] == 1 and live["days"][0]["picks"] == 2
    settings.scan_path.write_text(json.dumps({**scan, "data_date": "2026-01-06", "rows": []}), encoding="utf-8")
    assert run(settings) == 0                                                   # a later scan: the kept day stays
    assert len(read_history(settings.ml_history_path)) == 2


def test_the_page_gets_the_record_with_the_scores(tmp_path) -> None:
    from stock_entry.ml.store import read_predictions

    path, live = tmp_path / "ml.json", tmp_path / "live.json"
    path.write_text(json.dumps(predictions()), encoding="utf-8")
    assert read_predictions(path, live)["live"] is None                         # no record yet: the list still works
    live.write_text("not json", encoding="utf-8")
    assert read_predictions(path, live)["live"] is None
    live.write_text(json.dumps({"days": [], "total": {}}), encoding="utf-8")
    assert read_predictions(path, live)["live"] == {"days": [], "total": {}}
    assert "live" not in read_predictions(path)
