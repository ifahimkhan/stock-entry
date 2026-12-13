"""Win rate of the Near PV / SPV Zone lists: replay the past days without hindsight, score each trade.

A signal is the day a stock enters a list: its close is inside an active bullish zone, or above the zone's
high by NEAR_PCT or less (stock_entry/mri_zones.py), and it was not listed the day before. Three lists are
replayed, as on the page: "SPV", "PV" and "Any" (the "All" tab: near either kind).

The zone marks do not repaint (a mark is written on the bar that confirms it and never changes with later
bars), so one analysis of all bars gives what each past day saw. A zone is active on a day while no day
after its confirmation, up to that day, has traded below its low.

Trade rules, the same as the TBC Zone Entry win rate (stock_entry/zone_backtest.py):
- Entry: open of the first session after the signal day (the list is read after the close).
- Win: a daily high reaches entry x (1 + TARGET); loss: a daily low reaches entry x (1 - STOP); a session
  that opens beyond a level fills at that open. Both levels inside one candle count as a loss.
- Timeout: neither level within MAX_SESSIONS sessions; return at that close. Open: still running.
- One trade at a time per stock and list: a stock that leaves the list and comes back while its trade is
  still running does not start a second one.

Run `python -m stock_entry.mri_zone_backtest` to replay every stock of the daily store and save the trades.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from stock_entry.mri_zones import ABOVE, EMA_DAYS, INSIDE, LABEL_OF, NEAR_PCT, PERCENT, PV, SPV
from stock_entry.zone_backtest import FINISHED, MAX_SESSIONS, STOP, TARGET, WARMUP_BARS, Signal, score

logger = logging.getLogger(__name__)

ANY = "Any"                       # the "All" tab: near an SPV or a PV zone
KINDS = (ANY, SPV, PV)
KINDS_OF = {ANY: (SPV, PV), SPV: (SPV,), PV: (PV,)}
TIMEFRAME = "1d"
PRICE_DECIMALS = 2
OUTCOME_KEYS = ("entry_at", "entry", "outcome", "exit_at", "exit", "return_pct", "sessions")
TRADE_COLUMNS = ["kind", "ticker", "signal_at", "zone_kind", "zone_at", "zone_high", "zone_low", "position",
                 "distance_pct", "zone_above_ema", *OUTCOME_KEYS]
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
    close (the newer one, then SPV, when as near), with its distance; None on a day the stock is not listed."""
    close = frame["Close"].to_numpy(dtype=float)
    best: list[dict[str, Any] | None] = [None] * len(frame)
    for kind in kinds:
        for zone in _zones(frame, kind):
            for day in range(zone["at"], zone["end"]):
                if close[day] < zone["low"]:
                    continue
                distance = max(0.0, (close[day] - zone["high"]) / close[day] * PERCENT)
                held = best[day]
                if distance <= NEAR_PCT and (held is None or distance < held["distance"]
                                             or (distance == held["distance"] and held["kind"] == kind and zone["at"] > held["at"])):
                    best[day] = {**zone, "distance": distance}
    return best


def stock_trades(ticker: str, frame: pd.DataFrame, warmup: int = WARMUP_BARS) -> list[dict[str, Any]]:
    """The scored trades of one stock. `frame`: its analysed daily bars (Date, Open, High, Low, Close and
    the mri_ columns), oldest first."""
    clean = frame.dropna(subset=["Open", "High", "Low", "Close"]).reset_index(drop=True)
    if len(clean) <= warmup:
        return []
    dates = pd.to_datetime(clean["Date"]).reset_index(drop=True)
    close = clean["Close"].astype(float)
    average = close.ewm(span=EMA_DAYS, adjust=False).mean().to_numpy()
    trades = []
    for kind in KINDS:
        listed = _nearest_by_day(clean, KINDS_OF[kind])
        busy_until = -1                                      # position of the running trade's exit bar
        for day in range(warmup, len(clean)):
            zone = listed[day]
            if zone is None or listed[day - 1] is not None or day <= busy_until:
                continue
            signal = Signal(TIMEFRAME, ticker, dates[zone["candle"]], dates[day], kind, float(close.iloc[day]), None)
            outcome = score(signal, clean)
            trades.append({
                "kind": kind, "ticker": ticker, "signal_at": dates[day], "zone_kind": zone["kind"],
                "zone_at": dates[zone["candle"]], "zone_high": round(zone["high"], PRICE_DECIMALS),
                "zone_low": round(zone["low"], PRICE_DECIMALS),
                "position": INSIDE if close.iloc[day] <= zone["high"] else ABOVE,
                "distance_pct": round(zone["distance"], PRICE_DECIMALS),
                # as the page's checkbox: the zone's low is above the 200-day EMA of the signal day
                "zone_above_ema": bool(zone["low"] > average[day]) if day + 1 >= EMA_DAYS else None,
                **{key: outcome[key] for key in OUTCOME_KEYS}})
            # a trade still open blocks the rest of the bars; a finished one frees the stock after its exit
            busy_until = len(clean) if outcome["outcome"] not in FINISHED else day + outcome["sessions"]
    return trades


def replay(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Trades of every stock; `frames`: daily bars per ticker as the daily store keeps them."""
    from stock_entry.analysis import analyze   # here, not at the top: analysis imports mri_zones

    rows: list[dict[str, Any]] = []
    for ticker in sorted(frames):
        bars = frames[ticker]
        if bars is None or len(bars) <= WARMUP_BARS:
            continue
        try:
            rows += stock_trades(ticker, analyze(bars.sort_values("Date")))
        except Exception:  # one bad stock must not stop the replay
            logger.exception("PV / SPV zone replay failed for %s", ticker)
    return pd.DataFrame(rows, columns=TRADE_COLUMNS)


def replay_start(frames: dict[str, pd.DataFrame]) -> dict[str, pd.Timestamp]:
    """Per stock, the first day the replay can give a signal for (its bars before that are warm-up)."""
    return {ticker: pd.to_datetime(bars["Date"]).sort_values().iloc[WARMUP_BARS]
            for ticker, bars in frames.items() if bars is not None and len(bars) > WARMUP_BARS}


def merge_trades(saved: pd.DataFrame, fresh: pd.DataFrame, starts: dict[str, pd.Timestamp]) -> pd.DataFrame:
    """The replayed trades, plus the saved ones the replay can no longer see: the daily store keeps a fixed
    number of days, so a trade whose signal is older than its stock's first replayed day would be lost."""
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
         f"above its high, and not listed the day before). Entry at the open of the next session. Win = +{TARGET:.0%} "
         f"before -{STOP:.0%} (daily highs / lows; a gap through a level fills at the open; both in one candle counts as "
         f"a loss). Timeout = neither within {MAX_SESSIONS} sessions. Win rate = wins / (wins + losses). One trade at a "
         "time per stock and list. Replayed without hindsight on the current stock list, so stocks that were dropped "
         "are missing. No costs or slippage. Past results, not a forecast; not investment advice.")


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


def main() -> int:
    """python -m stock_entry.mri_zone_backtest"""
    from stock_entry.config import Settings
    from stock_entry.daily_store import read_store

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    frames = read_store(settings.daily_bars_path)
    if not frames:
        logger.error("No daily bars in %s: run the scan first", settings.daily_bars_path)
        return 1
    trades = merge_trades(read_trades(settings.mri_zone_trades_path), replay(frames), replay_start(frames))
    write_trades(trades, settings.mri_zone_trades_path)
    for row in summarize(trades):
        logger.info("%s: %d trades, %d wins, %d losses, %d timeouts, %d open, win rate %s%%, avg return %s%%",
                    row["kind"], row["trades"], row["wins"], row["losses"], row["timeouts"], row["open"],
                    row["win_rate"], row["avg_return"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
