"""News of the stocks near a PV / SPV zone (stock_entry/zone_news.py)."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import requests

from stock_entry import services, zone_news
from stock_entry.app import create_app
from stock_entry.bridge import handle_request
from stock_entry.config import PROJECT_ROOT, Settings
from stock_entry.store import ScanStore
from stock_entry.zone_news import (KEEP_DAYS, NSE, NewsError, bullets, collect, filing_items, merge, name_keys, names_company,
                                   press_items, read_news, refresh, refresh_if_old, tone_of, topic_of)

NOW = datetime(2026, 12, 29, 18, 0)
ROWS = [{"ticker": "WAAREEENER.NS", "name": "Waaree Energies Limited", "zone_near": True},
        {"ticker": "COALINDIA.NS", "name": "Coal India Limited", "zone_near": False, "wk_zone_near": True},
        {"ticker": "FAR.NS", "name": "Far Away Limited", "zone_near": False}]


def feed(*items: tuple[str, str, str, str]) -> bytes:
    body = "".join(f"<item><title>{title}</title><link>{link}</link><description>{text}</description><pubDate>{when}</pubDate></item>"
                   for title, link, text, when in items)
    return f"<rss><channel>{body}</channel></rss>".encode()


PRESS_FEED = feed(
    ("Waaree Energies bags order", "http://www.bing.com/news/apiclick.aspx?url=https%3a%2f%2fnews.example%2fa&amp;c=1",
     "Waaree Energies won a Rs. 500 crore order. Delivery starts in March.", "Mon, 28 Dec 2026 19:57:00 GMT"),
    ("Waaree Energies Share Price", "https://quotes.example/w", "Check Waaree Energies share price today.", "Mon, 28 Dec 2026 10:00:00 GMT"),
    ("Another company wins", "https://news.example/b", "Nothing about it.", "Mon, 28 Dec 2026 10:00:00 GMT"),
    ("Waaree Energies falls", "javascript:alert(1)", "Bad link.", "Mon, 28 Dec 2026 10:00:00 GMT"),
    ("Waaree Energies falls", "https://news.example/c", "No date.", "soon"))
FILINGS = feed(
    ("Waaree Energies Limited", "https://nsearchives.nseindia.in/corporate/x.pdf",
     "Waaree Energies Limited has informed the Exchange about Sale of a stake |SUBJECT: General Updates", "29-Dec-2026 17:25:13"),
    ("Waaree Energies Limited", "https://nsearchives.nseindia.inbroken.pdf", "Board Meeting Intimation |Meeting Date: 21-Jan-2027", "29-Dec-2026 17:00:00"),
    ("Unlisted Limited", "https://nsearchives.nseindia.in/corporate/y.pdf", "Something", "29-Dec-2026 17:00:00"))


def fake_fetch(url: str, params: dict[str, str]) -> bytes:
    if "nseindia" in url:
        return FILINGS if "announcements" in url else feed()
    return PRESS_FEED if "waaree" in params["q"] else feed()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    made = replace(Settings(), scan_path=tmp_path / "scan.json", zone_news_path=tmp_path / "news.json", web_dir=PROJECT_ROOT / "web")
    ScanStore(made.scan_path).save({"rows": ROWS})
    return made


def test_name_keys_are_the_shortest_telling_start_of_the_name() -> None:
    names = ["Waaree Energies Limited", "Coal India Limited", "Sun Pharma Advanced Research Company Limited", "The Andhra Sugars Limited",
             "Raymond Lifestyle Limited", "Raymond Limited", "Esab India Limited", "Travel Food Services Limited", "Tata Steel Limited", "Urban Company Limited"]
    keys = name_keys([{"ticker": name, "name": name} for name in names] + [{"ticker": "BARE.NS", "name": None}])
    assert [keys[name] for name in names] == ["waaree energies", "coal india", "sun pharma", "andhra sugars", "raymond lifestyle",
                                              "raymond", "esab", "travel food services", "tata steel", "urban company"]
    assert keys["BARE.NS"] == "bare"


def test_names_company_leaves_out_sister_companies() -> None:
    assert names_company("alembic", "Lupin and Alembic win approval") and not names_company("alembic", "Alembic Pharmaceuticals wins")
    assert not names_company("coal india", "US coal power falls")


def test_bullets_split_sentences_but_not_abbreviations() -> None:
    assert bullets("Won a Rs. 500 crore order from ABC Ltd. Shares rose. Up 5.2% today") == [
        "Won a Rs. 500 crore order from ABC Ltd. Shares rose.", "Up 5.2% today"]
    assert bullets("") == []


@pytest.mark.parametrize(("text", "tone"), [("Bags large order", "Positive"), ("Shares plunge on weak demand; profit falls", "Negative"),
                                            ("Board meeting on Monday", "Neutral"), ("Loss of share certificates", "Neutral")])
def test_tone_of(text: str, tone: str) -> None:
    assert tone_of(text) == tone


@pytest.mark.parametrize(("text", "topic"), [("Closure of Trading Window before Q3 results", "Routine filing"), ("Q3 results: net profit up", "Results"),
                                             ("Interim dividend declared", "Dividend, bonus, split"), ("Wins order worth Rs 5 crore", "Orders and deals"),
                                             ("GST demand notice", "Legal and penalty"), ("Volume rose; the Exchange, in order to inform investors, asked", "Other"), ("A new factory", "Other")])
def test_topic_of(text: str, topic: str) -> None:
    assert topic_of(text) == topic


def test_press_items_keep_stories_about_the_company_with_a_web_link_and_a_date() -> None:
    items = press_items("WAAREEENER.NS", "waaree energies", PRESS_FEED)
    assert [item["title"] for item in items] == ["Waaree Energies bags order"]
    assert items[0]["link"] == "https://news.example/a" and items[0]["published_at"] == "2026-12-29T01:27"      # Indian time
    assert len(items[0]["points"]) == 2 and items[0]["tone"] == "Positive" and items[0]["topic"] == "Orders and deals"


def test_filing_items_read_the_nse_wording() -> None:
    stake, meeting = filing_items({"WAAREEENER.NS": "waaree energies"}, FILINGS)
    assert stake["title"] == "Sale of a stake" and stake["points"] == ["Subject: General Updates"] and stake["source"] == NSE
    assert meeting["title"] == "Board Meeting Intimation" and meeting["points"] == ["Meeting Date: 21-Jan-2027"] and meeting["link"] == ""


def test_filings_of_a_sister_company_and_broken_links() -> None:
    link = "https://nsearchives.nseindia.in/a.pdf"
    items = filing_items({"ALEMBICLTD.NS": "alembic"}, feed(
        ("Alembic Pharmaceuticals Limited", link, "USFDA approval", "29-Dec-2026 17:00:00"),
        ("The Alembic Company Limited", "http://[bad", "Updates", "29-Dec-2026 17:00:00")))
    assert [(item["title"], item["link"]) for item in items] == [("Updates", "")]


def test_a_shared_name_needs_a_word_about_india() -> None:
    assert zone_news.needs_india("Nestle India Limited", "nestle") and zone_news.needs_india("Blue Star Limited", "blue star")
    assert zone_news.needs_india("FDC Limited", "fdc")
    assert not zone_news.needs_india("Infosys Limited", "infosys")
    assert not zone_news.needs_india("Waaree Energies Limited", "waaree energies")
    stories = feed(("Blue Star Donuts opens", "https://a.example/1", "A shop in Portland.", "Mon, 28 Dec 2026 10:00:00 GMT"),
                   ("Blue Star profit rises", "https://a.example/2", "Net profit of Rs 90 crore.", "Mon, 28 Dec 2026 10:00:00 GMT"))
    assert [item["title"] for item in press_items("BLUESTARCO.NS", "blue star", stories, True)] == ["Blue Star profit rises"]


def test_the_initials_of_a_company_name_it_in_indian_stories() -> None:
    assert zone_news.short_name("Tata Consultancy Services Limited", "TCS.NS") == "TCS"
    assert zone_news.short_name("Mahindra & Mahindra Limited", "M&M.NS") == "M&M"
    assert zone_news.short_name("AGI Greenpac Limited", "AGI.NS") == ""
    stories = feed(("TCS wins deal", "https://a.example/1", "Shares rose on the NSE.", "Mon, 28 Dec 2026 10:00:00 GMT"),
                   ("Tata Consultancy Services (TCS)", "https://a.example/3", "On the NSE.", "Mon, 28 Dec 2026 10:00:00 GMT"),
                   ("TCS bus routes", "https://a.example/2", "In Ohio.", "Mon, 28 Dec 2026 10:00:00 GMT"))
    assert [item["title"] for item in press_items("TCS.NS", "tata consultancy", stories, False, "TCS")] == ["TCS wins deal"]


def test_the_query_writes_and_as_the_press_does() -> None:
    assert zone_news.press_query("mahindra and mahindra")["q"] == '"mahindra & mahindra"'


def test_merge_keeps_two_filings_with_one_title() -> None:
    filings = [{"ticker": "A.NS", "title": "Updates", "kind": NSE, "link": f"https://x/{n}.pdf", "published_at": "2026-12-29T10:00"} for n in (1, 2)]
    assert len(merge(filings, filings, ["A.NS"], NOW)) == 2


def test_a_stock_that_left_the_zone_keeps_its_stories() -> None:
    old = [{"ticker": "FAR.NS", "title": "Kept", "link": "", "published_at": "2026-12-20T10:00"}]
    assert "Kept" in [item["title"] for item in collect({"rows": ROWS}, old, fake_fetch, NOW)["items"]]


def test_get_feed_limits_the_size(monkeypatch: pytest.MonkeyPatch) -> None:
    class Reply:
        def __enter__(self) -> "Reply":
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, size: int) -> list[bytes]:
            return [b"abc", b"def"]
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: Reply())
    assert zone_news.get_feed("https://x", {}) == b"abcdef"
    monkeypatch.setattr(zone_news, "MAX_FEED_BYTES", 4)
    with pytest.raises(ValueError):
        zone_news.get_feed("https://x", {})


def test_merge_drops_repeats_old_stories_and_other_stocks() -> None:
    def item(title: str, days: int = 0, ticker: str = "A.NS", link: str = "") -> dict:
        return {"ticker": ticker, "title": title, "link": link, "published_at": (NOW - timedelta(days=days)).isoformat(timespec="minutes")}
    kept = merge([item("One"), item("Old", KEEP_DAYS + 1), item("Two", 1, link="https://x/1")],
                 [item("one!"), item("Two again", 2, link="https://x/1"), item("Gone", ticker="B.NS")], ["A.NS"], NOW)
    assert [entry["title"] for entry in kept] == ["one!", "Two"]


def test_collect_asks_only_for_stocks_near_a_zone_and_counts_failures() -> None:
    asked = []

    def fetch(url: str, params: dict[str, str]) -> bytes:
        asked.append(params.get("q"))
        if params.get("q") == '"coal india"':
            raise requests.ConnectionError("down")
        return fake_fetch(url, params)
    news = collect({"rows": ROWS}, [], fetch, NOW)
    assert sorted(filter(None, asked)) == ['"coal india"', '"waaree energies"']
    assert (news["stocks"], news["feeds"], news["failed"], len(news["items"])) == (2, 4, 1, 3)


def test_a_feed_with_a_doctype_is_refused() -> None:
    news = collect({"rows": ROWS}, [], lambda url, params: b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', NOW)
    assert news["failed"] == news["feeds"] and news["items"] == []


def test_refresh_saves_and_a_total_failure_keeps_the_saved_news(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(zone_news, "now_ist", lambda: NOW)
    assert read_news(settings.zone_news_path)["items"] == []
    refresh(settings, fake_fetch)
    before = settings.zone_news_path.read_bytes()
    assert len(json.loads(before)["items"]) == 3

    def down(url: str, params: dict[str, str]) -> bytes:
        raise requests.ConnectionError("down")
    with pytest.raises(NewsError):
        refresh(settings, down)
    assert settings.zone_news_path.read_bytes() == before
    assert len(refresh_if_old(settings, down)["items"]) == 3                      # fetched a moment ago: not asked again
    monkeypatch.setattr(zone_news, "now_ist", lambda: NOW + timedelta(hours=1))
    with pytest.raises(NewsError):
        refresh_if_old(settings, down)
    with pytest.raises(NewsError, match="a moment ago"):                          # a failure is not repeated at once
        refresh_if_old(settings, fake_fetch)
    settings.zone_news_path.write_text("[]", encoding="utf-8")
    assert len(refresh(settings, fake_fetch)["items"]) == 3                       # an unreadable file is written again


def test_refresh_needs_a_scan(settings: Settings) -> None:
    settings.scan_path.unlink()
    with pytest.raises(NewsError, match="no saved scan"):
        refresh(settings, fake_fetch)


def test_api_and_bridge_serve_the_news(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    client = create_app(settings, fetch=lambda symbols: {}, fetch_fundamentals=lambda symbol: None).test_client()
    assert client.get("/api/zone-news").get_json()["data"]["items"] == []
    assert client.post("/api/zone-news").status_code == 403                       # only the page may ask for a fetch
    monkeypatch.setattr("stock_entry.app.refresh_if_old", lambda settings: refresh(settings, fake_fetch))
    header = {"X-Requested-With": "stock-entry"}
    assert client.post("/api/zone-news", headers=header).status_code == 200
    built = services.build_services(settings, fetch=lambda symbols: {}, fetch_fundamentals=lambda symbol: None)
    assert handle_request(built, {"id": "1", "op": "zone_news"})["success"] is True

    def fail(settings: Settings) -> dict:
        raise NewsError("No news feed could be reached.")
    monkeypatch.setattr("stock_entry.app.refresh_if_old", fail)
    monkeypatch.setattr("stock_entry.bridge.refresh_if_old", fail)
    assert client.post("/api/zone-news", headers=header).status_code == 502
    assert handle_request(built, {"id": "2", "op": "refresh_zone_news"})["error"] == "No news feed could be reached."
    settings.zone_news_path.write_text("{", encoding="utf-8")
    assert client.get("/api/zone-news").status_code == 500
    assert handle_request(built, {"id": "3", "op": "zone_news"})["success"] is False


def test_a_news_failure_never_fails_the_scan(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(settings: Settings) -> None:
        raise RuntimeError("news")
    monkeypatch.setattr(services.gap_up, "run", lambda settings: 0)
    monkeypatch.setattr(services.zone_flags, "run", lambda settings: 0)
    monkeypatch.setattr(services.zone_news, "refresh", fail)
    monkeypatch.setattr(services.sweep_job, "safe_run", lambda settings: None)

    class Bars:
        def save(self) -> None:
            pass
    services.after_scan_steps(Bars(), settings)()
