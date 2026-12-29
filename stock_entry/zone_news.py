"""Latest news of the stocks near a PV / SPV zone (daily or weekly), sorted by tone and by topic.

Two public RSS sources: the NSE's own feeds (company announcements and board meetings of the day) and Bing
News (press stories of the last days). A story is kept only when it names the company; share-price and
quote pages are dropped. Only what the feeds give is stored: title, short description, source and link.
The full article stays on the publisher's page.

tone (Positive / Negative / Neutral) and topic come from the words of the title and description
(TONE_WORDS, TOPICS): a first sorting aid, not a reading of the article, and not investment advice.

The NSE feeds hold one day only, so stories already saved are kept for KEEP_DAYS and new ones are added.
Run `python -m stock_entry.zone_news`; the scan runs it too.
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import requests

from stock_entry.clock import IST, now_ist
from stock_entry.config import Settings
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
NSE_FEEDS = ("https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml",
             "https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml")
BING_URL = "https://www.bing.com/news/search"
NSE, PRESS = "NSE filing", "Press"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; RSS reader)"}
TIMEOUT_SECONDS = (5, 10)       # to connect, and between two parts of the answer
MAX_FEED_SECONDS = 15           # for the whole answer of one feed
MAX_FEED_BYTES = 10_000_000
WORKERS = 4                     # parallel requests: a few, to stay polite
KEEP_DAYS = 30
MAX_PER_STOCK = 25
MAX_FETCH_SECONDS = 45          # feeds not started by then are skipped: the page waits for the answer
REFRESH_AFTER = timedelta(minutes=10)   # a page asking again sooner gets the saved news
TITLE_CHARS = 160
NEAR_KEYS = ("zone_near", "wk_zone_near")
POSITIVE, NEGATIVE, NEUTRAL = "Positive", "Negative", "Neutral"
OTHER = "Other"

Fetch = Callable[[str, dict[str, str]], bytes]
Item = dict[str, Any]

# Not news: quote, chart and list pages that the search also returns.
QUOTE_PAGE = re.compile(r"share price(?: today| live| nse| bse|\s*\(|$)|stock price(?: today|,|$)|stock/share price|^list of |market cap\b.*\b(?:nse|bse):|"
                        r"investor analysis|stocks? in india$|^best .*stocks?$|\bannouncements$|^stock research report|profit and loss$|balance sheet$|^cotations|\((?:asx|nyse|nasdaq|lse|tsx)\s*:|price chart|stock quote", re.I)
QUOTE_TEXT = re.compile(r"^(?:check|track|get|view|what's) .*(?:share price|stock price)", re.I)
# "loss of share certificate" is paperwork, not a loss
PAPERWORK = re.compile(r"loss of (?:share )?certificates?", re.I)
TONE_WORDS = {
    POSITIVE: re.compile(r"\b(?:bags?|bagged|wins?|won|secures?|secured|surges?|surged|soars?|soared|jumps?|jumped|rall(?:y|ies|ied)|gains?|gained|rises?|rose|"
                         r"climbs?|upgraded?|outperform|rated buy|buy rating|strong buy|record high|52-week high|all-time high|beats?|bonus|dividend|"
                         r"buy-?back|approval|approved|expansion|expands?|acquires?|joint venture|partnership|strong (?:growth|results|demand|momentum)|"
                         r"(?:profit|revenue|sales|pat) (?:up|rises?|grows?|jumps?)|bullish|turnaround)\b", re.I),
    NEGATIVE: re.compile(r"\b(?:falls?|fell|drops?|dropped|plunges?|plunged|slumps?|slumped|slides?|tumbles?|tumbled|declin(?:es?|ed|ing)|downgraded?|"
                         r"rated (?:strong )?sell|sell rating|strong sell|underperform|loss(?:es)?|penalt(?:y|ies)|fined|fraud|probe|raids?|defaults?|"
                         r"insolvency|resign(?:s|ed|ation)|miss(?:es|ed)|weak(?:ness|er|ens)?|bearish|52-week low|lawsuit|litigation|demand notice|"
                         r"show cause|tax demand|recall|shutdown|strike|setback|concerns?|(?:profit|revenue|sales|pat) (?:down|falls?|drops?))\b", re.I),
}
# The first topic whose words are found is the one; routine filings come before the words they also use.
TOPICS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Routine filing", re.compile(r"trading window|loss of (?:share )?certificates?|duplicate share|newspaper|(?:analyst|investor)s?.{0,25}(?:meet|call)|"
                                  r"regulation 74|certificate under|esop|esos|grant of options|shareholding pattern|postal ballot|scrutini[sz]er", re.I)),
    ("Legal and penalty", re.compile(r"penalt|\bfined\b|fraud|probe|\braids?\b|lawsuit|litigation|court|tribunal|nclt|show cause|tax demand|demand notice|\bgst\b|insolvency", re.I)),
    ("Dividend, bonus, split", re.compile(r"dividend|bonus|stock split|sub-?division|buy-?back|rights issue|record date", re.I)),
    ("Results", re.compile(r"results?\b|earnings|quarter|\bq[1-4]\b|net profit|revenue|ebitda|\bpat\b", re.I)),
    ("Orders and deals", re.compile(r"(?<!in )\border(?:s| book| win| worth)?\b|contract|acqui|merger|amalgamation|joint venture|partnership|tie[- ]?up|agreement|stake|\bmou\b|sale of", re.I)),
    ("Ratings and targets", re.compile(r"\brated\b|rating|upgrade|downgrade|target price|price target|brokerage|\b(?:out|under)perform\b", re.I)),
    ("Management and board", re.compile(r"appoint|resign|director|\bceo\b|\bcfo\b|board meeting|key managerial|auditor", re.I)),
    ("Price move", re.compile(r"shares?|stocks?|surge|rall(?:y|ies)|52-week|technical|momentum|open interest", re.I)),
)
# Everyday words: a name start made only of these (or of words several companies use) says too little
PLAIN_WORDS = {"one", "point", "travel", "food", "foods", "the", "of", "and", "new", "first", "best", "global", "indian", "india", "national",
               "general", "united", "standard", "excel", "home", "city", "star", "sun", "blue", "heritage", "power", "action", "coal", "steel", "industries", "brands", "systems", "alembic"}
# "Alembic Pharmaceuticals" is not "Alembic", "Balmer Lawrie Investment" not "Balmer Lawrie"
SISTER_WORDS = ("investment", "investments", "finance", "financial", "capital", "holdings", "pharma", "pharmaceuticals")
# What a story about a company listed in India mentions; asked for when the name alone is not enough
INDIAN = re.compile(r"\bindian?\b|\bnse\b|\bbse\b|sensex|nifty|\brs\b|₹|crore|lakh|mumbai|delhi|bengaluru|chennai", re.I)
SHORT_NAME_CHARS = 4
NAME_ENDINGS = {"limited", "ltd", "company", "co", "india", "the", "and"}
ABBREVIATIONS = re.compile(r"\b(?:Ltd|Rs|Mr|Mrs|Ms|Dr|No|Co|Inc|vs|Pvt|Corp|St)\.$")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9₹\"'“‘])")


def get_feed(url: str, params: dict[str, str]) -> bytes:
    stop = time.monotonic() + MAX_FEED_SECONDS
    body = bytearray()
    with requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT_SECONDS, stream=True) as reply:
        reply.raise_for_status()
        for part in reply.iter_content(65536):
            body += part
            if len(body) > MAX_FEED_BYTES or time.monotonic() > stop:
                raise ValueError("the feed is too large or too slow")
    return bytes(body)


def plain(text: str | None) -> str:
    """Text without HTML tags, entities and runs of spaces."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(text or ""))).strip()


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", text.lower().replace("&", " and ")).split()


def name_keys(rows: Iterable[dict[str, Any]]) -> dict[str, str]:
    """Per ticker, the words a story must contain to be about it: the shortest start of the company's name
    (two words or more) that no other scanned company shares and that holds a word of its own, not an everyday
    one; else its whole name."""
    names: dict[str, list[str]] = {}
    for row in rows:
        words = _words(row.get("name") or "")
        short = words
        while len(short) > 1 and short[-1] in NAME_ENDINGS:
            short = short[:-1]
        while len(words) > 1 and words[-1] in ("limited", "ltd"):
            words = words[:-1]
        if len(short) == 1 and words[1:2] == ["company"]:
            short = words[:2]                                   # "Urban Company", not "urban"
        words = words if PLAIN_WORDS.issuperset(short) else short      # "Coal India", not "coal"
        if len(words) > 2 and words[0] == "the":
            words = words[1:]
        names[row["ticker"]] = words or _words(row["ticker"].rsplit(".", 1)[0])
    starts: dict[tuple[str, ...], int] = {}
    for words in names.values():
        for size in range(1, len(words) + 1):
            starts[tuple(words[:size])] = starts.get(tuple(words[:size]), 0) + 1
    used: dict[str, int] = {}                                # in how many company names a word stands
    for words in names.values():
        for word in set(words):
            used[word] = used.get(word, 0) + 1

    def telling(words: list[str]) -> bool:
        return starts[tuple(words)] == 1 and any(used[word] == 1 and word not in PLAIN_WORDS for word in words)

    def key(words: list[str]) -> str:
        size = next((size for size in range(2, len(words)) if telling(words[:size])), len(words))
        while size < len(words) and words[size] in SISTER_WORDS:
            size += 1
        return " ".join(words[:size])

    return {ticker: key(words) for ticker, words in names.items()}


def names_company(key: str, text: str) -> bool:
    """True when the text names the company itself, not only a sister company (SISTER_WORDS)."""
    return re.search(rf"\b{re.escape(key)}\b(?! (?:{'|'.join(SISTER_WORDS)})\b)", " ".join(_words(text))) is not None


def needs_india(name: str, key: str) -> bool:
    """True when companies elsewhere share the name: the Indian arm of a group ("Nestle India"), a name
    of everyday words ("Blue Star") or a very short one ("FDC"). Their stories must also mention India (INDIAN)."""
    return "india" in _words(name) or len(key) <= SHORT_NAME_CHARS or PLAIN_WORDS.issuperset(key.split())


def short_name(name: str, ticker: str) -> str:
    """The symbol when it is the initials of the company's name ("TCS", Tata Consultancy Services), as the press
    then writes it; else ""."""
    symbol = ticker.rsplit(".", 1)[0]
    initials = "".join(word[0] for word in _words(name) if word not in ("limited", "ltd", "and", "of", "the"))
    return symbol if len(symbol) >= 3 and re.sub(r"[^a-z0-9]", "", symbol.lower()) == initials else ""


def bullets(text: str) -> list[str]:
    """The description as one point per sentence."""
    points: list[str] = []
    for part in SENTENCE_END.split(text):
        if points and ABBREVIATIONS.search(points[-1]):
            points = [*points[:-1], f"{points[-1]} {part}"]
        elif part.strip():
            points = [*points, part.strip()]
    return points


def tone_of(text: str) -> str:
    clean = PAPERWORK.sub(" ", text)
    good, bad = (len(TONE_WORDS[tone].findall(clean)) for tone in (POSITIVE, NEGATIVE))
    return POSITIVE if good > bad else NEGATIVE if bad > good else NEUTRAL


def topic_of(text: str) -> str:
    return next((topic for topic, words in TOPICS if words.search(text)), OTHER)


def _web_link(link: str) -> str | None:
    """The link when it is a web address (never javascript: or a file); Bing's redirect gives its target."""
    try:
        parts = urlparse(link.strip())
        if parts.hostname and parts.hostname.endswith("bing.com"):
            link = parse_qs(parts.query).get("url", [""])[0]
            parts = urlparse(link)
        return link.strip() if parts.scheme in ("http", "https") and parts.hostname else None
    except ValueError:          # e.g. "http://[bad": one broken address must not lose the feed
        return None


def _when(text: str) -> datetime | None:
    """A feed's time in Indian time: "29-Dec-2026 20:25:13" (NSE) or "Tue, 29 Dec 2026 02:31:00 GMT"."""
    try:
        return datetime.strptime(text.strip(), "%d-%b-%Y %H:%M:%S")
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(text.strip()).astimezone(IST).replace(tzinfo=None)
    except (ValueError, TypeError):
        return None


def _entries(feed: bytes) -> list[dict[str, str]]:
    if b"<!DOCTYPE" in feed[:2000].upper():
        raise ValueError("not an RSS feed")
    return [{child.tag.split("}")[-1].lower(): child.text or "" for child in entry} for entry in ElementTree.fromstring(feed).iter("item")]


def _first(sort: Callable[[str], str], unknown: str, title: str, text: str) -> str:
    """What the title says; the description only when the title says nothing."""
    found = sort(title)
    return found if found != unknown else sort(text)


def _item(ticker: str, title: str, points: list[str], source: str, kind: str, link: str, when: datetime) -> Item:
    text = " ".join(points)
    return {"ticker": ticker, "title": title, "points": points, "source": source, "kind": kind, "link": link,
            "published_at": when.isoformat(timespec="minutes"), "tone": _first(tone_of, NEUTRAL, title, text),
            "topic": _first(topic_of, OTHER, title, text)}


def _only_name(title: str, key: str, short: str) -> bool:
    """True for a title that is just the company's name: "Bharat Electronics Limited"."""
    words, name = _words(title), key.split()
    return words == name or (words[:len(name)] == name and len(words) <= len(name) + 3
                             and words[-1] in {"limited", "ltd", short.lower()})


def press_items(ticker: str, key: str, feed: bytes, indian_only: bool = False, short: str = "") -> list[Item]:
    """`short`: see short_name; it counts in capitals only, and only in a story that mentions India."""
    items = []
    for entry in _entries(feed):
        title, text = plain(entry.get("title")), plain(entry.get("description"))
        link, when = _web_link(entry.get("link", "")), _when(entry.get("pubdate", ""))
        if not title or link is None or when is None or QUOTE_PAGE.search(title) or QUOTE_TEXT.search(text):
            continue
        if _only_name(title, key, short):                   # a quote page
            continue
        host = urlparse(link).hostname or ""
        indian = bool(INDIAN.search(f"{title} {text}")) or host.endswith(".in")
        by_short = bool(short) and indian and re.search(rf"\b{re.escape(short)}\b", f"{title} {text}") is not None
        if by_short or ((indian or not indian_only) and (names_company(key, title) or names_company(key, text))):
            items.append(_item(ticker, title, bullets(text), plain(entry.get("source")) or host or PRESS, PRESS, link, when))
    return items


def filing_items(keys: dict[str, str], feed: bytes) -> list[Item]:
    """The filings of the companies of `keys` ({ticker: name key}). A description reads
    "X Limited has informed the Exchange about Y |SUBJECT: Z" or "Y |Meeting Date: D"."""
    items = []
    for entry in _entries(feed):
        company = " ".join(_words(plain(entry.get("title")))).removeprefix("the ")     # as in name_keys
        ticker = next((ticker for ticker, key in keys.items() if f"{company} ".startswith(f"{key} ") and names_company(key, company)), None)
        link, when = _web_link(entry.get("link", "")) or "", _when(entry.get("pubdate", ""))
        if not (urlparse(link).hostname or "").endswith((".nseindia.com", ".nseindia.in")):
            link = ""                                           # the feed has a broken address now and then
        parts = [part.strip() for part in plain(entry.get("description")).split("|") if part.strip()]
        if ticker is None or when is None or not parts:
            continue
        told = re.sub(r"^.*?has informed the Exchange (?:about|regarding|that|of)?\s*", "", parts[0], flags=re.I).strip(" .'\"") or parts[0]
        told = told[0].upper() + told[1:]
        title = told if len(told) <= TITLE_CHARS else f"{told[:TITLE_CHARS].rsplit(' ', 1)[0]}…"
        facts = [re.sub(r"^SUBJECT:\s*", "Subject: ", part) for part in parts[1:]]
        items.append(_item(ticker, title, [*([] if told == title else bullets(told)), *facts], NSE, NSE, link, when))
    return items


def merge(saved: Iterable[Item], fresh: Iterable[Item], tickers: Iterable[str], now: datetime) -> list[Item]:
    """Saved and new stories of `tickers`, newest first: none older than KEEP_DAYS, at most MAX_PER_STOCK a
    stock, a story once. Two filings with a document each are two stories even under one title."""
    wanted, oldest = set(tickers), (now - timedelta(days=KEEP_DAYS)).isoformat(timespec="minutes")
    seen: set[tuple[str, ...]] = set()
    count: dict[str, int] = {}
    kept = []
    for item in sorted([*fresh, *saved], key=lambda item: item["published_at"], reverse=True):
        ticker, title = item["ticker"], " ".join(_words(item["title"]))
        by_link = {(ticker, item["link"])} if item["link"] else set()
        by_title = {(ticker, title, item["published_at"][:10])}
        marks = by_link if by_link and item.get("kind") == NSE else by_link | by_title
        if ticker not in wanted or item["published_at"] < oldest or marks & seen or count.get(ticker, 0) >= MAX_PER_STOCK:
            continue
        seen |= marks
        count[ticker] = count.get(ticker, 0) + 1
        kept.append(item)
    return kept


def near_rows(scan: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in scan["rows"] if any(row.get(key) is True for key in NEAR_KEYS)]


def press_query(key: str, more: str = "") -> dict[str, str]:
    """`more`: words after the name, not part of the exact phrase."""
    phrase = key.replace(" and ", " & ")        # "Mahindra & Mahindra", as the press writes it
    return {"q": f'"{phrase}" {more}'.strip(), "format": "rss", "setmkt": "en-IN", "qft": 'sortbydate="1"'}


def read_feed(fetch: Fetch, url: str, params: dict[str, str], read: Callable[[bytes], list[Item]]) -> list[Item] | None:
    """The stories `read` finds in a feed; None when the feed fails."""
    try:
        return read(fetch(url, params))
    except (requests.RequestException, ElementTree.ParseError, ValueError) as exc:
        logger.warning("News feed %s %s failed: %s", url, params.get("q", ""), exc)
        return None


def collect(scan: dict[str, Any], saved: Iterable[Item], fetch: Fetch = get_feed, now: datetime | None = None) -> dict[str, Any]:
    """The news file: {fetched_at, stocks, failed, items}. A feed that fails is counted, never fatal."""
    now = now or now_ist()
    near = near_rows(scan)
    every_key = name_keys(scan["rows"])
    keys = {row["ticker"]: every_key[row["ticker"]] for row in near}
    short = {row["ticker"]: short_name(row.get("name") or "", row["ticker"]) for row in near}
    shared = {row["ticker"] for row in near if needs_india(row.get("name") or "", every_key[row["ticker"]])}

    deadline = time.monotonic() + MAX_FETCH_SECONDS

    def load(job: tuple[str, dict[str, str], Callable[[bytes], list[Item]]]) -> list[Item] | None:
        url, params, read = job
        return None if time.monotonic() > deadline else read_feed(fetch, url, params, read)

    def press_job(ticker: str, key: str) -> tuple[str, dict[str, str], Callable[[bytes], list[Item]]]:
        return BING_URL, press_query(key), lambda feed: press_items(ticker, key, feed, ticker in shared, short[ticker])

    jobs = [*((url, {}, lambda feed: filing_items(keys, feed)) for url in NSE_FEEDS), *(press_job(*pair) for pair in keys.items())]
    with ThreadPoolExecutor(WORKERS) as pool:
        found = list(pool.map(load, jobs))
    fresh = [item for items in found if items for item in items]
    return {"fetched_at": now.isoformat(timespec="seconds"), "stocks": len(near), "failed": sum(items is None for items in found),
            "feeds": len(jobs), "items": merge(saved, fresh, every_key, now)}   # a stock may come back near a zone: its stories stay


def read_news(path: Path) -> dict[str, Any]:
    """The saved news; an empty file's shape when none was fetched yet. Raises ValueError on an unreadable file."""
    if not path.is_file():
        return {"fetched_at": None, "stocks": 0, "failed": 0, "feeds": 0, "items": []}
    news = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(news, dict) or not isinstance(news.get("items"), list):
        raise ValueError(f"{path.name} is not a news file")
    return news


_running = threading.Lock()
_tried: dict[Path, datetime] = {}   # when each news file was last asked for, also when that failed


class NewsError(Exception):
    """The news could not be fetched; the message is safe to show on the page."""


def refresh_if_old(settings: Settings, fetch: Fetch = get_feed) -> dict[str, Any]:
    """For the page's button: the saved news when it was fetched a moment ago, else refresh()."""
    try:
        saved = read_news(settings.zone_news_path)
        if saved["fetched_at"] and now_ist() - datetime.fromisoformat(saved["fetched_at"]) < REFRESH_AFTER:
            return saved
    except (OSError, ValueError) as exc:
        logger.error("Saved news could not be read: %s", exc)
    tried = _tried.get(settings.zone_news_path)
    if tried is not None and now_ist() - tried < REFRESH_AFTER:
        raise NewsError("The news sources did not answer a moment ago. Try again in a few minutes.")
    return refresh(settings, fetch)


def refresh(settings: Settings, fetch: Fetch = get_feed) -> dict[str, Any]:
    """Fetch, save and return the news of the stocks near a zone in the saved scan."""
    if not _running.acquire(blocking=False):
        raise NewsError("The news is already being fetched. Try again in a minute.")
    try:
        scan = ScanStore(settings.scan_path).load()
        if scan is None:
            raise NewsError("There is no saved scan yet. Run a scan first.")
        try:
            saved = read_news(settings.zone_news_path)["items"]
        except (OSError, ValueError) as exc:
            logger.error("Saved news could not be read, starting again: %s", exc)
            saved = []
        _tried[settings.zone_news_path] = now_ist()
        news = collect(scan, saved, fetch)
        if news["feeds"] and news["failed"] == news["feeds"]:   # keep the saved file and its date
            raise NewsError("No news feed could be reached. Check the internet connection and try again.")
        settings.zone_news_path.parent.mkdir(parents=True, exist_ok=True)
        temp = settings.zone_news_path.with_suffix(".tmp")
        temp.write_text(json.dumps(news, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, settings.zone_news_path)
        logger.info("Zone news: %d stories of %d stocks, %d of %d feeds failed", len(news["items"]), news["stocks"], news["failed"], news["feeds"])
        return news
    finally:
        _running.release()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        refresh(Settings())
    except NewsError as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
