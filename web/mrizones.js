// Near PV / SPV Zone (stock_entry/mri_zones.py): stocks whose price is inside, or just above, an active
// bullish SPV or PV zone. The numbers in the texts are that module's constants, in words.

import { formatDate, formatPrice } from "./format.js";

const NEAR_PCT = 3;
const MOVE_KINDS = { Approaching: "wait", Inside: "entry", Leaving: "breakout" };
const RULES = [
  "SPV zone: the range (low to high) of a bullish SPV candle, an order block candle that starts a fair value gap after a structure break up. PV zone: the range of the first fair-value-gap candle after it.",
  "Active zone: no later day has traded below the zone's low. A zone that was traded through is dropped.",
  `Near: the latest close is inside the zone, or above its high by ${NEAR_PCT}% of the price or less. Of all active zones of a kind, the one nearest to the price is used.`,
  "Move: Approaching = the price is closer to the zone than 5 sessions ago; Leaving = it has moved away; Inside = it is in the zone.",
];
const BASE_HINT = `Active = no later day traded below the zone's low. Near = the close is inside the zone or ${NEAR_PCT}% or less above its high. `
  + "Bullish zones only (demand under the price). The rule has not been backtested: a list to research, not a buy signal. Not investment advice. Sorted by distance, nearest first.";

const text = (row, prefix, kind) => {
  const where = row[`${prefix}position`] === "Inside" ? "inside" : `${row[`${prefix}distance_pct`].toFixed(2)}% above`;
  return `${where} the ${kind} zone ${formatPrice(row[`${prefix}low`])} to ${formatPrice(row[`${prefix}high`])} of ${formatDate(row[`${prefix}date`])} · ${row[`${prefix}move`]}`;
};

/** Columns of one list; `prefix`: "zone_" (the nearer zone), "spv_near_" or "pv_near_". */
const columns = ({ TICKER, CLOSE, RSI, CAP }, prefix, withKind) => [TICKER,
  ...(withKind ? [{ key: "zone_kind", label: "Zone", type: "text", title: "SPV or PV: the nearer of the two active zones" }] : []),
  { key: `${prefix}date`, label: "Zone candle", type: "dateyear", title: "Day of the SPV / PV candle" },
  { key: `${prefix}low`, label: "Zone low", type: "price", title: "The zone stays active while price does not trade below this" },
  { key: `${prefix}high`, label: "Zone high", type: "price" },
  CLOSE,
  { key: `${prefix}position`, label: "Price is", type: "text", title: "Latest close against the zone: Inside it, or Above its high" },
  { key: `${prefix}distance_pct`, label: "Distance %", type: "num2", title: "Latest close above the zone's high, as % of the price (0 inside the zone)" },
  { key: `${prefix}move`, label: "Move", type: "badge", kinds: MOVE_KINDS, title: "Against the close 5 sessions ago: Approaching the zone, Leaving it, or Inside it" },
  { key: `${prefix}sessions`, label: "Zone age", type: "int", title: "Sessions since the zone was confirmed" },
  RSI, CAP];

/**
 * @param {{TICKER: object, CLOSE: object, RSI: object, CAP: object}} shared  columns every list of the page uses
 * @returns {object[]} the "All" list and its "SPV zone" / "PV zone" tabs
 */
export function mriZoneViews(shared) {
  const base = { mark: null, needsKey: "zone_near", chip: "Near PV / SPV Zone", tabGroup: "mrizone", rules: RULES };
  const kindView = (kind, id, prefix) => ({
    ...base, id, label: `Near ${kind} Zone`, tabLabel: `${kind} zone`, tabOf: "mrizone",
    note: (row) => `Price ${text(row, prefix, kind)}`,
    hint: `Stocks whose latest close is near an active bullish ${kind} zone of the MRI marks (daily bars). ${BASE_HINT}`,
    filter: (row) => row[prefix.slice(0, -1)] === true,
    columns: columns(shared, prefix, false), sort: { key: `${prefix}distance_pct`, dir: "asc" },
  });
  return [
    { ...base, id: "mrizone", label: "Near PV / SPV Zone", tabLabel: "All",
      note: (row) => `Price ${text(row, "zone_", row.zone_kind)}${row.zone_both ? " · near both zones" : ""}`,
      hint: `Stocks whose latest close is near an active bullish SPV or PV zone of the MRI marks (daily bars); a stock near both is listed with the nearer one. ${BASE_HINT}`,
      filter: (row) => row.zone_near === true,
      columns: columns(shared, "zone_", true), sort: { key: "zone_distance_pct", dir: "asc" } },
    kindView("SPV", "mrizonespv", "spv_near_"),
    kindView("PV", "mrizonepv", "pv_near_"),
  ];
}
