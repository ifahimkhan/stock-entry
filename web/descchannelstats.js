// High Liquidity (1D) win rate: the groups of the summary table (trades of stock_entry/desc_channel_backtest.py).
// No page code, so tests can load it.

import { ZONE_NEAR_PCT } from "./descchannel.js";
import { isNumber } from "./format.js";
import { breakEven } from "./mrizonestats.js";
import { tradeStats } from "./tradestats.js";

export const ALL_ENTRIES = "Entry now (L.E days)";
export const WITH_ZONE = `With PV / SPV zone (${ZONE_NEAR_PCT}% or less above it)`;
export const BEFORE_PB = "Before the P/B filter";

/** True when the close of the L.E day was inside an active PV / SPV zone or ZONE_NEAR_PCT or less above it. */
export const metZone = (trade) => isNumber(trade.pv_distance_pct) && trade.pv_distance_pct <= ZONE_NEAR_PCT;

/** Summary rows, each with its break-even win rate: the two tabs of the section, and the zone kinds of the second.
 *  `trades`: those of the stocks the section lists; `unfiltered`: all. */
export function channelSummaryRows(trades, unfiltered) {
  const row = (name, part) => ({ ...tradeStats(name, part), break_even: breakEven(part) });
  const zoned = trades.filter(metZone);
  return [
    row(ALL_ENTRIES, trades),
    row(WITH_ZONE, zoned),
    row("With PV / SPV zone: SPV zone", zoned.filter((trade) => trade.pv_kind === "SPV")),
    row("With PV / SPV zone: PV zone", zoned.filter((trade) => trade.pv_kind === "PV")),
    row(`${BEFORE_PB}: Entry now`, unfiltered),
    row(`${BEFORE_PB}: With PV / SPV zone`, unfiltered.filter(metZone)),
  ];
}
