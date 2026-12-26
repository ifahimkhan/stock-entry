"""Win rate of the EMA Ribbon Crossover signal: every past signal of the stored daily bars, as a trade.

The signal is the one of stock_entry/ema_ribbon.py (`signal_days`): the first day the 10 EMA is above the
20 EMA and the 20 EMA above the 50 EMA. An EMA uses only the bars up to its own day, so a past signal is
what that day saw.

Trade rules:
- Buy at the open of the first session after the signal day whose open is near the 10 EMA: on or above the
  10 EMA of the close before, and at most NEAR_PCT % above it (`near_fast`). While the open is further away,
  wait. The market must be up as well: at the close before, the equal-weight average of all replayed stocks
  is above its own 50 EMA (`market_up`; no index is stored). The order of the EMAs must hold on every close
  from the signal day to the buy: the wait ends without a trade on the first close where it is broken.
- Sell at the open of the session after the first close where the 10 EMA is under the 20 EMA.
- Return = sell / buy - 1, minus COST_PCT percentage points for costs. Win = above 0 after costs; anything
  else is a loss. A trade without a sell day yet is "open" and stays out of the win rate.
- One trade at a time per stock: signals before the exit day are skipped; a signal on the exit day itself
  may start the next trade. A signal on the latest bar has bought nothing yet and is no trade.
- The first MIN_BARS bars of a stock are warm-up: no signals from them.

Two signals are replayed, each with its own trades (column `rule`): "three" as above, and "four", where the
50 EMA must be above the 200 EMA as well. The sell rule is the same. `full_order` says whether all four
EMAs were in order on the signal day, so the three-line trades can also be counted with that filter.

Comparison, before costs: for each trade, the return from the buy open to the open HORIZON sessions later,
and the average of the same two days' opens over all stocks that pass the filters.

Trades are saved for every non-financial stock of the scan; the price-to-book filter is applied when the
results are shown, so a changing P/B never deletes trade history. Only today's P/B is known, not the P/B
on each past signal day.

Run `python -m stock_entry.ema_ribbon_backtest` to replay the daily store and save the trades.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.config import Settings
from stock_entry.daily_store import read_store
from stock_entry.ema_ribbon import (FAST, FOUR, MID, MIN_BARS, MIN_PB, NEAR_PCT, PERCENT, SIGNAL_RULES, THREE, near_fast,
                                    non_financial, passes_pb, priced, ribbon, signal_days)
from stock_entry.ema_ribbon_ideas import ENTRY_IDEAS, EXIT_IDEAS, exit_bars, market_up, slope_up, volume_up, weekly_up
from stock_entry.store import ScanStore

logger = logging.getLogger(__name__)

COST_PCT = 0.64                   # percentage points taken off every closed trade: brokerage, taxes, slippage
HORIZON = 20                      # the comparison: sessions from the buy open to the later open
SETTLED_BARS = 100                # bars after which the 10 and 20 EMAs no longer depend on where the stored bars begin
FEW_TRADES = 10                   # a stock with fewer closed trades than this gets no win rate in %
WIN, LOSS, OPEN = "win", "loss", "open"
PRICE_DECIMALS = 2
MARKET_LISTED, MARKET_ALL = "market20_pct", "market20_all_pct"   # the average stock: P/B above MIN_PB / every stock
TRADE_COLUMNS = ["rule", "ticker", "signal_at", "signal_close", "full_order", "near", "entry_at", "entry", "outcome", "cross_at",
                 "exit_at", "exit", "return_pct", "sessions", "fwd20_at", "fwd20_pct", MARKET_LISTED, MARKET_ALL,
                 *ENTRY_IDEAS, *(f"{name}_return_pct" for name in EXIT_IDEAS)]   # stock_entry/ema_ribbon_ideas.py
ADDED_COLUMNS = {"rule": THREE, **{column: None for column in TRADE_COLUMNS[TRADE_COLUMNS.index(MARKET_ALL) + 1:]},
                 "full_order": None, "near": None}   # a file from before the four-line signal: three-line trades
TIME_COLUMNS = ("signal_at", "entry_at", "cross_at", "exit_at", "fwd20_at")
KEY = ["rule", "ticker", "signal_at"]
LISTED_GROUP, BEFORE_GROUP = f"P/B above {MIN_PB:g}", "Before the P/B filter"
FULL_GROUP = f"{LISTED_GROUP}, all four lines in order on the signal day"
FOUR_PREFIX = "Four-line signal · "
TOO_FEW = "too few trades"


def trade_spans(signal: np.ndarray, below: np.ndarray, start: int = MIN_BARS, busy: int = 0,
                ready: np.ndarray | None = None, aligned: np.ndarray | None = None) -> list[tuple[int, int, int | None]]:
    """(signal bar, buy bar, cross bar) of every trade, in order. `below`: the 10 EMA closed under the 20 EMA
    on that bar. `start`: first bar that may signal; `busy`: exit bar of a trade already running. `ready`:
    the bar's open is near the 10 EMA, so it may be bought (None: every bar). The buy bar is the first ready
    bar after the signal bar, up to the cross bar; a signal that finds none is no trade and leaves the stock
    free. `aligned`: the EMAs are in the signal's order on that bar; the wait for a buy ends on the first bar
    after the signal where they are not, so a broken order is never bought (None: only the cross bar ends
    it). The cross bar is None when there is none yet; a trade is closed only when a bar follows it."""
    bars = len(signal)
    crosses = np.flatnonzero(below)
    opens = np.arange(bars) if ready is None else np.flatnonzero(ready)
    breaks = np.flatnonzero(~aligned) if aligned is not None else crosses
    spans: list[tuple[int, int, int | None]] = []
    for day in np.flatnonzero(signal):
        if day < start or day < busy or day + 1 >= bars:   # warm-up, inside a trade, or nothing bought yet
            continue
        later = crosses[crosses > day]
        cross = int(later[0]) if len(later) else None
        broken = breaks[breaks > day]                      # its open is the last one that may still be bought
        last = min(bars - 1 if cross is None else cross, int(broken[0]) if len(broken) else bars - 1)
        chances = opens[(opens > day) & (opens <= last)]
        if not len(chances):                               # still waiting, or the order broke before a buy
            continue
        spans.append((int(day), int(chances[0]), cross))
        busy = cross + 1 if cross is not None and cross + 1 < bars else bars
    return spans


def _price(value: float) -> float:
    return round(float(value), PRICE_DECIMALS)


def _closed(buy: float, sell: float) -> dict[str, Any]:
    """Result of a sold trade: the return after costs and whether it won."""
    after_costs = round((sell / buy - 1) * PERCENT - COST_PCT, PRICE_DECIMALS)
    return {"outcome": WIN if after_costs > 0 else LOSS, "exit": _price(sell), "return_pct": after_costs}


def _carried(earlier: Mapping[str, Any], dates: pd.Series, open_: np.ndarray, below: np.ndarray) -> tuple[dict[str, Any] | None, int]:
    """(the trade to save again or None, the bar its exit frees the stock on) for `earlier`, the stock's
    latest saved trade from before the replayed bars. A closed one only blocks the bars up to its exit; an
    open one is closed here once the 10 EMA has gone under the 20 EMA and a sell day followed. While its
    buy day is still among the bars, the buy price is read from them again: after a split or bonus the
    stored prices are rescaled, and the saved one would be on the old scale."""
    bars = len(dates)
    if earlier["outcome"] != OPEN:
        return None, int(dates.searchsorted(pd.Timestamp(earlier["exit_at"])))
    signal_bar = int(dates.searchsorted(pd.Timestamp(earlier["signal_at"])))
    crosses = np.flatnonzero(below)
    later = crosses[crosses >= max(signal_bar + 1, SETTLED_BARS)]
    if not len(later) or later[0] + 1 >= bars:
        return None, bars
    cross = int(later[0])
    entry_bar = int(dates.searchsorted(pd.Timestamp(earlier["entry_at"])))
    stored = entry_bar < bars and dates.iloc[entry_bar] == pd.Timestamp(earlier["entry_at"])
    buy = float(open_[entry_bar]) if stored else float(earlier["entry"])
    return {**earlier, "entry": _price(buy), "cross_at": dates.iloc[cross], "exit_at": dates.iloc[cross + 1],
            "sessions": cross + 1 - entry_bar if stored else None, **_closed(buy, open_[cross + 1])}, cross + 1


def stock_trades(ticker: str, bars: pd.DataFrame, earlier: Mapping[str, Any] | None = None,
                 rule: str = THREE, market: pd.Series | None = None) -> list[dict[str, Any]]:
    """The trades of one stock for the signal `rule`. `bars`: its daily bars (Date, Open, Close). `earlier`:
    its latest saved trade of that rule whose signal is older than the bars replayed here, so that the
    stock still has one trade at a time. `market`: per date, the market is up (stock_entry/ema_ribbon_ideas.py);
    a session is bought only when it was up at the close before. None: no market rule."""
    clean = priced(bars)
    count = len(clean)
    if count <= MIN_BARS:
        return []
    dates = pd.to_datetime(clean["Date"]).reset_index(drop=True)
    open_ = clean["Open"].to_numpy(dtype=float)
    close = clean["Close"].astype(float)
    emas = ribbon(close)
    aligned, signal = signal_days(close, emas, rule)
    full, _ = signal_days(close, emas, FOUR)
    near = near_fast(close.to_numpy(), emas[FAST])
    ideas = {"weekly": weekly_up(dates, close), "slope": slope_up(emas),
             "volume": volume_up(clean["Volume"]) if "Volume" in clean.columns else None}
    below = emas[FAST] < emas[MID]
    trades: list[dict[str, Any]] = []
    busy = 0
    if earlier is not None:
        carried, busy = _carried(earlier, dates, open_, below)
        if carried is not None:
            trades.append(carried)
    ready = np.r_[False, near_fast(open_[1:], emas[FAST][:-1])]   # the open against the 10 EMA of the close before
    if market is not None:
        up = market.reindex(dates).fillna(False).to_numpy(dtype=bool)
        ready[1:] &= up[:-1]                                      # the market at the close before
    for day, buy, cross in trade_spans(signal, below, MIN_BARS, busy, ready, aligned):
        later = buy + HORIZON
        sold = cross is not None and cross + 1 < count
        result = _closed(open_[buy], open_[cross + 1]) if sold else {"outcome": OPEN, "exit": None, "return_pct": None}
        other = {}
        for name, bar in exit_bars(close.to_numpy(), emas, below, day, buy).items():   # the same buy, another sell rule
            done = bar is not None and bar + 1 < count
            other[f"{name}_return_pct"] = _closed(open_[buy], open_[bar + 1])["return_pct"] if done else None
        trades.append({
            **other, "market": None, **{name: None if flag is None else bool(flag[day]) for name, flag in ideas.items()},
            "rule": rule, "ticker": ticker, "signal_at": dates.iloc[day], "signal_close": _price(close.iloc[day]),
            "full_order": bool(full[day]), "near": bool(near[day]),
            "entry_at": dates.iloc[buy], "entry": _price(open_[buy]),
            "cross_at": None if cross is None else dates.iloc[cross],
            "exit_at": dates.iloc[cross + 1] if sold else None, "sessions": cross + 1 - buy if sold else None,
            "fwd20_at": dates.iloc[later] if later < count else None,
            "fwd20_pct": round((open_[later] / open_[buy] - 1) * PERCENT, PRICE_DECIMALS) if later < count else None,
            MARKET_LISTED: None, MARKET_ALL: None, **result})
    return trades


def _with_market(trades: pd.DataFrame, opens: pd.DataFrame, listed: list[str]) -> pd.DataFrame:
    """`trades` with the average stock's return over each trade's own HORIZON sessions (buy day open to the
    later open): of the stocks in `listed` (P/B above MIN_PB) and of every stock in `opens`. Trades that
    already carry both (saved earlier, now outside the bars) keep them."""
    cache: dict[tuple[Any, Any], tuple[float | None, float | None]] = {}

    def average(buy: Any, later: Any) -> tuple[float | None, float | None]:
        if (buy, later) not in cache:
            change = (opens.loc[later] / opens.loc[buy] - 1) * PERCENT
            both = [change[listed].mean(), change.mean()]
            cache[(buy, later)] = tuple(None if pd.isna(value) else round(float(value), PRICE_DECIMALS) for value in both)
        return cache[(buy, later)]

    rows = []
    for row in trades.to_dict("records"):
        known = pd.notna(row["fwd20_at"]) and row["entry_at"] in opens.index and row["fwd20_at"] in opens.index
        if known and pd.isna(row[MARKET_ALL]):
            row[MARKET_LISTED], row[MARKET_ALL] = average(row["entry_at"], row["fwd20_at"])
        rows.append(row)
    return pd.DataFrame(rows, columns=TRADE_COLUMNS)


def replay(frames: Mapping[str, pd.DataFrame], scan_rows: list[dict[str, Any]], settings: Settings,
           saved: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict[str, pd.Timestamp]]:
    """(trades of every non-financial stock of the scan, per replayed stock the first day it could signal).
    A stock of `frames` without a scan row is left out. `saved`: the trades file, for the trades that began
    before the bars replayed here."""
    kept = {row["ticker"]: row for row in scan_rows if non_financial(row, settings)}
    saved = None if saved is None or saved.empty else _ruled(saved)
    rows: list[dict[str, Any]] = []
    starts: dict[str, pd.Timestamp] = {}
    opens: dict[str, pd.Series] = {}
    closes: dict[str, pd.Series] = {}
    cleaned: dict[str, pd.DataFrame] = {}
    for ticker in sorted(kept):
        bars = frames.get(ticker)
        if bars is None or len(bars) <= MIN_BARS:
            continue
        try:
            clean = priced(bars)
            if len(clean) > MIN_BARS:
                cleaned[ticker] = clean
                days = clean.drop_duplicates("Date").set_index("Date")
                opens[ticker], closes[ticker] = days["Open"].astype(float), days["Close"].astype(float)
        except Exception:
            logger.exception("EMA ribbon replay could not read %s", ticker)
    market = market_up(pd.DataFrame(closes).sort_index()) if closes else None   # the market every stock is bought against
    for ticker, clean in cleaned.items():
        try:
            start = pd.Timestamp(clean["Date"].iloc[MIN_BARS])
            before = None if saved is None else saved[(saved["ticker"] == ticker) & (saved["signal_at"] < start)]
            for rule in SIGNAL_RULES:
                mine = None if before is None else before[before["rule"] == rule]
                earlier = None if mine is None or mine.empty else mine.sort_values("signal_at").iloc[-1].to_dict()
                rows += stock_trades(ticker, clean, earlier, rule, market)
            starts[ticker] = start
        except Exception:  # one bad stock must not stop the replay: its saved trades are kept as they are
            logger.exception("EMA ribbon replay failed for %s", ticker)
    trades = pd.DataFrame(rows, columns=TRADE_COLUMNS)
    if trades.empty:
        return trades, starts
    table = pd.DataFrame(opens).sort_index()
    trades = _with_market(trades, table, [ticker for ticker in table.columns if passes_pb(kept[ticker].get("pb_ratio"))])
    rising = trades["signal_at"].map(market)                     # on the signal day; a carried trade keeps its saved value
    return trades.assign(market=trades["market"].where(trades["market"].notna(), rising)), starts


def buy_state(frames: Mapping[str, pd.DataFrame], scan_rows: list[dict[str, Any]], settings: Settings,
              data_date: str | None) -> tuple[bool | None, dict[str, str]]:
    """What the four-line rule says on the scan's day: (the market is up at that close, or None when it has no
    value for the day; per stock with a trade still running, the day it was bought). From the stored bars
    alone, as a rebuild of the trades sees them."""
    trades, _ = replay(frames, scan_rows, settings)
    closes = {}
    for row in scan_rows:
        bars = frames.get(row["ticker"]) if non_financial(row, settings) else None
        if bars is not None and len(bars) > MIN_BARS:
            clean = priced(bars)
            if len(clean) > MIN_BARS:
                closes[row["ticker"]] = clean.drop_duplicates("Date").set_index("Date")["Close"].astype(float)
    market = market_up(pd.DataFrame(closes).sort_index()) if closes else pd.Series(dtype=bool)
    day = pd.Timestamp(data_date) if data_date else None
    running = trades[(trades["rule"] == FOUR) & (trades["outcome"] == OPEN)] if len(trades) else trades
    bought = {row["ticker"]: pd.Timestamp(row["entry_at"]).strftime("%Y-%m-%d") for row in running.to_dict("records")}
    return (bool(market.loc[day]) if day is not None and day in market.index else None), bought


def merge_trades(saved: pd.DataFrame, fresh: pd.DataFrame, starts: Mapping[str, pd.Timestamp]) -> pd.DataFrame:
    """The replayed trades, plus the saved ones the replay can no longer see: the daily store keeps a fixed
    number of days, so a trade whose signal is older than its stock's first replayed day would be lost.
    The saved trades of a stock that was not replayed (dropped from the store, or failed) are kept as saved."""
    if saved.empty:
        merged = fresh
    else:
        saved = _ruled(saved)
        first = pd.to_datetime(saved["ticker"].map(dict(starts)))   # all NaT when nothing was replayed
        old = saved[first.isna() | (saved["signal_at"] < first)]
        merged = pd.concat([old, fresh], ignore_index=True) if len(old) else fresh
    return (_ruled(merged)[TRADE_COLUMNS].drop_duplicates(KEY, keep="last")
            .sort_values(["signal_at", "ticker", "rule"]).reset_index(drop=True))


def _ruled(trades: pd.DataFrame) -> pd.DataFrame:
    """`trades` with a rule on every row: one without it is a three-line trade."""
    return trades.assign(rule=trades["rule"].where(trades["rule"].notna(), THREE))


def read_trades(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame(columns=TRADE_COLUMNS)
    trades = pd.read_csv(path)
    for column, default in ADDED_COLUMNS.items():
        if column not in trades.columns:
            trades[column] = default
    missing = [column for column in TRADE_COLUMNS if column not in trades.columns]
    if missing:
        raise ValueError(f"{path.name} lacks the columns {', '.join(missing)}")
    for column in TIME_COLUMNS:
        trades[column] = pd.to_datetime(trades[column], errors="coerce")
    return _ruled(trades)


def write_trades(trades: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    trades[TRADE_COLUMNS].to_csv(temp, index=False, date_format="%Y-%m-%d")
    temp.replace(path)


def _mean(values: pd.Series) -> float | None:
    numbers = pd.to_numeric(values, errors="coerce").dropna()
    return round(float(numbers.mean()), PRICE_DECIMALS) if len(numbers) else None


def summarize(trades: pd.DataFrame, market: str = MARKET_LISTED) -> dict[str, Any]:
    """Closed trades, wins, losses, open, win % (wins / closed), average and median return, average win and
    loss; and the comparison before costs (`market`: the column of the average stock): HORIZON sessions after
    a signal against all stocks on the same dates, for every trade that has those sessions and for the closed
    ones alone."""
    closed = trades[trades["outcome"].isin([WIN, LOSS])]
    returns = pd.to_numeric(closed["return_pct"], errors="coerce")
    wins, losses = closed[closed["outcome"] == WIN], closed[closed["outcome"] == LOSS]
    timed, timed_closed = trades[trades["fwd20_pct"].notna()], closed[closed["fwd20_pct"].notna()]
    return {
        "trades": int(len(closed)), "wins": int(len(wins)), "losses": int(len(losses)),
        "open": int((trades["outcome"] == OPEN).sum()),
        "win_rate": round(len(wins) / len(closed) * PERCENT, 1) if len(closed) else None,
        "avg_return": _mean(returns), "median_return": round(float(returns.median()), PRICE_DECIMALS) if len(closed) else None,
        "avg_win": _mean(wins["return_pct"]), "avg_loss": _mean(losses["return_pct"]),
        "fwd20_trades": int(len(timed)), "fwd20": _mean(timed["fwd20_pct"]), "market20": _mean(timed[market]),
        "fwd20_closed_trades": int(len(timed_closed)), "fwd20_closed": _mean(timed_closed["fwd20_pct"]),
        "market20_closed": _mean(timed_closed[market]),
    }


def per_stock(trades: pd.DataFrame) -> list[dict[str, Any]]:
    """Per stock, by name: closed trades, wins, open, win rate and average return. With fewer than FEW_TRADES
    closed trades the win rate is None and `label` says "3 of 4 won · too few trades": such a number must
    not be read, or ranked, as a percentage."""
    closed = trades[trades["outcome"].isin([WIN, LOSS])]
    count = closed.groupby("ticker").size()
    won = closed[closed["outcome"] == WIN].groupby("ticker").size()
    average = pd.to_numeric(closed["return_pct"], errors="coerce").groupby(closed["ticker"]).mean()
    running = trades[trades["outcome"] == OPEN].groupby("ticker").size()
    rows = []
    for ticker in sorted(trades["ticker"].unique()):
        total, wins = int(count.get(ticker, 0)), int(won.get(ticker, 0))
        few = total < FEW_TRADES
        label = f"{wins} of {total} won" if total else "No closed trade"
        rows.append({"ticker": ticker, "trades": total, "wins": wins, "open": int(running.get(ticker, 0)),
                     "win_rate": None if few else round(wins / total * PERCENT, 1), "few": few,
                     "label": f"{label} · {TOO_FEW}" if few else None,
                     "avg_return": round(float(average[ticker]), PRICE_DECIMALS) if total and pd.notna(average[ticker]) else None})
    return rows


RULES = (f"A signal is the first day the 10 EMA of the close is above the 20 EMA and the 20 EMA above the 50 EMA. "
         f"The four-line signal also wants the 50 EMA above the 200 EMA: it is the first day all four are in order, "
         f"and has its own trades. The row \"all four lines in order on the signal day\" counts the three-line trades "
         f"that also had that order on their signal day. The stored prices are few for a 200 EMA, so early in a "
         f"stock's history it is only rough. "
         f"Buy at the open of the first later session whose open is on or above the 10 EMA of the close before "
         f"and at most {NEAR_PCT:g}% above it; while the open is further away, wait. The market must be up too: at the close "
         f"before the buy, the average of all stored stocks is above its own 50 EMA (no index is stored). The EMAs must stay in order from the signal day to the buy: the wait ends "
         f"on the first close where the order is broken, without a trade. Sell at the open of the session after the first close where the 10 EMA "
         f"is under the 20 EMA. Return = sell / buy - 1, minus {COST_PCT:g} percentage points for costs. Win = above 0 "
         f"after costs; anything else is a loss. Trades still running are open and stay out of the win rate. One trade "
         f"at a time per stock: signals before the exit day are skipped. The first {MIN_BARS} bars of a stock are "
         f"warm-up. The store keeps about 500 daily bars, so most stocks have only a few trades. Comparison, before "
         f"costs: the return from the buy open to the open {HORIZON} sessions later, against the average of all stocks "
         f"that pass the filters over the same dates. A win rate alone does not say whether the signal is any good. "
         f"Banks, financial and insurance companies are left out. Only today's P/B is known, not the P/B on each past "
         f"signal day: this makes the P/B above {MIN_PB:g} results look better than they really were, because stocks "
         f"that rose now have a higher P/B. Stocks dropped from the stock list are missing. Past results, not a "
         f"forecast; not investment advice.")


def _clean(key: str, value: Any) -> Any:
    """Strict JSON: no NaN / NaT, days as "YYYY-MM-DD"."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    if key in TIME_COLUMNS:
        return pd.Timestamp(value).strftime("%Y-%m-%d")
    return value.item() if hasattr(value, "item") else value


def results(path: Path, scan: Mapping[str, Any] | None, settings: Settings) -> dict[str, Any]:
    """Page payload: the win rate with and before the price-to-book filter, the per-stock table, every trade
    (newest first; `pb_ok`: its stock has a P/B above MIN_PB today) and the rules. Only the trades of the
    non-financial stocks of `scan` are counted. A missing trades file or scan gives empty results.

    Raises OSError when the file cannot be read and ValueError when it is not a trades file."""
    rows = (scan or {}).get("rows") or []
    pb_ok = {row["ticker"]: passes_pb(row.get("pb_ratio")) for row in rows if non_financial(row, settings)}
    saved = read_trades(path)
    trades = saved[saved["ticker"].isin(list(pb_ok))].assign(pb_ok=lambda frame: frame["ticker"].map(pb_ok).astype(bool))
    three, four = trades[trades["rule"] == THREE], trades[trades["rule"] == FOUR]
    listed = three[three["pb_ok"]]
    records = trades.sort_values(["signal_at", "ticker", "rule"], ascending=[False, True, True]).to_dict("records")
    return {"summary": [{"group": LISTED_GROUP, **summarize(listed, MARKET_LISTED)},
                        {"group": BEFORE_GROUP, **summarize(three, MARKET_ALL)},
                        {"group": FULL_GROUP, **summarize(listed[listed["full_order"].isin([True])], MARKET_LISTED)},
                        {"group": FOUR_PREFIX + LISTED_GROUP, **summarize(four[four["pb_ok"]], MARKET_LISTED)},
                        {"group": FOUR_PREFIX + BEFORE_GROUP, **summarize(four, MARKET_ALL)}],
            "stocks": [{**row, "pb_ok": pb_ok[row["ticker"]]} for row in per_stock(three)],
            "trades": [{key: _clean(key, value) for key, value in row.items()} for row in records],
            "rules": RULES, "min_pb": MIN_PB, "cost_pct": COST_PCT, "few_trades": FEW_TRADES, "horizon": HORIZON}


def main(arguments: list[str] | None = None) -> int:
    """python -m stock_entry.ema_ribbon_backtest [--rebuild]"""
    import argparse

    parser = argparse.ArgumentParser(description="Replay the EMA Ribbon Crossover signal and save its trades.")
    parser.add_argument("--rebuild", action="store_true",
                        help="drop the saved trades and keep only what the stored bars give: after a change of the rules")
    options = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    frames = read_store(settings.daily_bars_path)
    if not frames:
        logger.error("No daily bars in %s: run the scan first", settings.daily_bars_path)
        return 1
    scan = ScanStore(settings.scan_path).load()
    if scan is None:
        logger.error("No saved scan at %s: run the scan first", settings.scan_path)
        return 1
    saved = pd.DataFrame(columns=TRADE_COLUMNS) if options.rebuild else read_trades(settings.ema_ribbon_trades_path)
    fresh, starts = replay(frames, scan["rows"], settings, saved)
    write_trades(merge_trades(saved, fresh, starts), settings.ema_ribbon_trades_path)
    from stock_entry.ema_ribbon import apply_to_scan   # the buy signals of the Entry tab, from the same bars
    ScanStore(settings.scan_path).save(apply_to_scan(scan, frames, settings)[0])
    for row in results(settings.ema_ribbon_trades_path, scan, settings)["summary"]:
        logger.info("%s: %d closed trades, %d wins, %d open, win rate %s%%, avg return %s%%, median %s%%, "
                    "%d sessions after a signal %s%% against %s%% for all stocks",
                    row["group"], row["trades"], row["wins"], row["open"], row["win_rate"], row["avg_return"],
                    row["median_return"], HORIZON, row["fwd20"], row["market20"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
