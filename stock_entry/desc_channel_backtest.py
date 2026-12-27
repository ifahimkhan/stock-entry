"""Win rate of the High Liquidity (1D) entries: replay the L.E days of the past channels, score each trade.

A signal is a L.E day of a falling channel (stock_entry/desc_channel.py): a day whose Low reached the entry
zone. Without hindsight: a channel is only known RIGHT_BARS sessions after its swing high B, so the L.E
days before that are left out (nobody could have seen them that day).

Trade rules, those of the Near PV / SPV Zone win rate (stock_entry/mri_zone_backtest.score):
- Entry: the close of the L.E day.
- Win: a later daily high reaches close x (1 + TARGET).
- Loss: a later daily low reaches the channel's lower line of the L.E day x (1 - STOP): the level under
  which the channel breaks down. A session that opens beyond a level fills at that open; both levels inside
  one candle count as a loss.
- Timeout: neither within MAX_SESSIONS sessions. Open: still running.
- One trade at a time per stock: a L.E during a running trade starts no second one.

Each trade also carries the nearest active daily PV / SPV zone of that day (kind and how far the close was
above its high), so that the page can count the entries that met such a zone (its "With PV / SPV zone" tab),
and the stock's traded value of that day.

Run `python -m stock_entry.desc_channel_backtest` to replay every stock of the daily store and save the trades.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.desc_channel import LEFT_BARS, RIGHT_BARS, replay as channels_of
from stock_entry.liquidity import LIQUIDITY_DAYS, RUPEES_PER_CRORE
from stock_entry.mri_zone_backtest import MAX_SESSIONS, OUTCOME_KEYS, STOP, TARGET, _zones, score
from stock_entry.mri_zones import PERCENT, PV, SPV
from stock_entry.zone_backtest import FINISHED

logger = logging.getLogger(__name__)

PRICE_DECIMALS = 2
FIRST_BAR = LEFT_BARS + RIGHT_BARS      # no swing high, so no channel, before this bar
TRADE_COLUMNS = ["ticker", "signal_at", "entry_no", "swing_a_at", "swing_b_at", "lower", "zone_top", "width_pct", "liq_value_cr",
                 "pv_kind", "pv_high", "pv_low", "pv_distance_pct", *OUTCOME_KEYS]
TIME_COLUMNS = ("signal_at", "swing_a_at", "swing_b_at", "entry_at", "exit_at")
KEY = ["ticker", "signal_at"]

RULES = (f"A trade starts on a L.E day of a falling channel: a day whose Low reached the entry zone (the lowest 10% of the "
         f"channel). Entry at the close of that day. Win = a later daily high reaches the target, {TARGET:.0%} above that close. "
         f"Loss = a later daily low reaches the stop, {STOP:.0%} below the channel's lower line of the L.E day (the level under "
         f"which the channel breaks down), so the size of a loss depends on where in the zone the day closed. A gap through a "
         f"level fills at the open; both in one candle counts as a loss. Timeout = neither within {MAX_SESSIONS} sessions. "
         f"Win rate = wins / (wins + losses). One trade at a time per stock. A channel is known only {RIGHT_BARS} sessions after "
         f"its second swing high, so the L.E days before that are left out. The Entry now tab also lists the days after a L.E; "
         f"this counts the L.E days only. Replayed without hindsight on the current stock list, so stocks that were dropped are "
         f"missing. No costs or slippage. Past results, not a forecast; not investment advice.")


def _usable(analysed: pd.DataFrame) -> pd.DataFrame:
    """The bars with a day and positive finite prices, as desc_channel_fields keeps them."""
    prices = analysed[["Open", "High", "Low", "Close"]].apply(pd.to_numeric, errors="coerce")
    keep = (np.isfinite(prices) & (prices > 0)).all(axis=1) & analysed["Date"].notna()
    return analysed[keep].reset_index(drop=True)


def _zone_of_day(zones: list[dict[str, Any]], day: int, close: float) -> dict[str, Any] | None:
    """The active PV / SPV zone nearest to the close of `day` (close not under its low), with `distance`:
    the close above its high, in % of the close (0 inside)."""
    best = None
    for zone in zones:
        if not zone["at"] <= day < zone["end"] or close < zone["low"]:
            continue
        distance = max(0.0, (close - zone["high"]) / close * PERCENT)
        if best is None or distance < best["distance"]:
            best = {**zone, "distance": distance}
    return best


def stock_trades(ticker: str, analysed: pd.DataFrame) -> list[dict[str, Any]]:
    """The scored L.E trades of one stock. `analysed`: its analysed daily bars (stock_entry.analysis.analyze)."""
    clean = _usable(analysed)
    if len(clean) <= FIRST_BAR:
        return []
    high, low, close = (clean[column].to_numpy(dtype=float) for column in ("High", "Low", "Close"))
    dates = pd.to_datetime(clean["Date"]).reset_index(drop=True)
    value = (clean["Close"].astype(float) * pd.to_numeric(clean["Volume"], errors="coerce")).rolling(LIQUIDITY_DAYS).mean() / RUPEES_PER_CRORE
    zones = [zone for kind in (SPV, PV) for zone in _zones(clean, kind)] if "mri_signal" in clean.columns else []
    trades: list[dict[str, Any]] = []
    busy_until = -1
    for channel in channels_of(high, low, close):
        known = channel.b_bar + RIGHT_BARS                       # the day the channel is first drawn
        for day, number in channel.entries:
            if day < known or day < busy_until:
                continue
            upper, middle, zone_top, lower = channel.levels(day)
            outcome = score(clean, day, lower)
            zone = _zone_of_day(zones, day, close[day])
            traded = value.iloc[day]
            trades.append({
                "ticker": ticker, "signal_at": dates[day], "entry_no": number, "swing_a_at": dates[channel.a_bar],
                "swing_b_at": dates[channel.b_bar], "lower": round(lower, PRICE_DECIMALS), "zone_top": round(zone_top, PRICE_DECIMALS),
                "width_pct": round(channel.width / middle * PERCENT, 2) if middle > 0 else None,
                "liq_value_cr": round(float(traded), 2) if pd.notna(traded) else None,
                "pv_kind": zone["kind"] if zone else None, "pv_high": round(zone["high"], PRICE_DECIMALS) if zone else None,
                "pv_low": round(zone["low"], PRICE_DECIMALS) if zone else None,
                "pv_distance_pct": round(zone["distance"], 2) if zone else None,
                **{key: outcome[key] for key in OUTCOME_KEYS}})
            busy_until = len(clean) if outcome["outcome"] not in FINISHED else day + outcome["sessions"]
    return sorted(trades, key=lambda trade: trade["signal_at"])


def replay(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, pd.Timestamp]]:
    """(trades of every stock, per replayed stock the first day it could give a signal for)."""
    from stock_entry.analysis import analyze   # here, not at the top: analysis imports desc_channel

    rows: list[dict[str, Any]] = []
    starts: dict[str, pd.Timestamp] = {}
    for ticker in sorted(frames):
        bars = frames[ticker]
        if bars is None or len(bars) <= FIRST_BAR:
            continue
        try:
            analysed = analyze(bars.sort_values("Date"))
            clean = _usable(analysed)
            if len(clean) <= FIRST_BAR:
                continue
            rows += stock_trades(ticker, analysed)
            starts[ticker] = pd.Timestamp(clean["Date"].iloc[FIRST_BAR])
        except Exception:  # one bad stock must not stop the replay: its saved trades are kept as they are
            logger.exception("High Liquidity channel replay failed for %s", ticker)
    return pd.DataFrame(rows, columns=TRADE_COLUMNS), starts


def merge_trades(saved: pd.DataFrame, fresh: pd.DataFrame, starts: dict[str, pd.Timestamp]) -> pd.DataFrame:
    """The replayed trades, plus the saved ones the replay can no longer see (older than the stored days of
    their stock, or of a stock that was not replayed)."""
    if saved.empty:
        merged = fresh
    else:
        first = pd.to_datetime(saved["ticker"].map(dict(starts)))
        old = saved[first.isna() | (saved["signal_at"] < first)]
        merged = pd.concat([old, fresh], ignore_index=True) if len(old) else fresh
    return merged[TRADE_COLUMNS].drop_duplicates(KEY, keep="last").sort_values(["signal_at", "ticker"]).reset_index(drop=True)


def read_trades(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame(columns=TRADE_COLUMNS)
    trades = pd.read_csv(path)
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


def summarize(trades: pd.DataFrame) -> dict[str, Any]:
    counts = trades["outcome"].value_counts()
    wins, losses = int(counts.get("win", 0)), int(counts.get("loss", 0))
    done = trades[trades["outcome"].isin(FINISHED)]
    return {"trades": int(len(done)), "wins": wins, "losses": losses, "timeouts": int(counts.get("timeout", 0)),
            "open": int(counts.get("open", 0)), "win_rate": round(wins / (wins + losses) * PERCENT, 1) if wins + losses else None,
            "avg_return": round(float(done["return_pct"].mean()), 2) if len(done) else None}


def results(path: Path) -> dict[str, Any]:
    """Page payload: every trade (newest first), the summary of all of them and the rules.

    Raises OSError when the file cannot be read and ValueError when it is not a trades file."""
    trades = read_trades(path)

    def clean(key: str, value: Any) -> Any:   # strict JSON: no NaN / NaT, days as "YYYY-MM-DD"
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            return None
        if key in TIME_COLUMNS:
            return pd.Timestamp(value).strftime("%Y-%m-%d")
        return value.item() if hasattr(value, "item") else value

    records = trades.sort_values("signal_at", ascending=False).to_dict("records")
    return {"summary": summarize(trades) if len(trades) else None,
            "trades": [{key: clean(key, value) for key, value in row.items()} for row in records],
            "rules": RULES, "target": TARGET, "stop": STOP, "max_sessions": MAX_SESSIONS}


def main() -> int:
    """python -m stock_entry.desc_channel_backtest"""
    from stock_entry.config import Settings
    from stock_entry.daily_store import read_store

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    frames = read_store(settings.daily_bars_path)
    if not frames:
        logger.error("No daily bars in %s: run the scan first", settings.daily_bars_path)
        return 1
    fresh, starts = replay(frames)
    trades = merge_trades(read_trades(settings.desc_channel_trades_path), fresh, starts)
    write_trades(trades, settings.desc_channel_trades_path)
    row = summarize(trades)
    logger.info("High Liquidity L.E: %d trades, %d wins, %d losses, %d timeouts, %d open, win rate %s%%, avg return %s%%",
                row["trades"], row["wins"], row["losses"], row["timeouts"], row["open"], row["win_rate"], row["avg_return"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
