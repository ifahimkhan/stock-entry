"""How good a model's scores were: the same measures for every model, on the same rows."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from stock_entry.ml.config import MlConfig

PCT = 100.0
OUTCOMES = ["target", "fwd_ret_pct", "trade_ret_pct"]


def join_outcomes(scores: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """scores (Ticker, Date, score) + what happened next; rows without an outcome yet, or without a
    finite score, are dropped."""
    joined = scores.merge(panel[["Ticker", "Date", *OUTCOMES]], on=["Ticker", "Date"], how="inner")
    joined = joined.assign(score=joined["score"].astype(float).replace([np.inf, -np.inf], np.nan))
    return joined.dropna(subset=["score", *OUTCOMES]).reset_index(drop=True)


def _mean(values: pd.Series) -> float | None:
    return float(values.mean()) if len(values) else None


def _rank_ic(joined: pd.DataFrame) -> tuple[float | None, float | None]:
    """Average per-day rank correlation between score and forward return, and its t-statistic over days."""
    daily = (joined.groupby("Date")[["score", "fwd_ret_pct"]]
             .apply(lambda day: day["score"].rank().corr(day["fwd_ret_pct"].rank())).dropna())
    if daily.empty:
        return None, None
    spread = float(daily.std(ddof=1)) if len(daily) > 1 else 0.0
    t_stat = float(daily.mean()) / (spread / math.sqrt(len(daily))) if spread > 0 else None
    return float(daily.mean()), t_stat


def _top_picks(joined: pd.DataFrame, share: float) -> pd.DataFrame:
    """Each day's best-scored `share` of the stocks (at least one)."""
    rank = joined.groupby("Date")["score"].rank(method="first", ascending=False)
    size = (joined.groupby("Date")["score"].transform("size") * share).clip(lower=1.0)
    return joined[rank <= size]


def summarize(joined: pd.DataFrame, threshold: float, cfg: MlConfig) -> dict[str, float | int | None]:
    """Measures of one model on `joined` (from join_outcomes). A signal is a score at or above `threshold`.

    base_rate_pct: share of rows that rose (what "always buy" gets).  precision_pct: share of signals that rose.
    *_net_ret_pct: average trade return (next open to the close `horizon` bars later) after cost.
    *_excess_ret_pct: the same trades against the average stock of the same day (cost cancels out), so a
    model gets no credit for only picking days when the whole market rose.
    rank_ic: does a higher score mean a higher return? (0 = no, 1 = perfect).  top_*: the best-scored
    `top_share` of the stocks each day."""
    net = joined["trade_ret_pct"] - cfg.cost_pct
    excess = joined["trade_ret_pct"] - joined.groupby("Date")["trade_ret_pct"].transform("mean")
    signal = joined["score"] >= threshold
    top = _top_picks(joined, cfg.top_share)
    rank_ic, rank_ic_t = _rank_ic(joined)
    hit_rate = _mean(joined.loc[signal, "target"])
    top_hit_rate = _mean(top["target"])
    return {
        "rows": int(len(joined)),
        "dates": int(joined["Date"].nunique()),
        "base_rate_pct": _mean(joined["target"] * PCT),
        "universe_net_ret_pct": _mean(net),
        "signals": int(signal.sum()),
        "precision_pct": None if hit_rate is None else hit_rate * PCT,
        "signal_net_ret_pct": _mean(net[signal]),
        "signal_excess_ret_pct": _mean(excess[signal]),
        "rank_ic": rank_ic,
        "rank_ic_t": rank_ic_t,
        "top_picks": int(len(top)),
        "top_precision_pct": None if top_hit_rate is None else top_hit_rate * PCT,
        "top_net_ret_pct": _mean(net.loc[top.index]),
        "top_excess_ret_pct": _mean(excess.loc[top.index]),
    }
