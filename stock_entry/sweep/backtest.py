"""Trades of the liquidity sweep engine over the stored bars, and their totals.

The trades come from the same `evaluate` the scan uses, so there is one set of rules. A trade is a bullish
setup whose entry was filled. Results are in R (the planned risk of a share) and in rupees after charges
and slippage. About 500 two-hour bars a stock is a short history: few trades, read the totals with care.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from stock_entry.sweep.config import STOP_LOSS_HIT, TARGET_REACHED, TIME_EXIT, TRADE_ACTIVE, SweepConfig
from stock_entry.sweep.machine import Evaluation
from stock_entry.sweep.risk import net_result
from stock_entry.swings import bar_time

TRADE_COLUMNS = ["ticker", "sweep_at", "level", "sweep_low", "entry_at", "entry", "fill", "stop", "target_1", "target_2",
                 "quantity", "state", "outcome", "t1_hit", "exit_at", "exit_price", "result_r", "net_rupees", "warning_at"]
R_DECIMALS = 2


def trades_of(ticker: str, evaluation: Evaluation, config: SweepConfig) -> list[dict[str, Any]]:
    when = lambda index: None if index is None else bar_time(evaluation.bars["Date"].iloc[index])   # noqa: E731
    rows = []
    for setup in evaluation.setups:
        if setup.entry_index is None:
            continue
        closed = setup.exit_price is not None
        risk = setup.entry - setup.stop
        rows.append({
            "ticker": ticker, "sweep_at": when(setup.sweep_index), "level": round(setup.level, 2),
            "sweep_low": round(setup.sweep_price, 2), "entry_at": when(setup.entry_index), "entry": round(setup.entry, 2),
            "fill": round(setup.fill, 2), "stop": round(setup.stop, 2), "target_1": round(setup.target_1, 2),
            "target_2": round(setup.target_2, 2), "quantity": setup.quantity, "state": setup.state, "outcome": setup.outcome,
            "t1_hit": setup.t1_index is not None, "exit_at": when(setup.exit_index),
            "exit_price": round(setup.exit_price, 2) if closed else None,
            "result_r": round((setup.exit_price - setup.fill) / risk, R_DECIMALS) if closed and risk > 0 else None,
            "net_rupees": net_result(setup.fill, setup.exit_price, setup.quantity or 0, config) if closed else None,
            "warning_at": when(setup.warning_index),
        })
    return rows


def totals(trades: pd.DataFrame) -> dict[str, Any]:
    """Counts and averages of the closed trades; win = a positive result in rupees after costs."""
    closed = trades[trades["state"].isin([TARGET_REACHED, STOP_LOSS_HIT, TIME_EXIT])] if len(trades) else trades
    wins = int((closed["net_rupees"] > 0).sum()) if len(closed) else 0
    return {
        "trades": int(len(trades)), "open": int((trades["state"] == TRADE_ACTIVE).sum()) if len(trades) else 0,
        "closed": int(len(closed)), "wins": wins, "losses": int(len(closed)) - wins,
        "win_pct": round(wins / len(closed) * 100, 1) if len(closed) else None,
        "avg_r": round(float(closed["result_r"].mean()), R_DECIMALS) if len(closed) else None,
        "net_rupees": round(float(closed["net_rupees"].sum()), 2) if len(closed) else 0.0,
        "targets": int((closed["state"] == TARGET_REACHED).sum()) if len(closed) else 0,
        "stops": int((closed["state"] == STOP_LOSS_HIT).sum()) if len(closed) else 0,
        "time_exits": int((closed["state"] == TIME_EXIT).sum()) if len(closed) else 0,
    }
