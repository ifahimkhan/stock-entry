"""Streamlit front door: the page's API calls arrive as request dicts instead of HTTP requests.

The web page is the same one Flask serves. Under Streamlit its api.js is swapped for api.streamlit.js,
which sends {"id", "op", ...} through the Streamlit component channel; `handle_request` answers with
{"id", "success", "data", "error"} - the Flask envelope plus the request id.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import shutil
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from stock_entry.clock import now_ist
from stock_entry.history import StockNotFoundError
from stock_entry.market_data import MarketDataError
from stock_entry.rrg import FORMULAS, TIMEFRAMES, RrgError
from stock_entry.sector_breadth import BreadthError
from stock_entry.sector_stocks import AGAINST
from stock_entry.services import Services
from stock_entry.tickers import InvalidSymbolError, normalize_symbol
from stock_entry.ema_ribbon_backtest import results as ema_ribbon_results
from stock_entry.hh_hl import results as hh_hl_results
from stock_entry.ml.store import read_predictions
from stock_entry.desc_channel_backtest import results as desc_channel_results
from stock_entry.mri_zone_backtest import results as mri_zone_results
from stock_entry.mri_zone_weekly_backtest import results as mri_zone_weekly_results
from stock_entry.volume_profile import DEFAULT_RANGE, VolumeProfileError
from stock_entry.zone_news import NewsError, read_news, refresh_if_old
from stock_entry.zone_backtest import results as zone_results

logger = logging.getLogger(__name__)

BRIDGE_CLIENT = "api.streamlit.js"
MAX_ID_LENGTH = 64
PAGE_FILES = ("index.html", "app.js", "cards.js", "chart.js", "detail.js", "format.js", "market.js", "table.js", "theme.js", "winrate.js", "mrizonewinrate.js", "sweepviews.js", "mrizonestats.js", "descchannel.js", "tradestats.js", "mlrecord.js", "export.js", "chartzoom.js", "hhhl.js", "infotip.js", "overviewinfo.js", "gapup.js", "futureline.js", "fakeplot.js", "mrizones.js", "nestedzones.js", "zonenews.js", "newsstory.js", "stocknews.js", "columnfilter.js", "columnfiltermenu.js", "shell.js",
              "descchannelwinrate.js", "descchannelstats.js", "emaribbon.js", "emaribbonstats.js", "emaribbonwinrate.js", "mystocks.js",
              "columns.js", "channelviews.js", "swingviews.js", "views.js", "sections.js", "filters.js", "tvlogin.js", "dashboard.js", "dashboardstats.js", "rrg.js", "rrgmath.js", "volumeprofile.js", "volumeprofilecard.js",
              "styles.css", "layout.css", "list.css", "detail.css", "dashboard.css")


class BridgeError(Exception):
    """A request that cannot be served; the message is safe to show on the page."""


def _without_paths(services: Services, text: str | None) -> str | None:
    """Replace the server's file paths in a message with bare file names before visitors see it."""
    if not text:
        return text
    settings = services.settings
    paths = [getattr(settings, field.name) for field in fields(settings)]
    for path in sorted((p for p in paths if isinstance(p, Path)), key=lambda p: len(str(p)), reverse=True):
        text = text.replace(str(path), path.name)
    return text


def _progress(services: Services) -> dict[str, Any]:
    progress = services.scanner.progress()
    return {**progress, "error": _without_paths(services, progress.get("error"))}


def _cooldown_left(services: Services, now: datetime) -> float:
    """Seconds until another scan may start; 0 when one may start now."""
    progress = services.scanner.progress()
    try:
        finished = datetime.fromisoformat(progress["finished_at"])
    except (KeyError, TypeError, ValueError):
        return 0.0  # no scan has finished since the server started
    settings = services.settings
    cooldown = settings.failed_scan_cooldown_seconds if progress.get("error") else settings.scan_cooldown_seconds
    return max(0.0, cooldown - (now - finished).total_seconds())


def _scan(services: Services, request: dict[str, Any]) -> Any:
    return {"scan": services.store.load(), "progress": _progress(services)}


def _scan_status(services: Services, request: dict[str, Any]) -> Any:
    return {"progress": _progress(services)}


def _start_scan(services: Services, request: dict[str, Any]) -> Any:
    wait = _cooldown_left(services, now_ist())
    if wait > 0:
        minutes = math.ceil(wait / 60)
        raise BridgeError(f"A scan just finished. The next one can start in about {minutes} minute"
                          f"{'' if minutes == 1 else 's'}.")
    if not services.scanner.start():
        raise BridgeError("A scan is already running.")
    services.history.clear()
    return {"progress": _progress(services)}


def _tickers(services: Services, request: dict[str, Any]) -> Any:
    try:
        tickers = services.load_universe()
    except (FileNotFoundError, ValueError) as exc:
        raise BridgeError(_without_paths(services, str(exc)) or "The stock list could not be loaded.") from exc
    return [{"ticker": t.symbol, "name": t.name, "sector": t.sector} for t in tickers]


def _stock(services: Services, request: dict[str, Any]) -> Any:
    symbol = request.get("symbol")
    if not isinstance(symbol, str):
        raise BridgeError("Type a stock symbol, e.g. TCS or TCS.NS")
    try:
        normalized = normalize_symbol(symbol, services.settings.default_suffix)
        return services.history.get(services.fundamentals.enrich_one(services.known_ticker(normalized)))
    except (InvalidSymbolError, StockNotFoundError) as exc:
        raise BridgeError(str(exc)) from exc
    except MarketDataError as exc:
        logger.error("Price download failed for %s: %s", symbol[:30], exc)
        raise BridgeError("Could not reach Yahoo Finance. Try again in a minute.") from exc


def _stock_news(services: Services, request: dict[str, Any]) -> Any:
    """Latest news of one stock."""
    try:
        symbol = normalize_symbol(str(request.get("symbol") or ""), services.settings.default_suffix)
    except InvalidSymbolError as exc:
        raise BridgeError(str(exc)) from exc
    return services.stock_news.get(services.known_ticker(symbol))


def _zone_results(services: Services, request: dict[str, Any]) -> Any:
    """TBC Zone Entry win rate: summary, every replayed trade and the trade rules."""
    try:
        return zone_results(services.settings.zone_trades_path)
    except (OSError, ValueError, KeyError) as exc:
        logger.error("Could not read the Zone Entry results: %s", exc)
        raise BridgeError("The Zone Entry results could not be read.") from exc


def _desc_channel_results(services: Services, request: dict[str, Any]) -> Any:
    """High Liquidity (1D) win rate: every replayed L.E trade and the trade rules."""
    try:
        return desc_channel_results(services.settings.desc_channel_trades_path)
    except (OSError, ValueError, KeyError) as exc:
        logger.error("Could not read the High Liquidity results: %s", exc)
        raise BridgeError("The High Liquidity results could not be read.") from exc


def _mri_zone_weekly_results(services: Services, request: dict[str, Any]) -> Any:
    """Win rate of the weekly PV / SPV zones: the same shape as the daily one."""
    try:
        return mri_zone_weekly_results(services.settings.mri_zone_weekly_trades_path)
    except (OSError, ValueError, KeyError) as exc:
        logger.error("Could not read the weekly PV / SPV zone results: %s", exc)
        raise BridgeError("The weekly PV / SPV zone results could not be read.") from exc


def _mri_zone_results(services: Services, request: dict[str, Any]) -> Any:
    """Near PV / SPV Zone win rate: summary per list, every replayed trade and the trade rules."""
    try:
        return mri_zone_results(services.settings.mri_zone_trades_path)
    except (OSError, ValueError, KeyError) as exc:
        logger.error("Could not read the PV / SPV zone results: %s", exc)
        raise BridgeError("The PV / SPV zone results could not be read.") from exc


def _zone_news(services: Services, request: dict[str, Any]) -> Any:
    """Saved news of the stocks near a PV / SPV zone."""
    try:
        return read_news(services.settings.zone_news_path)
    except (OSError, ValueError) as exc:
        logger.error("Could not read the zone news: %s", exc)
        raise BridgeError("The news could not be read.") from exc


def _refresh_zone_news(services: Services, request: dict[str, Any]) -> Any:
    """Fetch the news now; the saved news when it is only minutes old."""
    try:
        return refresh_if_old(services.settings)
    except NewsError as exc:
        raise BridgeError(str(exc)) from exc
    except OSError as exc:
        logger.error("Could not save the zone news: %s", exc)
        raise BridgeError("The news could not be saved.") from exc


def _ema_ribbon_results(services: Services, request: dict[str, Any]) -> Any:
    """EMA Ribbon Crossover win rate: summary, comparison, per-stock table, every trade and the rules."""
    try:
        settings = services.settings
        return ema_ribbon_results(settings.ema_ribbon_trades_path, services.store.load(), settings)
    except (OSError, ValueError, KeyError) as exc:
        logger.error("Could not read the EMA ribbon results: %s", exc)
        raise BridgeError("The EMA ribbon results could not be read.") from exc


def _hh_hl(status_only: bool) -> Handler:
    def handler(services: Services, request: dict[str, Any]) -> Any:
        try:
            return hh_hl_results(services.settings.hh_hl_path, status_only)
        except (OSError, ValueError) as exc:
            logger.error("Could not read the HH/HL entries analysis: %s", exc)
            raise BridgeError("The HH/HL entries analysis could not be read.") from exc
    return handler


def _ml_predictions(services: Services, request: dict[str, Any]) -> Any:
    try:
        return read_predictions(services.settings.ml_predictions_path, services.settings.ml_live_path)
    except (OSError, ValueError) as exc:
        logger.error("Could not read the ML predictions: %s", exc)
        raise BridgeError("No ML predictions yet.") from exc


def _rrg(services: Services, request: dict[str, Any]) -> Any:
    """Sector indices against the Nifty 50 for the dashboard's rotation graph
    ("timeframe": weekly or daily, "formula": ratio or zscore)."""
    timeframe = request.get("timeframe") or TIMEFRAMES[0]
    formula = request.get("formula") or FORMULAS[0]
    if timeframe not in TIMEFRAMES:
        raise BridgeError(f"timeframe must be one of: {', '.join(TIMEFRAMES)}.")
    if formula not in FORMULAS:
        raise BridgeError(f"formula must be one of: {', '.join(FORMULAS)}.")
    try:
        return services.rrg.get(timeframe, formula)
    except MarketDataError as exc:
        logger.error("Index price download failed: %s", exc)
        raise BridgeError("Could not reach Yahoo Finance. Try again in a minute.") from exc
    except RrgError as exc:
        logger.error("Sector rotation graph: %s", exc)
        raise BridgeError(str(exc)) from exc


def _rrg_stocks(services: Services, request: dict[str, Any]) -> Any:
    """Member stocks of one sector index for its rotation graph ("sector", "timeframe", "formula", "against")."""
    try:
        return services.sector_stocks.get(
            str(request.get("sector") or ""), request.get("timeframe") or TIMEFRAMES[0],
            request.get("formula") or FORMULAS[0], request.get("against") or AGAINST[0])
    except ValueError as exc:
        raise BridgeError(f"{exc}.") from exc
    except MarketDataError as exc:
        logger.error("Sector stock price download failed: %s", exc)
        raise BridgeError("Could not reach Yahoo Finance. Try again in a minute.") from exc
    except (RrgError, BreadthError) as exc:
        logger.error("Sector stocks graph: %s", exc)
        raise BridgeError(str(exc)) from exc


def _volume_profile(services: Services, request: dict[str, Any]) -> Any:
    """Hourly Nifty futures bars with their volume profile ("range": 1M, 2M, 3M or 6M; "split": a date or nothing)."""
    try:
        return services.volume_profile.get(str(request.get("range") or DEFAULT_RANGE),
                                           str(request.get("split") or "") or None)
    except ValueError as exc:
        raise BridgeError(f"{exc}.") from exc
    except VolumeProfileError as exc:
        logger.error("Nifty volume profile: %s", exc)
        raise BridgeError(str(exc)) from exc


def _sector_breadth(services: Services, request: dict[str, Any]) -> Any:
    """Share of each sector index's member stocks above their 50- and 200-day average."""
    try:
        return services.sector_breadth.get()
    except MarketDataError as exc:
        logger.error("Sector member price download failed: %s", exc)
        raise BridgeError("Could not reach Yahoo Finance. Try again in a minute.") from exc
    except BreadthError as exc:
        logger.error("Sector breadth: %s", exc)
        raise BridgeError(str(exc)) from exc


def _tradingview(services: Services, request: dict[str, Any]) -> Any:
    """The public site is shared by every visitor, so a login typed there would be used for everyone."""
    raise BridgeError("Signing in to TradingView from the page only works in the local app. "
                      "On the live site set TV_USERNAME / TV_PASSWORD in the Streamlit secrets.")


Handler = Callable[[Services, dict[str, Any]], Any]
HANDLERS: dict[str, Handler] = {
    "scan": _scan, "scan_status": _scan_status, "start_scan": _start_scan, "tickers": _tickers, "stock": _stock,
    "tradingview": _tradingview, "tradingview_login": _tradingview, "tradingview_logout": _tradingview,
    "zone_results": _zone_results,
    "mri_zone_results": _mri_zone_results,
    "mri_zone_weekly_results": _mri_zone_weekly_results,
    "stock_news": _stock_news,
    "zone_news": _zone_news,
    "refresh_zone_news": _refresh_zone_news,
    "desc_channel_results": _desc_channel_results,
    "ema_ribbon_results": _ema_ribbon_results,
    "hh_hl_status": _hh_hl(status_only=True),
    "hh_hl_results": _hh_hl(status_only=False),
    "ml_predictions": _ml_predictions,
    "rrg": _rrg,
    "sector_breadth": _sector_breadth,
    "rrg_stocks": _rrg_stocks,
    "volume_profile": _volume_profile,
}


def request_id(request: Any) -> str | None:
    """The request's id when it has a usable one. The page uses it to match the reply to the call."""
    value = request.get("id") if isinstance(request, dict) else None
    return value if isinstance(value, str) and 0 < len(value) <= MAX_ID_LENGTH else None


def is_new_request(request: Any, handled: Any) -> bool:
    """True for a request to serve now. Streamlit shows the page's last request again on every rerun,
    so one that was already served - or has no usable id to match a reply to - must be skipped."""
    return request_id(request) is not None and request != handled


def _reply(request: Any, data: Any = None, error: str | None = None) -> dict[str, Any]:
    return {"id": request_id(request), "success": error is None, "data": data, "error": error}


def handle_request(services: Services, request: Any) -> dict[str, Any]:
    """Serve one request from the page. Never raises: every failure becomes an error envelope."""
    op = request.get("op") if isinstance(request, dict) else None
    handler = HANDLERS.get(op) if isinstance(op, str) else None
    if handler is None:
        return _reply(request, error="Unknown request from the page. Reload the page and try again.")
    try:
        return _reply(request, data=handler(services, request))
    except BridgeError as exc:
        return _reply(request, error=str(exc))
    except Exception:
        logger.exception("Unhandled error serving %s", op)
        return _reply(request, error="Something went wrong on the server. See the server log.")


# ES module imports between page files, e.g. from "./format.js"
_RELATIVE_IMPORT = re.compile(r'(from\s+"\./[\w.-]+\.js)(")')
# <script src="app.js"> / <link href="styles.css"> once "/static/" is removed
_ASSET_LINK = re.compile(r'((?:src|href)="[\w.-]+\.(?:js|css))(")')


def page_fingerprint(web_dir: Path) -> str:
    """Short hash of the page files: it changes whenever a deploy changes the page."""
    digest = hashlib.sha256()
    for name in (*PAGE_FILES, BRIDGE_CLIENT):
        path = web_dir / name
        digest.update(name.encode())
        digest.update(path.read_bytes() if path.is_file() else b"")
    return digest.hexdigest()[:12]


def code_fingerprint(package_dir: Path | None = None) -> str:
    """Short hash of the app's Python code: it changes whenever a deploy changes stock_entry/*.py."""
    package_dir = package_dir or Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for path in sorted(package_dir.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def build_component_dir(web_dir: Path, target: Path, version: str | None = None) -> Path:
    """Copy the page into `target` as a Streamlit component: relative asset links and the bridge api.js.

    With `version`, asset links and module imports get "?v=<version>", so a browser never mixes files it
    cached from an older deploy with new ones (Streamlit serves component files as cacheable).
    """
    missing = [name for name in (*PAGE_FILES, BRIDGE_CLIENT) if not (web_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Web page files missing from {web_dir}: {', '.join(missing)}")
    target.mkdir(parents=True, exist_ok=True)
    for name in PAGE_FILES:
        shutil.copyfile(web_dir / name, target / name)
    shutil.copyfile(web_dir / BRIDGE_CLIENT, target / "api.js")
    index = (target / "index.html").read_text(encoding="utf-8").replace("/static/", "")
    if version:
        tag = rf"\1?v={version}\2"
        index = _ASSET_LINK.sub(tag, index)
        for script in [target / name for name in (*PAGE_FILES, "api.js") if name.endswith(".js")]:
            script.write_text(_RELATIVE_IMPORT.sub(tag, script.read_text(encoding="utf-8")), encoding="utf-8")
    (target / "index.html").write_text(index, encoding="utf-8")
    return target
