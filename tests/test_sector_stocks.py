"""Rotation graph of the member stocks of one sector index."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from stock_entry.market_data import MarketDataError
from stock_entry.rrg import BENCHMARK, SECTOR_INDICES, RrgError, build_rrg
from stock_entry.sector_breadth import BreadthError
from stock_entry.sector_stocks import AGAINST, SectorStocksService, build_sector_stocks, sector_index, stock_label

FIRST, SECOND = SECTOR_INDICES[0], SECTOR_INDICES[1]
DAYS = pd.bdate_range("2025-01-01", periods=400)


def bars(rate: float, days: pd.DatetimeIndex = DAYS) -> pd.DataFrame:
    return pd.DataFrame({"Date": days, "Close": [100 * (1 + rate) ** n for n in range(len(days))]})


def prices(**stocks: float) -> dict[str, pd.DataFrame]:
    """Nifty 50 flat, the first sector index rising 0.1% a day, plus the stocks given by their daily rate."""
    return {BENCHMARK.symbol: bars(0.0), FIRST.symbol: bars(0.001), **{f"{name}.NS": bars(rate) for name, rate in stocks.items()}}


def members_file(tmp_path: Path, rows: list[tuple[str, str]]) -> Path:
    path = tmp_path / "sector_members.csv"
    path.write_text("index,sector,symbol\n" + "".join(f"{index},x,{symbol}\n" for index, symbol in rows), encoding="utf-8")
    return path


def test_the_sector_index_is_the_default_benchmark() -> None:
    result = build_sector_stocks(FIRST, ("FAST.NS",), prices(FAST=0.002))
    assert result["against"] == "sector" == AGAINST[0] and result["benchmark"] == f"Nifty {FIRST.name} index"


def test_each_stock_carries_its_cap_group() -> None:
    caps = {"BIG.NS": 200_000.0, "MID.NS": 50_000.0, "TINY.NS": 900.0, "NONE.NS": None}
    result = build_sector_stocks(FIRST, ("BIG.NS", "MID.NS", "TINY.NS", "NONE.NS", "ABSENT.NS"),
                                 prices(BIG=0.002, MID=0.002, TINY=0.002, NONE=0.002, ABSENT=0.002), caps=caps)
    assert [(stock["name"], stock["cap"], stock["market_cap_cr"]) for stock in result["sectors"]] == [
        ("BIG", "Large", 200_000.0), ("MID", "Mid", 50_000.0), ("TINY", "Small", 900.0), ("NONE", "", None), ("ABSENT", "", None)]
    assert build_sector_stocks(FIRST, ("BIG.NS",), prices(BIG=0.002))["sectors"][0]["cap"] == ""


def test_stocks_against_the_nifty() -> None:
    result = build_sector_stocks(FIRST, ("FAST.NS", "SLOW.NS"), prices(FAST=0.002, SLOW=-0.001), against="nifty")
    assert result["benchmark"] == BENCHMARK.name and result["against"] == "nifty"
    assert result["sector"] == {"symbol": FIRST.symbol, "name": FIRST.name}
    fast, slow = result["sectors"]
    assert (fast["symbol"], fast["name"], slow["name"]) == ("FAST.NS", "FAST", "SLOW")
    assert fast["points"][-1]["ratio"] > 100 > slow["points"][-1]["ratio"]
    assert len(fast["points"]) == len(result["dates"]) == 26 and result["missing"] == []


def test_against_the_sector_index_a_stock_slower_than_its_sector_is_weak() -> None:
    """MID beats the Nifty but trails its own sector index."""
    data = prices(MID=0.0005)
    against_nifty = build_sector_stocks(FIRST, ("MID.NS",), data, against="nifty")["sectors"][0]["points"][-1]["ratio"]
    result = build_sector_stocks(FIRST, ("MID.NS",), data, against="sector")
    assert against_nifty > 100 > result["sectors"][0]["points"][-1]["ratio"]
    assert result["benchmark"] == f"Nifty {FIRST.name} index" and result["against"] == "sector"


def test_time_unit_and_formula_are_passed_on() -> None:
    result = build_sector_stocks(FIRST, ("FAST.NS",), prices(FAST=0.002), timeframe="daily", formula="zscore")
    assert (result["timeframe"], result["formula"]) == ("daily", "zscore")
    assert result["dates"] == [day.strftime("%Y-%m-%d") for day in DAYS[-26:]]


def test_a_stock_without_prices_is_named_missing_and_no_stock_at_all_is_an_error() -> None:
    result = build_sector_stocks(FIRST, ("FAST.NS", "GONE.NS", "NEW.NS"), {**prices(FAST=0.002), "NEW.NS": bars(0.001, DAYS[-30:])})
    assert [stock["name"] for stock in result["sectors"]] == ["FAST"] and result["missing"] == ["GONE", "NEW"]
    with pytest.raises(RrgError, match=f"any {FIRST.name} stock"):
        build_sector_stocks(FIRST, ("GONE.NS",), prices())
    with pytest.raises(RrgError, match="benchmark"):
        build_sector_stocks(FIRST, ("FAST.NS",), {"FAST.NS": bars(0.002)})


def test_only_the_sectors_of_the_graph_and_known_choices_are_taken() -> None:
    assert sector_index(SECOND.symbol) is SECOND and AGAINST == ("sector", "nifty")
    assert stock_label("INFY.NS") == "INFY" and stock_label("^NSEI") == "^NSEI"
    with pytest.raises(ValueError, match="sector"):
        sector_index("^NSEBANK")
    with pytest.raises(ValueError, match="against"):
        build_sector_stocks(FIRST, ("FAST.NS",), prices(FAST=0.002), against="world")


def test_the_sector_graph_itself_is_unchanged_by_the_shared_code() -> None:
    result = build_rrg({BENCHMARK.symbol: bars(0.0), FIRST.symbol: bars(0.001)})
    assert result["benchmark"] == BENCHMARK.name and [s["name"] for s in result["sectors"]] == [FIRST.name]
    with pytest.raises(RrgError, match="any sector index"):
        build_rrg({BENCHMARK.symbol: bars(0.0)})


def test_service_downloads_a_sector_once_for_every_choice(tmp_path: Path) -> None:
    path = members_file(tmp_path, [(FIRST.symbol, "FAST.NS"), (FIRST.symbol, "SLOW.NS"), (SECOND.symbol, "FAST.NS")])
    calls: list[list[str]] = []
    now = [0.0]

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        calls.append(symbols)
        return {**prices(FAST=0.002, SLOW=-0.001), SECOND.symbol: bars(0.0005)}

    service = SectorStocksService(fetch, path, cache_seconds=3600, clock=lambda: now[0])
    weekly = service.get(FIRST.symbol)
    assert calls == [[BENCHMARK.symbol, FIRST.symbol, "FAST.NS", "SLOW.NS"]]
    assert service.get(FIRST.symbol) is weekly
    assert service.get(FIRST.symbol, "daily", "zscore", "sector")["against"] == "sector" and len(calls) == 1
    assert service.get(FIRST.symbol, against="nifty")["benchmark"] == BENCHMARK.name and len(calls) == 1
    assert [stock["name"] for stock in service.get(SECOND.symbol)["sectors"]] == ["FAST"] and len(calls) == 2
    now[0] += 3601
    assert service.get(FIRST.symbol) is not weekly and len(calls) == 3


def test_service_refuses_bad_input_before_downloading_and_keeps_no_failure(tmp_path: Path) -> None:
    path = members_file(tmp_path, [(FIRST.symbol, "FAST.NS")])
    answers: list[object] = [MarketDataError("offline"), prices(FAST=0.002)]

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer   # type: ignore[return-value]

    service = SectorStocksService(fetch, path, cache_seconds=3600)
    for bad in ((("^NSEBANK",), "sector"), ((FIRST.symbol, "monthly"), "timeframe"), ((FIRST.symbol, "weekly", "jdk"), "formula"),
                ((FIRST.symbol, "weekly", "ratio", "world"), "against")):
        with pytest.raises(ValueError, match=bad[1]):
            service.get(*bad[0])
    with pytest.raises(BreadthError, match="member list"):
        service.get(SECOND.symbol)            # no rows for this index in the file
    assert len(answers) == 2                  # nothing was downloaded so far
    with pytest.raises(MarketDataError):
        service.get(FIRST.symbol)
    assert service.get(FIRST.symbol)["sectors"][0]["name"] == "FAST"


def test_service_asks_for_caps_once_a_download_and_shows_the_graph_without_them(tmp_path: Path) -> None:
    path = members_file(tmp_path, [(FIRST.symbol, "FAST.NS"), (FIRST.symbol, "SLOW.NS")])
    asked: list[list[str]] = []

    def caps(symbols: list[str]) -> dict[str, float | None]:
        asked.append(symbols)
        return {"FAST.NS": 150_000.0, "SLOW.NS": 2_000.0}

    service = SectorStocksService(lambda symbols: prices(FAST=0.002, SLOW=-0.001), path, cache_seconds=3600, caps=caps)
    assert [stock["cap"] for stock in service.get(FIRST.symbol)["sectors"]] == ["Large", "Small"]
    assert [stock["cap"] for stock in service.get(FIRST.symbol, "daily")["sectors"]] == ["Large", "Small"]
    assert asked == [["FAST.NS", "SLOW.NS"]]

    def broken(symbols: list[str]) -> dict[str, float | None]:
        raise OSError("disk")

    failing = SectorStocksService(lambda symbols: prices(FAST=0.002), path, cache_seconds=3600, caps=broken)
    assert [stock["cap"] for stock in failing.get(FIRST.symbol)["sectors"]] == [""]
