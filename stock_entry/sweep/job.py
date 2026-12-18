"""Liquidity sweep fields of the saved scan, and the trades file.

    python -m stock_entry.sweep.job      (about half a minute; no downloads)

Reads data/daily_bars.csv and TBC_all_stocks_bars.csv, writes the `sw_` fields of every stock into
data/scan_latest.json and every past trade into data/sweep_trades.csv. The daily scan and the 2-hour
update call it, so the list follows both.
"""
from __future__ import annotations

import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from stock_entry.clock import now_ist
from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.store import ScanStore
from stock_entry.sweep.backtest import TRADE_COLUMNS, totals, trades_of
from stock_entry.sweep.config import NO_SETUP, SweepConfig
from stock_entry.sweep.events import clean_bars, completed_bars
from stock_entry.sweep.machine import evaluate
from stock_entry.sweep.summary import empty_fields, scan_fields
from stock_entry.two_hour_csv import read_bars

logger = logging.getLogger(__name__)
NO_BARS = "No 2-hour bars for this stock."
TRADES_FILE = "sweep_trades.csv"


def trades_path(settings: Settings) -> Path:
    """Next to the saved scan (data/sweep_trades.csv), so a scan kept elsewhere keeps its trades with it."""
    return settings.scan_path.parent / TRADES_FILE


def stock_result(ticker: str, daily: pd.DataFrame | None, two_hour: pd.DataFrame | None, config: SweepConfig,
                 now: datetime) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(scan fields, trades) of one stock. Only finished 2-hour bars are read."""
    if two_hour is None or len(two_hour) == 0:
        return empty_fields(NO_BARS), []
    finished = completed_bars(clean_bars(two_hour), now, config.session_close)
    evaluation = evaluate(daily, finished, config)
    return scan_fields(evaluation, config), trades_of(ticker, evaluation, config)


def apply_to_scan(scan: dict[str, Any], daily: dict[str, pd.DataFrame], two_hour: dict[str, pd.DataFrame],
                  config: SweepConfig, now: datetime) -> tuple[dict[str, Any], pd.DataFrame]:
    """A new scan whose rows carry the sweep fields, and the trades of every stock. One stock that fails
    gets empty fields: the others are still written."""
    rows, trades = [], []
    for row in scan["rows"]:
        ticker = row["ticker"]
        try:
            fields, found = stock_result(ticker, daily.get(ticker), two_hour.get(ticker), config, now)
        except Exception:
            logger.exception("Liquidity sweep failed for %s", ticker)
            fields, found = empty_fields("The sweep check failed for this stock."), []
        rows.append({**row, **fields})
        trades.extend(found)
    return {**scan, "rows": rows}, pd.DataFrame(trades, columns=TRADE_COLUMNS)


def run(settings: Settings, config: SweepConfig | None = None, now: datetime | None = None) -> int:
    config = config or SweepConfig()
    store = ScanStore(settings.scan_path)
    scan = store.load()
    if scan is None:
        logger.error("No saved scan at %s: run a scan first", settings.scan_path)
        return 1
    if not settings.two_hour_csv_path.is_file():
        logger.error("%s not found: the liquidity sweep needs the 2-hour bars", settings.two_hour_csv_path)
        return 1
    daily = read_store(settings.daily_bars_path) if settings.daily_bars_path.is_file() else {}
    updated, trades = apply_to_scan(scan, daily, read_bars(settings.two_hour_csv_path), config, now or now_ist())
    store.save(updated)
    trades.to_csv(trades_path(settings), index=False)
    states = Counter(row["sw_state"] for row in updated["rows"] if row["sw_state"] != NO_SETUP)
    logger.info("Liquidity sweep: %s; past trades %s", dict(states) or "no setup", totals(trades))
    return 0


def safe_run(settings: Settings) -> None:
    """For the steps after a scan: the scan is already saved, so a failure here only leaves the list as it was."""
    try:
        run(settings)
    except Exception:
        logger.exception("Liquidity sweep step failed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
