"""Warning flags of the Near PV / SPV Zone lists: the same rules for a past trade and for the live list."""
from __future__ import annotations

import pandas as pd
import pytest

from stock_entry import zone_flags
from stock_entry.config import Settings
from stock_entry.mri_zone_backtest import TRADE_COLUMNS, read_trades, results, write_trades
from stock_entry.store import ScanStore
from stock_entry.zone_flags import add_trade_flags, apply_to_scan, market_returns, stock_measures, zone_flag_values

pytestmark = pytest.mark.unit


def bars(closes: list[float], spread: float = 1.0) -> pd.DataFrame:
    days = pd.bdate_range("2026-01-01", periods=len(closes))
    return pd.DataFrame({"Date": days, "Open": closes, "High": [c + spread for c in closes],
                         "Low": [c - spread for c in closes], "Close": closes, "Volume": 1000.0})


FLAT = bars([100.0] * 30)                                   # no dip, range 2% of the price: slow
FALLING = bars([100.0] * 24 + [99, 97, 95, 93, 91, 89], spread=4.0)   # -11% in 5 sessions, wide range


def trade(ticker: str, frame: pd.DataFrame, zone_at: int, signal_at: int = 29, **over) -> dict:
    return {**dict.fromkeys(TRADE_COLUMNS), "kind": "Any", "ticker": ticker, "signal_at": frame["Date"].iloc[signal_at],
            "zone_at": frame["Date"].iloc[zone_at], "outcome": "win", "return_pct": 3.0, **over}


def test_each_flag_has_its_own_limit_and_a_value_on_the_limit_is_not_flagged_by_the_returns() -> None:
    assert zone_flag_values(-1.7, 3.0, -2.1, 7) == {"flag_market": True, "flag_slow": True, "flag_no_dip": True,
                                                   "flag_fresh": True, "flag_count": 4}
    assert zone_flag_values(-1.8, 3.1, -2.2, 8) == {"flag_market": False, "flag_slow": False, "flag_no_dip": False,
                                                   "flag_fresh": False, "flag_count": 0}


def test_an_unknown_measure_gives_an_unknown_flag_and_no_count() -> None:
    found = zone_flag_values(None, float("nan"), 1.0, 3)
    assert found["flag_market"] is None and found["flag_slow"] is None and found["flag_no_dip"] is True
    assert found["flag_count"] is None


def test_measures_use_only_the_bars_up_to_their_day() -> None:
    whole, cut = stock_measures(FALLING), stock_measures(FALLING.iloc[:27])
    pd.testing.assert_frame_equal(whole.iloc[:27], cut)
    assert whole["ret5"].iloc[-1] == pytest.approx((89 / 99 - 1) * 100)
    assert stock_measures(FLAT)["atr_pct"].iloc[-1] == pytest.approx(2.0)


def test_the_market_is_the_median_stock_and_needs_enough_stocks() -> None:
    measures = {name: stock_measures(frame) for name, frame in (("A", FLAT), ("B", FLAT), ("C", FALLING))}
    assert market_returns(measures, min_stocks=3).iloc[-1] == 0.0
    assert market_returns(measures, min_stocks=4).empty


def test_past_trades_get_their_flags_and_unseen_ones_keep_the_saved_flags() -> None:
    trades = pd.DataFrame([trade("A.NS", FLAT, 25), trade("B.NS", FALLING, 5),
                           trade("GONE.NS", FLAT, 5, flag_market=True, flag_slow=False, flag_no_dip=False, flag_fresh=False, flag_count=1)],
                          columns=TRADE_COLUMNS)
    before = trades.copy(deep=True)
    done = add_trade_flags(trades, {"A.NS": FLAT, "B.NS": FALLING}, min_stocks=1)
    pd.testing.assert_frame_equal(trades, before)                              # the given frame is not changed
    # the median of 0% and -10.1% is under the limit: the market is down for both
    assert done["flag_count"].tolist() == [3, 0, 1]
    assert done.loc[0, ["flag_market", "flag_slow", "flag_no_dip", "flag_fresh"]].tolist() == [False, True, True, True]


def test_the_scan_gets_the_flags_of_each_listed_zone() -> None:
    day = lambda at: FLAT["Date"].iloc[at].strftime("%Y-%m-%d")  # noqa: E731
    scan = {"rows": [{"ticker": "A.NS", "zone_date": day(5), "spv_near_date": day(5), "pv_near_date": day(26)},
                     {"ticker": "NONE.NS", "zone_date": None}]}
    updated = apply_to_scan(scan, {"A.NS": FLAT}, min_stocks=1)
    first, second = updated["rows"]
    assert (first["zone_flag_count"], first["pv_near_flag_count"]) == (3, 4)
    assert first["zone_flags"] == "Market not down, Slow stock, No pullback"
    assert second["zone_flag_count"] is None and second["zone_flags"] is None
    assert "zone_flags" not in scan["rows"][0]                                 # the saved scan is not changed


def test_live_flags_equal_the_flags_of_a_trade_of_the_same_day() -> None:
    frames = {"A.NS": FLAT, "B.NS": FALLING}
    live = apply_to_scan({"rows": [{"ticker": "B.NS", "zone_date": FALLING["Date"].iloc[24].strftime("%Y-%m-%d")}]}, frames, min_stocks=1)
    past = add_trade_flags(pd.DataFrame([trade("B.NS", FALLING, 24)], columns=TRADE_COLUMNS), frames, min_stocks=1)
    assert live["rows"][0]["zone_flag_count"] == past["flag_count"].iloc[0]


def test_flags_survive_the_file_and_reach_the_page(tmp_path) -> None:
    path = tmp_path / "trades.csv"
    write_trades(add_trade_flags(pd.DataFrame([trade("A.NS", FLAT, 5), trade("X.NS", FLAT, 5)], columns=TRADE_COLUMNS),
                                 {"A.NS": FLAT}, min_stocks=1), path)
    shown = {row["ticker"]: row for row in results(path)["trades"]}
    assert shown["A.NS"]["flag_count"] == 3 and shown["A.NS"]["flag_slow"] is True and shown["A.NS"]["flag_fresh"] is False
    assert shown["X.NS"]["flag_count"] is None and shown["X.NS"]["flag_slow"] is None


def test_a_file_saved_before_the_flags_is_still_read(tmp_path) -> None:
    path = tmp_path / "old.csv"
    old = [column for column in TRADE_COLUMNS if not column.startswith("flag_")]
    pd.DataFrame([trade("A.NS", FLAT, 5)])[old].to_csv(path, index=False)
    assert read_trades(path)["flag_count"].isna().all()


def test_run_writes_the_saved_scan(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    assert zone_flags.run(settings) == 1                                       # no scan yet
    ScanStore(settings.scan_path).save({"rows": [{"ticker": "A.NS", "zone_date": FLAT["Date"].iloc[5].strftime("%Y-%m-%d")}]})
    assert zone_flags.run(settings) == 1                                       # no daily bars
    settings.daily_bars_path.write_text("x")
    monkeypatch.setattr(zone_flags, "read_store", lambda path: {"A.NS": FLAT})
    monkeypatch.setattr(zone_flags, "MIN_MARKET_STOCKS", 1)
    assert zone_flags.run(settings) == 0
    assert ScanStore(settings.scan_path).load()["rows"][0]["zone_flag_count"] == 3


def test_a_filler_candle_is_not_a_session() -> None:
    filler = FALLING.iloc[[27]].assign(Date=FALLING["Date"].iloc[27], Volume=0.0)
    filler = filler.assign(**{column: FALLING["Close"].iloc[26] for column in ("Open", "High", "Low", "Close")})
    with_filler = pd.concat([FALLING.iloc[:27], filler, FALLING.iloc[28:]])
    without = FALLING.drop(index=27)
    pd.testing.assert_frame_equal(stock_measures(with_filler), stock_measures(without))


def test_new_zones_of_the_saved_scan_get_new_flags(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stock_entry import mri_zones

    settings = Settings(scan_path=tmp_path / "scan.json", daily_bars_path=tmp_path / "bars.csv")
    settings.daily_bars_path.write_text("x")
    ScanStore(settings.scan_path).save({"rows": [{"ticker": "A.NS", "zone_date": "2026-01-05", "zone_flag_count": 4, "zone_flags": "old"}]})
    monkeypatch.setattr(mri_zones, "read_store", lambda path: {"A.NS": FLAT})
    assert mri_zones.run(settings) == 0
    row = ScanStore(settings.scan_path).load()["rows"][0]
    assert row["zone_date"] is None and row["zone_flag_count"] is None and row["zone_flags"] is None


def test_a_weekly_zone_has_three_flags_and_no_fresh_one() -> None:
    assert zone_flag_values(0.0, 2.0, 0.0, 3, weekly=True) == {"flag_market": True, "flag_slow": True, "flag_no_dip": True,
                                                              "flag_fresh": None, "flag_count": 3}
    assert zone_flag_values(None, 2.0, 0.0, 3, weekly=True)["flag_count"] is None
    done = add_trade_flags(pd.DataFrame([trade("A.NS", FLAT, 27)], columns=TRADE_COLUMNS), {"A.NS": FLAT}, min_stocks=1, weekly=True)
    assert done["flag_count"].tolist() == [3] and done["flag_fresh"].tolist() == [None]
    day = FLAT["Date"].iloc[27].strftime("%Y-%m-%d")
    row = apply_to_scan({"rows": [{"ticker": "A.NS", "zone_date": day, "wk_zone_date": day}]}, {"A.NS": FLAT}, min_stocks=1)["rows"][0]
    assert (row["zone_flag_count"], row["wk_zone_flag_count"]) == (4, 3)
    assert row["wk_zone_flags"] == "Market not down, Slow stock, No pullback"
