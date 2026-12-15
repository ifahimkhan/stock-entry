"""Market caps of the sector member stocks, kept in a file."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from stock_entry.sector_caps import MarketCapStore, _crore

NOW = datetime(2026, 12, 16, 10, 0)


def store(path: Path, answers: dict[str, object], asked: list[str], now: list[datetime]) -> MarketCapStore:
    def fetch(symbol: str) -> float | None:
        asked.append(symbol)
        answer = answers[symbol]
        if isinstance(answer, Exception):
            raise answer
        return answer   # type: ignore[return-value]

    return MarketCapStore(path, fetch, max_age_days=7, workers=2, now=lambda: now[0])


def test_caps_are_fetched_once_kept_in_the_file_and_fetched_again_when_old(tmp_path: Path) -> None:
    path, asked, now = tmp_path / "caps.json", [], [NOW]
    caps = store(path, {"A.NS": 120_000.0, "B.NS": 900.0}, asked, now)
    assert caps.get(["A.NS", "B.NS"]) == {"A.NS": 120_000.0, "B.NS": 900.0}
    assert json.loads(path.read_text(encoding="utf-8"))["A.NS"]["market_cap_cr"] == 120_000.0
    assert caps.get(["A.NS", "B.NS"]) == {"A.NS": 120_000.0, "B.NS": 900.0} and sorted(asked) == ["A.NS", "B.NS"]
    now[0] = NOW + timedelta(days=8)
    caps.get(["A.NS"])
    assert sorted(asked) == ["A.NS", "A.NS", "B.NS"]


def test_a_stock_without_a_cap_is_none_and_is_asked_for_again(tmp_path: Path) -> None:
    path, asked, now = tmp_path / "caps.json", [], [NOW]
    caps = store(path, {"A.NS": 500.0, "GONE.NS": None, "ERR.NS": KeyError("marketCap"), "NAN.NS": float("nan")}, asked, now)
    assert caps.get(["A.NS", "GONE.NS", "ERR.NS", "NAN.NS"]) == {"A.NS": 500.0, "GONE.NS": None, "ERR.NS": None, "NAN.NS": None}
    assert list(json.loads(path.read_text(encoding="utf-8"))) == ["A.NS"]
    asked.clear()
    caps.get(["A.NS", "GONE.NS"])
    assert asked == ["GONE.NS"]


def test_a_broken_file_is_read_as_empty_and_rupees_become_crore(tmp_path: Path) -> None:
    path = tmp_path / "caps.json"
    path.write_text("{not json", encoding="utf-8")
    asked: list[str] = []
    assert store(path, {"A.NS": 10.0}, asked, [NOW]).get(["A.NS"]) == {"A.NS": 10.0}
    assert _crore(4.7e12) == 470_000 and _crore(None) is None and _crore(0) is None and _crore(float("nan")) is None
