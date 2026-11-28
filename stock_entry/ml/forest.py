"""Random forest, tested walk-forward: trained on the past, scored on the days that follow, then retrained."""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol

import numpy as np
import pandas as pd

from stock_entry.ml.config import MlConfig
from stock_entry.ml.dataset import evaluation_dates, model_columns

logger = logging.getLogger(__name__)

SCORE_COLUMNS = ["Ticker", "Date", "score"]


class Classifier(Protocol):
    def fit(self, features: pd.DataFrame, target: pd.Series) -> "Classifier": ...
    def predict_proba(self, features: pd.DataFrame) -> np.ndarray: ...


def make_forest(cfg: MlConfig) -> Classifier:
    from sklearn.ensemble import RandomForestClassifier   # imported here: the web app does not need scikit-learn

    return RandomForestClassifier(n_estimators=cfg.n_estimators, min_samples_leaf=cfg.min_samples_leaf,
                                  max_features=cfg.max_features, max_samples=cfg.max_samples,
                                  random_state=cfg.random_state, n_jobs=cfg.n_jobs)


def _fit(panel: pd.DataFrame, as_of: pd.Timestamp, cfg: MlConfig,
         make_model: Callable[[MlConfig], Classifier]) -> Classifier | None:
    """A model trained on every row whose outcome was known by `as_of`; None when there is none."""
    known = panel[panel["outcome_date"] <= as_of]
    if known.empty or known["target"].nunique() < 2:
        return None
    return make_model(cfg).fit(known[model_columns(cfg)], known["target"])


def _up_probability(model: Classifier, rows: pd.DataFrame, cfg: MlConfig) -> np.ndarray:
    return model.predict_proba(rows[model_columns(cfg)])[:, -1]


def walk_forward_scores(panel: pd.DataFrame, cfg: MlConfig,
                        make_model: Callable[[MlConfig], Classifier] = make_forest) -> pd.DataFrame:
    """Probability of "up" for every stock on every evaluation day (Ticker, Date, score).

    The evaluation days are cut into blocks of `retrain_every` sessions. Each block is scored by a model
    trained only on rows whose outcome was known on the block's first day."""
    dates = evaluation_dates(panel, cfg)
    per_block = max(1, cfg.retrain_every // cfg.eval_every)
    parts = []
    for start in range(0, len(dates), per_block):
        block = dates[start:start + per_block]
        model = _fit(panel, block[0], cfg, make_model)
        if model is None:
            logger.warning("no training rows before %s; block skipped", block[0].date())
            continue
        rows = panel[panel["Date"].isin(block)]
        parts.append(rows[["Ticker", "Date"]].assign(score=_up_probability(model, rows, cfg)))
        logger.info("forest: scored %d rows from %s", len(rows), block[0].date())
    if not parts:
        return pd.DataFrame(columns=SCORE_COLUMNS)
    return pd.concat(parts, ignore_index=True)[SCORE_COLUMNS]


def latest_scores(panel: pd.DataFrame, cfg: MlConfig,
                  make_model: Callable[[MlConfig], Classifier] = make_forest) -> pd.DataFrame:
    """Today's probability of "up" per stock: trained on every known outcome, scored on the latest day."""
    last_day = panel["Date"].max()
    model = _fit(panel, last_day, cfg, make_model)
    if model is None:
        raise ValueError("no row has a known outcome yet; the forest cannot be trained")
    rows = panel[panel["Date"] == last_day]
    return rows[["Ticker", "Date"]].assign(score=_up_probability(model, rows, cfg)).reset_index(drop=True)
