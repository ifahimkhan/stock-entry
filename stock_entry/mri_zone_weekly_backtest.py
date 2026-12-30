"""Win rate of the weekly Near PV / SPV Zone lists (the Weekly tab): replay the past weeks, score each trade.

The zones are those of the weekly bars (stock_entry/mri_zones.weekly_bars). A signal is the week a stock
enters a list: the close of the week is inside an active bullish weekly zone, or above its high by NEAR_PCT
or less, and the stock was not listed at the close of the week before. The trade is bought at that close
and scored on the DAILY bars after it, with the rules of the daily lists (stock_entry/mri_zone_backtest.py):
the same target, the stop under the low of the (weekly) zone, the same number of sessions.

Not the same as the live Weekly tab in one point: the live tab also looks at the running week, so a stock
can come into it in the middle of a week. Here only closed weeks give a signal: replaying every day's
running week would need one analysis per stock and day.

Run `python -m stock_entry.mri_zone_weekly_backtest` to replay every stock of the daily store and save the trades.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from stock_entry.mri_zone_backtest import (KINDS, KINDS_OF, MAX_SESSIONS, OUTCOME_KEYS, PRICE_DECIMALS, STOP, TARGET, TRADE_COLUMNS,
                                           WEEKLY_COLUMNS, _nearest_by_day, _priced, merge_trades, read_trades, score, summarize,
                                           write_trades)
from stock_entry.mri_zone_backtest import results as trade_results
from stock_entry.mri_zones import ABOVE, EMA_DAYS, INSIDE, NEAR_PCT, weekly_bars
from stock_entry.zone_backtest import FINISHED
from stock_entry.zone_flags import FLAG_COLUMNS, add_trade_flags

logger = logging.getLogger(__name__)

WARMUP_WEEKS = 26                 # weeks before the first signal: the marks of the first weeks are unreliable

RULES = (f"Weekly zones. A trade starts the week a stock enters the list: the close of the week (its last trading day) is "
         f"inside an active bullish weekly zone, or {NEAR_PCT:g}% or less above its high, and the stock was not listed at the "
         f"close of the week before. Entry at that close; the days after it are watched. Win = a later daily high reaches "
         f"the target, {TARGET:.0%} above that close. Loss = a later daily low reaches the stop, {STOP:.0%} below the low of "
         f"the weekly zone: weekly zones are wide, so a loss is usually much larger than a win. A gap through a level fills at "
         f"the open; both in one candle counts as a loss. Timeout = neither within {MAX_SESSIONS} sessions. Win rate = wins / "
         f"(wins + losses). One trade at a time per stock and list. Only closed weeks give a signal, while the Weekly tab "
         f"also looks at the running week, so a stock can show there some days before its trade here starts. The first "
         f"{WARMUP_WEEKS} weeks of a stock are warm-up. Replayed without hindsight on the current stock list, so stocks that "
         "were dropped are missing. No costs or slippage. Past results, not a forecast; not investment advice.")


def _weeks_of(analysed: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(the priced daily bars, their analysed weekly bars without the running week)."""
    from stock_entry.analysis import analyze   # here, not at the top: analysis imports mri_zones

    daily = _priced(analysed)
    weeks = _priced(analyze(weekly_bars(daily)))
    if len(weeks) and len(daily):
        last = pd.Timestamp(daily["Date"].iloc[-1])
        if last.day_of_week < 4:                               # the last day is not a Friday: its week may still run
            weeks = weeks.iloc[:-1]
    return daily, weeks.reset_index(drop=True)


def first_signal_day(analysed: pd.DataFrame, warmup: int = WARMUP_WEEKS) -> pd.Timestamp | None:
    """The first day `stock_trades` can give a signal for; None when the stock has too few weeks."""
    _, weeks = _weeks_of(analysed)
    return pd.Timestamp(weeks["Date"].iloc[warmup]) if len(weeks) > warmup else None


def stock_trades(ticker: str, analysed: pd.DataFrame, warmup: int = WARMUP_WEEKS) -> list[dict[str, Any]]:
    """The scored weekly-zone trades of one stock. `analysed`: its analysed daily bars, oldest first."""
    daily, weeks = _weeks_of(analysed)
    if len(weeks) <= warmup:
        return []
    day_of = {pd.Timestamp(date): position for position, date in enumerate(pd.to_datetime(daily["Date"]))}
    week_dates = pd.to_datetime(weeks["Date"]).reset_index(drop=True)
    week_close = weeks["Close"].astype(float)
    average = daily["Close"].astype(float).ewm(span=EMA_DAYS, adjust=False).mean().to_numpy()
    trades = []
    for kind in KINDS:
        listed = _nearest_by_day(weeks, KINDS_OF[kind])
        busy_until = -1                                      # daily position of the running trade's exit bar
        waiting = False                                      # came into the list during a trade, still listed
        for week in range(warmup, len(weeks)):
            zone = listed[week]
            if zone is None:
                waiting = False
                continue
            entered = listed[week - 1] is None
            day = day_of[week_dates[week]]
            if day < busy_until:
                waiting = waiting or entered
                continue
            if not (entered or waiting):
                continue
            waiting = False
            outcome = score(daily, day, zone["low"])
            trades.append({
                **WEEKLY_COLUMNS, **dict.fromkeys(FLAG_COLUMNS), "kind": kind, "ticker": ticker, "signal_at": week_dates[week], "zone_kind": zone["kind"],
                "zone_at": week_dates[zone["candle"]], "zone_high": round(zone["high"], PRICE_DECIMALS),
                "zone_low": round(zone["low"], PRICE_DECIMALS),
                "position": INSIDE if week_close.iloc[week] <= zone["high"] else ABOVE,
                "distance_pct": round(zone["distance"], PRICE_DECIMALS),
                # as the page's checkbox: the zone's low against the 200-day EMA of the signal day
                "zone_above_ema": bool(zone["low"] > average[day]) if day + 1 >= EMA_DAYS else None,
                **{key: outcome[key] for key in OUTCOME_KEYS}})
            busy_until = len(daily) if outcome["outcome"] not in FINISHED else day + outcome["sessions"]
    return trades


def replay(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, pd.Timestamp]]:
    """(trades of every stock, per replayed stock the first day it could give a signal for)."""
    from stock_entry.analysis import analyze

    rows: list[dict[str, Any]] = []
    starts: dict[str, pd.Timestamp] = {}
    for ticker in sorted(frames):
        bars = frames[ticker]
        if bars is None or bars.empty:
            continue
        try:
            analysed = analyze(bars.sort_values("Date"))
            start = first_signal_day(analysed)
            if start is None:
                continue
            rows += stock_trades(ticker, analysed)
            starts[ticker] = start
        except Exception:  # one bad stock must not stop the replay: its saved trades are kept as they are
            logger.exception("Weekly PV / SPV zone replay failed for %s", ticker)
    return pd.DataFrame(rows, columns=TRADE_COLUMNS), starts


def results(path: Path) -> dict[str, Any]:
    """Page payload of the Weekly tab's win rate; the same shape as the daily one."""
    return {**trade_results(path), "rules": RULES}


def main() -> int:
    """python -m stock_entry.mri_zone_weekly_backtest"""
    from stock_entry.config import Settings
    from stock_entry.daily_store import read_store

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    frames = read_store(settings.daily_bars_path)
    if not frames:
        logger.error("No daily bars in %s: run the scan first", settings.daily_bars_path)
        return 1
    fresh, starts = replay(frames)
    trades = add_trade_flags(merge_trades(read_trades(settings.mri_zone_weekly_trades_path), fresh, starts), frames, weekly=True)
    write_trades(trades, settings.mri_zone_weekly_trades_path)
    for row in summarize(trades):
        logger.info("Weekly %s: %d trades, %d wins, %d losses, %d timeouts, %d open, win rate %s%%, avg return %s%%",
                    row["kind"], row["trades"], row["wins"], row["losses"], row["timeouts"], row["open"],
                    row["win_rate"], row["avg_return"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
