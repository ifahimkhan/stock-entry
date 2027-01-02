"""Application settings. Override host/port with the STOCK_ENTRY_HOST / STOCK_ENTRY_PORT env vars."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 8765  # not 5000: Windows reserves port 5000 for a system service on this machine


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"          # local only: do not expose this server to the network
    port: int = DEFAULT_PORT
    # Stock list (ticker, name, market cap in crore, debt/equity, sector), used when present.
    universe_path: Path = PROJECT_ROOT / "Final_data_greater_1000_debt_0.02.csv"
    tickers_path: Path = PROJECT_ROOT / "tickers.csv"   # fallback list; also supplies company names
    scan_path: Path = PROJECT_ROOT / "data" / "scan_latest.json"
    web_dir: Path = PROJECT_ROOT / "web"
    fundamentals_path: Path = PROJECT_ROOT / "data" / "fundamentals.json"
    fundamentals_max_age_days: int = 7   # market cap / debt are re-fetched from Yahoo after this
    fundamentals_workers: int = 6        # parallel Yahoo requests while fetching them
    history_period: str = "2y"       # price history per stock; swing structure (50) and EMA 200 need long history
    interval: str = "1d"
    # Daily bars kept on disk: the first run downloads `history_period`, later runs only the missing days,
    # adding them and dropping the same number of oldest days (latest `daily_keep_bars` per stock).
    daily_bars_path: Path = PROJECT_ROOT / "data" / "daily_bars.csv"
    # Muhurat sessions missing from the daily bars (stock_entry/special_sessions.py)
    special_sessions_path: Path = PROJECT_ROOT / "data" / "special_sessions.csv"
    daily_keep_bars: int = 500
    # TBC Zone Entry trades replayed and scored for the win rate (python -m stock_entry.zone_backtest)
    zone_trades_path: Path = PROJECT_ROOT / "data" / "zone_entry_trades.csv"
    # Near PV / SPV Zone trades replayed and scored for the win rate (python -m stock_entry.mri_zone_backtest)
    mri_zone_trades_path: Path = PROJECT_ROOT / "data" / "mri_zone_trades.csv"
    # ... and those of the weekly zones (python -m stock_entry.mri_zone_weekly_backtest)
    mri_zone_weekly_trades_path: Path = PROJECT_ROOT / "data" / "mri_zone_weekly_trades.csv"
    # News of the stocks near a PV / SPV zone (python -m stock_entry.zone_news)
    zone_news_path: Path = PROJECT_ROOT / "data" / "zone_news.json"
    # High Liquidity (1D) L.E entries replayed and scored (python -m stock_entry.desc_channel_backtest)
    desc_channel_trades_path: Path = PROJECT_ROOT / "data" / "desc_channel_trades.csv"
    # EMA Ribbon Crossover trades replayed and scored for the win rate (python -m stock_entry.ema_ribbon_backtest)
    ema_ribbon_trades_path: Path = PROJECT_ROOT / "data" / "ema_ribbon_trades.csv"
    hh_hl_path: Path = PROJECT_ROOT / "data" / "hh_hl_entries.json"   # written by analysis/hh_hl_entries.py
    # Today's ML scores, written on this machine by python -m stock_entry.ml.predict_job
    ml_predictions_path: Path = PROJECT_ROOT / "data" / "ml_predictions.json"
    # The stocks the ML Prediction list showed each day, and how they did (python -m stock_entry.ml.live_record)
    ml_history_path: Path = PROJECT_ROOT / "data" / "ml_history.csv"
    ml_live_path: Path = PROJECT_ROOT / "data" / "ml_live.json"
    # Swing scan (TradingView.ipynb): TradingView 2-hour bars (TV_USERNAME / TV_PASSWORD), latest 500.
    swing_bars: int = 500            # same as the notebook's n_bars
    swing_detail_points: int = 30    # swing points listed in the single-stock view
    two_hour_detail_rows: int = 120  # every 2-hour bar (about 30 sessions) in the single-stock table
    daily_detail_rows: int = 500     # every daily bar (all the daily swings use) in the single-stock table
    # 2-hour bars written by the TradingView.ipynb loop. When present they are used first; stocks missing
    # from it (the notebook skips financial stocks) still come from TradingView.
    two_hour_csv_path: Path = PROJECT_ROOT / "TBC_all_stocks_bars.csv"
    batch_size: int = 40             # tickers per yfinance request
    max_failed_share: float = 0.25   # if more stocks than this return no data, keep the previous scan
    default_suffix: str = ".NS"      # appended to symbols typed without an exchange suffix
    excluded_sectors: tuple[str, ...] = ()
    exclude_banks: bool = True              # banks are left out (stock_entry.tickers.is_bank)
    exclude_financials: bool = True         # ... and financial and insurance companies (tickers.is_financial)
    history_cache_seconds: int = 600
    # Sector rotation graph (stock_entry.rrg): index prices from Yahoo, weekly closes of this much history
    rrg_period: str = "2y"
    rrg_cache_seconds: int = 3600
    # Nifty hourly chart with Volume Profile (stock_entry.volume_profile): the running hour moves, so minutes only
    volume_profile_cache_seconds: int = 300
    # Sector breadth (stock_entry.sector_breadth): members of the NSE sector indices, from the NSE's lists
    sector_members_path: Path = PROJECT_ROOT / "data" / "sector_members.csv"
    sector_caps_path: Path = PROJECT_ROOT / "data" / "sector_caps.json"   # market cap of the sector member stocks
    detail_rows: int = 252           # daily bars returned for the single-stock view: 12 months, the longest chart period
    # Streamlit (public) only: how soon a visitor may start another scan. Prices are daily, so a
    # fresh scan rarely changes, and back-to-back scans get the server rate-limited by Yahoo.
    scan_cooldown_seconds: int = 600
    failed_scan_cooldown_seconds: int = 60


def load_settings() -> Settings:
    port_text = os.environ.get("STOCK_ENTRY_PORT", str(DEFAULT_PORT))
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise ValueError(f"STOCK_ENTRY_PORT must be a port number between 1 and 65535, got {port_text!r}")
    return Settings(host=os.environ.get("STOCK_ENTRY_HOST", "127.0.0.1"), port=int(port_text))
