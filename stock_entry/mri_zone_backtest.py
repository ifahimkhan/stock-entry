"""Win rate of the Near PV / SPV Zone lists: replay the past days without hindsight, score each trade.

A signal is the day a stock enters a list: its close is inside an active bullish zone, or above the zone's
high by NEAR_PCT or less (stock_entry/mri_zones.py), and it was not listed the day before. Three lists are
replayed, as on the page: "SPV", "PV" and "Any" (the "All" tab: near either kind).

The zone marks do not repaint (a mark is written on the bar that confirms it and never changes with later
bars), so one analysis of all bars gives what each past day saw. A zone is active on a day while no day
after its confirmation, up to that day, has traded below its low.

Trade rules:
- Entry: the close of the signal day. The sessions after it are watched.
- Win: a daily high reaches close x (1 + TARGET), the target. Loss: a daily low reaches
  zone low x (1 - STOP), the stop: STOP below the low of the zone, so the loss of a trade depends on how
  far its close was above that low. A session that opens beyond a level fills at that open. Both levels
  inside one candle count as a loss.
- Timeout: neither level within MAX_SESSIONS sessions; return at that close. Open: still running.
- One trade at a time per stock and list: a stock that comes into the list while its trade is still
  running starts no second one; if it is still listed on the day that trade ends, the next trade starts
  from that day.

Run `python -m stock_entry.mri_zone_backtest` to replay every stock of the daily store and save the trades.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.mri_zones import (ABOVE, EMA_DAYS, INSIDE, LABEL_OF, NEAR_PCT, PERCENT, PV, SPV, safe_weekly_zone_fields,
                                   weekly_zone_around)
from stock_entry.zone_backtest import FINISHED, MAX_SESSIONS, WARMUP_BARS
from stock_entry.zone_flags import FLAG_COLUMNS, add_trade_flags

logger = logging.getLogger(__name__)

ANY = "Any"                       # the "All" tab: near an SPV or a PV zone
KINDS = (ANY, SPV, PV)
KINDS_OF = {ANY: (SPV, PV), SPV: (SPV,), PV: (PV,)}
TARGET = 0.03                     # win: a daily high this far above the close of the signal day
STOP = 0.02                       # loss: a daily low this far below the low of the zone
PRICE_DECIMALS = 2
OUTCOME_KEYS = ("entry_at", "entry", "target", "stop", "outcome", "exit_at", "exit", "return_pct", "sessions")
# The "Daily in Weekly" tab: was the daily zone inside an active weekly zone on the signal day, and which one.
# Columns added later: a trades file without them is read with these values (None = not known).
WEEKLY_COLUMNS = {"in_weekly": None, "weekly_kind": None, "weekly_high": None, "weekly_low": None}
TRADE_COLUMNS = ["kind", "ticker", "signal_at", "zone_kind", "zone_at", "zone_high", "zone_low", "position",
                 "distance_pct", "zone_above_ema", *OUTCOME_KEYS, *WEEKLY_COLUMNS, *FLAG_COLUMNS]
TIME_COLUMNS = ("signal_at", "zone_at", "entry_at", "exit_at")
KEY = ["kind", "ticker", "signal_at"]


def _zones(frame: pd.DataFrame, kind: str) -> list[dict[str, Any]]:
    """Every bullish zone of `kind`: the bar that confirmed it, its candle, its range and the first bar
    that traded below its low (len(frame) when none has)."""
    low = frame["Low"].to_numpy(dtype=float)
    zones = []
    for at in np.flatnonzero((frame["mri_signal"] == LABEL_OF[kind]).to_numpy()):
        high, floor = float(frame["mri_zone_high"].iloc[at]), float(frame["mri_zone_low"].iloc[at])
        if not floor <= high:
            continue
        broken = np.flatnonzero(low[at + 1:] < floor)
        zones.append({"kind": kind, "at": int(at), "candle": int(frame["mri_zone_bar"].iloc[at]), "high": high,
                      "low": floor, "end": int(at + 1 + broken[0]) if len(broken) else len(frame)})
    return zones


def _nearest_by_day(frame: pd.DataFrame, kinds: tuple[str, ...]) -> list[dict[str, Any] | None]:
    """For each day, the zone the list shows: the nearest active zone of `kinds` within NEAR_PCT of the
    close, with its distance; None on a day the stock is not listed. As near: the newer zone of a kind,
    and PV before SPV, as the live list picks (mri_zones.zone_fields)."""
    close = frame["Close"].to_numpy(dtype=float)
    best: list[dict[str, Any] | None] = [None] * len(frame)
    for kind in sorted(kinds, reverse=True):          # SPV first, so that a PV zone as near replaces it
        for zone in _zones(frame, kind):
            for day in range(zone["at"], zone["end"]):
                if close[day] < zone["low"]:
                    continue
                distance = max(0.0, (close[day] - zone["high"]) / close[day] * PERCENT)
                held = best[day]
                if distance <= NEAR_PCT and (held is None or distance < held["distance"] or (
                        distance == held["distance"] and (held["kind"] != kind or zone["at"] > held["at"]))):
                    best[day] = {**zone, "distance": distance}
    return best


def score(bars: pd.DataFrame, day: int, zone_low: float, target: float = TARGET, stop: float = STOP,
          max_sessions: int = MAX_SESSIONS) -> dict[str, Any]:
    """The trade of the signal on bar `day` of `bars` (Date, Open, High, Low, Close; oldest first, no gaps):
    bought at that close, sold at close x (1 + target) or at `zone_low` x (1 - stop)."""
    entry = float(bars["Close"].iloc[day])
    up, down = entry * (1 + target), zone_low * (1 - stop)
    after = bars.iloc[day + 1:day + 1 + max_sessions]
    levels = {"entry_at": bars["Date"].iloc[day], "entry": round(entry, PRICE_DECIMALS),
              "target": round(up, PRICE_DECIMALS), "stop": round(down, PRICE_DECIMALS)}
    if after.empty:
        return {**levels, "outcome": "open", "exit_at": None, "exit": None, "return_pct": None, "sessions": 0}
    outcome, exit_at, exit_price, sessions = None, None, None, len(after)
    for held, bar in enumerate(after.itertuples(index=False), 1):
        opening = float(bar.Open)
        if opening <= down:
            outcome, exit_price = "loss", opening
        elif opening >= up:
            outcome, exit_price = "win", opening
        elif float(bar.Low) <= down:          # both inside one candle: counted as a loss
            outcome, exit_price = "loss", down
        elif float(bar.High) >= up:
            outcome, exit_price = "win", up
        if outcome:
            exit_at, sessions = bar.Date, held
            break
    else:
        exit_at, exit_price = after["Date"].iloc[-1], float(after["Close"].iloc[-1])
        outcome = "timeout" if sessions >= max_sessions else "open"
    return {**levels, "outcome": outcome, "exit_at": exit_at, "exit": round(exit_price, PRICE_DECIMALS),
            "return_pct": round((exit_price / entry - 1) * PERCENT, PRICE_DECIMALS), "sessions": sessions}


def _priced(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.dropna(subset=["Open", "High", "Low", "Close"]).reset_index(drop=True)


def first_signal_day(frame: pd.DataFrame, warmup: int = WARMUP_BARS) -> pd.Timestamp | None:
    """The first day `stock_trades` can give a signal for (the bars before it are warm-up); None when the
    stock has too few bars. `frame`: the analysed daily bars, as for stock_trades."""
    clean = _priced(frame)
    return pd.Timestamp(clean["Date"].iloc[warmup]) if len(clean) > warmup else None


def stock_trades(ticker: str, frame: pd.DataFrame, warmup: int = WARMUP_BARS) -> list[dict[str, Any]]:
    """The scored trades of one stock. `frame`: its analysed daily bars (Date, Open, High, Low, Close and
    the mri_ columns), oldest first."""
    clean = _priced(frame)
    if len(clean) <= warmup:
        return []
    dates = pd.to_datetime(clean["Date"]).reset_index(drop=True)
    close = clean["Close"].astype(float)
    average = close.ewm(span=EMA_DAYS, adjust=False).mean().to_numpy()
    trades = []
    weekly_of: dict[int, dict[str, Any]] = {}                # per signal day: the weekly zones that day saw

    def weekly_columns(day: int, zone: dict[str, Any]) -> dict[str, Any]:
        """Without hindsight: the weekly bars are built from the days up to the signal day only, the
        running week as far as it had got, as the live list does."""
        if day not in weekly_of:
            weekly_of[day] = safe_weekly_zone_fields(clean.iloc[:day + 1])
        around = weekly_zone_around(zone["low"], zone["high"], weekly_of[day])
        return {"in_weekly": around is not None, "weekly_kind": around["kind"] if around else None,
                "weekly_high": around["high"] if around else None, "weekly_low": around["low"] if around else None}

    for kind in KINDS:
        listed = _nearest_by_day(clean, KINDS_OF[kind])
        busy_until = -1                                      # position of the running trade's exit bar
        waiting = False                                      # came into the list during a trade, still listed
        for day in range(warmup, len(clean)):
            zone = listed[day]
            if zone is None:
                waiting = False
                continue
            entered = listed[day - 1] is None
            if day < busy_until:                             # a signal on the exit day enters after the exit
                waiting = waiting or entered
                continue
            if not (entered or waiting):
                continue
            waiting = False
            outcome = score(clean, day, zone["low"])
            trades.append({
                "kind": kind, "ticker": ticker, "signal_at": dates[day], "zone_kind": zone["kind"],
                "zone_at": dates[zone["candle"]], "zone_high": round(zone["high"], PRICE_DECIMALS),
                "zone_low": round(zone["low"], PRICE_DECIMALS),
                "position": INSIDE if close.iloc[day] <= zone["high"] else ABOVE,
                "distance_pct": round(zone["distance"], PRICE_DECIMALS),
                # as the page's checkbox: the zone's low is above the 200-day EMA of the signal day
                "zone_above_ema": bool(zone["low"] > average[day]) if day + 1 >= EMA_DAYS else None,
                **{key: outcome[key] for key in OUTCOME_KEYS}, **weekly_columns(day, zone)})
            # a trade still open blocks the rest of the bars; a finished one frees the stock after its exit
            busy_until = len(clean) if outcome["outcome"] not in FINISHED else day + outcome["sessions"]
    return trades


def replay(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, pd.Timestamp]]:
    """(trades of every stock, per replayed stock the first day it could give a signal for).
    `frames`: daily bars per ticker as the daily store keeps them. The first days come from the analysed
    bars the trades are found on (the analysis drops filler bars), so that merge_trades keeps exactly the
    saved trades this replay could not see."""
    from stock_entry.analysis import analyze   # here, not at the top: analysis imports mri_zones

    rows: list[dict[str, Any]] = []
    starts: dict[str, pd.Timestamp] = {}
    for ticker in sorted(frames):
        bars = frames[ticker]
        if bars is None or len(bars) <= WARMUP_BARS:
            continue
        try:
            analysed = analyze(bars.sort_values("Date"))
            start = first_signal_day(analysed)
            if start is None:
                continue
            rows += stock_trades(ticker, analysed)
            starts[ticker] = start
        except Exception:  # one bad stock must not stop the replay: its saved trades are kept as they are
            logger.exception("PV / SPV zone replay failed for %s", ticker)
    return pd.DataFrame(rows, columns=TRADE_COLUMNS), starts


def merge_trades(saved: pd.DataFrame, fresh: pd.DataFrame, starts: dict[str, pd.Timestamp]) -> pd.DataFrame:
    """The replayed trades, plus the saved ones the replay can no longer see: the daily store keeps a fixed
    number of days, so a trade whose signal is older than its stock's first replayed day would be lost.
    The saved trades of a stock that was not replayed (dropped from the store, or failed) are kept as saved."""
    if saved.empty:
        merged = fresh
    else:
        first = saved["ticker"].map(starts)
        old = saved[first.isna() | (saved["signal_at"] < first)]
        merged = pd.concat([old, fresh], ignore_index=True) if len(old) else fresh
    return merged[TRADE_COLUMNS].drop_duplicates(KEY, keep="last").sort_values(["signal_at", "ticker", "kind"]).reset_index(drop=True)


def read_trades(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame(columns=TRADE_COLUMNS)
    trades = pd.read_csv(path)
    added = {**WEEKLY_COLUMNS, **dict.fromkeys(FLAG_COLUMNS)}
    trades = trades.assign(**{column: value for column, value in added.items() if column not in trades.columns})
    missing = [column for column in TRADE_COLUMNS if column not in trades.columns]
    if missing:
        raise ValueError(f"{path.name} lacks the columns {', '.join(missing)}")
    for column in TIME_COLUMNS:
        trades[column] = pd.to_datetime(trades[column], errors="coerce")
    return trades


def write_trades(trades: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    trades[TRADE_COLUMNS].to_csv(temp, index=False, date_format="%Y-%m-%d")
    temp.replace(path)


def summarize(trades: pd.DataFrame) -> list[dict[str, Any]]:
    """Per list: finished trades, wins, losses, timeouts, open, win % (wins / (wins + losses)), avg return."""
    out = []
    for kind in KINDS:
        part = trades[trades["kind"] == kind]
        counts = part["outcome"].value_counts()
        wins, losses = int(counts.get("win", 0)), int(counts.get("loss", 0))
        done = part[part["outcome"].isin(FINISHED)]
        out.append({"kind": kind, "trades": int(len(done)), "wins": wins, "losses": losses,
                    "timeouts": int(counts.get("timeout", 0)), "open": int(counts.get("open", 0)),
                    "win_rate": round(wins / (wins + losses) * PERCENT, 1) if wins + losses else None,
                    "avg_return": round(float(done["return_pct"].mean()), 2) if len(done) else None})
    return out


RULES = (f"A trade starts the day a stock enters the list (close inside an active bullish zone, or {NEAR_PCT:g}% or less "
         f"above its high, and not listed the day before). Entry at the close of that day. Win = a later daily high "
         f"reaches the target, {TARGET:.0%} above that close. Loss = a later daily low reaches the stop, {STOP:.0%} below "
         f"the low of the zone, so the size of a loss depends on how far the close was above that low. A gap through a "
         f"level fills at the open; both in one candle counts as a loss. Timeout = neither within {MAX_SESSIONS} sessions. Win rate = wins / (wins + losses). One trade at a "
         "time per stock and list; a stock that came into the list during its trade and is still listed when the "
         "trade ends starts the next one that day. Replayed without hindsight on the current stock list, so stocks that were dropped "
         "are missing. Daily in Weekly: only the trades whose daily zone lay inside an active weekly SPV or PV zone on the "
         "day of the signal, with the weekly bars built from the days up to that day only. No costs or slippage. Past results, not a forecast; not investment advice.")


def results(path: Path) -> dict[str, Any]:
    """Page payload: the win rate per list, every trade (newest first) and the rules.

    Raises OSError when the file cannot be read and ValueError when it is not a trades file."""
    trades = read_trades(path)

    def clean(key: str, value: Any) -> Any:   # strict JSON: no NaN / NaT, days as "YYYY-MM-DD"
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            return None
        if key in TIME_COLUMNS:
            return pd.Timestamp(value).strftime("%Y-%m-%d")
        return value.item() if hasattr(value, "item") else value

    records = trades.sort_values("signal_at", ascending=False).to_dict("records")
    return {"summary": summarize(trades) if len(trades) else [],
            "trades": [{key: clean(key, value) for key, value in row.items()} for row in records],
            "rules": RULES, "target": TARGET, "stop": STOP, "max_sessions": MAX_SESSIONS}


def main(arguments: list[str] | None = None) -> int:
    """python -m stock_entry.mri_zone_backtest [--rebuild]"""
    import argparse

    from stock_entry.config import Settings
    from stock_entry.daily_store import read_store

    parser = argparse.ArgumentParser(description="Replay the Near PV / SPV Zone lists and save their trades.")
    parser.add_argument("--rebuild", action="store_true",
                        help="drop the saved trades and keep only what the stored bars give: after a change of the rules")
    options = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    frames = read_store(settings.daily_bars_path)
    if not frames:
        logger.error("No daily bars in %s: run the scan first", settings.daily_bars_path)
        return 1
    fresh, starts = replay(frames)
    saved = pd.DataFrame(columns=TRADE_COLUMNS) if options.rebuild else read_trades(settings.mri_zone_trades_path)
    trades = add_trade_flags(merge_trades(saved, fresh, starts), frames)
    write_trades(trades, settings.mri_zone_trades_path)
    for row in summarize(trades):
        logger.info("%s: %d trades, %d wins, %d losses, %d timeouts, %d open, win rate %s%%, avg return %s%%",
                    row["kind"], row["trades"], row["wins"], row["losses"], row["timeouts"], row["open"],
                    row["win_rate"], row["avg_return"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
