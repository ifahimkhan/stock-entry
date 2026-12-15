"""Sector breadth: member stocks of each sector index above their moving average."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from stock_entry.market_data import MarketDataError
from stock_entry.rrg import SECTOR_INDICES
from stock_entry.sector_breadth import (
    NSE_LISTS, BreadthError, SectorBreadthService, build_breadth, fetch_members, parse_nse_list, read_members,
)

FIRST, SECOND = SECTOR_INDICES[0], SECTOR_INDICES[1]
DAYS = pd.bdate_range("2025-01-01", periods=260)


def bars(rate: float, days: pd.DatetimeIndex = DAYS) -> pd.DataFrame:
    return pd.DataFrame({"Date": days, "Close": [100 * (1 + rate) ** n for n in range(len(days))]})


def members_file(tmp_path: Path, rows: list[tuple[str, str, str]]) -> Path:
    path = tmp_path / "sector_members.csv"
    path.write_text("index,sector,symbol\n" + "".join(f"{i},{name},{symbol}\n" for i, name, symbol in rows), encoding="utf-8")
    return path


def test_breadth_counts_the_members_above_their_average() -> None:
    members = {FIRST.symbol: ("A.NS", "B.NS", "C.NS", "D.NS")}
    frames = {"A.NS": bars(0.002), "B.NS": bars(0.001), "C.NS": bars(0.003), "D.NS": bars(-0.002)}
    result = build_breadth(members, frames)
    sector = result["sectors"][0]
    assert (sector["symbol"], sector["name"], sector["members"], sector["priced"]) == (FIRST.symbol, FIRST.name, 4, 4)
    assert sector["averages"] == {"50": {"above": 3, "counted": 4, "pct": 75.0}, "200": {"above": 3, "counted": 4, "pct": 75.0}}
    assert result["as_of"] == DAYS[-1].strftime("%Y-%m-%d") and result["average_days"] == [50, 200]
    assert result["missing"] == []


def test_a_stock_above_its_long_average_but_under_its_short_one() -> None:
    """Rose for most of the year, fell for the last weeks: still above the 200-day average, under the 50-day."""
    closes = [100 * 1.004 ** n for n in range(230)]
    closes += [closes[-1] * 0.997 ** n for n in range(1, 31)]
    frames = {"A.NS": pd.DataFrame({"Date": DAYS, "Close": closes})}
    averages = build_breadth({FIRST.symbol: ("A.NS",)}, frames)["sectors"][0]["averages"]
    assert averages["50"]["above"] == 0 and averages["200"]["above"] == 1


def test_a_member_with_too_few_bars_is_not_counted_for_that_average() -> None:
    members = {FIRST.symbol: ("OLD.NS", "NEW.NS", "GONE.NS")}
    frames = {"OLD.NS": bars(0.002), "NEW.NS": bars(0.002, DAYS[-80:])}   # nothing came back for GONE.NS
    sector = build_breadth(members, frames)["sectors"][0]
    assert (sector["members"], sector["priced"]) == (3, 2)
    assert sector["averages"]["50"] == {"above": 2, "counted": 2, "pct": 100.0}
    assert sector["averages"]["200"] == {"above": 1, "counted": 1, "pct": 100.0}


def test_no_member_with_enough_history_gives_no_percentage() -> None:
    sector = build_breadth({FIRST.symbol: ("NEW.NS",)}, {"NEW.NS": bars(0.002, DAYS[-20:])})["sectors"][0]
    assert sector["averages"]["50"] == {"above": 0, "counted": 0, "pct": None}


def test_bad_closes_are_ignored_and_the_latest_bar_per_day_wins() -> None:
    frame = bars(0.002)
    frame.loc[frame.index[-1], "Close"] = float("nan")
    frame = pd.concat([frame, pd.DataFrame({"Date": [DAYS[-2]], "Close": [0.01]})], ignore_index=True)
    sector = build_breadth({FIRST.symbol: ("A.NS",)}, {"A.NS": frame})["sectors"][0]
    assert sector["averages"]["50"] == {"above": 0, "counted": 1, "pct": 0.0}   # the repeated day's last close: 0.01


def test_a_sector_without_any_priced_member_is_named_missing() -> None:
    members = {FIRST.symbol: ("A.NS",), SECOND.symbol: ("B.NS",)}
    result = build_breadth(members, {"A.NS": bars(0.002)})
    assert [sector["name"] for sector in result["sectors"]] == [FIRST.name] and result["missing"] == [SECOND.name]
    with pytest.raises(BreadthError, match="No prices"):
        build_breadth(members, {})


def test_read_members_groups_by_index_and_drops_repeats(tmp_path: Path) -> None:
    path = members_file(tmp_path, [(FIRST.symbol, FIRST.name, "A.NS"), (FIRST.symbol, FIRST.name, "A.NS"),
                                   (FIRST.symbol, FIRST.name, "B.NS"), (SECOND.symbol, SECOND.name, "A.NS")])
    assert read_members(path) == {FIRST.symbol: ("A.NS", "B.NS"), SECOND.symbol: ("A.NS",)}


def test_read_members_says_how_to_make_the_file(tmp_path: Path) -> None:
    with pytest.raises(BreadthError, match="python -m stock_entry.sector_breadth"):
        read_members(tmp_path / "absent.csv")
    wrong = tmp_path / "wrong.csv"
    wrong.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(BreadthError, match="columns"):
        read_members(wrong)


def test_service_downloads_each_member_once_and_keeps_a_complete_answer(tmp_path: Path) -> None:
    path = members_file(tmp_path, [(FIRST.symbol, FIRST.name, "A.NS"), (SECOND.symbol, SECOND.name, "A.NS"),
                                   (SECOND.symbol, SECOND.name, "B.NS")])
    calls: list[list[str]] = []
    now = [0.0]

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        calls.append(symbols)
        return {symbol: bars(0.002) for symbol in symbols}

    service = SectorBreadthService(fetch, path, cache_seconds=3600, clock=lambda: now[0])
    first = service.get()
    assert calls == [["A.NS", "B.NS"]]            # a stock in two indices is asked for once
    now[0] += 3000
    assert service.get() is first and len(calls) == 1
    now[0] += 700
    service.get()
    assert len(calls) == 2


def test_service_asks_again_soon_when_members_are_missing_and_keeps_no_failure(tmp_path: Path) -> None:
    path = members_file(tmp_path, [(FIRST.symbol, FIRST.name, "A.NS"), (FIRST.symbol, FIRST.name, "B.NS")])
    answers: list[object] = [MarketDataError("offline"), {"A.NS": bars(0.002)}, {"A.NS": bars(0.002), "B.NS": bars(0.002)}]
    now = [0.0]

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer   # type: ignore[return-value]

    service = SectorBreadthService(fetch, path, cache_seconds=3600, clock=lambda: now[0])
    with pytest.raises(MarketDataError):
        service.get()
    assert service.get()["sectors"][0]["priced"] == 1
    now[0] += 61
    assert service.get()["sectors"][0]["priced"] == 2


def test_parse_nse_list_reads_the_symbol_column() -> None:
    text = "Company Name,Industry,Symbol,Series,ISIN Code\nInfosys Ltd.,Information Technology,INFY,EQ,INE009A01021\nWipro Ltd.,IT, WIPRO ,EQ,X\n"
    assert parse_nse_list(text) == ["INFY.NS", "WIPRO.NS"]
    with pytest.raises(BreadthError, match="Symbol"):
        parse_nse_list("a,b\n1,2\n")


def test_every_index_of_the_graph_has_an_nse_list_and_fetch_members_uses_them() -> None:
    assert {index.symbol for index in SECTOR_INDICES} <= set(NSE_LISTS)
    asked: list[str] = []

    def download(name: str) -> str:
        asked.append(name)
        return f"Company Name,Industry,Symbol,Series,ISIN Code\nOne,X,{name.upper()},EQ,I\n"

    frame = fetch_members(download)
    assert asked == [NSE_LISTS[index.symbol] for index in SECTOR_INDICES]
    assert list(frame.columns) == ["index", "sector", "symbol"] and len(frame) == len(SECTOR_INDICES)
    assert frame.iloc[0].tolist() == [FIRST.symbol, FIRST.name, f"{NSE_LISTS[FIRST.symbol].upper()}.NS"]
    with pytest.raises(BreadthError, match="empty"):
        fetch_members(lambda name: "Company Name,Industry,Symbol,Series,ISIN Code\n")
