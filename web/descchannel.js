// High Liquidity (stock_entry/desc_channel.py; a descending channel with L.E entries): stocks inside a falling channel drawn through two
// swing highs, with the L.E entries at its lower line, and how much of the stock trades in a day
// (stock_entry/liquidity.py). The numbers in the texts are those modules' constants, in words.

import { SMALL_CAP_MIN_PB, smallCapPbOk } from "./channelviews.js";
import { formatDate, formatPrice, isNumber } from "./format.js";

const HIGH_LIQUIDITY_CR = 50;    // same number as HIGH_LIQUIDITY_CR in stock_entry/liquidity.py
const LIQUIDITY_DAYS = 20;
const RECENT_ENTRY_BARS = 5;     // same number as RECENT_ENTRY_BARS in stock_entry/desc_channel.py
export const ZONE_NEAR_PCT = 3.5; // "With PV / SPV zone" tab: the close is this % or less above the entry zone, and above the PV / SPV zone
const ZONE_KINDS = [["SPV", "spv_near_"], ["PV", "pv_near_"]];   // the active daily zone of each kind nearest to the price (stock_entry/mri_zones.py)
const STATUS_KINDS = { "In entry zone": "entry", "In channel": "wait", Breakdown: "breakout" };
const RULES = [
  "Swing high: a daily High above the 10 days before it and not below the 5 days after it (known 5 days later).",
  "Channel: two swing highs in a row, A then B, with B lower than A and 300 sessions apart or less. The upper line joins A and B; the lower line is parallel to it, through the Low between A and B that lies furthest below the upper line.",
  "No channel when a close between A and B is more than 2% above the upper line, while an earlier channel of the stock is still alive, or when swing high A is not after the day that channel ended.",
  "Entry zone: the lowest 10% of the channel, from the lower line up.",
  "L.E1, L.E2, …: each day after B whose Low reaches the entry zone. Between two of them the price must come back to the middle line: a close above it, or a later day's High at or above it.",
  "The channel ends on a close more than 2% below the lower line (Breakdown, listed on that day only) or more than 2% above the upper line.",
  `Traded / day: average of close × volume over the latest ${LIQUIDITY_DAYS} sessions, in ₹ crore. High liquidity: ₹${HIGH_LIQUIDITY_CR} crore or more.`,
  "A port of the TradingView indicator \"Descending Parallel Channel (P.E)\" on daily bars, zone measured from the Low. The rule has not been backtested: a list to research, not a buy signal.",
];
const HINT = "Stocks inside a falling channel through two swing highs (daily bars). L.E = a day whose Low reached the lowest 10% of the channel. "
  + `Traded / day = average daily traded value of the latest ${LIQUIDITY_DAYS} sessions. Not backtested; not investment advice.`;
const liquid = (row) => row.liq_high === true;
const recentEntry = (row) => row.dch_status === "In entry zone"
  || (isNumber(row.dch_entry_age) && row.dch_entry_age <= RECENT_ENTRY_BARS && row.dch_status !== "Breakdown");

/**
 * The active daily PV / SPV zone the latest candle meets together with the channel's entry zone: the close is
 * in the entry zone or ZONE_NEAR_PCT or less above its top (or the day's Low reached it: "In entry zone"), and
 * the close is inside the PV / SPV zone or ZONE_NEAR_PCT or less above its high. Of two zones, the nearer one.
 * `gap`: how far the two ranges lie apart, as % of the close (0 when they overlap).
 * @returns {{ kind: string, low: number, high: number, gap: number, distance: number }|null}
 */
export function zoneAtEntry(row) {
  if (![row.dch_lower, row.dch_zone_top, row.close].every(isNumber) || row.close <= 0) return null;
  const atEntry = row.dch_status === "In entry zone" || (isNumber(row.dch_zone_distance_pct) && row.dch_zone_distance_pct <= ZONE_NEAR_PCT);
  if (!atEntry) return null;
  const met = ZONE_KINDS.map(([kind, prefix]) => ({ kind, low: row[`${prefix}low`], high: row[`${prefix}high`], distance: row[`${prefix}distance_pct`] }))
    .filter((zone) => isNumber(zone.low) && isNumber(zone.high) && isNumber(zone.distance) && zone.distance <= ZONE_NEAR_PCT)
    .map((zone) => ({ ...zone, gap: Math.round((Math.max(0, zone.low - row.dch_zone_top, row.dch_lower - zone.high) / row.close) * 10000) / 100 }))
    .sort((x, y) => x.distance - y.distance || x.gap - y.gap);
  return met[0] || null;
}
const ZONE_COLUMNS = [
  { key: "dchz_kind", label: "Zone", type: "text", title: "Kind of the PV / SPV zone that meets the entry zone" },
  { key: "dchz_gap_pct", label: "Gap %", type: "num2", title: "Gap between the entry zone and the PV / SPV zone, as % of the price: 0 when they overlap" },
  { key: "dchz_high", label: "Zone high", type: "price", title: "High of the PV / SPV zone" },
  { key: "dchz_low", label: "Zone low", type: "price", title: "Low of the PV / SPV zone: it stays active while price does not trade below this" },
  { key: "dchz_distance_pct", label: "To PV/SPV %", type: "num2", title: `Latest close above the high of the PV / SPV zone, as % of the price (0 inside the zone): ${ZONE_NEAR_PCT} at most here` },
];
const ZONE_RULE = `With PV / SPV zone tab: the latest candle meets both levels. The close is in the channel's entry zone or ${ZONE_NEAR_PCT}% or less above its top (a day whose Low reached the zone counts too: "In entry zone"), and the close is inside an active bullish daily PV or SPV zone of the MRI marks or ${ZONE_NEAR_PCT}% or less above its high. Not on the day of a Breakdown. For each kind the active zone nearest to the price is looked at.`;

const note = (row) => {
  const entry = row.dch_entry ? `${row.dch_entry} on ${formatDate(row.dch_entry_date)}` : "no L.E yet";
  const traded = isNumber(row.liq_value_cr) ? ` · ₹${row.liq_value_cr.toFixed(0)} cr / day` : "";
  return `${row.dch_status} · ${entry} · zone up to ${formatPrice(row.dch_zone_top)}${traded}`;
};

const columns = ({ TICKER, CLOSE, RSI, CAP, PB }) => [TICKER,
  { key: "dch_status", label: "Where", type: "badge", kinds: STATUS_KINDS,
    title: "In entry zone: the latest Low is in the lowest 10% of the channel or under it. In channel: above it. Breakdown: closed more than 2% below the lower line today" },
  { key: "dch_entry", label: "Last L.E", type: "text", title: "The latest L.E of this channel: L.E1 is the first day after swing high B whose Low reached the entry zone" },
  { key: "dch_entry_date", label: "L.E on", type: "dateyear", title: "Day of that L.E" },
  { key: "liq_value_cr", label: "Traded / day (₹ cr)", type: "num2", title: `Average of close × volume over the latest ${LIQUIDITY_DAYS} sessions, in ₹ crore` },
  CLOSE,
  { key: "dch_zone_top", label: "Zone top", type: "price", title: "Top of the entry zone today: a Low at or under it is a L.E" },
  { key: "dch_zone_distance_pct", label: "To zone %", type: "num2", title: "Latest close above the top of the entry zone, as % of the price (0 in the zone or under it)" },
  { key: "dch_position_pct", label: "Position %", type: "num2", title: "Where the close sits in the channel: 0 = lower line, 100 = upper line" },
  { key: "dch_width_pct", label: "Width %", type: "num2", title: "Channel width, as % of its middle line" },
  { key: "dch_age", label: "Age", type: "int", title: "Sessions since swing high B" },
  RSI, CAP, PB,
  { key: "dch_upper", label: "Upper", type: "price", title: "Upper line today" },
  { key: "dch_lower", label: "Lower", type: "price", title: "Lower line today" },
  { key: "dch_a_date", label: "Swing A", type: "dateyear" },
  { key: "dch_b_date", label: "Swing B", type: "dateyear" }];

/**
 * @param {{TICKER: object, CLOSE: object, RSI: object, CAP: object, PB: object}} shared  columns every list of the page uses
 * @returns {object[]} "Entry now" (the list of the chip), "With PV / SPV zone", and the two lists without a tab ("High liquidity", "Any liquidity")
 */
export const DESC_CHANNEL_VIEW_IDS = ["dch", "dchentry", "dchall", "dchzone"];   // the lists of this section
const hasChartChannel = (summary) => summary.dch === true && [summary.dch_upper, summary.dch_lower, summary.dch_a_price].every(isNumber)
  && summary.dch_upper > summary.dch_lower && typeof summary.dch_a_date === "string";
/** The stock's High Liquidity channel as the fields the chart draws a channel from (see withChannel in detail.js),
 *  or null without one. The upper line runs from swing high A to its value on the latest day; the lower line is
 *  parallel; `channel_zone_share` is the share of the width the entry zone takes above the lower line. */
export function descChartChannel(summary) {
  if (!hasChartChannel(summary)) return null;
  const width = summary.dch_upper - summary.dch_lower;
  return {
    channel: true, channel_since: summary.dch_a_date, channel_start_lower: summary.dch_a_price - width,
    channel_lower: summary.dch_lower, channel_upper: summary.dch_upper,
    channel_zone_share: isNumber(summary.dch_zone_top) ? (summary.dch_zone_top - summary.dch_lower) / width : null,
    legend: "High Liquidity channel: upper, middle, lower line from swing high A; green dotted: top of the entry zone; L.E1, L.E2, … = its entries",
  };
}
/** {day: "L.E1", ...} of the channel's entries; the latest one only for a scan saved before all were kept. */
export function descChannelEntries(summary) {
  const marks = Array.isArray(summary.dch_entry_marks) ? summary.dch_entry_marks
    : [[summary.dch_entry_date, summary.dch_entry]];
  return new Map(marks.filter((mark) => Array.isArray(mark) && typeof mark[0] === "string" && typeof mark[1] === "string")
    .map(([day, text]) => [day.slice(0, 10), text]));
}

// Every tab of the section: a live channel; a small cap only with a P/B of SMALL_CAP_MIN_PB or more (as in Parallel Channel).
const inSection = (row) => row.dch === true && smallCapPbOk(row);
const SMALL_CAP_RULE = ` Small caps are listed only with a P/B of ${SMALL_CAP_MIN_PB} or more.`;
export function descChannelViews(shared) {
  // channelWinRate: the section has a Win rate tab (web/descchannelwinrate.js)
  const base = { mark: null, needsKey: "dch", chip: "High Liquidity (1D)", tabGroup: "dch", rules: RULES, note,
    columns: columns(shared), channelWinRate: true };
  // The tabs in sight: Entry now (the list the chip opens), With PV / SPV zone and Win rate. `hidden`: a list
  // that is kept (its fields and rules are still used) but has no tab.
  const entryNow = { ...base, id: "dchentry", label: "High Liquidity (1D): entry now", tabLabel: "Entry now",
    hint: `Stocks whose latest Low is in the entry zone (also without a new L.E that day), or whose latest L.E is ${RECENT_ENTRY_BARS} sessions old or less, whatever they trade in a day (see the Traded / day column). ${HINT} Sorted by the day of the L.E, newest first.${SMALL_CAP_RULE}`,
    filter: (row) => inSection(row) && recentEntry(row), sort: { key: "dch_entry_date", dir: "desc" } };
  return [
    entryNow,
    { ...base, id: "dch", label: "High Liquidity (1D)", tabLabel: "High liquidity", tabOf: "dchentry", hidden: true,
      hint: `Only stocks that trade ₹${HIGH_LIQUIDITY_CR} crore or more a day, with a L.E in their channel (channels still waiting for L.E1 are in the Any liquidity tab). ${HINT} Sorted by the day of the L.E, newest first.${SMALL_CAP_RULE}`,
      filter: (row) => inSection(row) && liquid(row) && Boolean(row.dch_entry_date), sort: { key: "dch_entry_date", dir: "desc" } },
    { ...base, id: "dchall", label: "High Liquidity (1D): any liquidity", tabLabel: "Any liquidity", tabOf: "dchentry", hidden: true,
      hint: `Every stock with a live channel, whatever it trades. ${HINT} Sorted by the day of the L.E, newest first; stocks without a L.E come last.${SMALL_CAP_RULE}`,
      filter: inSection, sort: { key: "dch_entry_date", dir: "desc" } },
    { ...base, id: "dchzone", label: "High Liquidity (1D): with PV / SPV zone", tabLabel: "With PV / SPV zone", tabOf: "dchentry", rules: [...RULES, ZONE_RULE],
      hint: `Stocks whose latest candle meets both levels: the close is ${ZONE_NEAR_PCT}% or less above the channel's entry zone (or the Low reached it) and ${ZONE_NEAR_PCT}% or less above an active daily PV or SPV zone (or inside it). Whatever they trade in a day (see the Traded / day column). An empty list means no stock is at both levels today. ${HINT} Sorted by how far the close is above the entry zone, nearest first.${SMALL_CAP_RULE}`,
      filter: (row) => inSection(row) && row.dch_status !== "Breakdown" && zoneAtEntry(row) !== null,
      rowsOf: (scanRows) => scanRows.flatMap((row) => {
        const zone = inSection(row) && row.dch_status !== "Breakdown" ? zoneAtEntry(row) : null;
        return zone ? [{ ...row, dchz_kind: zone.kind, dchz_gap_pct: zone.gap, dchz_high: zone.high, dchz_low: zone.low, dchz_distance_pct: zone.distance }] : [];
      }),
      columns: [...base.columns.slice(0, 8), ...ZONE_COLUMNS, ...base.columns.slice(8)], sort: { key: "dch_zone_distance_pct", dir: "asc" } },
  ];
}
