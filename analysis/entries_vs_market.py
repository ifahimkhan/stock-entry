"""Entry 1 / Entry 2 signals against the market: same days, same exit rule, stocks picked at random.

Run:  .venv\\Scripts\\python.exe analysis\\hh_hl_entries.py        (writes analysis/output/signals.csv)
      .venv\\Scripts\\python.exe analysis\\entries_vs_market.py

Same test as zone_vs_market.py, for the signals of hh_hl_entries.py (Daily and 2-hour). Every trade is
scored on daily bars with entry at the open of the session after the signal day, so a 2-hour signal is
entered later here than in hh_hl_entries.py (which enters at the next 2-hour bar).
Output: analysis/output/ml/entries_vs_market.csv and entries_vs_market.txt.
Past results do not predict future performance.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.zone_target_stop import COST_PCT, NO_LEVEL, OUTPUT_DIR, Rule  # noqa: E402
from analysis.zone_vs_market import BASELINE_STOCKS, evaluate  # noqa: E402
from stock_entry.config import Settings  # noqa: E402
from stock_entry.daily_store import read_store  # noqa: E402

logger = logging.getLogger("entries_vs_market")

SIGNALS_PATH = ROOT / "analysis" / "output" / "signals.csv"
TIMEFRAMES = ("Daily", "2h")
ENTRY_1, ENTRY_2 = 1, 2
GROUPS = ("Entry 1", "Entry 2 (a) after Entry 1", "Entry 2 (b) any")
MIN_SIGNALS = 30              # fewer signals than this: flagged as unreliable
RULES = [Rule(NO_LEVEL, NO_LEVEL, 5), Rule(NO_LEVEL, NO_LEVEL, 10), Rule(NO_LEVEL, NO_LEVEL, 20),
         Rule(0.05, 0.03, 20), Rule(0.08, 0.08, 10)]


def group_signals(signals: pd.DataFrame, timeframe: str, group: str) -> pd.DataFrame:
    """The signals of one timeframe and entry group, in the columns the scorer needs."""
    part = signals[signals["timeframe"] == timeframe]
    if group == GROUPS[0]:
        part = part[part["entry_type"] == ENTRY_1]
    elif group == GROUPS[1]:
        part = part[(part["entry_type"] == ENTRY_2) & (part["after_entry1"].astype(str) == "True")]
    else:
        part = part[part["entry_type"] == ENTRY_2]
    when = pd.to_datetime(part["signal_date"])
    return pd.DataFrame({"timeframe": timeframe, "ticker": part["stock"].to_numpy(), "hh_at": when.to_numpy(),
                         "signal_at": when.to_numpy(), "pattern": group, "hh_close": 0.0})


def evaluate_groups(signals: pd.DataFrame, store: dict[str, pd.DataFrame], rules: list[Rule],
                    per_day: int = BASELINE_STOCKS) -> pd.DataFrame:
    """zone_vs_market.evaluate for every timeframe and entry group (all signals, no early / late split:
    the groups are too small to halve)."""
    parts = []
    for timeframe in TIMEFRAMES:
        for group in GROUPS:
            trades = group_signals(signals, timeframe, group)
            if trades.empty:
                continue
            results = evaluate(trades, store, rules, per_day)
            parts.append(results[results["part"] == "all"].drop(columns="part")
                         .assign(timeframe=timeframe, group=group, signals=len(trades)))
            logger.info("done: %s %s (%d signals)", timeframe, group, len(trades))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def report_lines(results: pd.DataFrame) -> list[str]:
    lines = [f"Entry 1 / Entry 2 signals vs {BASELINE_STOCKS} random stocks of the same day, same exit rule, "
             f"{COST_PCT} % cost on both.",
             "Entry at the open of the session after the signal day. excess = signal minus random.",
             "t_stat beyond +/-2: unlikely to be luck (needs 30 signal days).", ""]
    for (timeframe, group), table in results.groupby(["timeframe", "group"], sort=False):
        count = int(table["signals"].iloc[0])
        flag = "  (too few signals: not reliable)" if count < MIN_SIGNALS else ""
        shown = table.drop(columns=["timeframe", "group", "signals"]).set_index("rule").astype(float)
        lines += [f"{timeframe}, {group}: {count} signals{flag}", shown.round(2).to_string(na_rep="-"), ""]
    return [*lines, "Past results do not predict future performance."]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not SIGNALS_PATH.is_file():
        logger.error("%s is missing: run analysis\\hh_hl_entries.py first", SIGNALS_PATH)
        return 1
    signals = pd.read_csv(SIGNALS_PATH)
    store = {ticker: bars.sort_values("Date").reset_index(drop=True)
             for ticker, bars in read_store(Settings().daily_bars_path).items()}
    results = evaluate_groups(signals, store, RULES)
    if results.empty:
        logger.error("No Daily or 2-hour signal in %s", SIGNALS_PATH)
        return 1
    lines = report_lines(results)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results.to_csv(OUTPUT_DIR / "entries_vs_market.csv", index=False)
    (OUTPUT_DIR / "entries_vs_market.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        logger.info(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
