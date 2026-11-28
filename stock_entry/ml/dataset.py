"""All stocks in one table: features known at each close, and what happened over the next `horizon` bars."""
from __future__ import annotations

import pandas as pd

from stock_entry.ml.config import MlConfig
from stock_entry.ml.features import feature_columns, ticker_features
from stock_entry.ml.swing_features import SWING_FEATURES, swing_features

PCT = 100.0
OUTCOME_COLUMNS = ["target", "fwd_ret_pct", "trade_ret_pct", "outcome_date"]
MARKET_COLUMNS = ["mkt_ret", "rel_ret"]


def model_columns(cfg: MlConfig) -> list[str]:
    return feature_columns(cfg) + MARKET_COLUMNS + (SWING_FEATURES if cfg.swing_features else [])


def add_outcomes(bars: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """bars + the outcome of each bar; the last `horizon` bars have none yet (NaN / NaT).

    fwd_ret_pct: this close to the close `horizon` bars later. target: 1 when that is a rise.
    trade_ret_pct: the next bar's open to that same close (a signal is known at the close, so the earliest
    entry is the next open). outcome_date: the day the outcome is known."""
    close, later = bars["Close"].astype(float), bars["Close"].astype(float).shift(-horizon)
    entry = bars["Open"].astype(float).shift(-1)
    return bars.assign(fwd_ret_pct=(later / close - 1) * PCT,
                       trade_ret_pct=(later / entry - 1) * PCT,
                       target=(later > close).astype(float).where(later.notna()),
                       outcome_date=bars["Date"].shift(-horizon))


def build_panel(store: dict[str, pd.DataFrame], cfg: MlConfig) -> pd.DataFrame:
    """One row per stock and day with complete features, oldest day first.

    With `swing_features` the app's swing structure is added, as it was known on each day.
    Adds the market's move (mkt_ret: median stock return over `market_window` bars that day) and the
    stock's move relative to it (rel_ret)."""
    market_ret = f"ret_{cfg.market_window}"
    if market_ret not in feature_columns(cfg):
        raise ValueError(f"market_window {cfg.market_window} must be one of feature_windows {cfg.feature_windows}")
    parts = []
    for ticker, bars in store.items():
        bars = bars.sort_values("Date").reset_index(drop=True)
        pieces = [add_outcomes(bars, cfg.horizon), ticker_features(bars, cfg)]
        if cfg.swing_features:
            pieces.append(swing_features(bars))
        frame = pd.concat(pieces, axis=1)
        frame = frame.dropna(subset=feature_columns(cfg))
        if len(frame):
            parts.append(frame.assign(Ticker=ticker))
    if not parts:
        raise ValueError("no stock has enough bars for the features")
    panel = pd.concat(parts, ignore_index=True)
    market = panel.groupby("Date")[market_ret].transform("median")
    panel = panel.assign(mkt_ret=market, rel_ret=panel[market_ret] - market)
    return panel.sort_values(["Date", "Ticker"]).reset_index(drop=True)


def evaluation_dates(panel: pd.DataFrame, cfg: MlConfig) -> list[pd.Timestamp]:
    """Days both models are scored on: after the warm-up, every `eval_every`-th session with a known outcome."""
    calendar = sorted(panel["Date"].unique())
    last = len(calendar) - cfg.horizon
    return [pd.Timestamp(d) for d in calendar[cfg.first_test_session:last:cfg.eval_every]]
