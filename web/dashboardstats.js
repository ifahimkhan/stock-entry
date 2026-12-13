/** Numbers behind the dashboard, worked out from the rows of the scan. No page access here: see dashboard.js. */
import { isNumber } from "./format.js";

export const NO_SECTOR = "Not classified";
export const OTHER_SECTORS = "Other sectors";
const TOP_SECTORS = 8;
const TOP_MOVERS = 5;
const RSI_LOW = 30;
const RSI_HIGH = 70;

/** Today's change in percent, in bins of [min, max). The outer bins are open-ended; exactly -5 counts as "-5% or less". */
export const CHANGE_BINS = Object.freeze([
  { label: "-5% or less", min: -Infinity, max: -5, side: "down", maxIncluded: true },
  { label: "-5 to -3%", min: -5, max: -3, side: "down", minExcluded: true },
  { label: "-3 to -2%", min: -3, max: -2, side: "down" },
  { label: "-2 to -1%", min: -2, max: -1, side: "down" },
  { label: "-1 to 0%", min: -1, max: 0, side: "down" },
  { label: "0 to +1%", min: 0, max: 1, side: "up" },
  { label: "+1 to +2%", min: 1, max: 2, side: "up" },
  { label: "+2 to +3%", min: 2, max: 3, side: "up" },
  { label: "+3 to +5%", min: 3, max: 5, side: "up" },
  { label: "+5% or more", min: 5, max: Infinity, side: "up" },
]);

const changes = (rows) => rows.map((row) => row.pct_change).filter(isNumber);
const mean = (values) => (values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null);

function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/**
 * @param {ReadonlyArray<object>} rows rows of the scan
 * @returns {{ total: number, advancing: number, declining: number, flat: number, median: number|null,
 *            aboveEma200: number, emaKnown: number }}
 */
export function summary(rows) {
  const moved = changes(rows);
  const withEma = rows.filter((row) => isNumber(row.close) && isNumber(row.ema200));
  return {
    total: rows.length,
    advancing: moved.filter((value) => value > 0).length,
    declining: moved.filter((value) => value < 0).length,
    flat: moved.filter((value) => value === 0).length,
    median: median(moved),
    aboveEma200: withEma.filter((row) => row.close > row.ema200).length,
    emaKnown: withEma.length,
  };
}

const inBin = (value, bin) => (bin.minExcluded ? value > bin.min : value >= bin.min)
  && (bin.maxIncluded ? value <= bin.max : value < bin.max);

/** @returns {Array<{ label: string, side: "up"|"down", count: number }>} one entry per bin of CHANGE_BINS, in order */
export function changeHistogram(rows) {
  const moved = changes(rows);
  return CHANGE_BINS.map((bin) => ({
    label: bin.label, side: bin.side, count: moved.filter((value) => inBin(value, bin)).length,
  }));
}

/**
 * @param {ReadonlyArray<object>} rows rows of the scan
 * @param {number} top how many named sectors to keep before the rest is folded into one row
 * @returns {Array<{ name: string, count: number, avgChange: number|null }>} largest first; the folded row and
 *          the stocks without a sector come last
 */
export function sectorCounts(rows, top = TOP_SECTORS) {
  const entry = (name, members) => ({ name, count: members.length, avgChange: mean(changes(members)) });
  const named = rows.filter((row) => row.sector);
  const names = [...new Set(named.map((row) => row.sector))];
  const ranked = names.map((name) => entry(name, named.filter((row) => row.sector === name)))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
  const kept = ranked.slice(0, top);
  const keptNames = new Set(kept.map((sector) => sector.name));
  const tail = named.filter((row) => !keptNames.has(row.sector));
  const unnamed = rows.filter((row) => !row.sector);
  return [
    ...kept,
    ...(tail.length ? [entry(OTHER_SECTORS, tail)] : []),
    ...(unnamed.length ? [entry(NO_SECTOR, unnamed)] : []),
  ];
}

const parts = (pairs) => pairs.map(([name, count]) => ({ name, count })).filter((part) => part.count > 0);

/** @returns {Array<{ name: string, count: number }>} internal trend of each stock; parts without a stock are left out */
export function trendSplit(rows) {
  const count = (trend) => rows.filter((row) => row.smc_trend === trend).length;
  const bullish = count("Bullish");
  const bearish = count("Bearish");
  return parts([["Bullish", bullish], ["Bearish", bearish], ["No trend", rows.length - bullish - bearish]]);
}

/** @returns {Array<{ name: string, count: number }>} RSI 14 below 30, 30 to 70, above 70 */
export function rsiSplit(rows) {
  const values = rows.map((row) => row.rsi).filter(isNumber);
  return parts([
    [`Below ${RSI_LOW}`, values.filter((value) => value < RSI_LOW).length],
    [`${RSI_LOW} to ${RSI_HIGH}`, values.filter((value) => value >= RSI_LOW && value <= RSI_HIGH).length],
    [`Above ${RSI_HIGH}`, values.filter((value) => value > RSI_HIGH).length],
  ]);
}

/** @returns {{ gainers: object[], losers: object[] }} the largest rises and the largest falls of the day */
export function movers(rows, count = TOP_MOVERS) {
  const moved = rows.filter((row) => isNumber(row.pct_change));
  return {
    gainers: moved.filter((row) => row.pct_change > 0).sort((a, b) => b.pct_change - a.pct_change).slice(0, count),
    losers: moved.filter((row) => row.pct_change < 0).sort((a, b) => a.pct_change - b.pct_change).slice(0, count),
  };
}
