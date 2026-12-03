"""Today's "close higher in N sessions?" score of every stock, for the page's ML Prediction list.

    python -m stock_entry.ml.predict_job              (about 5 minutes; needs scikit-learn: requirements-ml.txt)
    python -m stock_entry.ml.predict_job --no-track   (today's scores only, keeps the saved track record)

Runs on this machine, not on the live site: it trains the random forest of stock_entry/ml on
data/daily_bars.csv (every row whose outcome is known) and scores the latest day. The file it writes,
data/ml_predictions.json, is what the page reads; commit and push it to publish. The job then keeps today's
list in data/ml_history.csv and checks the earlier lists (stock_entry/ml/live_record.py -> data/ml_live.json).

The same file carries the model's walk-forward track record (trained only on the past, scored on the days
that followed), so the page shows how the scores did before, next to the scores of today.
Past results do not predict future performance. Not investment advice.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.ml.config import MlConfig
from stock_entry.ml.dataset import build_panel
from stock_entry.ml.evaluate import join_outcomes, summarize
from stock_entry.ml.forest import Classifier, latest_scores, make_forest, walk_forward_scores
from stock_entry.ml.store import read_predictions
from stock_entry.tickers import load_universe

logger = logging.getLogger(__name__)
MODEL_NAME = "Random forest"
SCORE_DECIMALS = 4
TRACK_DECIMALS = 3
# Measures of stock_entry.ml.evaluate.summarize kept for the page.
TRACK_KEYS = ("rows", "dates", "base_rate_pct", "universe_net_ret_pct", "signals", "precision_pct",
              "signal_net_ret_pct", "signal_excess_ret_pct", "rank_ic", "rank_ic_t", "top_picks",
              "top_precision_pct", "top_net_ret_pct", "top_excess_ret_pct")
MakeModel = Callable[[MlConfig], Classifier]


def _day(value: Any) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def today_scores(panel: pd.DataFrame, cfg: MlConfig, tickers: set[str] | None = None,
                 make_model: MakeModel = make_forest) -> list[dict[str, Any]]:
    """The latest day's probability of "up" per stock, best first, with its rank (1 = highest).
    `tickers`: only these stocks are listed (the model is still trained on every stock of the panel)."""
    latest = latest_scores(panel, cfg, make_model)
    if tickers is not None:
        latest = latest[latest["Ticker"].isin(tickers)]
    ordered = latest.sort_values(["score", "Ticker"], ascending=[False, True]).reset_index(drop=True)
    return [{"ticker": row.Ticker, "score": round(float(row.score), SCORE_DECIMALS), "rank": position + 1}
            for position, row in enumerate(ordered.itertuples(index=False))]


def track_record(panel: pd.DataFrame, cfg: MlConfig, make_model: MakeModel = make_forest) -> dict[str, Any] | None:
    """How the scores did in the walk-forward test; None when the history is too short for one test day."""
    scores = walk_forward_scores(panel, cfg, make_model)
    joined = join_outcomes(scores, panel)
    if joined.empty:
        return None
    measures = summarize(joined, cfg.forest_threshold, cfg)
    rounded = {key: (round(value, TRACK_DECIMALS) if isinstance(value, float) else value)
               for key, value in measures.items() if key in TRACK_KEYS}
    return {**rounded, "from": _day(joined["Date"].min()), "to": _day(joined["Date"].max())}


def build_predictions(store: dict[str, pd.DataFrame], cfg: MlConfig, tickers: set[str] | None = None,
                      track: dict[str, Any] | None = None, with_track: bool = True,
                      make_model: MakeModel = make_forest, now: datetime | None = None) -> dict[str, Any]:
    """The content of data/ml_predictions.json. `track`: a saved track record, kept when `with_track` is off."""
    panel = build_panel(store, cfg)
    logger.info("%d stocks, %d rows, %s to %s", panel["Ticker"].nunique(), len(panel),
                _day(panel["Date"].min()), _day(panel["Date"].max()))
    return {
        "data_date": _day(panel["Date"].max()),
        "generated_at": (now or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S"),
        "model": MODEL_NAME, "horizon": cfg.horizon, "threshold": cfg.forest_threshold,
        "top_share": cfg.top_share, "cost_pct": cfg.cost_pct, "swing_features": cfg.swing_features,
        "predictions": today_scores(panel, cfg, tickers, make_model),
        "track": track_record(panel, cfg, make_model) if with_track else track,
    }


def run(settings: Settings, cfg: MlConfig, with_track: bool = True) -> int:
    store = read_store(settings.daily_bars_path)
    if not store:
        logger.error("No daily bars in %s: run a scan first", settings.daily_bars_path)
        return 1
    tickers = {ticker.symbol for ticker in load_universe(
        (settings.universe_path, settings.tickers_path), settings.default_suffix,
        settings.excluded_sectors, settings.exclude_banks, settings.exclude_financials)}
    saved = None
    if not with_track:
        try:
            saved = read_predictions(settings.ml_predictions_path).get("track")
        except (OSError, ValueError):
            logger.warning("No saved track record to keep; run once without --no-track")
    result = build_predictions(store, cfg, tickers, track=saved, with_track=with_track)
    path: Path = settings.ml_predictions_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    best = ", ".join(f"{row['ticker']} {row['score']:.2f}" for row in result["predictions"][:5])
    logger.info("Saved %d scores for %s to %s. Highest: %s", len(result["predictions"]), result["data_date"], path.name, best)
    from stock_entry.ml.live_record import run as keep_record   # imported here: live_record reads this file's output

    if keep_record(settings) != 0:   # the scores are saved; only the record of the lists is missing
        logger.warning("The record of the published lists was not updated")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-track", action="store_true", help="today's scores only; keep the saved track record")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return run(Settings(), MlConfig(), with_track=not args.no_track)


if __name__ == "__main__":
    sys.exit(main())
