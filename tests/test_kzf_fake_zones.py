"""The fake-zone functions of tradingview/kzf.pine give the same answer as stock_entry/fake_zones.py.

The Pine functions themselves are run: their few statement forms are rewritten to Python line by line."""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest

from stock_entry.fake_plot import chart_plot
from stock_entry.fake_zones import ATR_DAYS, NEAR_ATR, _average_true_range, is_fake, mark_chart_zones, mark_past_fakes, open_fall
from stock_entry.future_line import MOVE_DAYS, PERIOD, line_values

SCRIPT = Path(__file__).resolve().parents[1] / "tradingview" / "kzf.pine"
CONSTANTS = ("FUTURE_LINE_BARS", "FALL_BARS", "FAKE_NEAR_ATR", "PRICE_ROUNDING")


def _python_line(line: str) -> str:
    code = line.split("//")[0].rstrip()
    code = re.sub(r"^(\s*)(?:int|float|bool) (?=\w+ =)", r"\1", code).replace(":=", "=")
    code = re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False", code))
    loop = re.match(r"^(\s*)for (\w+) = (.+) to (.+)$", code)
    if loop:
        return f"{loop[1]}for {loop[2]} in range({loop[3]}, ({loop[4]}) + 1):"
    return f"{code}:" if re.match(r"^\s*if ", code) else code


def _function(source: str, name: str) -> str:
    head, body = re.search(rf"^{name}\((.*?)\) =>\n((?:    .*\n)+)", source, re.M).groups()
    names = ", ".join(part.split()[-1] for part in head.split(","))
    lines = [_python_line(line) for line in body.rstrip("\n").split("\n")]
    return "\n".join([f"def {name}({names}):", *lines[:-1], f"    return {lines[-1].strip()}"])


def _pine() -> dict[str, Any]:
    source = SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n")
    space: dict[str, Any] = {name: float(value) if "." in value else int(value) for name, value in
                             ((name, re.search(rf"^(?:int|float) +{name} += ([\d.]+)", source, re.M)[1]) for name in CONSTANTS)}
    space |= {"math": SimpleNamespace(round=round, min=min, max=max),
              "array": SimpleNamespace(size=len, get=lambda values, at: values[at])}
    exec("\n\n".join(_function(source, name) for name in ("openFall", "zoneIsFake", "fallStart", "fakeSince")), space)  # our own file
    return space


def _newest_first(values: Any, digits: int) -> list[float]:
    return [round(float(value), digits) for value in np.asarray(values, dtype=float)[::-1]]


def _pine_marks(bars: pd.DataFrame, zones: list[dict[str, Any]]) -> tuple[str | None, list[bool]]:
    space = _pine()
    high, low, close = (bars[name].to_numpy(dtype=float) for name in ("High", "Low", "Close"))
    near = close - space["FAKE_NEAR_ATR"] * _average_true_range(high, low, close)
    highs, lows, closes, middles, reach = (_newest_first(values, space["PRICE_ROUNDING"]) for values in
                                           (high, low, close, line_values(bars), near))
    last = len(bars) - 1
    days = pd.to_datetime(bars["Date"]).dt.strftime("%Y-%m-%d").tolist()
    back, target = space["openFall"](highs, lows, closes, middles, 0)
    marks = [space["zoneIsFake"](back, target, reach, zone["low"], last - days.index(zone["confirmed"]),
                                 last - days.index(zone["end"]) if zone["end"] else -1) for zone in zones]
    return (days[last - back] if back >= 1 else None), marks


def _random_bars(seed: int) -> pd.DataFrame:
    random = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(random.normal(0, 0.02, 90)))
    spread = close[:, None] * random.uniform(0.002, 0.02, (90, 2))
    prices = pd.DataFrame({"High": close + spread[:, 0], "Low": close - spread[:, 1], "Close": close}).round(2)
    return prices.assign(Date=pd.bdate_range("2026-01-01", periods=90))


def _zones(bars: pd.DataFrame) -> list[dict[str, Any]]:
    """Zones at several depths under the latest bars, active and traded through."""
    days = bars["Date"].dt.strftime("%Y-%m-%d").tolist()
    lows = [round(float(bars["Close"].iloc[-1]) * share, 2) for share in (0.85, 0.92, 0.96, 0.98, 1.0, 1.03)]
    return [{"bullish": True, "low": low, "confirmed": days[confirmed], "end": end and days[end]}
            for low in lows for confirmed, end in ((40, None), (-3, None), (40, -2), (40, -1))]


@pytest.mark.unit
def test_pine_and_scanner_mark_the_same_zones() -> None:
    falls = marked = 0
    for seed in range(400):
        bars = _random_bars(seed)
        zones, fall = _zones(bars), open_fall(bars)
        expected = [is_fake(zone, fall) for zone in zones]
        assert _pine_marks(bars, zones) == (fall and fall["cross"], expected), f"seed {seed}"
        falls, marked = falls + (fall is not None), marked + sum(expected)
    assert falls > 20 and marked > 20   # the comparison saw real cases


@pytest.mark.unit
def test_pine_and_app_keep_the_same_broken_fake_zones() -> None:
    space, kept = _pine(), 0
    for seed in range(120):
        bars = _random_bars(seed)
        days, last = bars["Date"].dt.strftime("%Y-%m-%d").tolist(), len(bars) - 1
        zones = mark_chart_zones([{"bullish": True, "low": round(float(bars["Low"].iloc[end]) + 0.01, 2), "confirmed": days[35], "end": days[end]}
                                  for end in range(45, 88, 3)], open_fall(bars))
        high, low, close = (bars[name].to_numpy(dtype=float) for name in ("High", "Low", "Close"))
        lists = [_newest_first(values, 4) for values in (high, low, close, line_values(bars))]
        reach = _newest_first(close - _average_true_range(high, low, close), 4)
        for zone in mark_past_fakes(zones, bars, "X.NS"):
            broke = last - days.index(zone["end"])
            back, target = space["openFall"](*lists, broke + 1)
            found = not zone["fake"] and space["zoneIsFake"](back, target, reach, zone["low"], last - 35, broke)
            assert found == zone["was_fake"], f"seed {seed}"
            kept += found
    assert kept > 20


@pytest.mark.unit
def test_pine_uses_the_scanner_numbers() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    assert "float futureLine = hl2[FUTURE_LINE_BARS]" in source
    assert f"float fakeAtr = ta.atr({ATR_DAYS})" in source
    assert _pine()["FUTURE_LINE_BARS"] == PERIOD
    assert _pine()["FALL_BARS"] == MOVE_DAYS
    assert _pine()["FAKE_NEAR_ATR"] == NEAR_ATR


@pytest.mark.unit
def test_pine_hands_its_functions_the_right_values() -> None:
    """The lists and bar distances are made in the drawing part, which the comparison above does not run."""
    source = SCRIPT.read_text(encoding="utf-8")
    for line in ("array.push(fallHigh, math.round(high[k], PRICE_ROUNDING))",
                 "array.push(fallLow, math.round(low[k], PRICE_ROUNDING))",
                 "array.push(fallClose, math.round(close[k], PRICE_ROUNDING))",
                 "array.push(fallLine, math.round(futureLine[k], PRICE_ROUNDING))",
                 "array.push(fallReach, math.round(close[k] - FAKE_NEAR_ATR * fakeAtr[k], PRICE_ROUNDING))",
                 "openFall(fallHigh, fallLow, fallClose, fallLine, 0)",
                 "openFall(fallHigh, fallLow, fallClose, fallLine, brokeBack + 1)",
                 "zoneIsFake(pastBack, pastTarget, fallReach, zoneLow, bar_index - array.get(X, confirm), brokeBack)",
                 "zoneIsFake(fallBack, fallTarget, fallReach, zoneLow, bar_index - array.get(X, confirm), "
                 "active ? -1 : bar_index - array.get(X, usedBar))"):
        assert source.count(line) == 1, line


@pytest.mark.unit
def test_pine_draws_the_steps_of_the_app() -> None:
    """The start of the fall and the day each zone was marked, as stock_entry/fake_plot.py gives them to the app."""
    space, compared = _pine(), 0
    for seed in range(400):
        bars = _random_bars(seed)
        fall = open_fall(bars)
        zones = mark_chart_zones([{**zone, "kind": "PV", "high": zone["low"] + 1} for zone in _zones(bars)], fall)
        plot = chart_plot(bars, zones, fall)
        if plot is None:
            continue
        days, last = bars["Date"].dt.strftime("%Y-%m-%d").tolist(), len(bars) - 1
        high, low, close = (bars[name].to_numpy(dtype=float) for name in ("High", "Low", "Close"))
        reach = _newest_first(close - space["FAKE_NEAR_ATR"] * _average_true_range(high, low, close), space["PRICE_ROUNDING"])
        back = last - days.index(plot["cross"]["date"])
        assert days[last - space["fallStart"](_newest_first(high, 4), back)] == plot["start"]["date"], f"seed {seed}"
        since = [space["fakeSince"](back, reach, zone["low"], last - days.index(zone["confirmed"]),
                                    last - days.index(zone["end"]) if zone["end"] else -1) for zone in zones if zone["fake"]]
        assert [days[last - at] for at in since] == [mark["date"] for mark in plot["marks"]], f"seed {seed}"
        compared += len(since)
    assert compared > 20
