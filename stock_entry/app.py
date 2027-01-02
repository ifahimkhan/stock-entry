"""Flask app: serves the web page and a small JSON API.

Every API response uses the same envelope: {"success": bool, "data": ..., "error": str | None}.
"""
from __future__ import annotations

import logging
from typing import Any

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from stock_entry.config import Settings
from stock_entry.fundamentals import FetchOne
from stock_entry.history import StockNotFoundError
from stock_entry.market_data import MarketDataError
from stock_entry.rrg import FORMULAS, TIMEFRAMES, RrgError
from stock_entry.sector_breadth import BreadthError
from stock_entry.sector_stocks import AGAINST
from stock_entry.services import Fetch, build_services
from stock_entry.tickers import InvalidSymbolError, normalize_symbol
from stock_entry.tv_login import TradingViewLogin, TradingViewLoginError
from stock_entry.ema_ribbon_backtest import results as ema_ribbon_results
from stock_entry.hh_hl import results as hh_hl_results
from stock_entry.ml.store import read_predictions
from stock_entry.desc_channel_backtest import results as desc_channel_results
from stock_entry.mri_zone_backtest import results as mri_zone_results
from stock_entry.mri_zone_weekly_backtest import results as mri_zone_weekly_results
from stock_entry.volume_profile import DEFAULT_RANGE, FetchHourly, VolumeProfileError
from stock_entry.zone_backtest import results as zone_results
from stock_entry.zone_news import NewsError, read_news, refresh_if_old

logger = logging.getLogger(__name__)

CLIENT_HEADER = "X-Requested-With"   # browsers cannot set this on cross-site form posts
CLIENT_HEADER_VALUE = "stock-entry"


def _ok(data: Any, status: int = 200) -> tuple[Response, int]:
    return jsonify({"success": True, "data": data, "error": None}), status


def _fail(message: str, status: int) -> tuple[Response, int]:
    return jsonify({"success": False, "data": None, "error": message}), status


def create_app(settings: Settings, fetch: Fetch | None = None,
               fetch_fundamentals: FetchOne | None = None, tv_login: TradingViewLogin | None = None,
               hourly_fetch: FetchHourly | None = None) -> Flask:
    """Build the app. `fetch` (symbols -> {symbol: bars}) and `fetch_fundamentals` can be replaced in tests."""
    services = build_services(settings, fetch, fetch_fundamentals, tv_login=tv_login, hourly_fetch=hourly_fetch)
    store, scanner, history, fundamentals = services.store, services.scanner, services.history, services.fundamentals
    load_universe, known_ticker = services.load_universe, services.known_ticker

    app = Flask(__name__, static_folder=None)
    allowed_hosts = {"127.0.0.1", "localhost", settings.host}

    @app.before_request
    def reject_foreign_hosts() -> tuple[Response, int] | None:
        """Blocks DNS-rebinding: a web page on another domain cannot reach this local server."""
        hostname = request.host.rsplit(":", 1)[0] if ":" in request.host else request.host
        if hostname not in allowed_hosts:
            return _fail("This server only answers requests made to 127.0.0.1 or localhost.", 403)
        return None

    @app.get("/")
    def index() -> Response:
        return send_from_directory(settings.web_dir, "index.html")

    @app.get("/static/<path:filename>")
    def static_files(filename: str) -> Response:
        return send_from_directory(settings.web_dir, filename)

    @app.get("/api/scan")
    def get_scan() -> tuple[Response, int]:
        return _ok({"scan": store.load(), "progress": scanner.progress()})

    @app.post("/api/scan")
    def start_scan() -> tuple[Response, int]:
        if request.headers.get(CLIENT_HEADER) != CLIENT_HEADER_VALUE:
            return _fail("This request must come from the Stock Entry page.", 403)
        if not scanner.start():
            return _fail("A scan is already running.", 409)
        history.clear()
        return _ok({"progress": scanner.progress()}, 202)

    @app.get("/api/scan/status")
    def scan_status() -> tuple[Response, int]:
        return _ok({"progress": scanner.progress()})

    tv_login = services.tv_login

    def _from_page() -> bool:
        return request.headers.get(CLIENT_HEADER) == CLIENT_HEADER_VALUE

    @app.get("/api/tradingview")
    def tradingview_status() -> tuple[Response, int]:
        if tv_login is None:
            return _fail("TradingView login is not used by this server.", 404)
        return _ok(tv_login.status())

    @app.post("/api/tradingview/login")
    def tradingview_sign_in() -> tuple[Response, int]:
        """Body {"username", "password"}. Kept in memory only, so it is gone when the server restarts."""
        if not _from_page():
            return _fail("This request must come from the Stock Entry page.", 403)
        if tv_login is None:
            return _fail("TradingView login is not used by this server.", 404)
        if scanner.progress().get("running"):
            return _fail("Wait for the running scan to finish, then sign in.", 409)
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        try:
            status = tv_login.sign_in(body.get("username"), body.get("password"))
        except TradingViewLoginError as exc:
            return _fail(str(exc), 400)
        history.clear()   # stock details opened before now have no (or old) 2-hour bars
        return _ok(status)

    @app.post("/api/tradingview/logout")
    def tradingview_sign_out() -> tuple[Response, int]:
        if not _from_page():
            return _fail("This request must come from the Stock Entry page.", 403)
        if tv_login is None:
            return _fail("TradingView login is not used by this server.", 404)
        if scanner.progress().get("running"):
            return _fail("Wait for the running scan to finish, then sign out.", 409)
        history.clear()
        return _ok(tv_login.sign_out())

    @app.get("/api/tickers")
    def list_tickers() -> tuple[Response, int]:
        try:
            tickers = load_universe()
        except (FileNotFoundError, ValueError) as exc:
            return _fail(str(exc), 404)
        return _ok([{"ticker": t.symbol, "name": t.name, "sector": t.sector} for t in tickers])

    @app.get("/api/zone-results")
    def get_zone_results() -> tuple[Response, int]:
        """TBC Zone Entry win rate: summary, every replayed trade and the trade rules."""
        try:
            return _ok(zone_results(settings.zone_trades_path))
        except (OSError, ValueError, KeyError) as exc:
            logger.error("Could not read %s: %s", settings.zone_trades_path.name, exc)
            return _fail("The Zone Entry results could not be read.", 500)

    @app.get("/api/mri-zone-results")
    def get_mri_zone_results() -> tuple[Response, int]:
        """Near PV / SPV Zone win rate: summary per list, every replayed trade and the trade rules."""
        try:
            return _ok(mri_zone_results(settings.mri_zone_trades_path))
        except (OSError, ValueError, KeyError) as exc:
            logger.error("Could not read %s: %s", settings.mri_zone_trades_path.name, exc)
            return _fail("The PV / SPV zone results could not be read.", 500)

    @app.get("/api/mri-zone-weekly-results")
    def get_mri_zone_weekly_results() -> tuple[Response, int]:
        """Win rate of the weekly PV / SPV zones: the same shape as /api/mri-zone-results."""
        try:
            return _ok(mri_zone_weekly_results(settings.mri_zone_weekly_trades_path))
        except (OSError, ValueError, KeyError) as exc:
            logger.error("Could not read %s: %s", settings.mri_zone_weekly_trades_path.name, exc)
            return _fail("The weekly PV / SPV zone results could not be read.", 500)

    @app.get("/api/zone-news")
    def get_zone_news() -> tuple[Response, int]:
        """Saved news of the stocks near a PV / SPV zone (data/zone_news.json)."""
        try:
            return _ok(read_news(settings.zone_news_path))
        except (OSError, ValueError) as exc:
            logger.error("Could not read %s: %s", settings.zone_news_path.name, exc)
            return _fail("The news could not be read.", 500)

    @app.post("/api/zone-news")
    def refresh_zone_news() -> tuple[Response, int]:
        """Fetch the news now; the saved news when it is only minutes old."""
        if not _from_page():
            return _fail("This request must come from the Stock Entry page.", 403)
        try:
            return _ok(refresh_if_old(settings))
        except NewsError as exc:
            return _fail(str(exc), 502)
        except OSError as exc:
            logger.error("Could not save the news: %s", exc)
            return _fail("The news could not be saved.", 500)

    @app.get("/api/desc-channel-results")
    def get_desc_channel_results() -> tuple[Response, int]:
        """High Liquidity (1D) win rate: every replayed L.E trade and the trade rules."""
        try:
            return _ok(desc_channel_results(settings.desc_channel_trades_path))
        except (OSError, ValueError, KeyError) as exc:
            logger.error("Could not read %s: %s", settings.desc_channel_trades_path.name, exc)
            return _fail("The High Liquidity results could not be read.", 500)

    @app.get("/api/ema-ribbon-results")
    def get_ema_ribbon_results() -> tuple[Response, int]:
        """EMA Ribbon Crossover win rate: summary, comparison, per-stock table, every trade and the rules."""
        try:
            return _ok(ema_ribbon_results(settings.ema_ribbon_trades_path, store.load(), settings))
        except (OSError, ValueError, KeyError) as exc:
            logger.error("Could not read %s: %s", settings.ema_ribbon_trades_path.name, exc)
            return _fail("The EMA ribbon results could not be read.", 500)

    def _hh_hl(status_only: bool) -> tuple[Response, int]:
        try:
            return _ok(hh_hl_results(settings.hh_hl_path, status_only))
        except (OSError, ValueError) as exc:
            logger.error("Could not read %s: %s", settings.hh_hl_path.name, exc)
            return _fail("The HH/HL entries analysis could not be read. Run analysis/hh_hl_entries.py first.", 500)

    @app.get("/api/hh-hl-status")
    def get_hh_hl_status() -> tuple[Response, int]:
        """Each stock's current HH/HL stage (HH1 / HL1 / HH2 / Entry fired)."""
        return _hh_hl(status_only=True)

    @app.get("/api/hh-hl-results")
    def get_hh_hl_results() -> tuple[Response, int]:
        """The whole HH/HL entries study: summary tables, comparison and every signal."""
        return _hh_hl(status_only=False)

    @app.get("/api/ml-predictions")
    def get_ml_predictions() -> tuple[Response, int]:
        """Today's ML score per stock and the model's track record (data/ml_predictions.json)."""
        try:
            return _ok(read_predictions(settings.ml_predictions_path, settings.ml_live_path))
        except (OSError, ValueError) as exc:
            logger.error("Could not read %s: %s", settings.ml_predictions_path.name, exc)
            return _fail("No ML predictions yet. Run python -m stock_entry.ml.predict_job first.", 500)

    @app.get("/api/rrg")
    def get_rrg() -> tuple[Response, int]:
        """Sector indices against the Nifty 50 for the dashboard's rotation graph
        (?timeframe=weekly|daily&formula=ratio|zscore)."""
        timeframe = request.args.get("timeframe", TIMEFRAMES[0])
        formula = request.args.get("formula", FORMULAS[0])
        if timeframe not in TIMEFRAMES:
            return _fail(f"timeframe must be one of: {', '.join(TIMEFRAMES)}.", 400)
        if formula not in FORMULAS:
            return _fail(f"formula must be one of: {', '.join(FORMULAS)}.", 400)
        try:
            return _ok(services.rrg.get(timeframe, formula))
        except MarketDataError as exc:
            logger.error("Index price download failed: %s", exc)
            return _fail("Could not reach Yahoo Finance. Check the internet connection and try again.", 502)
        except RrgError as exc:
            logger.error("Sector rotation graph: %s", exc)
            return _fail(str(exc), 502)

    @app.get("/api/rrg/stocks")
    def get_rrg_stocks() -> tuple[Response, int]:
        """Member stocks of one sector index for its rotation graph
        (?sector=^CNXIT&timeframe=weekly|daily&formula=ratio|zscore&against=nifty|sector)."""
        try:
            return _ok(services.sector_stocks.get(
                request.args.get("sector", ""), request.args.get("timeframe", TIMEFRAMES[0]),
                request.args.get("formula", FORMULAS[0]), request.args.get("against", AGAINST[0])))
        except ValueError as exc:
            return _fail(f"{exc}.", 400)
        except MarketDataError as exc:
            logger.error("Sector stock price download failed: %s", exc)
            return _fail("Could not reach Yahoo Finance. Check the internet connection and try again.", 502)
        except (RrgError, BreadthError) as exc:
            logger.error("Sector stocks graph: %s", exc)
            return _fail(str(exc), 502)

    @app.get("/api/volume-profile")
    def get_volume_profile() -> tuple[Response, int]:
        """Hourly Nifty futures bars with their volume profile (?range=1M|2M|3M|6M&split=2026-11-04)."""
        try:
            return _ok(services.volume_profile.get(request.args.get("range") or DEFAULT_RANGE,
                                                   request.args.get("split") or None))
        except ValueError as exc:
            return _fail(f"{exc}.", 400)
        except VolumeProfileError as exc:
            logger.error("Nifty volume profile: %s", exc)
            return _fail(str(exc), 502)

    @app.get("/api/sector-breadth")
    def get_sector_breadth() -> tuple[Response, int]:
        """Share of each sector index's member stocks above their 50- and 200-day average."""
        try:
            return _ok(services.sector_breadth.get())
        except MarketDataError as exc:
            logger.error("Sector member price download failed: %s", exc)
            return _fail("Could not reach Yahoo Finance. Check the internet connection and try again.", 502)
        except BreadthError as exc:
            logger.error("Sector breadth: %s", exc)
            return _fail(str(exc), 502)

    @app.get("/api/stocks/<symbol>")
    def get_stock(symbol: str) -> tuple[Response, int]:
        try:
            normalized = normalize_symbol(symbol, settings.default_suffix)
            return _ok(history.get(fundamentals.enrich_one(known_ticker(normalized))))
        except InvalidSymbolError as exc:
            return _fail(str(exc), 400)
        except StockNotFoundError as exc:
            return _fail(str(exc), 404)
        except MarketDataError as exc:
            logger.error("Price download failed for %s: %s", symbol, exc)
            return _fail("Could not reach Yahoo Finance. Check the internet connection and try again.", 502)

    @app.get("/api/stocks/<symbol>/news")
    def get_stock_news(symbol: str) -> tuple[Response, int]:
        """Latest news of one stock, fetched when it was not in the last minutes."""
        try:
            return _ok(services.stock_news.get(known_ticker(normalize_symbol(symbol, settings.default_suffix))))
        except InvalidSymbolError as exc:
            return _fail(str(exc), 400)

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException) -> tuple[Response, int]:
        return _fail(exc.name, exc.code or 500)

    @app.errorhandler(Exception)
    def unexpected(exc: Exception) -> tuple[Response, int]:
        logger.exception("Unhandled error on %s", request.path, exc_info=exc)
        return _fail("Something went wrong on the server. See the server log.", 500)

    return app
