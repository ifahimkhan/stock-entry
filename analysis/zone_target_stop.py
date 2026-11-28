"""Zone Entry signals under other exit rules: which target / stop / holding time would have paid?

Run:  .venv\\Scripts\\python.exe analysis\\zone_target_stop.py

The signals of data/zone_entry_trades.csv are scored again with stock_entry.zone_backtest.score for every
rule of the grid (the entry stays the next open). Trying many rules always finds one that looks good by
luck, so the best rule is chosen on the earlier half of the signals and then checked on the later half.
Output: analysis/output/ml/zone_target_stop.csv and zone_target_stop.txt.
Past results do not predict future performance.
"""
from __future__ import annotations

import logging
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stock_entry.config import Settings  # noqa: E402
from stock_entry.daily_store import read_store  # noqa: E402
from stock_entry.zone_backtest import Signal, read_trades, score  # noqa: E402

logger = logging.getLogger("zone_target_stop")

PCT = 100.0
COST_PCT = 0.2                                   # round trip, taken off every trade
TARGETS = (0.03, 0.05, 0.08, 0.10, 0.15)
STOPS = (0.02, 0.03, 0.05, 0.08)
SESSIONS = (10, 20, 40)
HOLD_SESSIONS = (5, 10, 20, 40)                  # no target, no stop: sell at that session's close
NO_LEVEL = 10.0                                  # a target / stop that no price reaches
MIN_DAYS = 30                                    # fewer signal days than this: no t-statistic
OUTPUT_DIR = ROOT / "analysis" / "output" / "ml"
RESULT_COLUMNS = ["rule", "part", "trades", "days", "win_pct", "loss_pct", "timeout_pct", "avg_net_ret_pct",
                  "t_stat"]


@dataclass(frozen=True)
class Rule:
    target: float
    stop: float
    sessions: int

    @property
    def name(self) -> str:
        if self.target >= NO_LEVEL:
            return f"hold {self.sessions} sessions"
        return f"+{self.target:.0%} / -{self.stop:.0%} / {self.sessions} sessions"


def grid() -> list[Rule]:
    rules = [Rule(target, stop, sessions) for sessions in SESSIONS for target in TARGETS for stop in STOPS]
    return rules + [Rule(NO_LEVEL, NO_LEVEL, sessions) for sessions in HOLD_SESSIONS]


def rescore(trades: pd.DataFrame, store: dict[str, pd.DataFrame], rule: Rule) -> pd.DataFrame:
    """Every signal scored under `rule`; trades still open under it (too few sessions so far) are left out."""
    rows = []
    for row in trades.itertuples(index=False):
        bars = store.get(row.ticker)
        if bars is None:
            continue
        day = pd.Timestamp(row.signal_at).normalize()
        after = bars[bars["Date"] > day].head(rule.sessions)   # all the bars `score` can use
        signal = Signal(row.timeframe, row.ticker, row.hh_at, row.signal_at, row.pattern, row.hh_close, None)
        rows.append(score(signal, after, rule.target, rule.stop, rule.sessions))
    scored = pd.DataFrame(rows)
    if scored.empty:
        return scored
    return scored[scored["outcome"] != "open"].reset_index(drop=True)


def measure(scored: pd.DataFrame, rule: Rule, part: str) -> dict:
    """Result of one rule on `scored`. t_stat is over signal days (trades of one day move together)."""
    if scored.empty:
        return {"rule": rule.name, "part": part, "trades": 0, "days": 0, "win_pct": None, "loss_pct": None,
                "timeout_pct": None, "avg_net_ret_pct": None, "t_stat": None}
    net = scored["return_pct"].astype(float) - COST_PCT
    daily = net.groupby(pd.to_datetime(scored["signal_at"]).dt.normalize()).mean()
    spread = float(daily.std(ddof=1)) if len(daily) >= MIN_DAYS else 0.0
    share = scored["outcome"].value_counts(normalize=True) * PCT
    return {"rule": rule.name, "part": part, "trades": int(len(scored)), "days": int(len(daily)),
            "win_pct": float(share.get("win", 0.0)), "loss_pct": float(share.get("loss", 0.0)),
            "timeout_pct": float(share.get("timeout", 0.0)), "avg_net_ret_pct": float(net.mean()),
            "t_stat": float(daily.mean()) / (spread / math.sqrt(len(daily))) if spread > 0 else None}


def split_day(trades: pd.DataFrame) -> pd.Timestamp:
    """The median signal day: signals before it choose the rule, the others check it."""
    days = pd.to_datetime(trades["signal_at"]).dt.normalize().sort_values()
    return days.iloc[len(days) // 2]


def evaluate(trades: pd.DataFrame, store: dict[str, pd.DataFrame], rules: list[Rule]) -> pd.DataFrame:
    """One row per rule and part ("all", "early", "late")."""
    cut = split_day(trades)
    rows = []
    for rule in rules:
        scored = rescore(trades, store, rule)
        early = scored[pd.to_datetime(scored["signal_at"]).dt.normalize() < cut] if len(scored) else scored
        late = scored[pd.to_datetime(scored["signal_at"]).dt.normalize() >= cut] if len(scored) else scored
        rows += [measure(scored, rule, "all"), measure(early, rule, "early"), measure(late, rule, "late")]
        logger.info("scored: %s", rule.name)
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


def report_lines(results: pd.DataFrame, cut: pd.Timestamp) -> list[str]:
    def part(name: str) -> pd.DataFrame:
        return results[results["part"] == name].set_index("rule")

    whole, early, late = part("all"), part("early"), part("late")
    best = early["avg_net_ret_pct"].astype(float).idxmax()
    lines = [f"Zone Entry signals under {len(whole)} exit rules. Entry at the next open; {COST_PCT} % cost taken off.",
             "", "All signals, best average return first:",
             whole.sort_values("avg_net_ret_pct", ascending=False).drop(columns="part").round(2).to_string(),
             "", f"Honest check. Rule chosen on signals before {cut.date()}: {best}",
             f"  before (chosen on these): {early.loc[best, 'trades']} trades, "
             f"avg {early.loc[best, 'avg_net_ret_pct']:.2f} %",
             f"  after  (never seen):      {late.loc[best, 'trades']} trades, "
             f"avg {late.loc[best, 'avg_net_ret_pct']:.2f} %, win {late.loc[best, 'win_pct']:.1f} %",
             f"Rules with a positive average in both halves: "
             f"{int(((early['avg_net_ret_pct'] > 0) & (late['avg_net_ret_pct'] > 0)).sum())} of {len(whole)}",
             f"Rules with a positive average after {cut.date()}: {int((late['avg_net_ret_pct'] > 0).sum())}",
             "Past results do not predict future performance."]
    return lines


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
    results = evaluate(trades, store, grid())
    lines = report_lines(results, split_day(trades))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results.to_csv(OUTPUT_DIR / "zone_target_stop.csv", index=False)
    (OUTPUT_DIR / "zone_target_stop.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        logger.info(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
