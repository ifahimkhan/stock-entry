"""How good the signal model's win probabilities were on the walk-forward trades."""
from __future__ import annotations

import math

import pandas as pd

from stock_entry.ml.config import SignalConfig

PCT = 100.0
BUCKET_COLUMNS = ["low", "high", "trades", "win_rate_pct", "avg_net_ret_pct"]


def auc(score: pd.Series, target: pd.Series) -> float | None:
    """Chance that a random winner got a higher score than a random loser (0.5 = no skill, ties count half)."""
    wins = target.to_numpy(dtype=float) == 1
    n_win, n_loss = int(wins.sum()), int((~wins).sum())
    if not n_win or not n_loss:
        return None
    ranks = score.rank(method="average").to_numpy(dtype=float)
    return float((ranks[wins].sum() - n_win * (n_win + 1) / 2) / (n_win * n_loss))


def _auc_p_value(value: float, n_win: int, n_loss: int) -> float:
    """Two-sided p-value of an AUC against 0.5 (normal approximation of the rank-sum test)."""
    spread = math.sqrt((n_win + n_loss + 1) / (12 * n_win * n_loss))
    return math.erfc(abs(value - 0.5) / spread / math.sqrt(2))


def _rates(part: pd.DataFrame, cfg: SignalConfig) -> tuple[float | None, float | None]:
    if part.empty:
        return None, None
    return float(part["target"].mean() * PCT), float(part["return_pct"].mean() - cfg.cost_pct)


def bucket_table(scored: pd.DataFrame, cfg: SignalConfig) -> pd.DataFrame:
    """Trades grouped by win probability (`probability_edges`): how many, how many won, average return
    after cost. The edges are fixed numbers, so a group does not depend on trades that came later."""
    edges = [0.0, *cfg.probability_edges, 1.0]
    rows = []
    for low, high in zip(edges[:-1], edges[1:]):
        inside = (scored["win_probability"] >= low) & ((scored["win_probability"] < high) | (high == 1.0))
        rows.append((low, high, int(inside.sum()), *_rates(scored[inside], cfg)))
    return pd.DataFrame(rows, columns=BUCKET_COLUMNS)


def bucket_rate(probability: float, buckets: pd.DataFrame) -> tuple[float | None, int]:
    """(win rate %, trades) of the tested group this probability falls in."""
    inside = buckets[(buckets["low"] <= probability) & ((probability < buckets["high"]) | (buckets["high"] == 1.0))]
    if inside.empty:
        return None, 0
    rate = inside["win_rate_pct"].iloc[0]
    return (None if pd.isna(rate) else float(rate)), int(inside["trades"].iloc[0])


def signal_summary(scored: pd.DataFrame, cfg: SignalConfig) -> dict[str, object]:
    """Measures over all walk-forward trades. win_rate_pct is what "take every signal" got."""
    win_rate, net = _rates(scored, cfg)
    value = auc(scored["win_probability"], scored["target"]) if len(scored) else None
    wins = int((scored["target"] == 1).sum())
    return {
        "trades": int(len(scored)),
        "first_day": scored["signal_day"].min() if len(scored) else None,
        "last_day": scored["signal_day"].max() if len(scored) else None,
        "win_rate_pct": win_rate,
        "avg_net_ret_pct": net,
        "auc": value,
        "auc_p_value": None if value is None else _auc_p_value(value, wins, len(scored) - wins),
    }
