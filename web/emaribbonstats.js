// EMA Ribbon Crossover win rate: the numbers of the panel, from the trades of stock_entry/ema_ribbon_backtest.py.
// Worked out in the page, as that module's `summarize` and `per_stock` do, so that "My stocks only" can
// filter them without the names leaving the browser. No page code here, so tests can load it.

import { formatPercent } from "./format.js";

export const LISTED_GROUP = "P/B above 2";
export const BEFORE_GROUP = "Before the P/B filter";
export const MARKET_LISTED = "market20_pct";       // the average stock with a P/B above 2, same dates
export const MARKET_ALL = "market20_all_pct";      // the average of every non-financial stock, same dates
export const TOO_FEW = "too few trades";
export const FULL_GROUP = `${LISTED_GROUP}, all four lines in order on the signal day`;
export const FOUR_PREFIX = "Four-line signal · ";
export const THREE = "three";   // the signal of a trade: 10 > 20 > 50 ...
export const FOUR = "four";     // ... or 10 > 20 > 50 > 200
/** The trades of one signal; a trade without a rule is a three-line trade. */
export const tradesOf = (trades, rule) => trades.filter((trade) => (trade.rule || THREE) === rule);
const CLOSED = new Set(["win", "loss"]);

const isNumber = (value) => typeof value === "number" && Number.isFinite(value);
const round = (value, digits = 2) => Math.round(value * 10 ** digits) / 10 ** digits;
const mean = (values) => (values.length ? round(values.reduce((sum, value) => sum + value, 0) / values.length) : null);
function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return round(sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2);
}
const numbers = (trades, key) => trades.map((trade) => trade[key]).filter(isNumber);

/**
 * Win rate of a set of trades; open trades are counted apart and stay out of it.
 * @param {string} group  name of the row
 * @param {object[]} trades
 * @param {string} market  the trade field of the average stock (MARKET_LISTED or MARKET_ALL)
 * @param {number} fewTrades  with fewer closed trades than this there is no percentage: `few` is true,
 *   `win_rate` is null and `result` reads "3 of 4 won · too few trades"
 */
export function tradeSummary(group, trades, market = MARKET_LISTED, fewTrades = 0) {
  const closed = trades.filter((trade) => CLOSED.has(trade.outcome));
  const wins = closed.filter((trade) => trade.outcome === "win");
  const losses = closed.filter((trade) => trade.outcome === "loss");
  const timed = trades.filter((trade) => isNumber(trade.fwd20_pct));
  const timedClosed = closed.filter((trade) => isNumber(trade.fwd20_pct));
  const few = closed.length < fewTrades;
  const rate = closed.length ? round((wins.length / closed.length) * 100, 1) : null;
  const count = closed.length ? `${wins.length} of ${closed.length} won` : "No closed trade";
  return {
    group, trades: closed.length, wins: wins.length, losses: losses.length,
    open: trades.filter((trade) => trade.outcome === "open").length,
    few, win_rate: few ? null : rate, result: few ? `${count} · ${TOO_FEW}` : rate === null ? "" : `${rate.toFixed(1)}%`,
    avg_return: mean(numbers(closed, "return_pct")), median_return: median(numbers(closed, "return_pct")),
    avg_win: mean(numbers(wins, "return_pct")), avg_loss: mean(numbers(losses, "return_pct")),
    fwd20_trades: timed.length, fwd20: mean(numbers(timed, "fwd20_pct")), market20: mean(numbers(timed, market)),
    fwd20_closed_trades: timedClosed.length, fwd20_closed: mean(numbers(timedClosed, "fwd20_pct")),
    market20_closed: mean(numbers(timedClosed, market)),
  };
}

/** The two rows of the summary: the listed stocks (P/B above 2 today) and every trade before that filter. */
export function summaryRows(trades, prefix = "", fewTrades = 0) {
  return [
    tradeSummary(prefix + LISTED_GROUP, trades.filter((trade) => trade.pb_ok === true), MARKET_LISTED, fewTrades),
    tradeSummary(prefix + BEFORE_GROUP, trades, MARKET_ALL, fewTrades),
  ];
}

/** The rows of the summary: the four-line rule's trades with a P/B above 2, and before that filter. */
export function ribbonSummary(trades, prefix = "", fewTrades = 0) {
  return summaryRows(tradesOf(trades, FOUR), prefix, fewTrades);   // the page shows the four-line rule only
}

/** The entry ideas of stock_entry/ema_ribbon_ideas.py: a yes / no on each trade, for its signal day. The
 * market idea is not here: it became part of the buy rule. */
export const ENTRY_IDEAS = [
  ["weekly", "Weekly: 10-week EMA above 20-week EMA"],
  ["slope", "Slope: 20 and 50 EMA higher than 10 sessions earlier"],
  ["volume", "Volume above its 20-session average"],
];
export const EXIT_IDEAS = [
  ["stop50", "Same buys, sell also on a close under the signal day's 50 EMA"],
  ["trail20", "Same buys, sell on the first close under the 20 EMA"],
];

/**
 * The ideas measured next to the plain signal, on `trades` (one signal, already filtered): the signal alone,
 * each entry idea, all of them together, then each exit idea on the same buys. `versus`: 20 sessions after
 * the signal minus all stocks on the same dates, before costs.
 */
export function ideaRows(trades, fewTrades = 0) {
  const row = (group, set) => {
    const stats = tradeSummary(group, set, MARKET_LISTED, fewTrades);
    return { ...stats, versus: difference(stats.fwd20, stats.market20) };
  };
  const sold = (key) => (trade) => {
    const result = trade[`${key}_return_pct`];
    return { ...trade, return_pct: isNumber(result) ? result : null, outcome: !isNumber(result) ? "open" : result > 0 ? "win" : "loss" };
  };
  return [
    row("Signal alone", trades),
    ...ENTRY_IDEAS.map(([key, name]) => row(`Entry · ${name}`, trades.filter((trade) => trade[key] === true))),
    row("Entry · all three together", trades.filter((trade) => ENTRY_IDEAS.every(([key]) => trade[key] === true))),
    ...EXIT_IDEAS.map(([key, name]) => row(`Exit · ${name}`, trades.map(sold(key)))),
  ];
}

const difference = (signal, market) => (isNumber(signal) && isNumber(market) ? round(signal - market) : null);

/** The comparison: 20 sessions after a signal against all stocks on the same dates, before costs. */
export function comparisonRows(summary) {
  return summary.flatMap((row) => [
    { group: `${row.group}: every trade with 20 sessions`, trades: row.fwd20_trades, signal: row.fwd20, market: row.market20,
      difference: difference(row.fwd20, row.market20) },
    { group: `${row.group}: closed trades only`, trades: row.fwd20_closed_trades, signal: row.fwd20_closed,
      market: row.market20_closed, difference: difference(row.fwd20_closed, row.market20_closed) },
  ]);
}

/**
 * One row per stock, by name. With fewer than `fewTrades` closed trades there is no percentage: `result`
 * reads "3 of 4 won · too few trades". The rows are never sorted by the win rate.
 */
export function stockRows(trades, fewTrades) {
  const byTicker = new Map();
  for (const trade of trades) byTicker.set(trade.ticker, [...(byTicker.get(trade.ticker) || []), trade]);
  return [...byTicker.keys()].sort().map((ticker) => {
    const stats = tradeSummary(ticker, byTicker.get(ticker), MARKET_LISTED, fewTrades);
    return { ticker, trades: stats.trades, wins: stats.wins, open: stats.open, few: stats.few,
      win_rate: stats.win_rate, result: stats.result, avg_return: stats.avg_return };
  });
}

/** One plain sentence for the first row of the summary. */
export function headline(row) {
  if (row && row.trades && row.few) {
    return `${row.group}: ${row.result} for a win rate or a comparison (${row.open} open). A few trades say nothing about a signal.`;
  }
  if (!row || !row.trades) return `${row ? row.group : "EMA Ribbon Crossover"}: no closed trades yet${row && row.open ? ` (${row.open} open)` : ""}.`;
  const versus = isNumber(row.fwd20) && isNumber(row.market20)
    ? ` 20 sessions after a signal: ${formatPercent(row.fwd20)} against ${formatPercent(row.market20)} for all stocks on the same dates, before costs`
      + ` (${row.fwd20 > row.market20 ? "better" : "not better"} than the average stock; closed trades only: ${formatPercent(row.fwd20_closed)} against ${formatPercent(row.market20_closed)}).`
    : "";
  return `${row.group}: ${row.wins} of ${row.trades} closed trades won (${row.win_rate.toFixed(1)}%), ${row.open} open. `
    + `Average return ${formatPercent(row.avg_return)} a trade after costs, median ${formatPercent(row.median_return)}.${versus}`;
}
