"""The trade of a Near PV / SPV Zone signal: bought in two halves inside the zone.

- Entry 1: half the money at the high of the zone. Entry 2: the other half at its middle.
- The orders stand from the session after the signal. An order fills on a day whose low reaches its price, at
  the open when the day opens below it. Entry 1 not reached within MAX_SESSIONS sessions: "unfilled", no trade.
  Once entry 1 is bought, the order of entry 2 stands until the trade ends.
- Target: TARGET above the average price paid so far; everything is sold there. Stop: STOP below the zone's low.
- A day that reaches the stop is a loss, whatever else it reached. A day that buys below its open cannot win: its
  high may have come before the buy. A day that opens beyond a level fills at that open.
- On the careful side: when the day entry 1 is reached opens under the stop, both halves count as bought at their
  orders and sold at that open, a loss, though a real order would have been filled at the open.
- "timeout": neither level within MAX_SESSIONS sessions after entry 1, sold at that close. "open": still running.
  "waiting": not bought yet, the order still stands.

return_pct is on the full planned money: when only entry 1 was bought, the other half earned nothing.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from stock_entry.zone_backtest import MAX_SESSIONS

TARGET = 0.03                     # win: a daily high this far above the average price paid
STOP = 0.02                       # loss: a daily low this far below the low of the zone
PERCENT = 100.0
PRICE_DECIMALS = 2
UNFILLED, WAITING = "unfilled", "waiting"
Bars = list[tuple[float, float, float, float]]


def _average(paid: tuple[float, ...]) -> float:
    """The average price of equal amounts of money spent at each of the prices `paid`."""
    return len(paid) / sum(1 / price for price in paid)


def _walk(bars: Bars, orders: tuple[float, float], stop: float, target: float,
          max_sessions: int) -> tuple[str, float, int, tuple[float, ...]]:
    """(outcome, exit price, position of the exit bar, prices paid). `bars` start on the day entry 1 fills."""
    paid: tuple[float, ...] = ()
    for at, (opening, high, low, _) in enumerate(bars[:max_sessions + 1]):
        if not paid and opening <= stop:                       # opens under the stop: both orders count as bought
            return "loss", opening, at, orders
        if paid and opening <= stop:
            return "loss", opening, at, paid
        if paid and opening >= _average(paid) * (1 + target):
            return "win", opening, at, paid
        bought = tuple(min(opening, order) for order in orders[len(paid):] if low <= order)
        at_open = all(price == opening for price in bought)
        paid = (*paid, *bought)
        if low <= stop:
            return "loss", stop, at, paid
        if at_open and high >= _average(paid) * (1 + target):
            return "win", _average(paid) * (1 + target), at, paid
    last = min(len(bars) - 1, max_sessions)
    return "timeout" if len(bars) > max_sessions else "open", bars[last][3], last, paid


def score_entries(frame: pd.DataFrame, day: int, zone_high: float, zone_low: float, target: float = TARGET,
                  stop: float = STOP, max_sessions: int = MAX_SESSIONS) -> dict[str, Any]:
    """The trade of the signal on bar `day` of `frame` (Date, Open, High, Low, Close; oldest first, no gaps).
    `closed_on`: the position of the bar that freed the stock for its next trade, len(frame) while it runs."""
    orders, down = (zone_high, (zone_high + zone_low) / 2), zone_low * (1 - stop)
    after = frame.iloc[day + 1:day + 2 + 2 * max_sessions]
    bars: Bars = list(after[["Open", "High", "Low", "Close"]].astype(float).itertuples(index=False, name=None))
    first = next((at for at, bar in enumerate(bars[:max_sessions]) if bar[2] <= zone_high), None)
    if first is None:
        ended = len(bars) >= max_sessions
        return {"entry_at": None, "entry_1": None, "entry_2": None, "entry": None, "target": None,
                "stop": round(down, PRICE_DECIMALS), "outcome": UNFILLED if ended else WAITING, "exit_at": None, "exit": None,
                "return_pct": None, "sessions": None, "closed_on": day + max_sessions if ended else len(frame)}
    outcome, price, held, paid = _walk(bars[first:], orders, down, target, max_sessions)
    average, last = _average(paid), day + 1 + first + held
    return {"entry_at": after["Date"].iloc[first], "entry_1": round(paid[0], PRICE_DECIMALS),
            "entry_2": round(paid[1], PRICE_DECIMALS) if len(paid) > 1 else None, "entry": round(average, PRICE_DECIMALS),
            "target": round(average * (1 + target), PRICE_DECIMALS), "stop": round(down, PRICE_DECIMALS),
            "outcome": outcome, "exit_at": frame["Date"].iloc[last], "exit": round(price, PRICE_DECIMALS),
            "return_pct": round((price / average - 1) * PERCENT * len(paid) / len(orders), PRICE_DECIMALS),
            "sessions": held, "closed_on": len(frame) if outcome == "open" else last}
