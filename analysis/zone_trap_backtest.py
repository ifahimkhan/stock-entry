"""Do the trap rules improve the Zone Entry win rate? The saved daily trades, split by trap rule.

Run:  .venv\\Scripts\\python.exe analysis\\zone_trap_backtest.py

Every 1D trade of data/zone_entry_trades.csv is checked against stock_entry/zone_traps.py with only the
bars known on its signal day (the day the stock entered the list), so no rule uses hindsight. The trades
themselves are not changed: same entry (next open), same +5 % / -3 % / 20 sessions scoring.
Output: analysis/output/zone_trap_backtest.csv (every trade with its rules) and zone_trap_backtest.txt.
Past results do not predict future performance.
"""
from __future__ import annotations

import logging
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stock_entry.config import Settings  # noqa: E402
from stock_entry.daily_store import read_store  # noqa: E402
from stock_entry.intraday import analyze_swings  # noqa: E402
from stock_entry.swings import HH  # noqa: E402
from stock_entry.zone_backtest import FINISHED, STOP, TARGET, WINDOW_BARS, read_trades  # noqa: E402
from stock_entry.zone_traps import TRAP_REASONS, zone_trap_rules  # noqa: E402

logger = logging.getLogger("zone_trap_backtest")

PCT = 100.0
COST_PCT = 0.2
MIN_SAMPLE = 30
OUTPUT_DIR = ROOT / "analysis" / "output"
TABLE_COLUMNS = ["group", "trades", "wins", "losses", "timeouts", "win_rate_pct", "avg_net_ret_pct"]


def rules_on_signal_day(bars: pd.DataFrame, hh_at: pd.Timestamp, signal_at: pd.Timestamp) -> list[int] | None:
    """Trap rules of the HH at `hh_at`, from the bars up to `signal_at` only (the window a live scan sees).
    None when that HH is not a clean HH in those bars."""
    known = bars[bars["Date"] <= signal_at].tail(WINDOW_BARS).reset_index(drop=True)
    asof = analyze_swings(known)
    hits = np.flatnonzero((asof["Date"] == hh_at).to_numpy() & (asof["swing_clean"] == HH).to_numpy())
    return zone_trap_rules(asof, int(hits[-1])) if len(hits) else None


def tag_trades(trades: pd.DataFrame, store: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Finished 1D trades + `rules` (list of rule numbers, [] = clean). Trades that cannot be replayed are
    left out."""
    daily = trades[(trades["timeframe"] == "1d") & trades["outcome"].isin(FINISHED)]
    rows, skipped = [], 0
    for row in daily.to_dict("records"):
        bars = store.get(row["ticker"])
        rules = None if bars is None else rules_on_signal_day(bars, row["hh_at"], row["signal_at"])
        if rules is None:
            skipped += 1
            continue
        rows.append({**row, "rules": rules})
    if skipped:
        logger.info("%d trades could not be replayed (no bars, or the HH is not there as of the signal day)", skipped)
    return pd.DataFrame(rows, columns=[*trades.columns, "rules"])


def _row(group: str, part: pd.DataFrame) -> dict:
    counts = part["outcome"].value_counts()
    wins, losses = int(counts.get("win", 0)), int(counts.get("loss", 0))
    return {"group": group, "trades": int(len(part)), "wins": wins, "losses": losses,
            "timeouts": int(counts.get("timeout", 0)),
            "win_rate_pct": wins / (wins + losses) * PCT if wins + losses else None,   # as on the app's page
            "avg_net_ret_pct": float(part["return_pct"].mean() - COST_PCT) if len(part) else None}


def win_table(tagged: pd.DataFrame) -> pd.DataFrame:
    """All trades, the clean ones, the trapped ones, and the trades each rule takes out."""
    trapped = tagged["rules"].map(len) > 0
    rows = [_row("All 1D signals", tagged), _row("Kept (no trap rule)", tagged[~trapped]),
            _row("Ignored (any trap rule)", tagged[trapped])]
    rows += [_row(TRAP_REASONS[rule], tagged[tagged["rules"].map(lambda rules, rule=rule: rule in rules)])
             for rule in TRAP_REASONS]
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def kept_vs_ignored_p(table: pd.DataFrame) -> float | None:
    """Two-sided p-value: is the win rate of the kept trades different from the ignored ones?"""
    kept, ignored = table.iloc[1], table.iloc[2]
    n1, n2 = kept["wins"] + kept["losses"], ignored["wins"] + ignored["losses"]
    if not n1 or not n2:
        return None
    pooled = (kept["wins"] + ignored["wins"]) / (n1 + n2)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if spread == 0:
        return None
    return math.erfc(abs(kept["wins"] / n1 - ignored["wins"] / n2) / spread / math.sqrt(2))


def report_lines(table: pd.DataFrame) -> list[str]:
    break_even = (STOP * PCT + COST_PCT) / ((TARGET + STOP) * PCT) * PCT
    shown = table.assign(note=["" if n >= MIN_SAMPLE else "too few" for n in table["trades"]]).set_index("group")
    p_value = kept_vs_ignored_p(table)
    return [
        f"Zone Entry 1D trades by trap rule. Entry next open, win = +{TARGET:.0%} before -{STOP:.0%}.",
        f"Win rate = wins / (wins + losses). Break-even after {COST_PCT} % cost: {break_even:.1f} %.",
        "Rules are checked with the bars known on the signal day. A trade can break several rules.", "",
        shown.round(2).to_string(na_rep="-"), "",
        "Kept vs ignored win rate, p-value: " + ("n/a" if p_value is None else f"{p_value:.3f}")
        + "  (below 0.05 = the difference is unlikely to be luck)",
        "Past results do not predict future performance."]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings()
    store = {ticker: bars.dropna(subset=["High", "Low", "Close"]).sort_values("Date").reset_index(drop=True)
             for ticker, bars in read_store(settings.daily_bars_path).items()}
    trades = read_trades(settings.zone_trades_path)
    if not store or trades.empty:
        logger.error("Need daily bars and %s: run the scan and stock_entry.zone_backtest first",
                     settings.zone_trades_path)
        return 1
    tagged = tag_trades(trades, store)
    lines = report_lines(win_table(tagged))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tagged.assign(rules=tagged["rules"].map(lambda rules: " ".join(map(str, rules)))).to_csv(
        OUTPUT_DIR / "zone_trap_backtest.csv", index=False)
    (OUTPUT_DIR / "zone_trap_backtest.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        logger.info(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
