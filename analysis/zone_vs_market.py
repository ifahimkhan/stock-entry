"""Zone Entry signals against the market: same days, same exit rule, but stocks picked at random.

Run:  .venv\\Scripts\\python.exe analysis\\zone_vs_market.py

For every signal day, `BASELINE_STOCKS` other stocks are drawn at random (seeded) and traded with the same
rule: entry at the next open, same target / stop / holding time, same cost. The difference between the
signal trades and these random trades of the same day is what the signal itself adds.
Output: analysis/output/ml/zone_vs_market.csv and zone_vs_market.txt.
Past results do not predict future performance.
"""
from __future__ import annotations

import logging
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.zone_target_stop import COST_PCT, MIN_DAYS, NO_LEVEL, OUTPUT_DIR, PCT, Rule, rescore, split_day  # noqa: E402
from stock_entry.config import Settings  # noqa: E402
from stock_entry.daily_store import read_store  # noqa: E402
from stock_entry.zone_backtest import read_trades  # noqa: E402

logger = logging.getLogger("zone_vs_market")

BASELINE_STOCKS = 50          # random stocks traded per signal day
SEED = 7
RULES = [Rule(0.05, 0.03, 20), Rule(0.08, 0.08, 10), Rule(0.03, 0.08, 10),
         Rule(NO_LEVEL, NO_LEVEL, 5), Rule(NO_LEVEL, NO_LEVEL, 10), Rule(NO_LEVEL, NO_LEVEL, 20),
         Rule(NO_LEVEL, NO_LEVEL, 40)]
RESULT_COLUMNS = ["rule", "part", "days", "signal_trades", "signal_net_ret_pct", "market_net_ret_pct",
                  "excess_ret_pct", "t_stat", "signal_win_pct", "market_win_pct"]


def baseline_trades(trades: pd.DataFrame, store: dict[str, pd.DataFrame], per_day: int, seed: int) -> pd.DataFrame:
    """Random "signals": for each signal day, up to `per_day` stocks that traded that day and had no signal."""
    rng = np.random.default_rng(seed)
    days = pd.to_datetime(trades["signal_at"]).dt.normalize()
    traded = {ticker: set(bars["Date"]) for ticker, bars in store.items()}
    rows = []
    for day in sorted(days.unique()):
        day = pd.Timestamp(day)
        taken = set(trades.loc[days == day, "ticker"])
        free = sorted(ticker for ticker, dates in traded.items() if day in dates and ticker not in taken)
        picks = rng.choice(free, size=min(per_day, len(free)), replace=False) if free else []
        rows += [{"timeframe": "1d", "ticker": str(ticker), "hh_at": day, "signal_at": day, "pattern": "random",
                  "hh_close": 0.0} for ticker in picks]
    return pd.DataFrame(rows, columns=["timeframe", "ticker", "hh_at", "signal_at", "pattern", "hh_close"])


def _by_day(scored: pd.DataFrame) -> pd.DataFrame:
    """Per signal day: trades, average return after cost, share of wins."""
    day = pd.to_datetime(scored["signal_at"]).dt.normalize()
    frame = pd.DataFrame({"day": day, "net": scored["return_pct"].astype(float) - COST_PCT,
                          "win": (scored["outcome"] == "win").astype(float) * PCT})
    return frame.groupby("day").agg(trades=("net", "size"), net=("net", "mean"), win=("win", "mean"))


def compare(signal: pd.DataFrame, market: pd.DataFrame, rule: Rule, part: str) -> dict:
    """Signal trades vs random trades on the days that have both. Averages weight a day by its number of
    signals; t_stat is over the per-day differences (signal average minus random average)."""
    empty = {"rule": rule.name, "part": part, "days": 0, "signal_trades": 0, **dict.fromkeys(RESULT_COLUMNS[4:])}
    if signal.empty or market.empty:
        return empty
    days = _by_day(signal).merge(_by_day(market), left_index=True, right_index=True, how="inner",
                                 suffixes=("_signal", "_market"))
    if days.empty:
        return empty
    weight = days["trades_signal"] / days["trades_signal"].sum()
    excess = days["net_signal"] - days["net_market"]
    spread = float(excess.std(ddof=1)) if len(days) >= MIN_DAYS else 0.0
    has_target = rule.target < NO_LEVEL
    return {"rule": rule.name, "part": part, "days": int(len(days)), "signal_trades": int(days["trades_signal"].sum()),
            "signal_net_ret_pct": float((days["net_signal"] * weight).sum()),
            "market_net_ret_pct": float((days["net_market"] * weight).sum()),
            "excess_ret_pct": float((excess * weight).sum()),
            "t_stat": float(excess.mean()) / (spread / math.sqrt(len(days))) if spread > 0 else None,
            "signal_win_pct": float((days["win_signal"] * weight).sum()) if has_target else None,
            "market_win_pct": float((days["win_market"] * weight).sum()) if has_target else None}


def evaluate(trades: pd.DataFrame, store: dict[str, pd.DataFrame], rules: list[Rule],
             per_day: int = BASELINE_STOCKS, seed: int = SEED) -> pd.DataFrame:
    """One row per rule and part ("all", "early", "late": signals before / from the median signal day)."""
    cut = split_day(trades)
    random_trades = baseline_trades(trades, store, per_day, seed)
    rows = []
    for rule in rules:
        signal, market = rescore(trades, store, rule), rescore(random_trades, store, rule)
        for part, keep in (("all", lambda day: day == day), ("early", lambda day: day < cut),
                           ("late", lambda day: day >= cut)):
            halves = [frame[keep(pd.to_datetime(frame["signal_at"]).dt.normalize())] if len(frame) else frame
                      for frame in (signal, market)]
            rows.append(compare(*halves, rule, part))
        logger.info("scored: %s", rule.name)
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


def report_lines(results: pd.DataFrame, cut: pd.Timestamp) -> list[str]:
    lines = [f"Zone Entry signals vs {BASELINE_STOCKS} random stocks of the same day, same exit rule, "
             f"{COST_PCT} % cost on both.",
             "excess = signal minus random. t_stat beyond +/-2: unlikely to be luck.", ""]
    titles = {"all": "All signals", "early": f"Signals before {cut.date()}", "late": f"Signals from {cut.date()}"}
    for part, title in titles.items():
        table = results[results["part"] == part].drop(columns="part").set_index("rule")
        lines += [title, table.round(2).to_string(na_rep="-"), ""]
    return [*lines, "Past results do not predict future performance."]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings()
    store = {ticker: bars.sort_values("Date").reset_index(drop=True)
             for ticker, bars in read_store(settings.daily_bars_path).items()}
    trades = read_trades(settings.zone_trades_path)
    if not store or trades.empty:
        logger.error("Need daily bars and %s: run the scan and stock_entry.zone_backtest first",
                     settings.zone_trades_path)
        return 1
    results = evaluate(trades, store, RULES)
    lines = report_lines(results, split_day(trades))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results.to_csv(OUTPUT_DIR / "zone_vs_market.csv", index=False)
    (OUTPUT_DIR / "zone_vs_market.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        logger.info(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
