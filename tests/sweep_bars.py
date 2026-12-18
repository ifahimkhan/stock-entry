"""Synthetic bars for the liquidity sweep tests: a hand-made 2-hour path with one clean bullish setup."""
from __future__ import annotations

import pandas as pd

from stock_entry.sweep.config import SweepConfig

SLOTS = ("09:15", "11:15", "13:15", "15:15")
START = "2026-03-02"
# Small swings and a short ATR keep the hand-made path short; every other value is the default.
CONFIG = SweepConfig(swing_left=2, swing_right=2, atr_length=5, volume_min_samples=2, volume_window=5)
Bar = tuple[float, float, float, float]   # open, high, low, close

FLAT: list[Bar] = [(100, 100.5, 99.5, 100)] * 8
# a swing low at 97 (index 10), then a swing high at 103 (index 14), then a drift back down
SWINGS: list[Bar] = [(100, 100.2, 98.5, 99), (99, 99.2, 98, 98.2), (98.2, 98.6, 97, 98.4), (98.4, 99.6, 98.2, 99.5),
                     (99.5, 101, 99.2, 100.8), (100.8, 102, 100.5, 101.8), (101.8, 103, 101.5, 102.4),
                     (102.4, 102.6, 101, 101.2), (101.2, 101.4, 99.8, 100), (100, 100.2, 98.6, 98.8), (98.8, 99, 97.8, 98)]
SWEEP_BAR: Bar = (98, 100.5, 96, 98.5)                # index 19: under 97, back above it, long lower wick
SHIFT: list[Bar] = [(98.5, 100.6, 98.4, 100.5),       # 20
                    (100.5, 104.2, 100.4, 104),       # 21: closes above the 103 swing high
                    (104, 104.5, 102.5, 104.2)]       # 22: low 102.5 above the 100.6 high of bar 20 = gap
RETRACE: Bar = (104.2, 104.3, 101.4, 102)             # 23: down to the middle of the gap (entry 101.55)
BASE: list[Bar] = [*FLAT, *SWINGS, SWEEP_BAR, *SHIFT]
LEVEL_INDEX, SWEEP_INDEX, MSS_INDEX, GAP_INDEX, ENTRY_INDEX = 10, 19, 21, 22, 23
LEVEL, SWEEP_LOW, SWING_HIGH, GAP_LOW, GAP_HIGH, ENTRY = 97.0, 96.0, 103.0, 100.6, 102.5, 101.55


def bar_times(count: int, start: str = START) -> list[pd.Timestamp]:
    days = pd.bdate_range(start, periods=count // len(SLOTS) + 1)
    return [pd.Timestamp(f"{day.date()} {slot}") for day in days for slot in SLOTS][:count]


def two_hour(bars: list[Bar], volumes: list[float] | None = None, start: str = START) -> pd.DataFrame:
    frame = pd.DataFrame(bars, columns=["Open", "High", "Low", "Close"]).astype(float)
    return frame.assign(Date=bar_times(len(bars), start), Volume=volumes or [1000.0] * len(bars))


def mirrored(frame: pd.DataFrame, around: float = 200.0) -> pd.DataFrame:
    """The same path upside down: a bullish setup becomes a bearish one."""
    return frame.assign(Open=around - frame["Open"], Close=around - frame["Close"],
                        High=around - frame["Low"], Low=around - frame["High"])


def daily(rate: float = 0.004, days: int = 90, last: float = 99.0, end: str = "2026-02-27") -> pd.DataFrame:
    """Daily bars ending before the 2-hour path. A positive rate rises steadily (Bullish, no swing high
    above), a negative one falls (Bearish), 0 is flat."""
    dates = pd.bdate_range(end=end, periods=days)
    closes = [last / (1 + rate) ** (days - 1 - n) for n in range(days)]
    return pd.DataFrame({"Date": dates, "Open": closes, "High": [c * 1.005 for c in closes],
                         "Low": [c * 0.995 for c in closes], "Close": closes, "Volume": 1_000_000.0})
