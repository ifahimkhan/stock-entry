"""News of one stock (stock_entry/stock_news.py)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from stock_entry import stock_news
from stock_entry.app import create_app
from stock_entry.bridge import handle_request
from stock_entry.config import PROJECT_ROOT, Settings
from stock_entry.services import build_services
from stock_entry.stock_news import StockNews, no_feed
from stock_entry.store import ScanStore
from stock_entry.tickers import Ticker
from tests.test_zone_news import NOW, ROWS, fake_fetch

WAAREE = Ticker("WAAREEENER.NS", "Waaree Energies Limited")


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setattr(stock_news, "now_ist", lambda: NOW)
    made = replace(Settings(), scan_path=tmp_path / "scan.json", zone_news_path=tmp_path / "news.json", web_dir=PROJECT_ROOT / "web",
                   universe_path=tmp_path / "none.csv", tickers_path=tmp_path / "none2.csv")
    ScanStore(made.scan_path).save({"rows": ROWS})
    return made


def test_one_stock_gets_its_press_and_filings_and_the_saved_stories(settings: Settings) -> None:
    saved = {"ticker": WAAREE.symbol, "title": "Saved before", "link": "", "published_at": "2026-12-20T10:00"}
    settings.zone_news_path.write_text(json.dumps({"items": [saved, {**saved, "ticker": "FAR.NS"}]}), encoding="utf-8")
    news = StockNews(settings, fake_fetch).get(WAAREE)
    assert [item["title"] for item in news["items"]] == ["Sale of a stake", "Board Meeting Intimation", "Waaree Energies bags order", "Saved before"]
    assert (news["failed"], news["feeds"]) == (0, 3)


def test_the_name_comes_from_the_scan_and_the_scan_may_be_missing(settings: Settings) -> None:
    assert len(StockNews(settings, fake_fetch).get(Ticker(WAAREE.symbol))["items"]) == 3
    settings.scan_path.unlink()
    settings.zone_news_path.write_text("{", encoding="utf-8")
    assert len(StockNews(settings, fake_fetch).get(WAAREE)["items"]) == 3


def test_an_answer_is_kept_for_minutes_a_total_failure_for_one(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def fetch(url: str, params: dict[str, str]) -> bytes:
        asked.append(url)
        return (fake_fetch if len(asked) > 3 else no_feed)(url, params)
    service = StockNews(settings, fetch)
    assert service.get(WAAREE)["failed"] == 3 and service.get(WAAREE)["failed"] == 3 and len(asked) == 3
    for minutes, total in ((2, 6), (11, 6), (13, 9)):      # after a failure 1 minute, else 10
        monkeypatch.setattr(stock_news, "now_ist", lambda at=NOW + timedelta(minutes=minutes): at)
        assert service.get(WAAREE)["failed"] == 0 and len(asked) == total


def test_the_nse_feeds_are_shared_and_one_stock_is_fetched_once(settings: Settings) -> None:
    asked = []

    def fetch(url: str, params: dict[str, str]) -> bytes:
        asked.append(url)
        time.sleep(0.02)
        return fake_fetch(url, params)
    service = StockNews(settings, fetch)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(service.get, [WAAREE] * 5))
    assert len(asked) == 3
    service.get(Ticker("A.NS"))
    assert len(asked) == 4                                                        # only the press search is asked again


def test_only_so_many_answers_are_kept(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stock_news, "MAX_KEPT", 2)
    service = StockNews(settings, fake_fetch)
    for symbol in ("A.NS", "B.NS", "C.NS"):
        service.get(Ticker(symbol))
    assert list(service._kept) == ["B.NS", "C.NS"]


def test_api_and_bridge_serve_the_news_of_a_stock(settings: Settings) -> None:
    client = create_app(settings, fetch=lambda symbols: {}, fetch_fundamentals=lambda symbol: None).test_client()
    data = client.get("/api/stocks/waareeener/news").get_json()["data"]
    assert data["items"] == [] and data["failed"] == data["feeds"]                # tests never ask the network
    assert client.get("/api/stocks/b@d/news").status_code == 400
    built = build_services(settings, fetch=lambda symbols: {}, fetch_fundamentals=lambda symbol: None)
    assert handle_request(built, {"id": "1", "op": "stock_news", "symbol": "WAAREEENER"})["success"] is True
    assert handle_request(built, {"id": "2", "op": "stock_news", "symbol": None})["success"] is False
