"""Stop, targets and quantity of a long trade. Pure arithmetic: no bars are read here."""
from __future__ import annotations

import math
from typing import Any

from stock_entry.sweep.config import SweepConfig

PRICE_DECIMALS = 2


def stop_price(sweep_low: float, atr: float, config: SweepConfig) -> float:
    """Stop under the sweep low: by a share of the ATR, or by a share of the price when the ATR is not known."""
    buffer = config.stop_buffer_atr * atr if math.isfinite(atr) and atr > 0 else sweep_low * config.stop_buffer_pct / 100.0
    return sweep_low - buffer


def entry_price(gap_lower: float, gap_upper: float, config: SweepConfig) -> float:
    return gap_upper - (gap_upper - gap_lower) * config.entry_retrace_pct / 100.0


def position_size(entry: float, stop: float, config: SweepConfig) -> dict[str, Any]:
    """Shares to buy so that a stop-out costs no more than the risk budget, charges and slippage included,
    and the purchase fits the capital. quantity 0 comes with the reason."""
    risk = entry - stop
    if not (math.isfinite(entry) and math.isfinite(stop)) or risk <= 0 or entry <= 0:
        return {"quantity": 0, "risk_per_share": None, "cost_per_share": None, "capital_used": 0.0,
                "planned_loss": 0.0, "note": "The stop is not below the entry."}
    side = (config.charges_pct_side + config.slippage_pct_side) / 100.0
    costs = (entry + stop) * side                       # buying at the entry, selling at the stop
    gap = entry * config.gap_risk_pct / 100.0
    per_share = risk + costs + gap
    by_risk = math.floor(config.max_risk / per_share)
    by_capital = math.floor(config.capital / (entry * (1 + side)))
    quantity = max(min(by_risk, by_capital), 0)
    note = None
    if quantity == 0:
        note = ("One share costs more than the capital." if by_capital == 0
                else "The risk of one share is above the risk budget.")
    elif by_capital < by_risk:
        note = "Quantity limited by the capital, not by the risk budget."
    return {"quantity": int(quantity), "risk_per_share": round(risk, PRICE_DECIMALS),
            "cost_per_share": round(costs + gap, PRICE_DECIMALS),
            "capital_used": round(quantity * entry * (1 + side), PRICE_DECIMALS),
            "planned_loss": round(quantity * per_share, PRICE_DECIMALS), "note": note}


def trade_plan(gap_lower: float, gap_upper: float, sweep_low: float, atr: float, config: SweepConfig) -> dict[str, float]:
    entry = entry_price(gap_lower, gap_upper, config)
    stop = stop_price(sweep_low, atr, config)
    risk = entry - stop
    return {"entry": entry, "stop": stop, "risk": risk,
            "target_1": entry + config.target_1_r * risk, "target_2": entry + config.target_2_r * risk}


def net_result(fill: float, exit_price: float, quantity: int, config: SweepConfig) -> float:
    """Rupees won or lost on a closed long trade, after charges and slippage on both sides."""
    side = (config.charges_pct_side + config.slippage_pct_side) / 100.0
    return round(quantity * ((exit_price - fill) - (fill + exit_price) * side), PRICE_DECIMALS)
