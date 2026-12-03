"""How the ML Prediction list did: each day's listed stocks are kept, then checked against the closes after.

    python -m stock_entry.ml.live_record      (seconds; needs pandas only, so the daily scan can run it)

Two files:
  * data/ml_history.csv: the stocks the page listed on each prediction day (data_date, predicted_at, ticker,
    score, rank). A day is added when the saved scan is of the same day as the saved scores, because the
    list depends on that day's RSI and P/B; a day that is already kept is never changed by a later scan.
  * data/ml_live.json: for each kept day, how many of its stocks closed higher on the next session and
    `horizon` sessions later (the question the model answers), their average return, and the same two
    numbers for every stock in the daily bars. A list is only good when it beats that all-stock number.

Unlike the walk-forward track record in ml_predictions.json, this is the record of the scores that were
really published. Past results do not predict future performance. Not investment advice.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.ml.store import read_predictions
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)
# The page's ML Prediction list (web/app.js: ML_TOP, ML_MIN_RSI, MIN_PB, MIN_PB_CAPS). Keep the two in step.
LIST_TOP = 10
MIN_RSI = 45.0
MIN_PB = 2.0
MIN_PB_CAPS = frozenset({"Small", "Mid"})
HISTORY_COLUMNS = ["data_date", "predicted_at", "ticker", "score", "rank"]
PERCENT = 100.0
RETURN_DECIMALS = 2
SHARE_DECIMALS = 1


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def listed(predictions: list[dict[str, Any]], scan_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The scored stocks the page lists: in the scan, RSI above MIN_RSI, not hidden by the P/B filter; the
    LIST_TOP best ranks. The filters come first, the ranking after: the list's rank 1 is its best score."""
    rows = {row["ticker"]: row for row in scan_rows}

    def shown(ticker: str) -> bool:
        row = rows.get(ticker)
        if row is None or not _is_number(row.get("rsi")) or row["rsi"] <= MIN_RSI:
            return False
        return not (row.get("cap_category") in MIN_PB_CAPS and _is_number(row.get("pb_ratio"))
                    and row["pb_ratio"] < MIN_PB)

    ranked = sorted((pick for pick in predictions if shown(pick["ticker"])), key=lambda pick: pick["rank"])
    return ranked[:LIST_TOP]


def read_history(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame(columns=HISTORY_COLUMNS)
    return pd.read_csv(path, dtype={"data_date": str, "predicted_at": str, "ticker": str})[HISTORY_COLUMNS]


def add_day(history: pd.DataFrame, predictions: dict[str, Any], picks: list[dict[str, Any]]) -> pd.DataFrame:
    """A new history with the day of `predictions` holding `picks` (the day is replaced when already there)."""
    day = predictions["data_date"]
    fresh = pd.DataFrame([{"data_date": day, "predicted_at": predictions.get("generated_at"),
                           "ticker": pick["ticker"], "score": pick["score"], "rank": pick["rank"]}
                          for pick in picks], columns=HISTORY_COLUMNS)
    kept = history[history["data_date"] != day]
    merged = fresh if kept.empty else pd.concat([kept, fresh], ignore_index=True)
    return merged.sort_values(["data_date", "rank"], kind="stable").reset_index(drop=True)


def _closes(daily: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Closes of every stock: one row per session, one column per stock."""
    series = {ticker: bars.dropna(subset=["Close"]).drop_duplicates("Date").set_index("Date")["Close"].astype(float)
              for ticker, bars in daily.items() if len(bars)}
    if not series:
        return pd.DataFrame()
    closes = pd.DataFrame(series).sort_index()
    return closes.set_axis(pd.to_datetime(closes.index).normalize(), axis=0)


def _share(part: int, whole: int) -> float | None:
    return round(part / whole * PERCENT, SHARE_DECIMALS) if whole else None


def _check(returns: pd.Series, tickers: list[str], date: pd.Timestamp) -> dict[str, Any]:
    """How `tickers` did on one later session, next to every stock; `returns`: % return per stock."""
    market = returns.dropna()
    picks = returns.reindex(tickers).dropna()
    return {"date": date.strftime("%Y-%m-%d"), "known": int(len(picks)), "up": int((picks > 0).sum()),
            "hit_pct": _share(int((picks > 0).sum()), len(picks)),
            "avg_ret_pct": round(float(picks.mean()), RETURN_DECIMALS) if len(picks) else None,
            "market_ret_pct": round(float(market.mean()), RETURN_DECIMALS) if len(market) else None,
            "market_up_pct": _share(int((market > 0).sum()), len(market))}


def _value(series: pd.Series | None, ticker: str, decimals: int = RETURN_DECIMALS) -> float | None:
    if series is None or ticker not in series.index or pd.isna(series[ticker]):
        return None
    return round(float(series[ticker]), decimals)


def _day_record(day: str, picks: pd.DataFrame, closes: pd.DataFrame, horizon: int) -> dict[str, Any] | None:
    """One prediction day; None when the day is not in the stored bars."""
    at = closes.index.get_indexer([pd.Timestamp(day)])[0]
    if at < 0:
        return None
    start = closes.iloc[at]
    later = {name: ((closes.iloc[at + ahead] / start - 1) * PERCENT, closes.index[at + ahead])
             for name, ahead in (("next_day", 1), ("horizon", horizon)) if at + ahead < len(closes)}
    tickers = picks["ticker"].tolist()
    next_returns = later["next_day"][0] if "next_day" in later else None
    horizon_returns = later["horizon"][0] if "horizon" in later else None
    # place: the rank inside the list (after the RSI and P/B filters); rank: among every scored stock
    stocks = [{"ticker": row.ticker, "place": place, "rank": int(row.rank), "score": float(row.score),
               "close": _value(start, row.ticker), "next_ret_pct": _value(next_returns, row.ticker),
               "horizon_ret_pct": _value(horizon_returns, row.ticker)}
              for place, row in enumerate(picks.itertuples(index=False), start=1)]
    predicted_at = picks["predicted_at"].iloc[0]
    return {"data_date": day, "predicted_at": None if pd.isna(predicted_at) else predicted_at, "picks": len(tickers),
            **{name: _check(*later[name][:1], tickers, later[name][1]) if name in later else None
               for name in ("next_day", "horizon")},
            "stocks": stocks}


def _total(days: list[dict[str, Any]], key: str) -> dict[str, Any]:
    """Every checked stock of every day together; the all-stock return is weighted by the day's stock count."""
    checks = [day[key] for day in days if day[key] and day[key]["known"]]
    known, up = sum(check["known"] for check in checks), sum(check["up"] for check in checks)

    def weighted(name: str) -> float | None:
        return round(sum(check[name] * check["known"] for check in checks) / known, RETURN_DECIMALS) if known else None

    return {"days": len(checks), "known": known, "up": up, "hit_pct": _share(up, known),
            "avg_ret_pct": weighted("avg_ret_pct"), "market_ret_pct": weighted("market_ret_pct")}


def live_record(history: pd.DataFrame, daily: dict[str, pd.DataFrame], horizon: int) -> dict[str, Any]:
    """The content of data/ml_live.json: every kept day, newest first, and the totals."""
    closes = _closes(daily)
    days = []
    if len(closes):
        for day, picks in history.groupby("data_date", sort=True):
            best = picks.sort_values("rank").head(LIST_TOP)   # a day kept when the list was longer: its best only
            record = _day_record(str(day), best, closes, horizon)
            if record is not None:
                days.append(record)
    days.reverse()
    return {"horizon": horizon, "list_top": LIST_TOP, "days": days,
            "total": {"next_day": _total(days, "next_day"), "horizon": _total(days, "horizon")}}


def run(settings: Settings) -> int:
    try:
        predictions = read_predictions(settings.ml_predictions_path)
    except (OSError, ValueError) as exc:
        logger.error("No ML predictions to check (%s): run python -m stock_entry.ml.predict_job first", exc)
        return 1
    daily = read_store(settings.daily_bars_path) if settings.daily_bars_path.is_file() else {}
    if not daily:
        logger.error("No daily bars in %s: run a scan first", settings.daily_bars_path)
        return 1
    history = read_history(settings.ml_history_path)
    scan = ScanStore(settings.scan_path).load()
    day = predictions.get("data_date")
    if scan is not None and scan.get("data_date") == day:
        history = add_day(history, predictions, listed(predictions["predictions"], scan["rows"]))
        settings.ml_history_path.parent.mkdir(parents=True, exist_ok=True)
        history.to_csv(settings.ml_history_path, index=False)
    elif day not in set(history["data_date"]):
        logger.warning("The saved scan is not of %s, so that day's list is not kept", day)
    record = live_record(history, daily, int(predictions.get("horizon") or 0) or 1)
    settings.ml_live_path.parent.mkdir(parents=True, exist_ok=True)
    settings.ml_live_path.write_text(json.dumps(record, separators=(",", ":")), encoding="utf-8")
    logger.info("ML list record: %d days kept, %d with a known next day", len(record["days"]),
                record["total"]["next_day"]["days"])
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(run(Settings()))
