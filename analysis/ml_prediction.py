"""Will a stock close higher N bars from now? A random forest and the pretrained Kronos model, same test.

Run:  .venv\\Scripts\\python.exe analysis\\ml_prediction.py            (forest + Kronos)
      .venv\\Scripts\\python.exe analysis\\ml_prediction.py --skip-kronos
      .venv\\Scripts\\python.exe analysis\\ml_prediction.py --kronos-stocks 100   (Kronos on 100 stocks, every day)
      .venv\\Scripts\\python.exe analysis\\ml_prediction.py --kronos-dates 10 --limit-stocks 50   (quick trial)

Both models are scored on the same (stock, day) rows, each using only the bars up to that day's close.
Kronos forecasts are slow on a CPU; they are saved after every day, so a stopped run continues where it was.
Output in analysis/output/ml/. See analysis/README.md for every assumption.
Past results do not predict future performance.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stock_entry.daily_store import read_store  # noqa: E402
from stock_entry.ml.config import MlConfig  # noqa: E402
from stock_entry.ml.dataset import build_panel  # noqa: E402
from stock_entry.ml.evaluate import join_outcomes, summarize  # noqa: E402
from stock_entry.ml.forest import latest_scores, walk_forward_scores  # noqa: E402
from stock_entry.ml.kronos_model import SCORE_COLUMNS, Predictor, kronos_scores, load_predictor  # noqa: E402

logger = logging.getLogger("ml_prediction")

FOREST, KRONOS = "Random forest", "Kronos"
MEASURES = [  # (key from summarize, label, decimals)
    ("rows", "Rows scored (stock x day)", 0), ("dates", "Days", 0),
    ("base_rate_pct", "Rose anyway, % (always buy)", 1), ("universe_net_ret_pct", "Always buy: avg return after cost, %", 2),
    ("signals", "Buy signals", 0), ("precision_pct", "Signals that rose, %", 1),
    ("signal_net_ret_pct", "Signals: avg return after cost, %", 2),
    ("signal_excess_ret_pct", "Signals: vs average stock that day, %", 2),
    ("rank_ic", "Rank correlation score vs return", 3), ("rank_ic_t", "  its t-statistic over days", 2),
    ("top_picks", "Top picks (best scores each day)", 0), ("top_precision_pct", "Top picks that rose, %", 1),
    ("top_net_ret_pct", "Top picks: avg return after cost, %", 2),
    ("top_excess_ret_pct", "Top picks: vs average stock that day, %", 2),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--horizon", type=int, default=MlConfig.horizon, help="bars ahead (default %(default)s)")
    parser.add_argument("--limit-stocks", type=int, default=None, help="first N stocks only (quick trial)")
    parser.add_argument("--skip-kronos", action="store_true", help="random forest only")
    parser.add_argument("--no-swings", action="store_true", help="forest without the app's swing features")
    parser.add_argument("--kronos-dates", type=int, default=None,
                        help="Kronos on the latest N evaluation days only (it is slow on a CPU)")
    parser.add_argument("--kronos-stocks", type=int, default=None,
                        help="Kronos on a fixed random sample of N stocks only (same reason)")
    args = parser.parse_args()
    for name in ("horizon", "limit_stocks", "kronos_dates", "kronos_stocks"):
        value = getattr(args, name)
        if value is not None and value < 1:
            parser.error(f"--{name.replace('_', '-')} must be 1 or more, got {value}")
    return args


def read_scores(path: Path) -> pd.DataFrame:
    if not path.is_file() or path.stat().st_size == 0:
        return pd.DataFrame({"Ticker": pd.Series(dtype=str), "Date": pd.Series(dtype="datetime64[ns]"),
                             "score": pd.Series(dtype=float)})[SCORE_COLUMNS]
    scores = pd.read_csv(path, dtype={"Ticker": str})
    return scores.assign(Date=pd.to_datetime(scores["Date"]))


def kronos_walk(store: dict[str, pd.DataFrame], points: pd.DataFrame, predictor: Predictor, cfg: MlConfig,
                path: Path) -> pd.DataFrame:
    """Kronos forecasts for `points`, newest day first; forecasts already in `path` are not computed again."""
    saved = read_scores(path)
    done = set(zip(saved["Ticker"], saved["Date"]))
    todo = points[pd.Series([key not in done for key in zip(points["Ticker"], points["Date"])],
                            index=points.index, dtype=bool)]
    days = sorted(todo["Date"].unique(), reverse=True)
    for number, day in enumerate(days, start=1):
        fresh = kronos_scores(store, todo[todo["Date"] == day], predictor, cfg)
        fresh.to_csv(path, mode="a", header=not path.is_file() or path.stat().st_size == 0, index=False)
        logger.info("kronos: day %d / %d (%s), %d stocks", number, len(days), pd.Timestamp(day).date(), len(fresh))
    scores = read_scores(path)
    return scores.merge(points[["Ticker", "Date"]], on=["Ticker", "Date"])


def format_value(value: float | int | None, decimals: int) -> str:
    return "-" if value is None else f"{value:,.{decimals}f}"


def report_lines(title: str, results: dict[str, dict], cfg: MlConfig) -> list[str]:
    names = list(results)
    lines = [title, f"{'':42}" + "".join(f"{name:>16}" for name in names)]
    for key, label, decimals in MEASURES:
        lines.append(f"{label:42}" + "".join(f"{format_value(results[n][key], decimals):>16}" for n in names))
    for name in names:
        if results[name]["signals"] < cfg.min_sample:
            lines.append(f"  ! {name}: fewer than {cfg.min_sample} signals - not reliable")
    return lines + [""]


def run(args: argparse.Namespace) -> list[str]:
    cfg = dataclasses.replace(MlConfig(), horizon=args.horizon, eval_every=args.horizon,
                              swing_features=not args.no_swings)
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    store = read_store(cfg.daily_bars_path)
    if not store:
        raise FileNotFoundError(f"no daily bars in {cfg.daily_bars_path}")
    if args.limit_stocks:
        store = dict(list(store.items())[:args.limit_stocks])
    panel = build_panel(store, cfg)
    logger.info("%d stocks, %d rows, %s to %s", panel["Ticker"].nunique(), len(panel),
                panel["Date"].min().date(), panel["Date"].max().date())

    forest = walk_forward_scores(panel, cfg)
    if forest.empty:
        raise ValueError("no evaluation day: the history is shorter than first_test_session + horizon")
    forest.to_csv(cfg.output_dir / f"forest_scores_h{cfg.horizon}.csv", index=False)
    forest_joined = join_outcomes(forest, panel)
    title = f"Close higher after {cfg.horizon} bars? Walk-forward test, {forest['Date'].min().date()} to {forest['Date'].max().date()}"
    lines = report_lines(title + " - every scored row",
                         {FOREST: summarize(forest_joined, cfg.forest_threshold, cfg)}, cfg)
    latest = latest_scores(panel, cfg).rename(columns={"score": "forest_up_probability"})

    if not args.skip_kronos:
        days = sorted(forest["Date"].unique())[-args.kronos_dates:] if args.kronos_dates else forest["Date"].unique()
        points = forest[forest["Date"].isin(days)][["Ticker", "Date"]]
        latest_points = latest[["Ticker", "Date"]]
        if args.kronos_stocks:
            tickers = pd.Series(sorted(points["Ticker"].unique()))
            chosen = set(tickers.sample(min(args.kronos_stocks, len(tickers)), random_state=cfg.random_state))
            points = points[points["Ticker"].isin(chosen)]
            latest_points = latest_points[latest_points["Ticker"].isin(chosen)]
        predictor = load_predictor(cfg)
        # Saved forecasts are reused, so the file name carries everything that changes a forecast.
        suffix = (f"h{cfg.horizon}_{cfg.kronos_model.split('/')[-1]}_look{cfg.kronos_lookback}"
                  f"_n{cfg.kronos_sample_count}_t{cfg.kronos_temperature}_p{cfg.kronos_top_p}")
        kronos = kronos_walk(store, points, predictor, cfg, cfg.output_dir / f"kronos_scores_{suffix}.csv")
        kronos_joined = join_outcomes(kronos, panel)
        both = forest_joined.merge(kronos_joined[["Ticker", "Date"]], on=["Ticker", "Date"])
        lines += report_lines(title + " - same rows for both models",
                              {FOREST: summarize(both, cfg.forest_threshold, cfg),
                               KRONOS: summarize(kronos_joined, cfg.kronos_threshold, cfg)}, cfg)
        today = kronos_scores(store, latest_points, predictor, cfg)
        latest = latest.merge(today.rename(columns={"score": "kronos_forecast_return"}), on=["Ticker", "Date"], how="left")

    latest.sort_values("forest_up_probability", ascending=False).to_csv(
        cfg.output_dir / f"predictions_latest_h{cfg.horizon}.csv", index=False)
    lines.append("Past results do not predict future performance.")
    (cfg.output_dir / f"report_h{cfg.horizon}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    sys.stdout.write("\n" + "\n".join(run(parse_args())) + "\n")


if __name__ == "__main__":
    main()
