"""Entry and exit ideas for the EMA Ribbon Crossover, measured next to the plain signal: not part of it.

Each entry idea is a yes / no per bar, known at that bar's close (no look-ahead); the backtest saves it for
the signal day of every trade. Each exit idea is another sell rule for the same buy.

  weekly  the 10-week EMA of the close is above the 20-week EMA, the running week counted up to that day
  slope   the 20 EMA and the 50 EMA are both above their value SLOPE_SESSIONS sessions earlier
  market  the market is above its own 50 EMA. No index is stored, so "the market" is the equal-weight
          average of the daily changes of every replayed stock
  volume  the day's volume is above the average of the VOLUME_SESSIONS sessions before it

  stop50   the usual sell rule, or earlier: the first close under the 50 EMA of the signal day
  trail20  the first close under the 20 EMA, in place of the usual sell rule
"""
from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

FAST, MID, SLOW = 10, 20, 50          # EMA lengths, as in stock_entry/ema_ribbon.py
SLOPE_SESSIONS = 10
VOLUME_SESSIONS = 20
WEEK = "W-FRI"
ENTRY_IDEAS = ("weekly", "slope", "market", "volume")
EXIT_IDEAS = ("stop50", "trail20")


def _ema(values: pd.Series, span: int) -> pd.Series:
    return values.astype(float).ewm(span=span, adjust=False).mean()


def weekly_up(dates: pd.Series, close: pd.Series) -> np.ndarray:
    """Per day: weekly EMA FAST above weekly EMA MID, where the running week's close is that day's close."""
    weeks = pd.to_datetime(dates).dt.to_period(WEEK).reset_index(drop=True)
    close = close.astype(float).reset_index(drop=True)
    finished = close.groupby(weeks).last()                       # the close of every week, oldest first
    values = {}
    for span in (FAST, MID):
        before = weeks.map(_ema(finished, span).shift(1))        # the EMA up to the week before
        alpha = 2 / (span + 1)
        values[span] = (alpha * close + (1 - alpha) * before).where(before.notna(), close)
    return (values[FAST] > values[MID]).to_numpy()


def slope_up(emas: Mapping[int, np.ndarray]) -> np.ndarray:
    """Per day: the MID and the SLOW EMA are both above their value SLOPE_SESSIONS sessions earlier."""
    rising = np.ones(len(emas[MID]), dtype=bool)
    for span in (MID, SLOW):
        line = pd.Series(emas[span])
        rising &= (line > line.shift(SLOPE_SESSIONS)).to_numpy()
    return rising


def volume_up(volume: pd.Series) -> np.ndarray:
    """Per day: volume above the average of the VOLUME_SESSIONS sessions before it."""
    volume = volume.astype(float).reset_index(drop=True)
    usual = volume.shift(1).rolling(VOLUME_SESSIONS).mean()
    return (volume > usual).fillna(False).to_numpy()


def market_up(closes: pd.DataFrame) -> pd.Series:
    """Per date: the equal-weight market (average daily change of the columns of `closes`) above its SLOW EMA."""
    index = (1 + closes.pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod()
    return index > _ema(index, SLOW)


def exit_bars(close: np.ndarray, emas: Mapping[int, np.ndarray], below: np.ndarray, day: int,
              buy: int) -> dict[str, int | None]:
    """Per exit idea, the bar whose close triggers the sale of the trade signalled on `day` and bought on
    `buy` (None: not yet). `below`: the usual sell rule, per bar."""
    rules = {"stop50": below | (close < emas[SLOW][day]), "trail20": close < emas[MID]}
    found: dict[str, int | None] = {}
    for name, rule in rules.items():
        later = np.flatnonzero(rule[buy:])
        found[name] = buy + int(later[0]) if len(later) else None
    return found
