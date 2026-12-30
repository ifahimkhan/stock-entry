"""API integration tests: real Flask app, fake price download, temp files."""
from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from flask.testing import FlaskClient

from stock_entry.clock import now_ist
from stock_entry.app import CLIENT_HEADER, CLIENT_HEADER_VALUE, create_app
from stock_entry.config import PROJECT_ROOT, Settings, load_settings
from stock_entry.fundamentals import Fundamentals
from stock_entry.market_data import MarketDataError
from tests.conftest import SANSERA_CLOSES, make_prices

pytestmark = pytest.mark.integration
HEADERS = {CLIENT_HEADER: CLIENT_HEADER_VALUE}


def fake_fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
    if "DOWN.NS" in symbols:
        raise MarketDataError("offline")
    data = {"ENTRY.NS": make_prices(SANSERA_CLOSES[:30]), "WAIT.NS": make_prices(SANSERA_CLOSES[:29])}
    return {symbol: data[symbol] for symbol in symbols if symbol in data}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    tickers = tmp_path / "tickers.csv"
    tickers.write_text("Ticker,Name,Sector\nENTRY.NS,Entry Co,Auto\nWAIT.NS,Wait Co,IT\nNODATA.NS,,\n", encoding="utf-8")
    return replace(Settings(), universe_path=tmp_path / "stock_M_d_S_I.csv", tickers_path=tickers,
                   scan_path=tmp_path / "data" / "scan.json",
                   fundamentals_path=tmp_path / "data" / "fundamentals.json",
                   zone_trades_path=tmp_path / "data" / "zone_entry_trades.csv",
                   mri_zone_trades_path=tmp_path / "data" / "mri_zone_trades.csv",
                   zone_news_path=tmp_path / "data" / "zone_news.json",
                   mri_zone_weekly_trades_path=tmp_path / "data" / "mri_zone_weekly_trades.csv",
                   desc_channel_trades_path=tmp_path / "data" / "desc_channel_trades.csv",
                   ema_ribbon_trades_path=tmp_path / "data" / "ema_ribbon_trades.csv",
                   hh_hl_path=tmp_path / "data" / "hh_hl_entries.json",
                   ml_predictions_path=tmp_path / "data" / "ml_predictions.json",
                   ml_history_path=tmp_path / "data" / "ml_history.csv", ml_live_path=tmp_path / "data" / "ml_live.json",
                   web_dir=PROJECT_ROOT / "web", batch_size=2, max_failed_share=0.5)


def fake_fundamentals(symbol: str) -> Fundamentals:
    known = {"ENTRY.NS": Fundamentals(150_000, 0.1, 50.0), "WAIT.NS": Fundamentals(50_000, 0.25)}
    return known.get(symbol, Fundamentals())


@pytest.fixture
def client(settings: Settings) -> FlaskClient:
    return create_app(settings, fetch=fake_fetch, fetch_fundamentals=fake_fundamentals).test_client()


def wait_for_scan(client: FlaskClient) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        progress = client.get("/api/scan/status").get_json()["data"]["progress"]
        if not progress["running"]:
            return progress
        time.sleep(0.01)
    raise AssertionError("scan did not finish")


def test_scan_flow_end_to_end(client: FlaskClient) -> None:
    empty = client.get("/api/scan").get_json()
    assert empty == {"success": True, "error": None,
                     "data": {"scan": None, "progress": empty["data"]["progress"]}}

    started = client.post("/api/scan", headers=HEADERS)
    assert started.status_code == 202
    assert wait_for_scan(client)["error"] is None

    scan = client.get("/api/scan").get_json()["data"]["scan"]
    assert {row["ticker"]: row["status"] for row in scan["rows"]} == {"ENTRY.NS": "entry", "WAIT.NS": "wait"}
    assert scan["failed"] == ["NODATA.NS"]
    assert scan["rows"][0]["name"] == "Entry Co"
    caps = {row["ticker"]: (row["cap_category"], row["market_cap_cr"], row["debt_to_equity"]) for row in scan["rows"]}
    assert caps == {"ENTRY.NS": ("Large", 150_000, 0.1), "WAIT.NS": ("Mid", 50_000, 0.25)}
    assert client.get("/api/stocks/WAIT").get_json()["data"]["summary"]["cap_category"] == "Mid"


def test_scan_post_requires_page_header(client: FlaskClient) -> None:
    response = client.post("/api/scan")
    assert response.status_code == 403
    assert response.get_json()["success"] is False


def test_stock_detail(client: FlaskClient) -> None:
    body = client.get("/api/stocks/entry").get_json()  # lower case, no suffix
    assert body["success"] is True
    assert body["data"]["summary"]["ticker"] == "ENTRY.NS"
    assert body["data"]["summary"]["name"] == "Entry Co"
    assert body["data"]["history"][-1]["entry_status"] == "entry"


@pytest.mark.parametrize(("symbol", "status"), [
    ("NODATA", 404), ("bad%20symbol!", 400), ("DOWN", 502), ("A" * 40, 400),
])
def test_stock_detail_errors(client: FlaskClient, symbol: str, status: int) -> None:
    response = client.get(f"/api/stocks/{symbol}")
    body = response.get_json()
    assert response.status_code == status
    assert body["success"] is False and body["data"] is None and body["error"]
    assert "Traceback" not in body["error"] and "offline" not in body["error"]


def test_tickers_endpoint(client: FlaskClient, settings: Settings) -> None:
    body = client.get("/api/tickers").get_json()
    assert [row["ticker"] for row in body["data"]] == ["ENTRY.NS", "WAIT.NS", "NODATA.NS"]
    settings.tickers_path.unlink()
    assert client.get("/api/tickers").status_code == 404
    assert client.get("/api/stocks/ENTRY").status_code == 200  # detail works without the list


def test_page_static_and_error_envelopes(client: FlaskClient) -> None:
    assert b"<html" in client.get("/").data.lower()
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/../run.py").status_code == 404
    missing = client.get("/api/nope")
    assert missing.status_code == 404 and missing.get_json()["success"] is False
    assert client.delete("/api/scan").status_code == 405


def test_notebook_file_is_the_stock_list_when_present(client: FlaskClient, settings: Settings) -> None:
    settings.universe_path.write_text(
        "Ticker,Market Cap,Debt to Equity,Sector,Industry\n"
        "ENTRY.NS,1.2e12,0.05,Technology,Software\n"       # 1.2e12 rupees = 120,000 crore -> Large
        "NBFC.NS,5e11,0.9,Financial Services,Credit Services\n"
        "BANK.NS,5e11,0.9,Financial Services,Banks\n",
        encoding="utf-8",
    )
    listed = client.get("/api/tickers").get_json()["data"]
    assert listed[0] == {"ticker": "ENTRY.NS", "name": "Entry Co", "sector": "Technology"}  # name from tickers.csv
    assert [item["ticker"] for item in listed] == ["ENTRY.NS"]   # banks and other financial companies are left out
    summary = client.get("/api/stocks/ENTRY").get_json()["data"]["summary"]
    assert (summary["market_cap_cr"], summary["debt_to_equity"], summary["cap_category"]) == (120_000, 0.05, "Large")


def test_requests_for_another_host_are_rejected(client: FlaskClient) -> None:
    response = client.get("/api/scan", headers={"Host": "evil.example.com"})
    assert response.status_code == 403 and response.get_json()["success"] is False
    assert client.get("/api/scan", headers={"Host": "127.0.0.1:8765"}).status_code == 200


def test_bad_tick_does_not_break_json(settings: Settings) -> None:
    bad_tick = make_prices([("2026-01-01", 5.0), ("2026-01-02", 0.0), ("2026-01-05", 5.0), ("2026-01-06", 6.0)])
    client = create_app(settings, fetch=lambda symbols: {"ZERO.NS": bad_tick},
                        fetch_fundamentals=fake_fundamentals).test_client()
    response = client.get("/api/stocks/ZERO")
    assert response.status_code == 200
    assert b"Infinity" not in response.data and b"NaN" not in response.data
    assert len(response.get_json()["data"]["history"]) == 3  # the zero-price bar is dropped


def test_load_settings_validates_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOCK_ENTRY_PORT", "8123")
    assert load_settings().port == 8123
    monkeypatch.setenv("STOCK_ENTRY_PORT", "99999")
    with pytest.raises(ValueError, match="STOCK_ENTRY_PORT"):
        load_settings()


def test_scan_job_saves_a_scan_and_reports_failure(settings: Settings, tmp_path: Path) -> None:
    from stock_entry.scan_job import run_once
    from stock_entry.services import build_services

    services = build_services(settings, fetch=fake_fetch, fetch_fundamentals=fake_fundamentals)
    assert run_once(services) == 0
    saved = services.store.load()
    assert {row["ticker"] for row in saved["rows"]} == {"ENTRY.NS", "WAIT.NS"}

    broken = build_services(replace(settings, tickers_path=tmp_path / "missing.csv"),
                            fetch=fake_fetch, fetch_fundamentals=fake_fundamentals)
    assert run_once(broken) == 1


def test_zone_results_endpoint_returns_summary_trades_and_rules(client: FlaskClient, settings: Settings) -> None:
    empty = client.get("/api/zone-results").get_json()["data"]
    assert empty["summary"] == [] and empty["trades"] == [] and "Win" in empty["rules"]
    settings.zone_trades_path.parent.mkdir(parents=True, exist_ok=True)
    settings.zone_trades_path.write_text(
        "timeframe,ticker,hh_at,signal_at,pattern,hh_close,change_pct,entry_at,entry,outcome,exit_at,exit,return_pct,sessions\n"
        "1d,A.NS,2026-01-01 00:00,2026-01-08 00:00,3LL-HH,10,4.2,2026-01-09 00:00,10,win,2026-01-12 00:00,10.5,5.0,2\n"
        "2h,B.NS,2026-01-01 09:15,2026-01-02 11:15,4LL-HH,20,,,,open,,,,0\n", encoding="utf-8")
    response = client.get("/api/zone-results")
    assert b"NaN" not in response.data   # strict JSON: the browser cannot read NaN
    data = response.get_json()["data"]
    every = {(row["timeframe"], row["pattern"]): row for row in data["summary"]}
    assert every[("1d", "all")]["win_rate"] == 100.0 and every[("2h", "all")]["open"] == 1
    assert [trade["ticker"] for trade in data["trades"]] == ["A.NS", "B.NS"]   # newest signal first
    assert data["trades"][1]["change_pct"] is None   # missing values come back as null, not NaN


HH_HL_FILE = ('{"data_date": "2026-11-20", "rules": "r", "status": {"A.NS": "HH2"}, "status_2h": {"B.NS": "HL1"}, "summary": [{"group": "Entry 1"}],'
              ' "comparison": [], "trend_split": [], "signals": [{"stock": "A.NS", "r1": null}]}')


def _index_bars(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Two years of weekly closes: the Nifty 50 flat, the first sector index rising against it."""
    from stock_entry.rrg import BENCHMARK, SECTOR_INDICES

    dates = pd.date_range("2025-01-03", periods=80, freq="W-FRI")
    data = {BENCHMARK.symbol: pd.DataFrame({"Date": dates, "Close": 100.0}),
            SECTOR_INDICES[0].symbol: pd.DataFrame({"Date": dates, "Close": [100 * 1.01 ** week for week in range(80)]})}
    return {symbol: data[symbol] for symbol in symbols if symbol in data}


def test_rrg_endpoint_returns_the_sector_trails(settings: Settings) -> None:
    client = create_app(settings, fetch=_index_bars, fetch_fundamentals=fake_fundamentals).test_client()
    body = client.get("/api/rrg").get_json()
    assert body["success"] and body["data"]["benchmark"] == "Nifty 50"
    sector = body["data"]["sectors"][0]
    assert sector["quadrant"] in {"Leading", "Weakening"} and sector["points"][-1]["ratio"] > 100


def test_rrg_endpoint_takes_the_time_unit(settings: Settings) -> None:
    def daily_bars(symbols: list[str]) -> dict[str, pd.DataFrame]:
        from stock_entry.rrg import BENCHMARK, SECTOR_INDICES

        days = pd.bdate_range("2025-01-01", periods=400)
        data = {BENCHMARK.symbol: pd.DataFrame({"Date": days, "Close": 100.0}),
                SECTOR_INDICES[0].symbol: pd.DataFrame({"Date": days, "Close": [100 * 1.002 ** n for n in range(400)]})}
        return {symbol: data[symbol] for symbol in symbols if symbol in data}

    client = create_app(settings, fetch=daily_bars, fetch_fundamentals=fake_fundamentals).test_client()
    by_day = client.get("/api/rrg?timeframe=daily").get_json()["data"]
    weekly = client.get("/api/rrg").get_json()["data"]
    assert by_day["timeframe"] == "daily" and weekly["timeframe"] == "weekly"
    gap = pd.to_datetime(by_day["dates"]).to_series().diff().dt.days.max()
    assert gap <= 3 < pd.to_datetime(weekly["dates"]).to_series().diff().dt.days.max()
    refused = client.get("/api/rrg?timeframe=monthly")
    assert refused.status_code == 400 and "timeframe" in refused.get_json()["error"]
    scored = client.get("/api/rrg?formula=zscore").get_json()["data"]
    assert scored["formula"] == "zscore" and weekly["formula"] == "ratio"
    refused = client.get("/api/rrg?formula=jdk")
    assert refused.status_code == 400 and "formula" in refused.get_json()["error"]


def test_sector_breadth_endpoint(settings: Settings, tmp_path: Path) -> None:
    from stock_entry.rrg import SECTOR_INDICES

    index = SECTOR_INDICES[0]
    members = tmp_path / "sector_members.csv"
    members.write_text(f"index,sector,symbol\n{index.symbol},{index.name},UP.NS\n{index.symbol},{index.name},DOWN.NS\n", encoding="utf-8")
    days = pd.bdate_range("2025-01-01", periods=260)
    bars = {"UP.NS": pd.DataFrame({"Date": days, "Close": [100 * 1.002 ** n for n in range(260)]}),
            "DOWN.NS": pd.DataFrame({"Date": days, "Close": [100 * 0.998 ** n for n in range(260)]})}
    with_members = replace(settings, sector_members_path=members)
    client = create_app(with_members, fetch=lambda symbols: {s: bars[s] for s in symbols if s in bars},
                        fetch_fundamentals=fake_fundamentals).test_client()
    data = client.get("/api/sector-breadth").get_json()["data"]
    assert data["sectors"][0]["name"] == index.name
    assert data["sectors"][0]["averages"]["50"] == {"above": 1, "counted": 2, "pct": 50.0}

    none = create_app(replace(settings, sector_members_path=tmp_path / "absent.csv"), fetch=lambda symbols: {},
                      fetch_fundamentals=fake_fundamentals).test_client().get("/api/sector-breadth")
    assert none.status_code == 502 and "sector_breadth" in none.get_json()["error"]


def test_rrg_stocks_endpoint(settings: Settings, tmp_path: Path) -> None:
    from stock_entry.rrg import BENCHMARK, SECTOR_INDICES

    index = SECTOR_INDICES[0]
    members = tmp_path / "sector_members.csv"
    members.write_text(f"index,sector,symbol\n{index.symbol},{index.name},UP.NS\n{index.symbol},{index.name},DOWN.NS\n", encoding="utf-8")
    days = pd.bdate_range("2025-01-01", periods=400)
    rates = {BENCHMARK.symbol: 0.0, index.symbol: 0.001, "UP.NS": 0.002, "DOWN.NS": -0.002}
    bars = {symbol: pd.DataFrame({"Date": days, "Close": [100 * (1 + rate) ** n for n in range(400)]}) for symbol, rate in rates.items()}
    caps = tmp_path / "sector_caps.json"
    caps.write_text(json.dumps({"UP.NS": {"market_cap_cr": 150000.0, "fetched_at": now_ist().isoformat()}}), encoding="utf-8")
    client = create_app(replace(settings, sector_members_path=members, sector_caps_path=caps), fetch=lambda symbols: {s: bars[s] for s in symbols if s in bars},
                        fetch_fundamentals=fake_fundamentals).test_client()
    assert client.get("/api/rrg/stocks", query_string={"sector": index.symbol}).get_json()["data"]["against"] == "sector"
    data = client.get("/api/rrg/stocks", query_string={"sector": index.symbol, "against": "nifty"}).get_json()["data"]
    assert data["sector"]["name"] == index.name and data["benchmark"] == "Nifty 50"
    assert [(stock["cap"], stock["market_cap_cr"]) for stock in data["sectors"]] == [("Large", 150000.0), ("", None)]
    assert [(stock["name"], stock["points"][-1]["ratio"] > 100) for stock in data["sectors"]] == [("UP", True), ("DOWN", False)]
    choice = {"sector": index.symbol, "timeframe": "daily", "formula": "zscore", "against": "sector"}
    other = client.get("/api/rrg/stocks", query_string=choice).get_json()["data"]
    assert (other["timeframe"], other["formula"], other["against"]) == ("daily", "zscore", "sector")
    for bad in ({"sector": "^NSEBANK"}, {}, {"sector": index.symbol, "against": "world"}, {"sector": index.symbol, "timeframe": "monthly"}):
        assert client.get("/api/rrg/stocks", query_string=bad).status_code == 400


def test_rrg_endpoint_says_so_when_prices_cannot_be_had(client: FlaskClient, settings: Settings) -> None:
    body = client.get("/api/rrg")   # the usual test fetch knows no index
    assert body.status_code == 502 and "Nifty 50" in body.get_json()["error"]

    def offline(symbols: list[str]) -> dict[str, pd.DataFrame]:
        raise MarketDataError("offline")

    down = create_app(settings, fetch=offline, fetch_fundamentals=fake_fundamentals).test_client().get("/api/rrg")
    assert down.status_code == 502 and "Yahoo" in down.get_json()["error"]


def test_ml_predictions_endpoint_returns_the_saved_scores(client: FlaskClient, settings: Settings) -> None:
    assert client.get("/api/ml-predictions").status_code == 500   # the job has not run yet: a clear error, no crash
    settings.ml_predictions_path.parent.mkdir(parents=True, exist_ok=True)
    settings.ml_predictions_path.write_text('{"data_date": "2026-11-30", "predictions": [{"ticker": "A.NS", "score": 0.61, "rank": 1}], "track": null}', encoding="utf-8")
    data = client.get("/api/ml-predictions").get_json()["data"]
    assert data["data_date"] == "2026-11-30" and data["predictions"][0] == {"ticker": "A.NS", "score": 0.61, "rank": 1}
    settings.ml_predictions_path.write_text("[1, 2]", encoding="utf-8")
    assert client.get("/api/ml-predictions").status_code == 500   # not the expected shape


def test_hh_hl_endpoints_return_the_saved_analysis(client: FlaskClient, settings: Settings) -> None:
    assert client.get("/api/hh-hl-status").status_code == 500   # not generated yet: a clear error, no crash
    settings.hh_hl_path.parent.mkdir(parents=True, exist_ok=True)
    settings.hh_hl_path.write_text(HH_HL_FILE, encoding="utf-8")
    status = client.get("/api/hh-hl-status").get_json()["data"]
    assert status == {"data_date": "2026-11-20", "status": {"A.NS": "HH2"}, "status_2h": {"B.NS": "HL1"},
                      "status_since": None, "status_2h_since": None}   # the light part only
    full = client.get("/api/hh-hl-results").get_json()["data"]
    assert full["summary"] == [{"group": "Entry 1"}] and full["signals"][0]["stock"] == "A.NS"
    settings.hh_hl_path.write_text("[1, 2]", encoding="utf-8")
    assert client.get("/api/hh-hl-results").status_code == 500   # not the expected shape


def test_stock_detail_carries_book_value_and_pb_ratio(client: FlaskClient) -> None:
    summary = client.get("/api/stocks/ENTRY").get_json()["data"]["summary"]
    assert summary["book_value"] == 50.0
    assert summary["pb_ratio"] == round(summary["close"] / 50.0, 2)
    waiting = client.get("/api/stocks/WAIT").get_json()["data"]["summary"]
    assert waiting["book_value"] is None and waiting["pb_ratio"] is None


MRI_ZONE_TRADES = ("kind,ticker,signal_at,zone_kind,zone_at,zone_high,zone_low,position,distance_pct,zone_above_ema,"
                   "entry_at,entry,target,stop,outcome,exit_at,exit,return_pct,sessions\n"
                   "Any,A.NS,2026-11-02,SPV,2026-10-20,105.0,100.0,Inside,0.0,True,2026-11-02,104.0,107.12,98.0,win,2026-11-06,107.12,3.0,4\n"
                   "PV,B.NS,2026-11-10,PV,2026-10-28,52.0,50.0,Above,1.2,,2026-11-10,53.0,54.59,49.0,open,,,,3\n")


def test_mri_zone_results_endpoint_returns_summary_trades_and_rules(client: FlaskClient, settings: Settings) -> None:
    empty = client.get("/api/mri-zone-results").get_json()["data"]
    assert empty["trades"] == [] and empty["summary"] == [] and empty["rules"]
    settings.mri_zone_trades_path.parent.mkdir(parents=True, exist_ok=True)
    settings.mri_zone_trades_path.write_text(MRI_ZONE_TRADES, encoding="utf-8")
    data = client.get("/api/mri-zone-results").get_json()["data"]
    assert [trade["ticker"] for trade in data["trades"]] == ["B.NS", "A.NS"]          # newest first
    assert data["trades"][0]["exit"] is None and data["trades"][0]["zone_above_ema"] is None   # strict JSON
    assert data["trades"][1]["signal_at"] == "2026-11-02" and data["trades"][1]["zone_above_ema"] is True
    any_list = next(row for row in data["summary"] if row["kind"] == "Any")
    assert (any_list["trades"], any_list["wins"], any_list["win_rate"]) == (1, 1, 100.0)


def test_desc_channel_results_endpoint_returns_trades_and_rules(client: FlaskClient, settings: Settings) -> None:
    from stock_entry.desc_channel_backtest import TRADE_COLUMNS

    empty = client.get("/api/desc-channel-results").get_json()["data"]
    assert empty["trades"] == [] and empty["summary"] is None and empty["rules"]
    settings.desc_channel_trades_path.parent.mkdir(parents=True, exist_ok=True)
    line = {**dict.fromkeys(TRADE_COLUMNS, ""), "ticker": "A.NS", "signal_at": "2026-11-02", "entry_no": 1, "outcome": "win", "return_pct": 3.0}
    settings.desc_channel_trades_path.write_text(",".join(TRADE_COLUMNS) + "\n" + ",".join(str(line[key]) for key in TRADE_COLUMNS) + "\n", encoding="utf-8")
    data = client.get("/api/desc-channel-results").get_json()["data"]
    assert data["trades"][0]["ticker"] == "A.NS" and data["trades"][0]["pv_kind"] is None and data["trades"][0]["signal_at"] == "2026-11-02"
    assert (data["summary"]["trades"], data["summary"]["win_rate"]) == (1, 100.0)
    settings.desc_channel_trades_path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    assert client.get("/api/desc-channel-results").status_code == 500


def test_mri_zone_weekly_results_endpoint_reads_its_own_file_and_gives_the_weekly_rules(client: FlaskClient, settings: Settings) -> None:
    empty = client.get("/api/mri-zone-weekly-results").get_json()["data"]
    assert empty["trades"] == [] and empty["rules"].startswith("Weekly zones.")
    settings.mri_zone_weekly_trades_path.parent.mkdir(parents=True, exist_ok=True)
    settings.mri_zone_weekly_trades_path.write_text(MRI_ZONE_TRADES, encoding="utf-8")
    data = client.get("/api/mri-zone-weekly-results").get_json()["data"]
    assert [trade["ticker"] for trade in data["trades"]] == ["B.NS", "A.NS"] and data["target"] == 0.03
    assert client.get("/api/mri-zone-results").get_json()["data"]["trades"] == []      # the daily file is another one
    settings.mri_zone_weekly_trades_path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    assert client.get("/api/mri-zone-weekly-results").status_code == 500


def test_mri_zone_results_endpoint_reports_a_file_that_is_not_a_trades_file(client: FlaskClient, settings: Settings) -> None:
    settings.mri_zone_trades_path.parent.mkdir(parents=True, exist_ok=True)
    settings.mri_zone_trades_path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    response = client.get("/api/mri-zone-results")
    assert response.status_code == 500 and response.get_json()["success"] is False


EMA_RIBBON_TRADES = ("ticker,signal_at,signal_close,entry_at,entry,outcome,cross_at,exit_at,exit,return_pct,sessions,"
                     "fwd20_at,fwd20_pct,market20_pct,market20_all_pct\n"
                     "ENTRY.NS,2026-10-01,100.0,2026-10-02,101.0,win,2026-10-20,2026-10-21,111.0,9.26,13,2026-10-30,6.0,1.0,0.5\n"
                     "WAIT.NS,2026-11-10,50.0,2026-11-11,50.5,open,,,,,,,,,\n"
                     "GONE.NS,2026-11-12,20.0,2026-11-13,20.5,loss,2026-11-17,2026-11-18,20.0,-3.08,3,,,,\n")


def test_ema_ribbon_results_endpoint_works_without_a_trades_file_and_filters_by_the_scan(client: FlaskClient, settings: Settings) -> None:
    empty = client.get("/api/ema-ribbon-results").get_json()
    assert empty["success"] is True and empty["data"]["trades"] == [] and empty["data"]["rules"]   # no file, no scan
    client.post("/api/scan", headers=HEADERS)
    wait_for_scan(client)
    settings.ema_ribbon_trades_path.parent.mkdir(parents=True, exist_ok=True)
    settings.ema_ribbon_trades_path.write_text(EMA_RIBBON_TRADES, encoding="utf-8")
    data = client.get("/api/ema-ribbon-results").get_json()["data"]
    assert [trade["ticker"] for trade in data["trades"]] == ["WAIT.NS", "ENTRY.NS"]    # newest first; GONE.NS is not in the scan
    assert data["trades"][0]["exit"] is None and data["trades"][1]["signal_at"] == "2026-10-01"
    assert {trade["ticker"]: trade["pb_ok"] for trade in data["trades"]} == {"ENTRY.NS": True, "WAIT.NS": False}
    listed, before = data["summary"][:2]
    assert (listed["trades"], listed["wins"], listed["win_rate"], listed["open"], before["open"]) == (1, 1, 100.0, 0, 1)
    assert {trade["rule"] for trade in data["trades"]} == {"three"} and len(data["summary"]) == 5   # a file from before the four-line signal
    assert data["stocks"][0]["label"] == "1 of 1 won · too few trades" and data["stocks"][0]["win_rate"] is None


def test_ema_ribbon_results_endpoint_reports_a_file_that_is_not_a_trades_file(client: FlaskClient, settings: Settings) -> None:
    settings.ema_ribbon_trades_path.parent.mkdir(parents=True, exist_ok=True)
    settings.ema_ribbon_trades_path.write_text("ticker,price\nA.NS,1\n", encoding="utf-8")
    response = client.get("/api/ema-ribbon-results")
    assert response.status_code == 500 and response.get_json()["success"] is False
