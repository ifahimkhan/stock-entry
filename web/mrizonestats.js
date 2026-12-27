// Near PV / SPV Zone win rate: the groups of the summary table (trades of stock_entry/mri_zone_backtest.py).

import { tradeStats } from "./tradestats.js";

export const ALL_LISTED = "All listed stocks";
export const BEFORE_PB = "Before the P/B filter";
const CAPS = ["Large", "Mid", "Small"];
const PERCENT = 100;

/** The trades of one list ("Any" = the All tab, "SPV", "PV"), each with its stock's cap. `inWeekly`: only
 *  those whose daily zone lay inside an active weekly zone on the day of the signal (the Daily in Weekly tab). */
export const tradesOf = (results, kind, capOf, inWeekly = false) => results.trades
  .filter((trade) => trade.kind === kind && (!inWeekly || trade.in_weekly === true))
  .map((trade) => ({ ...trade, cap: capOf(trade.ticker) }));

/** Summary rows. `trades`: the ones the list would have shown; `unfiltered`: every trade of the list. */
export function summaryRows(trades, unfiltered) {
  const where = (name, test) => tradeStats(name, trades.filter(test));
  return [
    tradeStats(ALL_LISTED, trades),
    where("Close inside the zone", (trade) => trade.position === "Inside"),
    where("Close above the zone", (trade) => trade.position === "Above"),
    where("Zone above the 200 EMA", (trade) => trade.zone_above_ema === true),
    where("Zone not above the 200 EMA", (trade) => trade.zone_above_ema === false),
    ...CAPS.map((cap) => where(`${cap} cap`, (trade) => trade.cap === cap)),
    tradeStats(BEFORE_PB, unfiltered),
  ];
}

const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;

/**
 * Win rate at which the wins pay for the losses, in %: average loss / (average win + average loss), from the
 * returns of the trades themselves, because the stop sits under the zone and so every loss has its own size.
 * @param {{outcome: string, return_pct: number}[]} trades
 * @returns {number|null} null without a win or without a loss, or when the wins lost money
 */
export function breakEven(trades) {
  const returnsOf = (outcome) => trades.filter((trade) => trade.outcome === outcome && Number.isFinite(trade.return_pct))
    .map((trade) => trade.return_pct);
  const wins = returnsOf("win");
  const losses = returnsOf("loss");
  if (!wins.length || !losses.length) return null;
  const gain = mean(wins);
  const loss = -mean(losses);
  if (gain <= 0 || loss <= 0) return null;
  return Math.round((loss / (gain + loss)) * PERCENT * 10) / 10;
}

const firstDay = (trades) => trades.reduce((first, trade) => (!first || trade.signal_at < first ? trade.signal_at : first), null);
const lastDay = (trades) => trades.reduce((last, trade) => (!last || trade.signal_at > last ? trade.signal_at : last), null);

/**
 * The three tabs side by side, for every saved trade: Daily, Weekly and Daily in Weekly, each for all zones,
 * SPV and PV. Per row the trades the list would have shown (today's P/B filter) and every trade (all_*).
 * @param {{trades: object[]}|null} daily   results of the daily zones; null while not loaded
 * @param {{trades: object[]}|null} weekly  results of the weekly zones; null while not loaded
 * @param {(ticker: string) => boolean} shownOf  false for a stock the list hides
 */
export function comparisonRows(daily, weekly, shownOf) {
  const lists = [
    { name: "Daily", results: daily, inWeekly: false },
    { name: "Weekly", results: weekly, inWeekly: false },
    { name: "Daily in Weekly", results: daily, inWeekly: true },
  ];
  const kinds = [["Any", "All zones"], ["SPV", "SPV zone"], ["PV", "PV zone"]];
  return lists.filter((list) => list.results).flatMap((list) => kinds.map(([kind, zone]) => {
    const every = tradesOf(list.results, kind, () => "", list.inWeekly);
    const listed = every.filter((trade) => shownOf(trade.ticker));
    const all = tradeStats("", every);
    return {
      ...tradeStats(list.name, listed), zone, break_even: breakEven(listed), from: firstDay(every), to: lastDay(every),
      all_trades: all.trades, all_win_rate: all.win_rate, all_avg_return: all.avg_return,
    };
  }));
}
