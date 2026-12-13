// Descending Channel P.E (stock_entry/desc_channel.py): stocks inside a falling channel drawn through two
// swing highs, with the P.E entries at its lower line, and how much of the stock trades in a day
// (stock_entry/liquidity.py). The numbers in the texts are those modules' constants, in words.

import { formatDate, formatPrice, isNumber } from "./format.js";

const HIGH_LIQUIDITY_CR = 50;    // same number as HIGH_LIQUIDITY_CR in stock_entry/liquidity.py
const LIQUIDITY_DAYS = 20;
const RECENT_ENTRY_BARS = 5;     // same number as RECENT_ENTRY_BARS in stock_entry/desc_channel.py
const STATUS_KINDS = { "In entry zone": "entry", "In channel": "wait", Breakdown: "breakout" };
const RULES = [
  "Swing high: a daily High above the 10 days before it and not below the 5 days after it (known 5 days later).",
  "Channel: two swing highs in a row, A then B, with B lower than A and 300 sessions apart or less. The upper line joins A and B; the lower line is parallel to it, through the Low between A and B that lies furthest below the upper line.",
  "No channel when a close between A and B is more than 2% above the upper line, while an earlier channel of the stock is still alive, or when swing high A is not after the day that channel ended.",
  "Entry zone: the lowest 10% of the channel, from the lower line up.",
  "P.E1, P.E2, …: each day after B whose Low reaches the entry zone. Between two of them the price must come back to the middle line: a close above it, or a later day's High at or above it.",
  "The channel ends on a close more than 2% below the lower line (Breakdown, listed on that day only) or more than 2% above the upper line.",
  `Traded / day: average of close × volume over the latest ${LIQUIDITY_DAYS} sessions, in ₹ crore. High liquidity: ₹${HIGH_LIQUIDITY_CR} crore or more.`,
  "A port of the TradingView indicator \"Descending Parallel Channel (P.E)\" on daily bars, zone measured from the Low. The rule has not been backtested: a list to research, not a buy signal.",
];
const HINT = "Stocks inside a falling channel through two swing highs (daily bars). P.E = a day whose Low reached the lowest 10% of the channel. "
  + `Traded / day = average daily traded value of the latest ${LIQUIDITY_DAYS} sessions. Not backtested; not investment advice.`;
const liquid = (row) => row.liq_high === true;
const recentEntry = (row) => row.dch_status === "In entry zone"
  || (isNumber(row.dch_entry_age) && row.dch_entry_age <= RECENT_ENTRY_BARS && row.dch_status !== "Breakdown");

const note = (row) => {
  const entry = row.dch_entry ? `${row.dch_entry} on ${formatDate(row.dch_entry_date)}` : "no P.E yet";
  const traded = isNumber(row.liq_value_cr) ? ` · ₹${row.liq_value_cr.toFixed(0)} cr / day` : "";
  return `${row.dch_status} · ${entry} · zone up to ${formatPrice(row.dch_zone_top)}${traded}`;
};

const columns = ({ TICKER, CLOSE, RSI, CAP, PB }) => [TICKER,
  { key: "dch_status", label: "Where", type: "badge", kinds: STATUS_KINDS,
    title: "In entry zone: the latest Low is in the lowest 10% of the channel or under it. In channel: above it. Breakdown: closed more than 2% below the lower line today" },
  { key: "dch_entry", label: "Last P.E", type: "text", title: "The latest P.E of this channel: P.E1 is the first day after swing high B whose Low reached the entry zone" },
  { key: "dch_entry_date", label: "P.E on", type: "dateyear", title: "Day of that P.E" },
  { key: "liq_value_cr", label: "Traded / day (₹ cr)", type: "num2", title: `Average of close × volume over the latest ${LIQUIDITY_DAYS} sessions, in ₹ crore` },
  CLOSE,
  { key: "dch_zone_top", label: "Zone top", type: "price", title: "Top of the entry zone today: a Low at or under it is a P.E" },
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
 * @returns {object[]} the high-liquidity list and its "P.E now" / "Any liquidity" tabs
 */
export const DESC_CHANNEL_VIEW_IDS = ["dch", "dchentry", "dchall"];   // the lists of this section
const hasChartChannel = (summary) => summary.dch === true && [summary.dch_upper, summary.dch_lower, summary.dch_a_price].every(isNumber)
  && summary.dch_upper > summary.dch_lower && typeof summary.dch_a_date === "string";
/** The stock's Descending Channel P.E as the fields the chart draws a channel from (see withChannel in detail.js),
 *  or null without one. The upper line runs from swing high A to its value on the latest day; the lower line is
 *  parallel; `channel_zone_share` is the share of the width the entry zone takes above the lower line. */
export function descChartChannel(summary) {
  if (!hasChartChannel(summary)) return null;
  const width = summary.dch_upper - summary.dch_lower;
  return {
    channel: true, channel_since: summary.dch_a_date, channel_start_lower: summary.dch_a_price - width,
    channel_lower: summary.dch_lower, channel_upper: summary.dch_upper,
    channel_zone_share: isNumber(summary.dch_zone_top) ? (summary.dch_zone_top - summary.dch_lower) / width : null,
    legend: "Descending channel P.E: upper, middle, lower line from swing high A; green dotted: top of the entry zone; P.E1, P.E2, … = its entries",
  };
}
/** {day: "P.E1", ...} of the channel's entries; the latest one only for a scan saved before all were kept. */
export function descChannelEntries(summary) {
  const marks = Array.isArray(summary.dch_entry_marks) ? summary.dch_entry_marks
    : [[summary.dch_entry_date, summary.dch_entry]];
  return new Map(marks.filter((mark) => Array.isArray(mark) && typeof mark[0] === "string" && typeof mark[1] === "string")
    .map(([day, text]) => [day.slice(0, 10), text]));
}

export function descChannelViews(shared) {
  const base = { mark: null, needsKey: "dch", chip: "Descending Channel P.E (1D)", tabGroup: "dch", rules: RULES, note,
    columns: columns(shared) };
  return [
    { ...base, id: "dch", label: "Descending Channel P.E: high liquidity", tabLabel: "High liquidity",
      hint: `Only stocks that trade ₹${HIGH_LIQUIDITY_CR} crore or more a day, with a P.E in their channel (channels still waiting for P.E1 are in the Any liquidity tab). ${HINT} Sorted by the day of the P.E, newest first.`,
      filter: (row) => row.dch === true && liquid(row) && Boolean(row.dch_entry_date), sort: { key: "dch_entry_date", dir: "desc" } },
    { ...base, id: "dchentry", label: "Descending Channel P.E: at an entry", tabLabel: "P.E now", tabOf: "dch",
      hint: `High-liquidity stocks whose latest Low is in the entry zone (also without a new P.E that day), or whose latest P.E is ${RECENT_ENTRY_BARS} sessions old or less. ${HINT} Sorted by the day of the P.E, newest first.`,
      filter: (row) => row.dch === true && liquid(row) && recentEntry(row), sort: { key: "dch_entry_date", dir: "desc" } },
    { ...base, id: "dchall", label: "Descending Channel P.E: any liquidity", tabLabel: "Any liquidity", tabOf: "dch",
      hint: `Every stock with a live channel, whatever it trades. ${HINT} Sorted by the day of the P.E, newest first; stocks without a P.E come last.`,
      filter: (row) => row.dch === true, sort: { key: "dch_entry_date", dir: "desc" } },
  ];
}
