"""Will this Zone Entry signal win? A random forest on the app's own scored trades, tested walk-forward.

One row per trade of data/zone_entry_trades.csv (stock_entry/zone_backtest.py: entry at the next open,
win = +5 % before -3 %). Features are known at the close of the signal day, before the entry. A model is
only trained on trades that had already ended on the first day it scores.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

import pandas as pd

from stock_entry.ml.config import MlConfig, SignalConfig
from stock_entry.ml.dataset import model_columns
from stock_entry.ml.forest import Classifier

logger = logging.getLogger(__name__)

WIN = "win"
FINISHED = ("win", "loss", "timeout")   # as in stock_entry/zone_backtest.py; a timeout is "not a win"
TRADE_KEY = ["timeframe", "ticker", "hh_at"]
SIGNAL_FEATURES = [
    "is_2h",              # the signal came from the 2-hour list (else the daily list)
    "is_4ll",             # pattern 4LL-HH (else 3LL-HH)
    "change_pct",         # the HH's rise from the LH before it (0 when unknown)
    "days_since_hh",      # calendar days from the HH pivot to the signal day
    "close_vs_hh",        # signal day's close vs the HH's close
    "signals_that_day",   # how many signals the lists had that day
]


def signal_columns(price_cfg: MlConfig) -> list[str]:
    return model_columns(price_cfg) + SIGNAL_FEATURES


def make_signal_forest(cfg: SignalConfig) -> Classifier:
    from sklearn.ensemble import RandomForestClassifier   # imported here: the web app does not need scikit-learn

    return RandomForestClassifier(n_estimators=cfg.n_estimators, min_samples_leaf=cfg.min_samples_leaf,
                                  max_features=cfg.max_features, random_state=cfg.random_state, n_jobs=cfg.n_jobs)


def signal_table(trades: pd.DataFrame, panel: pd.DataFrame, price_cfg: MlConfig) -> pd.DataFrame:
    """trades + the features of each signal day, oldest signal first.

    `panel` is build_panel's table (price features per stock and day). A trade whose stock has no complete
    features that day is left out. target: 1 win, 0 loss or timeout, NaN while the trade is open.
    exit_day: the day the outcome was known (NaT while open)."""
    signal_at, hh_at = pd.to_datetime(trades["signal_at"]), pd.to_datetime(trades["hh_at"])
    trades = trades.assign(signal_at=signal_at, hh_at=hh_at, signal_day=signal_at.dt.normalize())
    days = (panel[["Ticker", "Date", "Close", *model_columns(price_cfg)]]
            .rename(columns={"Ticker": "ticker", "Date": "signal_day"}))
    days = days.assign(signal_day=pd.to_datetime(days["signal_day"]).astype(trades["signal_day"].dtype))
    table = trades.merge(days, on=["ticker", "signal_day"], how="inner")
    finished = table["outcome"].isin(FINISHED)
    table = table.assign(
        target=(table["outcome"] == WIN).astype(float).where(finished),
        exit_day=pd.to_datetime(table["exit_at"]).dt.normalize().where(finished),
        is_2h=(table["timeframe"] == "2h").astype(float),
        is_4ll=(table["pattern"] == "4LL-HH").astype(float),
        change_pct=pd.to_numeric(table["change_pct"], errors="coerce").fillna(0.0),
        days_since_hh=(table["signal_day"] - table["hh_at"].dt.normalize()).dt.days.astype(float),
        close_vs_hh=table["Close"].astype(float) / table["hh_close"].astype(float) - 1,
        signals_that_day=table.groupby("signal_day")["ticker"].transform("size").astype(float))
    if len(table) < len(trades):
        logger.info("signals: %d of %d trades have no features on the signal day; left out",
                    len(trades) - len(table), len(trades))
    return table.sort_values(["signal_day", "timeframe", "ticker"]).reset_index(drop=True)


def _fit(table: pd.DataFrame, as_of: pd.Timestamp, cfg: SignalConfig, price_cfg: MlConfig,
         make_model: Callable[[SignalConfig], Classifier]) -> Classifier | None:
    """A model trained on every trade that had ended by `as_of`; None when there are under `min_train`."""
    known = table[table["target"].notna() & (table["exit_day"] <= as_of)]
    if len(known) < cfg.min_train or known["target"].nunique() < 2:
        return None
    return make_model(cfg).fit(known[signal_columns(price_cfg)], known["target"])


def _win_probability(model: Classifier, rows: pd.DataFrame, price_cfg: MlConfig) -> pd.Series:
    return pd.Series(model.predict_proba(rows[signal_columns(price_cfg)])[:, -1], index=rows.index, dtype=float)


def walk_forward_signals(table: pd.DataFrame, cfg: SignalConfig, price_cfg: MlConfig,
                         make_model: Callable[[SignalConfig], Classifier] = make_signal_forest) -> pd.DataFrame:
    """Finished trades with `win_probability` and `block` (the day their model was trained).

    The signal days are cut into blocks of `retrain_days` calendar days. A block is scored by a model
    trained on the trades that had ended by the block's first day; blocks before `min_train` such trades
    exist are not scored."""
    finished = table[table["target"].notna()]
    parts = []
    if len(finished):
        step = pd.Timedelta(days=cfg.retrain_days)
        start, last = finished["signal_day"].min(), finished["signal_day"].max()
        while start <= last:
            rows = finished[(finished["signal_day"] >= start) & (finished["signal_day"] < start + step)]
            model = _fit(table, start, cfg, price_cfg, make_model) if len(rows) else None
            if model is not None:
                parts.append(rows.assign(win_probability=_win_probability(model, rows, price_cfg), block=start))
                logger.info("signals: scored %d trades from %s", len(rows), start.date())
            start += step
    if not parts:
        return table.iloc[:0].assign(win_probability=pd.Series(dtype=float), block=pd.Series(dtype="datetime64[ns]"))
    return pd.concat(parts, ignore_index=True)


def latest_signals(table: pd.DataFrame, cfg: SignalConfig, price_cfg: MlConfig,
                   make_model: Callable[[SignalConfig], Classifier] = make_signal_forest) -> pd.DataFrame:
    """The open trades with `win_probability`, from a model trained on every finished trade; best first."""
    model = _fit(table, table["signal_day"].max(), cfg, price_cfg, make_model)
    if model is None:
        raise ValueError(f"fewer than {cfg.min_train} finished trades; the signal model cannot be trained")
    rows = table[table["target"].isna()]
    if rows.empty:
        return rows.assign(win_probability=pd.Series(dtype=float))
    scored = rows.assign(win_probability=_win_probability(model, rows, price_cfg))
    return scored.sort_values("win_probability", ascending=False).reset_index(drop=True)
