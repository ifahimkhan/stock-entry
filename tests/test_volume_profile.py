"""Volume profile of the hourly Nifty future: the rows, the POC, ranges and splits, the cache, both front doors."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry.app import create_app
from stock_entry.bridge import handle_request
from stock_entry.config import Settings
from stock_entry.services import build_services
from stock_entry.tradingview import TradingViewFeed
from stock_entry.volume_profile import (
    N_BARS, RANGES, SYMBOL, VolumeProfileError, VolumeProfileService, build_profile, point_of_control, volume_rows,
)
from tests.test_api import fake_fetch, fake_fundamentals
from tests.test_tradingview import FakeClient, raw_frame

pytestmark = pytest.mark.unit


def bars(*rows: tuple[str, float, float, float]) -> pd.DataFrame:
    """(time, low, high, volume) -> bars that close in the middle."""
    return pd.DataFrame([{"Date": pd.Timestamp(when), "Open": low, "High": high, "Low": low, "Close": (low + high) / 2,
                          "Volume": volume} for when, low, high, volume in rows])


def sessions(count: int, low: float = 100.0, volume: float = 10.0) -> pd.DataFrame:
    days = pd.bdate_range("2026-01-01", periods=count)
    return bars(*[(f"{day.date()} {hour}:15", low, low + 20, volume) for day in days for hour in ("09", "10")])


def test_volume_is_spread_over_the_range_of_the_bar_and_none_is_lost() -> None:
    rows = volume_rows(bars(("2026-01-01 09:15", 90, 130, 400), ("2026-01-01 10:15", 100, 110, 50)), 20)
    assert [(row["low"], row["high"], row["volume"]) for row in rows] == [(80, 100, 100), (100, 120, 250), (120, 140, 100)]
    assert sum(row["volume"] for row in rows) == 450
    assert point_of_control(rows) == 110


def test_a_bar_of_one_price_goes_into_the_row_of_that_price() -> None:
    rows = volume_rows(bars(("2026-01-01 09:15", 120, 120, 70), ("2026-01-01 10:15", 100, 120, 10)), 20)
    assert [row["volume"] for row in rows] == [10, 70]


def test_a_missing_volume_counts_as_none() -> None:
    rows = volume_rows(bars(("2026-01-01 09:15", 100, 120, float("nan")), ("2026-01-01 10:15", 100, 120, 10)), 20)
    assert sum(row["volume"] for row in rows) == 10


def test_no_bars_no_volume_and_a_bad_row_size() -> None:
    assert volume_rows(sessions(1).iloc[:0]) == []
    assert point_of_control([]) is None
    assert point_of_control([{"low": 0, "high": 20, "volume": 0}]) is None
    with pytest.raises(ValueError):
        volume_rows(sessions(1), 0)


def test_the_profile_covers_exactly_the_sessions_shown() -> None:
    old, new = sessions(30, low=100, volume=1000), sessions(30, low=500, volume=1)
    new = new.assign(Date=new["Date"] + pd.Timedelta(days=90))
    result = build_profile(pd.concat([old, new]), "1M")
    assert len({bar["Date"][:10] for bar in result["bars"]}) == RANGES["1M"]
    assert [profile["poc"] for profile in result["profiles"]] == [510]   # the heavy old sessions are not in it
    assert result["profiles"][0]["from"] == result["bars"][0]["Date"][:10]
    assert result["bars"][0]["pct_change"] == 0   # measured against the bar before the range


def test_a_split_gives_one_profile_before_the_date_and_one_from_it_on() -> None:
    first, second = sessions(5, low=100), sessions(5, low=500)
    second = second.assign(Date=second["Date"] + pd.Timedelta(days=30))
    day = second["Date"].iloc[0].strftime("%Y-%m-%d")
    before, after = build_profile(pd.concat([first, second]), "1M", day)["profiles"]
    assert (before["part"], before["poc"], after["part"], after["poc"]) == ("before", 110, "after", 510)
    assert before["to"] < day == after["from"]


@pytest.mark.parametrize("split", ["4 Nov", "2026-01-01", "2025-01-01", "2027-01-01"])
def test_a_split_that_leaves_a_side_empty_is_refused(split: str) -> None:
    with pytest.raises(ValueError, match="split must be"):
        build_profile(sessions(5), "1M", split)


def test_bars_that_will_not_do_give_an_error_and_no_empty_profile() -> None:
    with pytest.raises(VolumeProfileError, match="without volume"):
        build_profile(sessions(5, volume=0))
    with pytest.raises(VolumeProfileError):
        build_profile(sessions(5).iloc[:0])
    with pytest.raises(ValueError, match="range must be"):
        build_profile(sessions(5), "9Y")


def test_the_service_keeps_the_bars_for_a_while_but_never_a_failure() -> None:
    now, asked, answers = [0.0], [], [None, sessions(5), sessions(5)]

    def fetch(symbol: str, n_bars: int) -> pd.DataFrame | None:
        asked.append((symbol, n_bars))
        return answers.pop(0)

    service = VolumeProfileService(fetch, 300, clock=lambda: now[0])
    with pytest.raises(ValueError):
        service.get("9Y")
    assert asked == []
    with pytest.raises(VolumeProfileError, match="TradingView login"):
        service.get()
    service.get("1M")
    service.get("3M")
    assert asked == [(SYMBOL, N_BARS)] * 2
    now[0] = 301.0
    service.get()
    assert len(asked) == 3


def test_hourly_bars_use_the_sign_in_of_the_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stock_entry.tradingview._one_hour_interval", lambda: "1H")
    asked: list[tuple] = []

    class Client(FakeClient):
        def get_hist(self, symbol, exchange, interval=None, n_bars=10, **rest):   # noqa: ANN001, ANN003, ANN202
            asked.append((symbol, exchange, interval, n_bars))
            return raw_frame()

    feed = TradingViewFeed("user", "pw", n_bars=500, workers=1, attempts=1, interval="2H", session=lambda: None,
                           make_client=lambda name, password: Client(name, password, {}, []), wait=lambda s: None)
    assert not feed.fetch_hourly(SYMBOL, 1000).empty
    feed.fetch_one("A.NS")
    assert asked == [("NIFTY1!", "NSE", "1H", 1000), ("A", "NSE", "2H", 500)]


def test_a_missing_tvdatafeed_gives_no_bars_instead_of_an_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing() -> None:
        raise ModuleNotFoundError("tvDatafeed")

    for name in ("_one_hour_interval", "_two_hour_interval"):
        monkeypatch.setattr(f"stock_entry.tradingview.{name}", missing)
    feed = TradingViewFeed(None, None, n_bars=5, workers=1, attempts=1, session=lambda: "token",
                           make_client=lambda name, password: FakeClient(name, password, {}, []), wait=lambda s: None)
    assert feed(["A.NS"]) == {} and feed.fetch_hourly(SYMBOL, 5) is None


def test_both_front_doors_answer_alike() -> None:
    hourly = lambda symbol, n_bars: sessions(30)   # noqa: E731
    client = create_app(Settings(), fetch=fake_fetch, fetch_fundamentals=fake_fundamentals, hourly_fetch=hourly).test_client()
    services = build_services(Settings(), fetch=fake_fetch, fetch_fundamentals=fake_fundamentals, hourly_fetch=hourly)
    page = client.get("/api/volume-profile?range=1M&split=").get_json()
    assert page["success"] and page["data"]["range"] == "1M"
    assert handle_request(services, {"id": "1", "op": "volume_profile", "range": "1M", "split": ""})["data"] == page["data"]
    assert client.get("/api/volume-profile?range=").get_json()["data"]["range"] == "2M"   # empty: the default, as in the bridge
    for query, extra in (("range=9Y", {"range": "9Y"}), ("split=x", {"split": "x"})):
        assert client.get(f"/api/volume-profile?{query}").status_code == 400
        assert not handle_request(services, {"id": "1", "op": "volume_profile", **extra})["success"]


def test_without_a_tradingview_feed_the_error_is_shown() -> None:
    client = create_app(Settings(), fetch=fake_fetch, fetch_fundamentals=fake_fundamentals).test_client()
    answer = client.get("/api/volume-profile")
    assert answer.status_code == 502 and "TradingView" in answer.get_json()["error"]
    services = build_services(Settings(), fetch=fake_fetch, fetch_fundamentals=fake_fundamentals)
    assert "TradingView" in handle_request(services, {"id": "1", "op": "volume_profile"})["error"]
