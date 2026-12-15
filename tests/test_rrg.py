"""Relative Rotation Graph: sector indices against the Nifty 50."""
from __future__ import annotations

import math

import pandas as pd
import pytest

from stock_entry.market_data import MarketDataError
from stock_entry.rrg import (
    BENCHMARK, FORMULAS, SECTOR_INDICES, RrgError, RrgService, build_rrg, quadrant, relative_rotation,
)

WEEKS = 80


def closes(values: list[float], start: str = "2025-01-03") -> pd.DataFrame:
    """Weekly (Friday) closes as the tidy frame market_data returns."""
    dates = pd.date_range(start, periods=len(values), freq="W-FRI")
    return pd.DataFrame({"Date": dates, "Close": values})


def growth(rate: float, weeks: int = WEEKS) -> list[float]:
    return [100 * (1 + rate) ** week for week in range(weeks)]


def frames(**sectors: list[float]) -> dict[str, pd.DataFrame]:
    """Benchmark flat at 100, plus the sector indices given by position in SECTOR_INDICES."""
    result = {BENCHMARK.symbol: closes([100.0] * WEEKS)}
    for (index, values) in zip(SECTOR_INDICES, sectors.values()):
        result[index.symbol] = closes(values)
    return result


@pytest.mark.parametrize("ratio, momentum, name", [
    (101, 101, "Leading"), (101, 99, "Weakening"), (99, 99, "Lagging"), (99, 101, "Improving"),
    (100, 100, "Leading"),   # on the lines counts as the stronger side
])
def test_quadrant(ratio: float, momentum: float, name: str) -> None:
    assert quadrant(ratio, momentum) == name


def test_a_sector_that_moves_with_the_benchmark_sits_at_the_centre() -> None:
    bench = pd.Series(growth(0.004))
    rotation = relative_rotation(bench * 3, bench).dropna()
    assert len(rotation) > 20
    assert rotation["ratio"].sub(100).abs().max() < 1e-9
    assert rotation["momentum"].sub(100).abs().max() < 1e-9


def test_a_sector_that_keeps_outperforming_has_a_ratio_above_100() -> None:
    bench = pd.Series([100.0] * WEEKS)
    rotation = relative_rotation(pd.Series(growth(0.01)), bench).dropna()
    assert (rotation["ratio"] > 100).all()
    weaker = relative_rotation(pd.Series(growth(-0.01)), bench).dropna()
    assert (weaker["ratio"] < 100).all()


def test_momentum_turns_before_the_ratio_does() -> None:
    """A sector that fell and then recovers: momentum crosses 100 first (Improving), the ratio later."""
    values = growth(-0.01, 50) + [growth(-0.01, 50)[-1] * 1.02 ** week for week in range(1, 31)]
    rotation = relative_rotation(pd.Series(values), pd.Series([100.0] * 80)).dropna().reset_index(drop=True)
    first_momentum_up = rotation.index[rotation["momentum"] > 100][0]
    first_ratio_up = rotation.index[rotation["ratio"] > 100][0]
    assert first_momentum_up < first_ratio_up
    at_turn = rotation.loc[first_momentum_up]
    assert quadrant(at_turn["ratio"], at_turn["momentum"]) == "Improving"


def test_too_short_a_history_gives_no_points() -> None:
    rotation = relative_rotation(pd.Series(growth(0.01, 10)), pd.Series([100.0] * 10))
    assert rotation.dropna().empty


def test_build_lists_each_sector_with_its_trail_and_quadrant() -> None:
    result = build_rrg(frames(up=growth(0.01), down=growth(-0.01)), trail=12)
    assert result["benchmark"] == BENCHMARK.name
    assert result["timeframe"] == "weekly"
    names = [sector["name"] for sector in result["sectors"]]
    assert names == [SECTOR_INDICES[0].name, SECTOR_INDICES[1].name]
    up, down = result["sectors"]
    assert len(up["points"]) == 12
    assert up["points"][-1]["date"] == result["as_of"]
    assert up["quadrant"] == quadrant(up["points"][-1]["ratio"], up["points"][-1]["momentum"])
    assert up["points"][-1]["ratio"] > 100 > down["points"][-1]["ratio"]
    assert all(set(point) == {"date", "ratio", "momentum"} for point in up["points"])
    assert [point["date"] for point in up["points"]] == sorted(point["date"] for point in up["points"])
    assert result["dates"] == [point["date"] for point in up["points"]]


def test_build_names_the_sectors_that_came_back_without_data() -> None:
    result = build_rrg(frames(up=growth(0.01)), trail=8)
    assert len(result["sectors"]) == 1
    assert SECTOR_INDICES[1].name in result["missing"]
    assert len(result["missing"]) == len(SECTOR_INDICES) - 1


def test_build_leaves_out_a_sector_with_too_little_history() -> None:
    data = frames(up=growth(0.01))
    data[SECTOR_INDICES[1].symbol] = closes(growth(0.01, 8))
    result = build_rrg(data, trail=8)
    assert [sector["name"] for sector in result["sectors"]] == [SECTOR_INDICES[0].name]
    assert SECTOR_INDICES[1].name in result["missing"]


def daily(rate: float, days: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame({"Date": days, "Close": [100 * (1 + rate) ** n for n in range(len(days))]})


def test_a_sector_that_is_a_day_behind_does_not_drop_or_shift_the_others() -> None:
    """Yahoo often serves one index a day late. The first sector lacks the latest day here."""
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    data = {BENCHMARK.symbol: daily(0.0, days), SECTOR_INDICES[0].symbol: daily(0.002, days[:-1]),
            SECTOR_INDICES[1].symbol: daily(-0.002, days), SECTOR_INDICES[2].symbol: daily(0.001, days)}
    result = build_rrg(data, trail=6)
    assert [sector["name"] for sector in result["sectors"]] == [index.name for index in SECTOR_INDICES[:3]]
    assert result["as_of"] == days[-1].strftime("%Y-%m-%d")           # the benchmark's last day, not the late sector's
    assert all([point["date"] for point in sector["points"]] == result["dates"] for sector in result["sectors"])


def test_a_sector_without_a_bar_in_one_week_carries_its_close_but_not_for_longer() -> None:
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    one_week_short = daily(0.002, days[:-5])      # nothing in the benchmark's last week
    data = {BENCHMARK.symbol: daily(0.0, days), SECTOR_INDICES[0].symbol: one_week_short}
    assert len(build_rrg(data, trail=6)["sectors"]) == 1
    data[SECTOR_INDICES[1].symbol] = daily(0.002, days[:-15])   # three weeks behind: not carried
    result = build_rrg(data, trail=6)
    assert [sector["name"] for sector in result["sectors"]] == [SECTOR_INDICES[0].name]
    assert SECTOR_INDICES[1].name in result["missing"]


def test_closes_that_are_not_positive_numbers_are_ignored() -> None:
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    bench = daily(0.0, days)
    bench.loc[bench.index[-3], "Close"] = 0.0
    sector = daily(0.002, days)
    sector.loc[sector.index[-8], "Close"] = float("inf")
    result = build_rrg({BENCHMARK.symbol: bench, SECTOR_INDICES[0].symbol: sector}, trail=6)
    values = [value for point in result["sectors"][0]["points"] for value in (point["ratio"], point["momentum"])]
    assert all(math.isfinite(value) for value in values)


def test_build_uses_weekly_closes_of_daily_bars() -> None:
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    result = build_rrg({BENCHMARK.symbol: daily(0.0, days), SECTOR_INDICES[0].symbol: daily(0.002, days)}, trail=6)
    dates = pd.to_datetime([point["date"] for point in result["sectors"][0]["points"]])
    assert len(dates) == 6
    gaps = dates.to_series().diff().dropna().dt.days
    assert (gaps.iloc[:-1] == 7).all()   # one point a week, not one a day
    assert gaps.iloc[-1] <= 7             # the running week ends on its last traded day


def test_bank_psu_bank_and_financial_services_are_not_in_the_graph() -> None:
    names = {index.name for index in SECTOR_INDICES}
    assert names.isdisjoint({"Bank", "PSU Bank", "Financial Services"})
    assert {"IT", "Auto", "Pharma"} <= names


def test_daily_timeframe_gives_one_point_a_trading_day() -> None:
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    data = {BENCHMARK.symbol: daily(0.0, days), SECTOR_INDICES[0].symbol: daily(0.002, days)}
    result = build_rrg(data, trail=10, timeframe="daily")
    assert result["timeframe"] == "daily"
    assert result["dates"] == [day.strftime("%Y-%m-%d") for day in days[-10:]]
    assert [point["date"] for point in result["sectors"][0]["points"]] == result["dates"]
    assert result["sectors"][0]["points"][-1]["ratio"] > 100


def test_daily_and_weekly_differ_on_the_same_bars() -> None:
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    data = {BENCHMARK.symbol: daily(0.0, days), SECTOR_INDICES[0].symbol: daily(0.002, days)}
    by_day = build_rrg(data, trail=6, timeframe="daily")["sectors"][0]["points"][-1]
    by_week = build_rrg(data, trail=6, timeframe="weekly")["sectors"][0]["points"][-1]
    assert by_week["ratio"] > by_day["ratio"] > 100   # the same growth over 14 weeks is more than over 14 days


def test_daily_sector_a_day_behind_carries_its_close_for_one_day_only() -> None:
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)
    data = {BENCHMARK.symbol: daily(0.0, days), SECTOR_INDICES[0].symbol: daily(0.002, days[:-1]),
            SECTOR_INDICES[1].symbol: daily(0.002, days[:-3])}
    result = build_rrg(data, trail=6, timeframe="daily")
    assert [sector["name"] for sector in result["sectors"]] == [SECTOR_INDICES[0].name]
    assert SECTOR_INDICES[1].name in result["missing"]
    assert result["as_of"] == days[-1].strftime("%Y-%m-%d")


def test_an_unknown_timeframe_is_refused() -> None:
    with pytest.raises(ValueError, match="timeframe"):
        build_rrg(frames(up=growth(0.01)), timeframe="monthly")
    with pytest.raises(ValueError, match="timeframe"):
        RrgService(lambda symbols: frames(up=growth(0.01)), cache_seconds=60).get("monthly")


def test_service_keeps_one_answer_for_each_timeframe() -> None:
    calls: list[list[str]] = []
    days = pd.bdate_range("2025-01-01", periods=WEEKS * 5)

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        calls.append(symbols)
        return {BENCHMARK.symbol: daily(0.0, days), **{index.symbol: daily(0.002, days) for index in SECTOR_INDICES}}

    service = RrgService(fetch, cache_seconds=3600, clock=lambda: 0.0)
    weekly, by_day, scored = service.get(), service.get("daily"), service.get("weekly", "zscore")
    assert weekly["timeframe"] == "weekly" and by_day["timeframe"] == "daily"
    assert weekly["formula"] == "ratio" and scored["formula"] == "zscore"
    assert service.get("weekly") is weekly and service.get("daily") is by_day and service.get("weekly", "zscore") is scored
    assert len(calls) == 1   # one download serves every time unit and formula


def test_formulas_offered() -> None:
    assert FORMULAS == ("ratio", "zscore")


def test_zscore_of_a_sector_that_moves_with_the_benchmark_sits_at_the_centre() -> None:
    bench = pd.Series(growth(0.004))
    rotation = relative_rotation(bench * 3, bench, formula="zscore").dropna()
    assert len(rotation) > 20
    assert (rotation["ratio"] == 100).all() and (rotation["momentum"] == 100).all()


def test_zscore_puts_a_calm_and_a_volatile_sector_on_one_scale() -> None:
    """Both rise steadily against the benchmark, one ten times faster: the ratio formula shows the size,
    the z-score shows the same steady trend for both."""
    bench = pd.Series([100.0] * WEEKS)
    calm, wild = pd.Series(growth(0.001)), pd.Series(growth(0.01))
    by_ratio = [relative_rotation(s, bench)["ratio"].iloc[-1] - 100 for s in (calm, wild)]
    by_score = [relative_rotation(s, bench, formula="zscore")["ratio"].iloc[-1] - 100 for s in (calm, wild)]
    assert by_ratio[1] > 5 * by_ratio[0] > 0
    assert by_score[0] > 1 and abs(by_score[1] - by_score[0]) < 0.1


def test_zscore_stays_within_the_range_of_its_window() -> None:
    bench = pd.Series([100.0] * WEEKS)
    values = pd.Series([100 + (7 * week) % 13 for week in range(WEEKS)], dtype=float)
    rotation = relative_rotation(values, bench, window=14, formula="zscore").dropna()
    limit = (14 - 1) ** 0.5 + 1e-9   # the farthest one value of 14 can be from their average
    assert rotation.sub(100).abs().max().max() <= limit
    assert rotation.notna().all().all()


def test_build_with_the_zscore_formula() -> None:
    result = build_rrg(frames(up=growth(0.01), down=growth(-0.01)), trail=12, formula="zscore")
    up, down = result["sectors"]
    assert result["formula"] == "zscore"
    assert up["points"][-1]["ratio"] > 100 > down["points"][-1]["ratio"]
    assert up["quadrant"] == quadrant(up["points"][-1]["ratio"], up["points"][-1]["momentum"])


def test_an_unknown_formula_is_refused() -> None:
    with pytest.raises(ValueError, match="formula"):
        build_rrg(frames(up=growth(0.01)), formula="jdk")
    with pytest.raises(ValueError, match="formula"):
        RrgService(lambda symbols: frames(up=growth(0.01)), cache_seconds=60).get("weekly", "jdk")


def test_build_needs_the_benchmark_and_at_least_one_sector() -> None:
    with pytest.raises(RrgError, match="Nifty 50"):
        build_rrg({SECTOR_INDICES[0].symbol: closes(growth(0.01))})
    with pytest.raises(RrgError, match="sector"):
        build_rrg({BENCHMARK.symbol: closes([100.0] * WEEKS)})


def test_values_are_plain_rounded_numbers() -> None:
    point = build_rrg(frames(up=growth(0.01)), trail=4)["sectors"][0]["points"][-1]
    assert isinstance(point["ratio"], float) and math.isfinite(point["ratio"])
    assert round(point["ratio"], 2) == point["ratio"]


def test_service_downloads_once_and_reuses_the_answer_while_it_is_fresh() -> None:
    calls: list[list[str]] = []
    now = [1000.0]

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        calls.append(symbols)
        return frames(up=growth(0.01))

    service = RrgService(fetch, cache_seconds=3600, clock=lambda: now[0])
    first = service.get()
    assert service.get() is first and len(calls) == 1
    assert BENCHMARK.symbol in calls[0] and SECTOR_INDICES[0].symbol in calls[0]
    now[0] += 61          # this answer has sectors missing: it is asked for again after a minute, not an hour
    service.get()
    assert len(calls) == 2


def test_service_keeps_a_complete_answer_for_the_whole_cache_time() -> None:
    calls: list[list[str]] = []
    now = [0.0]
    everything = {BENCHMARK.symbol: closes([100.0] * WEEKS), **{index.symbol: closes(growth(0.01)) for index in SECTOR_INDICES}}

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        calls.append(symbols)
        return everything

    service = RrgService(fetch, cache_seconds=3600, clock=lambda: now[0])
    assert service.get()["missing"] == []
    now[0] += 3000
    service.get()
    assert len(calls) == 1
    now[0] += 700
    service.get()
    assert len(calls) == 2


def test_service_does_not_keep_a_failure() -> None:
    answers = [MarketDataError("offline"), frames(up=growth(0.01))]

    def fetch(symbols: list[str]) -> dict[str, pd.DataFrame]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    service = RrgService(fetch, cache_seconds=60)
    with pytest.raises(MarketDataError):
        service.get()
    assert service.get()["sectors"]
