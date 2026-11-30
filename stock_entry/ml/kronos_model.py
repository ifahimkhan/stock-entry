"""Kronos (pretrained candlestick model, github.com/shiyu-coder/Kronos): forecast return per stock and day.

Kronos is not on PyPI. Clone it once (see analysis/README.md) into vendor/Kronos; its weights are downloaded
from the Hugging Face Hub on first use. Nothing is trained here: the model only sees the bars up to the day.
"""
from __future__ import annotations

import logging
import math
import sys
from typing import Any, Protocol

import pandas as pd

from stock_entry.ml.config import MlConfig

logger = logging.getLogger(__name__)

KRONOS_COLUMNS = {"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"}
SCORE_COLUMNS = ["Ticker", "Date", "score"]


class Predictor(Protocol):
    def predict_batch(self, df_list: list[pd.DataFrame], x_timestamp_list: list[pd.Series],
                      y_timestamp_list: list[pd.Series], pred_len: int, **kwargs: Any) -> list[pd.DataFrame]: ...


def load_predictor(cfg: MlConfig) -> Predictor:
    """The pretrained model and its tokenizer (CPU, or the GPU when torch sees one)."""
    if not (cfg.kronos_dir / "model" / "kronos.py").is_file():
        raise FileNotFoundError(f"Kronos is not in {cfg.kronos_dir}. Clone it: "
                                f"git clone https://github.com/shiyu-coder/Kronos {cfg.kronos_dir}")
    if str(cfg.kronos_dir) not in sys.path:
        sys.path.insert(0, str(cfg.kronos_dir))
    from model import Kronos, KronosPredictor, KronosTokenizer   # the cloned repository's package

    tokenizer = KronosTokenizer.from_pretrained(cfg.kronos_tokenizer)
    model = Kronos.from_pretrained(cfg.kronos_model)
    return KronosPredictor(model, tokenizer, max_context=cfg.kronos_max_context)


def _window(bars: pd.DataFrame, day: pd.Timestamp, lookback: int) -> pd.DataFrame | None:
    """The last `lookback` bars up to and including `day`; None when the stock has fewer, or no bar that day."""
    known = bars[bars["Date"] <= day]
    if len(known) < lookback or known["Date"].iloc[-1] != day:
        return None
    window = known.tail(lookback)
    return None if window[list(KRONOS_COLUMNS)].isna().any().any() else window


def kronos_scores(store: dict[str, pd.DataFrame], points: pd.DataFrame, predictor: Predictor,
                  cfg: MlConfig) -> pd.DataFrame:
    """Forecast return (close `horizon` bars ahead vs the last close) for each (Ticker, Date) in `points`.

    Points without `kronos_lookback` bars of history are left out."""
    ordered = {ticker: bars.sort_values("Date").reset_index(drop=True) for ticker, bars in store.items()}
    ready = []
    for ticker, day in points[["Ticker", "Date"]].itertuples(index=False):
        window = _window(ordered[ticker], pd.Timestamp(day), cfg.kronos_lookback) if ticker in ordered else None
        if window is not None:
            ready.append((ticker, pd.Timestamp(day), window))
    rows = []
    for start in range(0, len(ready), cfg.kronos_batch_size):
        batch = ready[start:start + cfg.kronos_batch_size]
        frames = [w[list(KRONOS_COLUMNS)].rename(columns=KRONOS_COLUMNS).reset_index(drop=True) for _, _, w in batch]
        past = [w["Date"].reset_index(drop=True) for _, _, w in batch]
        # Only weekday / day / month of the future bars are used; business days stand in for sessions.
        future = [pd.Series(pd.bdate_range(day + pd.Timedelta(days=1), periods=cfg.horizon)) for _, day, _ in batch]
        forecasts = predictor.predict_batch(
            df_list=frames, x_timestamp_list=past, y_timestamp_list=future, pred_len=cfg.horizon,
            T=cfg.kronos_temperature, top_p=cfg.kronos_top_p, sample_count=cfg.kronos_sample_count, verbose=False)
        for (ticker, day, window), forecast in zip(batch, forecasts):
            last_close = float(window["Close"].iloc[-1])
            score = float(forecast["close"].iloc[-1]) / last_close - 1 if last_close > 0 else math.nan
            if math.isfinite(score):
                rows.append((ticker, day, score))
            else:
                logger.warning("kronos: no usable forecast for %s on %s; left out", ticker, day.date())
        logger.info("kronos: %d / %d forecasts", min(start + cfg.kronos_batch_size, len(ready)), len(ready))
    return pd.DataFrame(rows, columns=SCORE_COLUMNS)
