// Near PV / SPV Zone win rate: the groups of the summary table (trades of stock_entry/mri_zone_backtest.py).

import { tradeStats } from "./tradestats.js";

export const ALL_LISTED = "All listed stocks";
export const BEFORE_PB = "Before the P/B filter";
const CAPS = ["Large", "Mid", "Small"];
const PERCENT = 100;

/** The trades of one list ("Any" = the All tab, "SPV", "PV"), each with its stock's cap. */
export const tradesOf = (results, kind, capOf) => results.trades
  .filter((trade) => trade.kind === kind)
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
