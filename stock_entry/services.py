"""Builds the objects both front doors share: the Flask API (app.py) and the Streamlit bridge (bridge.py)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import partial
from typing import Callable

import pandas as pd

from stock_entry import gap_up, zone_flags, zone_news
from stock_entry.config import Settings
from stock_entry.daily_store import DailyBarStore
from stock_entry.fundamentals import FetchOne, FundamentalsService, fetch_from_yahoo
from stock_entry.history import HistoryService
from stock_entry.market_data import download_history
from stock_entry.rrg import RrgService
from stock_entry.scanner import Scanner
from stock_entry.sector_breadth import SectorBreadthService
from stock_entry.sector_caps import MarketCapStore, fetch_market_cap_cr
from stock_entry.sector_stocks import SectorStocksService
from stock_entry.stock_news import StockNews, no_feed
from stock_entry.store import ScanStore
from stock_entry.sweep import job as sweep_job
from stock_entry.tickers import Ticker
from stock_entry.tickers import load_universe as read_universe
from stock_entry.tv_login import TradingViewLogin
from stock_entry.two_hour_csv import CsvFirstTwoHourBars, CsvTwoHourBars
from stock_entry.volume_profile import FetchHourly, VolumeProfileService, no_hourly_bars

Fetch = Callable[[list[str]], dict[str, pd.DataFrame]]
logger = logging.getLogger(__name__)


def after_scan_steps(daily_store: DailyBarStore, settings: Settings) -> Callable[[], None]:
    """What runs once a scan is saved: write the daily bars, then the steps that need every stock's bars
    together (the market state of the Positive Gap-Up Screener, the warning flags and the news of the Near PV / SPV Zone list)."""
    def steps() -> None:
        daily_store.save()
        try:
            gap_up.run(settings)
        except Exception:   # the scan itself is saved; only the market state of the gap-up list is missing
            logger.exception("Gap-up market state failed")
        try:
            zone_flags.run(settings)
        except Exception:   # likewise: only the flags of the Near PV / SPV Zone list are missing
            logger.exception("Zone warning flags failed")
        try:
            zone_news.refresh(settings)
        except Exception:   # the news saved before stays
            logger.exception("Zone news failed")
        if settings.two_hour_csv_path.is_file():   # the Liquidity Sweep list needs the 2-hour bars
            sweep_job.safe_run(settings)
    return steps


@dataclass(frozen=True)
class Services:
    settings: Settings
    load_universe: Callable[[], list[Ticker]]
    store: ScanStore
    fundamentals: FundamentalsService
    scanner: Scanner
    history: HistoryService
    rrg: RrgService
    sector_breadth: SectorBreadthService
    sector_stocks: SectorStocksService
    stock_news: StockNews
    volume_profile: VolumeProfileService
    tv_login: TradingViewLogin | None = None   # None when tests pass their own bars

    def known_ticker(self, symbol: str) -> Ticker:
        """The ticker with its name / sector when listed; a bare one otherwise."""
        try:
            return next((ticker for ticker in self.load_universe() if ticker.symbol == symbol), Ticker(symbol))
        except (FileNotFoundError, ValueError):
            return Ticker(symbol)  # the single-stock view still works without a ticker list


def _two_hour_fetch(settings: Settings) -> TradingViewLogin:
    """2-hour bars from TradingView only: TV_USERNAME / TV_PASSWORD at start, or a login typed into the
    page later. A stock TradingView does not return gets empty 2-hour swing fields; without a login every
    stock does."""
    return TradingViewLogin(n_bars=settings.swing_bars)


def build_services(settings: Settings, fetch: Fetch | None = None,
                   fetch_fundamentals: FetchOne | None = None, swing_fetch: Fetch | None = None,
                   tv_login: TradingViewLogin | None = None,
                   hourly_fetch: FetchHourly | None = None) -> Services:
    """`fetch` (symbols -> {symbol: daily bars}), `swing_fetch` (symbols -> {symbol: 2-hour bars}) and
    `fetch_fundamentals` can be replaced in tests. Passing `fetch` without `swing_fetch` turns the
    2-hour swing scan off, so tests never reach TradingView by accident. `tv_login` (tests) replaces the
    TradingView login built from the environment; `hourly_fetch` (tests) its 1-hour bars."""
    if tv_login is None and swing_fetch is None and fetch is None:
        tv_login = _two_hour_fetch(settings)
    swing_fetch = tv_login if tv_login is not None else swing_fetch
    if fetch is None and settings.two_hour_csv_path.is_file():
        # The notebook's bars first; TradingView only for the stocks the file does not list.
        swing_fetch = CsvFirstTwoHourBars(CsvTwoHourBars(settings.two_hour_csv_path), swing_fetch)
    # The re-ask for stocks a batch dropped makes one attempt only: those are often delisted symbols.
    refetch = fetch or partial(download_history, period=settings.history_period, interval=settings.interval,
                               attempts=1)
    daily_store = None
    if fetch is None:
        daily_store = DailyBarStore(
            settings.daily_bars_path,
            lambda symbols, period: download_history(symbols, period=period, interval=settings.interval),
            settings.history_period, settings.daily_keep_bars)
    fetch = fetch or daily_store
    load_universe = partial(read_universe, (settings.universe_path, settings.tickers_path),
                            settings.default_suffix, settings.excluded_sectors, settings.exclude_banks,
                            settings.exclude_financials)
    store = ScanStore(settings.scan_path)
    fundamentals = FundamentalsService(settings.fundamentals_path, fetch_fundamentals or fetch_from_yahoo,
                                       settings.fundamentals_max_age_days, settings.fundamentals_workers)
    scanner = Scanner(load_universe, fetch, store, settings.batch_size, settings.max_failed_share,
                      enrich=fundamentals.enrich, refetch=refetch, swing_fetch=swing_fetch,
                      after_scan=after_scan_steps(daily_store, settings) if daily_store is not None else None)
    history = HistoryService(fetch, settings.history_cache_seconds, settings.detail_rows,
                             swing_fetch=swing_fetch, swing_points=settings.swing_detail_points,
                             two_hour_rows=settings.two_hour_detail_rows,
                             daily_rows=settings.daily_detail_rows)
    # Index prices are not kept in the daily-bar file of the stocks: a plain download, or the test's fetch.
    rrg_fetch = partial(download_history, period=settings.rrg_period, interval="1d") if daily_store is not None else fetch
    rrg = RrgService(rrg_fetch, settings.rrg_cache_seconds)
    sector_breadth = SectorBreadthService(rrg_fetch, settings.sector_members_path, settings.rrg_cache_seconds)
    # In tests (a `fetch` was given) Yahoo is not asked: only the caps already in the file are used.
    sector_caps = MarketCapStore(settings.sector_caps_path, fetch_market_cap_cr if daily_store is not None else (lambda symbol: None),
                                 settings.fundamentals_max_age_days, settings.fundamentals_workers)
    sector_stocks = SectorStocksService(rrg_fetch, settings.sector_members_path, settings.rrg_cache_seconds, caps=sector_caps.get)
    hourly_fetch = hourly_fetch or (tv_login.hourly if tv_login is not None else no_hourly_bars)
    volume_profile = VolumeProfileService(hourly_fetch, settings.volume_profile_cache_seconds)
    return Services(settings=settings, volume_profile=volume_profile, load_universe=load_universe, store=store, fundamentals=fundamentals,
                    scanner=scanner, history=history, rrg=rrg, sector_breadth=sector_breadth, sector_stocks=sector_stocks,
                    stock_news=StockNews(settings, zone_news.get_feed if daily_store is not None else no_feed), tv_login=tv_login)
