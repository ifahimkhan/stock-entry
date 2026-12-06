"""Positive Gap-Up Screener: a 5%+ gap and close on high volume, the pullback to the 9 / 15 EMA, the bounce."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import pytest

from stock_entry.gap_up import (BOUNCE, EXIT_ALERT, HOLDING, LOOKBACK, MARKET_DAYS, PULLBACK, STOP_HIT, WEAK_MARKET,
                                apply_to_scan, empty_gap_up, gap_up_fields, market_up_days, run, safe_gap_up_fields)

pytestmark = pytest.mark.unit

FLAT = (100.0, 100.0, 100.0, 100.0, 1000.0)          # open, high, low, close, volume
GAP = (106.0, 110.0, 105.5, 109.0, 5000.0)           # +6% open, +9% close, 5x the average volume
SIDE = (110.0, 110.5, 109.5, 110.0, 1200.0)          # holds far above the averages
DIP = (110.0, 110.2, 107.0, 108.0, 900.0)            # red candle whose low reaches the 9 EMA (about 107.4)
GREEN = (108.0, 111.0, 107.8, 110.8, 2000.0)         # strong green candle off the 9 EMA
HOLD = (110.8, 112.0, 110.5, 111.5, 1500.0)          # stays above the 9 EMA
BELOW = (111.0, 111.2, 107.2, 107.5, 1500.0)         # closes under the 9 EMA (about 108.5)
TO_BOUNCE = [GAP, *[SIDE] * 5, DIP, GREEN]


def bars(*after: tuple[float, ...], flat: int = 40) -> pd.DataFrame:
    rows = [FLAT] * flat + list(after)
    frame = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close", "Volume"])
    return frame.assign(Date=pd.bdate_range("2026-01-01", periods=len(rows)))


def test_no_gap_or_a_weak_one_is_not_a_setup() -> None:
    assert gap_up_fields(bars()) == empty_gap_up() and empty_gap_up()["gap_up"] is False
    assert gap_up_fields(bars((104.0, 110.0, 104.0, 109.0, 5000.0)))["gap_up"] is False     # open only +4%
    assert gap_up_fields(bars((106.0, 107.0, 104.0, 104.5, 5000.0)))["gap_up"] is False     # close only +4.5%
    assert gap_up_fields(bars((106.0, 110.0, 105.5, 109.0, 1400.0)))["gap_up"] is False     # volume only 1.4x
    assert gap_up_fields(bars(GAP, flat=5))["gap_up"] is False                               # too few bars
    assert gap_up_fields(bars((106.0, 112.0, 105.5, 109.0, 5000.0)))["gap_up"] is False     # closed in the middle of its range
    assert gap_up_fields(bars((106.0, 110.0, 105.5, 108.9, 5000.0)))["gap_up"] is True      # top quarter of the range
    assert gap_up_fields(bars(GAP).drop(columns="Open")) == empty_gap_up()


def test_after_the_gap_the_stock_waits_for_the_pullback() -> None:
    found = gap_up_fields(bars(GAP, SIDE, SIDE))
    assert (found["gap_up"], found["gap_status"], found["gap_ready"], found["gap_touched"]) == (True, PULLBACK, False, False)
    assert (found["gap_open_pct"], found["gap_close_pct"], found["gap_volume_x"], found["gap_bars"]) == (6.0, 9.0, 5.0, 2)
    assert found["gap_date"] == "2026-02-26" and found["gap_ema15_pct"] > found["gap_ema9_pct"] > 0
    assert (found["gap_entry_price"], found["gap_entry_date"], found["gap_trail"]) == (None, None, None)
    assert found["gap_stop"] == 109.5                    # lowest low since the high of the move, so far
    touched = gap_up_fields(bars(GAP, *[SIDE] * 5, DIP))
    assert (touched["gap_status"], touched["gap_touched"], touched["gap_stop"]) == (PULLBACK, True, 107.0)
    assert set(found) == set(empty_gap_up())


def test_a_strong_green_candle_off_the_average_is_the_bounce() -> None:
    found = gap_up_fields(bars(*TO_BOUNCE))
    assert (found["gap_status"], found["gap_ready"], found["gap_entry_bars"]) == (BOUNCE, True, 0)
    assert (found["gap_entry_price"], found["gap_stop"], found["gap_trail"]) == (110.8, 107.0, HOLDING)
    assert found["gap_risk_pct"] == round((110.8 - 107.0) / 110.8 * 100, 2)
    weak = (108.0, 111.0, 107.8, 108.4, 2000.0)          # green, but a small body: not a strong candle
    assert gap_up_fields(bars(GAP, *[SIDE] * 5, DIP, weak))["gap_status"] == PULLBACK
    far = (110.0, 113.0, 109.9, 112.5, 2000.0)           # strong green, but two bars after the touch and off the EMA
    late = gap_up_fields(bars(GAP, *[SIDE] * 5, DIP, SIDE, far))
    assert late["gap_status"] == PULLBACK


def test_a_bounce_counts_only_when_the_market_is_up() -> None:
    frame = bars(*TO_BOUNCE)
    bounce_day, latest = frame["Date"].iloc[-1].strftime("%Y-%m-%d"), bars(*TO_BOUNCE, HOLD)["Date"].iloc[-1].strftime("%Y-%m-%d")
    up = gap_up_fields(frame, {bounce_day: True})
    assert (up["gap_status"], up["gap_ready"], up["gap_market"]) == (BOUNCE, True, "Up")
    down = gap_up_fields(frame, {bounce_day: False})
    assert (down["gap_status"], down["gap_ready"], down["gap_market"]) == (WEAK_MARKET, False, "Down")
    assert (down["gap_entry_price"], down["gap_stop"], down["gap_trail"]) == (110.8, 107.0, HOLDING)   # still shown
    later = gap_up_fields(bars(*TO_BOUNCE, HOLD), {bounce_day: False, latest: True})   # the bounce day decides
    assert (later["gap_status"], later["gap_market"]) == (WEAK_MARKET, "Down")
    assert gap_up_fields(frame, {})["gap_status"] == BOUNCE and gap_up_fields(frame)["gap_market"] is None   # not known
    waiting = gap_up_fields(bars(GAP, SIDE), {bars(GAP, SIDE)["Date"].iloc[-1].strftime("%Y-%m-%d"): False})
    assert (waiting["gap_status"], waiting["gap_market"]) == (PULLBACK, "Down")        # the market of the latest day


def test_the_market_is_up_when_the_all_stock_index_is_above_its_average() -> None:
    days = pd.bdate_range("2026-01-01", periods=MARKET_DAYS + 20)
    rising = [100.0 * 1.01 ** step for step in range(len(days))]
    falling = [100.0 * 0.99 ** step for step in range(len(days))]
    turn = rising[:MARKET_DAYS + 10] + [rising[MARKET_DAYS + 9] * 0.9 ** (step + 1) for step in range(10)]
    frame = lambda closes: pd.DataFrame({"Date": days, "Close": closes})   # noqa: E731
    up = market_up_days({"A.NS": frame(rising), "B.NS": frame(rising)})
    assert up[days[-1].strftime("%Y-%m-%d")] is True and len(up) == 21     # no answer before the average exists
    assert market_up_days({"A.NS": frame(falling)})[days[-1].strftime("%Y-%m-%d")] is False
    turned = market_up_days({"A.NS": frame(turn)})
    assert turned[days[MARKET_DAYS + 5].strftime("%Y-%m-%d")] is True and turned[days[-1].strftime("%Y-%m-%d")] is False
    assert market_up_days({}) == {} and market_up_days({"A.NS": pd.DataFrame()}) == {}
    scan = {"rows": [{"ticker": "A.NS"}]}
    weak, _ = apply_to_scan(scan, {"A.NS": bars(*TO_BOUNCE), "M.NS": frame(falling)}, market={bars(*TO_BOUNCE)["Date"].iloc[-1].strftime("%Y-%m-%d"): False})
    assert weak["rows"][0]["gap_status"] == WEAK_MARKET


def test_after_the_entry_the_9_ema_trails_the_trade() -> None:
    held = gap_up_fields(bars(*TO_BOUNCE, HOLD))
    assert (held["gap_ready"], held["gap_entry_bars"], held["gap_trail"], held["gap_trail_stop"]) == (False, 1, HOLDING, None)
    out = gap_up_fields(bars(*TO_BOUNCE, HOLD, BELOW, HOLD))
    assert (out["gap_status"], out["gap_trail"], out["gap_trail_stop"]) == (BOUNCE, EXIT_ALERT, 107.2)
    assert out["gap_trail_date"] == pd.bdate_range("2026-01-01", periods=50)[49].strftime("%Y-%m-%d")
    hit = gap_up_fields(bars(*TO_BOUNCE, (111.0, 112.0, 106.0, 111.5, 1500.0)))   # low under the stop, close above the EMA
    assert (hit["gap_trail"], hit["gap_trail_stop"]) == (STOP_HIT, 107.0)


def test_a_filled_or_old_gap_is_dropped() -> None:
    under_low = gap_up_fields(bars(GAP, (108.0, 108.0, 104.0, 105.0, 900.0)))   # under the gap day's low, gap not filled
    assert (under_low["gap_up"], under_low["gap_status"]) == (True, PULLBACK)
    assert gap_up_fields(bars(GAP, (108.0, 108.0, 99.0, 99.5, 900.0)))["gap_up"] is False   # close under the pre-gap close
    assert gap_up_fields(bars(GAP, *[SIDE] * LOOKBACK))["gap_up"] is False
    assert gap_up_fields(bars(GAP, *[SIDE] * (LOOKBACK - 1)))["gap_up"] is True


def test_scan_rows_get_the_fields(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry import gap_up
    from stock_entry.config import Settings

    assert safe_gap_up_fields(None) == empty_gap_up() and safe_gap_up_fields(pd.DataFrame()) == empty_gap_up()
    scan = {"rows": [{"ticker": "A.NS"}, {"ticker": "B.NS"}]}
    updated, found = apply_to_scan(scan, {"A.NS": bars(*TO_BOUNCE)})
    assert found == 1 and updated["rows"][0]["gap_ready"] is True and updated["rows"][1]["gap_up"] is False
    assert scan["rows"][0] == {"ticker": "A.NS"}
    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    assert run(settings) == 1
    settings.scan_path.write_text(json.dumps(scan), encoding="utf-8")
    assert run(settings) == 1
    bars(*TO_BOUNCE).assign(Ticker="A.NS")[["Ticker", "Date", "Open", "High", "Low", "Close", "Volume"]].to_csv(
        settings.daily_bars_path, index=False)
    assert run(settings) == 0
    assert json.loads(settings.scan_path.read_text(encoding="utf-8"))["rows"][0]["gap_status"] == BOUNCE
    monkeypatch.setattr(gap_up, "gap_up_fields", lambda frame: 1 / 0)
    assert safe_gap_up_fields(bars(GAP)) == empty_gap_up()                # a failure never drops the stock


def test_the_scan_saves_the_bars_and_then_marks_the_market(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry import gap_up, services
    from stock_entry.config import Settings

    calls: list[str] = []

    class Bars:
        def save(self) -> None:
            calls.append("saved")

    settings = replace(Settings(), scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    monkeypatch.setattr(gap_up, "run", lambda given: calls.append("gap-up") or 0)
    services.after_scan_steps(Bars(), settings)()
    assert calls == ["saved", "gap-up"]
    monkeypatch.setattr(gap_up, "run", lambda given: 1 / 0)
    services.after_scan_steps(Bars(), settings)()          # a gap-up failure never fails the scan
    assert calls == ["saved", "gap-up", "saved"]
