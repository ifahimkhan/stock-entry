// Near PV / SPV Zone win rate: the groups of the summary table (trades of stock_entry/mri_zone_backtest.py).

import { tradeStats } from "./tradestats.js";

export const ALL_LISTED = "All listed stocks";
export const BEFORE_PB = "Before the P/B filter";
const CAPS = ["Large", "Mid", "Small"];
const PERCENT = 100;

/** tradeStats, plus the signals without a trade: never bought (no low reached the zone's high in time), or the order still stands. */
const zoneStats = (group, trades) => ({ ...tradeStats(group, trades),
  unfilled: trades.filter((trade) => trade.outcome === "unfilled").length, waiting: trades.filter((trade) => trade.outcome === "waiting").length });
const NESTED = "DW ";   // same text as NESTED in stock_entry/mri_zone_backtest.py

/** The trades of one list ("Any" = the All tab, "SPV", "PV"), each with its stock's cap. `inWeekly`: those
 *  of the Daily in Weekly tab, which are replayed apart from the daily ones and saved as "DW Any", "DW SPV", "DW PV". */
export const tradesOf = (results, kind, capOf, inWeekly = false) => results.trades
  .filter((trade) => trade.kind === `${inWeekly ? NESTED : ""}${kind}`)
  .map((trade) => ({ ...trade, cap: capOf(trade.ticker) }));

const isPrice = (value) => Number.isFinite(value);
/** Summary rows. `trades`: the ones the list would have shown; `unfiltered`: every trade of the list. */
export function summaryRows(trades, unfiltered) {
  const where = (name, test) => zoneStats(name, trades.filter(test));
  return [
    zoneStats(ALL_LISTED, trades),
    where("Only entry 1 bought", (trade) => isPrice(trade.entry_1) && !isPrice(trade.entry_2)),
    where("Entry 1 and 2 bought", (trade) => isPrice(trade.entry_2)),
    where("Close inside the zone", (trade) => trade.position === "Inside"),
    where("Close above the zone", (trade) => trade.position === "Above"),
    where("Zone above the 200 EMA", (trade) => trade.zone_above_ema === true),
    where("Zone not above the 200 EMA", (trade) => trade.zone_above_ema === false),
    ...CAPS.map((cap) => where(`${cap} cap`, (trade) => trade.cap === cap)),
    zoneStats(BEFORE_PB, unfiltered),
  ];
}

/** The warning flags of stock_entry/zone_flags.py: the field of a trade and the name on the page. */
export const FLAGS = [["flag_market", "Market not down"], ["flag_slow", "Slow stock"], ["flag_no_dip", "No pullback"], ["flag_fresh", "Fresh zone"]];
export const WEEKLY_FLAGS = FLAGS.filter(([key]) => key !== "flag_fresh");   // a weekly zone is never that fresh
const MAX_KEPT_FLAGS = 1;

/** Per flag: the win rate of the trades that had it and of the ones left when they are skipped. A trade whose flag is not known is in neither. */
export function flagRows(trades, flags = FLAGS) {
  return flags.map(([key, flag]) => {
    const flagged = zoneStats(flag, trades.filter((trade) => trade[key] === true));
    const kept = zoneStats(flag, trades.filter((trade) => trade[key] === false));
    return { flag, trades: flagged.trades, win_rate: flagged.win_rate, avg_return: flagged.avg_return,
      kept_trades: kept.trades, kept_win_rate: kept.win_rate, kept_avg_return: kept.avg_return };
  });
}

/** The win rate per number of flags, then of the trades with few of them. Empty when no trade has its flags. */
export function flagCountRows(trades, flags = FLAGS) {
  const known = trades.filter((trade) => Number.isFinite(trade.flag_count));
  if (!known.length) return [];
  return [
    ...[0, ...flags.map((_, index) => index + 1)].map((count) => zoneStats(`${count} flag${count === 1 ? "" : "s"}`, known.filter((trade) => trade.flag_count === count))),
    zoneStats(`0 or ${MAX_KEPT_FLAGS} flags (skip the rest)`, known.filter((trade) => trade.flag_count <= MAX_KEPT_FLAGS)),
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
    const all = zoneStats("", every);
    return {
      ...zoneStats(list.name, listed), zone, break_even: breakEven(listed), from: firstDay(every), to: lastDay(every),
      all_trades: all.trades, all_win_rate: all.win_rate, all_avg_return: all.avg_return,
    };
  }));
}
