// Win rate of a set of replayed trades: shared by the win-rate tabs (no page code, so tests can load it).

const FINISHED = new Set(["win", "loss", "timeout"]);

/** Win rate of a set of trades, as stock_entry/zone_backtest.py summarize computes it. */
export function tradeStats(group, trades) {
  const count = (outcome) => trades.filter((trade) => trade.outcome === outcome).length;
  const wins = count("win");
  const losses = count("loss");
  const done = trades.filter((trade) => FINISHED.has(trade.outcome) && Number.isFinite(trade.return_pct));
  const sum = done.reduce((total, trade) => total + trade.return_pct, 0);
  return {
    group, trades: trades.filter((trade) => FINISHED.has(trade.outcome)).length, wins, losses,
    timeouts: count("timeout"), open: count("open"),
    win_rate: wins + losses ? Math.round((wins / (wins + losses)) * 1000) / 10 : null,
    avg_return: done.length ? Math.round((sum / done.length) * 100) / 100 : null,
  };
}
