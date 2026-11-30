"""When a Zone Entry signal fires, what is the chance the trade wins? Random forest on the app's own trades.

Run:  .venv\\Scripts\\python.exe analysis\\signal_win_probability.py

Reads data/zone_entry_trades.csv (update it first: python -m stock_entry.zone_backtest) and the daily bars.
Writes to analysis/output/ml/:
  signal_report.txt              the walk-forward test: did a higher probability mean more wins?
  signal_scores.csv              every tested trade with the probability it got before its entry
  signal_predictions_latest.csv  the open signals, best probability first
See analysis/README.md for every assumption. Past results do not predict future performance.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stock_entry.daily_store import read_store  # noqa: E402
from stock_entry.ml.config import MlConfig, SignalConfig  # noqa: E402
from stock_entry.ml.dataset import build_panel  # noqa: E402
from stock_entry.ml.signal_evaluate import bucket_rate, bucket_table, signal_summary  # noqa: E402
from stock_entry.ml.signal_model import latest_signals, signal_table, walk_forward_signals  # noqa: E402
from stock_entry.zone_backtest import MAX_SESSIONS, STOP, TARGET, read_trades  # noqa: E402

logger = logging.getLogger("signal_win_probability")

PCT = 100.0
SIGNIFICANT = 0.05
SCORE_COLUMNS = ["timeframe", "ticker", "pattern", "signal_at", "outcome", "return_pct", "win_probability", "block"]
LATEST_COLUMNS = ["ticker", "timeframe", "pattern", "signal_at", "enter", "win_probability_pct",
                  "tested_win_rate_pct", "tested_trades"]


def break_even_pct(cfg: SignalConfig) -> float:
    """Win rate at which +TARGET / -STOP trades earn nothing after cost."""
    return (STOP * PCT + cfg.cost_pct) / ((TARGET + STOP) * PCT) * PCT


def _number(value: object, decimals: int) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:,.{decimals}f}"


def verdict(summary: dict, buckets: pd.DataFrame, cfg: SignalConfig) -> str:
    if summary["auc"] is None:
        return "Not enough finished trades to test the model."
    best = buckets.iloc[-1]
    reliable = summary["auc_p_value"] < SIGNIFICANT and summary["auc"] > 0.5
    profitable = best["trades"] >= cfg.min_sample and (best["win_rate_pct"] or 0) > break_even_pct(cfg)
    if reliable and profitable:
        return "The probabilities carried information and the best group was above break-even in this test."
    if reliable:
        return "The probabilities ranked trades better than chance, but the best group was not above break-even."
    return "The probabilities did not rank trades better than chance. Do not rely on them."


def report_lines(summary: dict, buckets: pd.DataFrame, cfg: SignalConfig) -> list[str]:
    days = "n/a" if summary["first_day"] is None else f"{summary['first_day'].date()} to {summary['last_day'].date()}"
    lines = [
        "Zone Entry signals: win probability from a random forest, walk-forward test",
        f"Trade: entry at the next open, win = +{TARGET:.0%} before -{STOP:.0%}, else loss or "
        f"timeout after {MAX_SESSIONS} sessions.",
        f"Break-even win rate after {cfg.cost_pct} % cost: {break_even_pct(cfg):.1f} %",
        "",
        f"Tested trades: {summary['trades']}  ({days})",
        f"Take every signal: {_number(summary['win_rate_pct'], 1)} % won, "
        f"average return after cost {_number(summary['avg_net_ret_pct'], 2)} %",
        f"AUC (0.5 = no skill): {_number(summary['auc'], 3)}   p-value: {_number(summary['auc_p_value'], 3)}",
        "",
        f"{'Win probability':<18}{'Trades':>8}{'Won, %':>10}{'Avg return after cost, %':>28}",
    ]
    for row in buckets.itertuples(index=False):
        label = f"{row.low * PCT:.0f} - {row.high * PCT:.0f} %"
        flag = "  (too few)" if row.trades < cfg.min_sample else ""
        lines.append(f"{label:<18}{row.trades:>8}{_number(row.win_rate_pct, 1):>10}"
                     f"{_number(row.avg_net_ret_pct, 2):>28}{flag}")
    return [*lines, "", verdict(summary, buckets, cfg), "Past results do not predict future performance."]


def latest_table(latest: pd.DataFrame, buckets: pd.DataFrame) -> pd.DataFrame:
    """The open signals for the page / a spreadsheet: probability and what that probability did in the test."""
    tested = [bucket_rate(p, buckets) for p in latest["win_probability"]]
    out = latest.assign(
        enter=["next open" if s == 0 else "already entered" for s in latest["sessions"]],
        win_probability_pct=(latest["win_probability"] * PCT).round(1),
        tested_win_rate_pct=[None if rate is None else round(rate, 1) for rate, _ in tested],
        tested_trades=[count for _, count in tested])
    return out.sort_values(["sessions", "win_probability_pct"], ascending=[True, False])[LATEST_COLUMNS]


def run(cfg: SignalConfig, price_cfg: MlConfig) -> int:
    store = read_store(price_cfg.daily_bars_path)
    trades = read_trades(cfg.trades_path)
    if not store or trades.empty:
        logger.error("Need daily bars (%s) and trades (%s): run the scan and stock_entry.zone_backtest first",
                     price_cfg.daily_bars_path, cfg.trades_path)
        return 1
    table = signal_table(trades, build_panel(store, price_cfg), price_cfg)
    logger.info("%d trades with features (%d finished)", len(table), int(table["target"].notna().sum()))
    scored = walk_forward_signals(table, cfg, price_cfg)
    summary, buckets = signal_summary(scored, cfg), bucket_table(scored, cfg)
    lines = report_lines(summary, buckets, cfg)

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    (cfg.output_dir / "signal_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    scored[SCORE_COLUMNS].to_csv(cfg.output_dir / "signal_scores.csv", index=False)
    try:
        latest = latest_table(latest_signals(table, cfg, price_cfg), buckets)
    except ValueError as error:
        logger.error("No list of open signals: %s", error)
        return 1
    latest.to_csv(cfg.output_dir / "signal_predictions_latest.csv", index=False)
    for line in lines:
        logger.info(line)
    logger.info("Open signals (%d):\n%s", len(latest), latest.to_string(index=False))
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # The signal is itself a swing pattern, so the swing features of the direction study are left out.
    return run(SignalConfig(), MlConfig(swing_features=False))


if __name__ == "__main__":
    raise SystemExit(main())
