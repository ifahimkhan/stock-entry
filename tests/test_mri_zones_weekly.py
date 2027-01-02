"""Weekly PV / SPV zones: the daily bars as weekly ones, and the zone fields with wk_ in front."""
from __future__ import annotations

import pandas as pd

from stock_entry.mri_zones import (WEEKLY_PREFIX, apply_to_scan, empty_weekly_zones, empty_zones, safe_weekly_zone_fields,
                                   weekly_bars)


def daily(days: int = 260) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-06", periods=days)                       # a Monday
    close = [100 + (step % 30) * 1.5 + step * 0.05 for step in range(days)]
    return pd.DataFrame({"Date": dates, "Open": [value - 0.5 for value in close], "High": [value + 1 for value in close],
                         "Low": [value - 1 for value in close], "Close": close, "Volume": 1000.0})


def test_a_weekly_bar_is_the_week_from_its_first_open_to_its_last_close() -> None:
    frame = daily(12)                                                        # two whole weeks and two days of a third
    weeks = weekly_bars(frame)
    assert len(weeks) == 3 and list(weeks["Date"]) == [frame["Date"].iloc[4], frame["Date"].iloc[9], frame["Date"].iloc[11]]
    first = weeks.iloc[0]
    assert (first["Open"], first["Close"]) == (frame["Open"].iloc[0], frame["Close"].iloc[4])
    assert (first["High"], first["Low"], first["Volume"]) == (frame["High"].iloc[:5].max(), frame["Low"].iloc[:5].min(), 5000.0)
    running = weeks.iloc[-1]                                                 # the running week, as far as it has got
    assert (running["Open"], running["Close"], running["Volume"]) == (frame["Open"].iloc[10], frame["Close"].iloc[11], 2000.0)
    shuffled = weekly_bars(frame.sample(frac=1, random_state=3))            # the order of the rows does not matter
    assert shuffled.equals(weeks)


def test_the_weekly_fields_are_the_daily_names_with_a_prefix_and_no_200_average() -> None:
    names = set(empty_weekly_zones())
    assert names == {f"{WEEKLY_PREFIX}{key}" for key in empty_zones() if "ema200" not in key}
    assert {"wk_zone_near", "wk_zone_kind", "wk_spv_near", "wk_pv_near_low", "wk_zone_noticed"} <= names
    found = safe_weekly_zone_fields(daily())
    assert set(found) == names and isinstance(found["wk_zone_near"], bool)
    assert safe_weekly_zone_fields(None) == empty_weekly_zones()
    assert safe_weekly_zone_fields(daily()[["Date"]]) == empty_weekly_zones()   # no prices: empty, not an error


def test_the_scan_rows_get_daily_and_weekly_zone_fields() -> None:
    scan = {"data_date": "2026-01-02", "rows": [{"ticker": "A.NS"}, {"ticker": "NOBARS.NS"}]}
    updated, _ = apply_to_scan(scan, {"A.NS": daily()})
    assert "wk_zone_near" not in scan["rows"][0]                             # the saved scan is not changed
    for row in updated["rows"]:
        assert set(empty_zones()) | set(empty_weekly_zones()) <= set(row)
    assert updated["rows"][1]["wk_zone_near"] is False


def test_a_trades_file_from_before_the_weekly_columns_is_still_read(tmp_path) -> None:
    from stock_entry import mri_zone_backtest as backtest

    old = tmp_path / "old.csv"                                                  # a file from before these columns
    frame = pd.DataFrame([{**dict.fromkeys(backtest.TRADE_COLUMNS), "kind": "Any", "ticker": "A.NS", "signal_at": "2026-01-02"}])
    frame.drop(columns=list(backtest.WEEKLY_COLUMNS)).to_csv(old, index=False)
    assert backtest.read_trades(old)["in_weekly"].isna().all()
