// Near PV / SPV Zone (stock_entry/mri_zones.py): stocks whose price is inside, or just above, an active
// bullish SPV or PV zone. The numbers in the texts are that module's constants, in words.

import { formatDate, formatPrice, isNumber } from "./format.js";

const NEAR_PCT = 1.8;   // same number as NEAR_PCT in stock_entry/mri_zones.py
// Within NEAR_PCT of the zone: asked here as well, so a stock further above its zone is never listed.
const nearEnough = (row, prefix) => isNumber(row[`${prefix}distance_pct`]) && row[`${prefix}distance_pct`] <= NEAR_PCT;
const EMA_DAYS = 200;   // same number as EMA_DAYS in stock_entry/mri_zones.py
// The checkbox of these lists: ticked, only the stocks whose listed zone lies above the 200-day EMA stay
// (the zone's low is above the latest value of the average). `prefix`: the zone the list shows.
const aboveEma = (prefix) => ({
  id: "zoneAboveEma", label: `Zone above ${EMA_DAYS} EMA only`,
  title: `Show only the stocks whose zone is above the ${EMA_DAYS}-day exponential average of the close: the zone's low is above the latest value of the average`,
  match: (row) => isNumber(row.zone_ema200) && isNumber(row[`${prefix}low`]) && row[`${prefix}low`] > row.zone_ema200,
});
// Lowest price-to-book a stock of each cap group may have to be listed here; a stock without a P/B stays.
const MIN_PB = { Small: 4, Mid: 2, Large: 2 };
export const pbOk = (row) => !(isNumber(row.pb_ratio) && isNumber(MIN_PB[row.cap_category]) && row.pb_ratio < MIN_PB[row.cap_category]);
const MOVE_KINDS = { Approaching: "wait", Inside: "entry", Leaving: "breakout" };
const RULES = [
  "SPV zone: the range (low to high) of a bullish SPV candle, an order block candle that starts a fair value gap after a structure break up. PV zone: the range of the first fair-value-gap candle after it.",
  "Active zone: no later day has traded below the zone's low. A zone that was traded through is dropped.",
  `Near: the latest close is inside the zone, or above its high by ${NEAR_PCT}% of the price or less. Of all active zones of a kind, the one nearest to the price is used.`,
  "Move: Approaching = the price is closer to the zone than 5 sessions ago; Leaving = it has moved away; Inside = it is in the zone.",
  "Noticed on: the day the stock got near this zone (the first day of the latest unbroken run of near days). The list is sorted by it, newest first.",
  "Not listed: Small caps with a P/B under 4, Mid and Large caps with a P/B under 2.",
  `Zone above ${EMA_DAYS} EMA only (checkbox): keeps the stocks whose listed zone lies above the ${EMA_DAYS}-day exponential average of the close, that is, the zone's low is above the latest value of the average. A stock with fewer than ${EMA_DAYS} days of prices has no such average and is left out while the box is ticked.`,
];
const BASE_HINT = `Active = no later day traded below the zone's low. Near = the close is inside the zone or ${NEAR_PCT}% or less above its high. `
  + "Small caps with a P/B under 4 and Mid / Large caps with a P/B under 2 are left out. "
  + "Bullish zones only (demand under the price). The Win rate tab shows how past stocks of this list did: a list to research, not a buy signal. Not investment advice. Sorted by the day the stock was noticed, newest first.";

const text = (row, prefix, kind) => {
  const where = row[`${prefix}position`] === "Inside" ? "inside" : `${row[`${prefix}distance_pct`].toFixed(2)}% above`;
  return `${where} the ${kind} zone ${formatPrice(row[`${prefix}low`])} to ${formatPrice(row[`${prefix}high`])} of ${formatDate(row[`${prefix}date`])} · ${row[`${prefix}move`]}`;
};

/** Columns of one list; `prefix`: "zone_" (the nearer zone), "spv_near_" or "pv_near_". */
const columns = ({ TICKER, CLOSE, RSI, CAP, PB }, prefix, withKind) => [TICKER,
  { key: "d1_final", label: "Final", type: "text", title: "Latest Final status of the daily bars (Swings 1D): Before Entry, Entry1, Entry2 or LH breakout" },
  { key: "d1_mfinal", label: "MFinal", type: "moon", title: "Moon phase of the latest day: Red from a new moon to the full moon, Blue from the full moon to the next new moon" },
  { key: `${prefix}noticed`, label: "Noticed on", type: "dateyear", title: `The day the stock got near this zone: first day of the latest unbroken run of days within ${NEAR_PCT}% of it` },
  ...(withKind ? [{ key: "zone_kind", label: "Zone", type: "text", title: "SPV or PV: the nearer of the two active zones" }] : []),
  { key: `${prefix}date`, label: "Zone candle", type: "dateyear", title: "Day of the SPV / PV candle" },
  CLOSE,
  { key: `${prefix}position`, label: "Price is", type: "text", title: "Latest close against the zone: Inside it, or Above its high" },
  { key: `${prefix}distance_pct`, label: "Distance %", type: "num2", title: "Latest close above the zone's high, as % of the price (0 inside the zone)" },
  { key: `${prefix}move`, label: "Move", type: "badge", kinds: MOVE_KINDS, title: "Against the close 5 sessions ago: Approaching the zone, Leaving it, or Inside it" },
  { key: `${prefix}sessions`, label: "Zone age", type: "int", title: "Sessions since the zone was confirmed" },
  RSI, CAP, PB,
  // The zone's two prices come last, after every other column.
  { key: `${prefix}high`, label: "Zone high", type: "price" },
  { key: `${prefix}low`, label: "Zone low", type: "price", title: "The zone stays active while price does not trade below this" }];

/**
 * @param {{TICKER: object, CLOSE: object, RSI: object, CAP: object, PB: object}} shared  columns every list of the page uses
 * @returns {object[]} the "All" list and its "SPV zone" / "PV zone" tabs
 */
export function mriZoneViews(shared) {
  const base = { mark: null, needsKey: "zone_near", chip: "Near PV / SPV Zone", tabGroup: "mrizone", rules: RULES };
  const kindView = (kind, id, prefix) => ({
    ...base, id, label: `Near ${kind} Zone`, tabLabel: `${kind} zone`, tabOf: "mrizone", toggle: aboveEma(prefix), winRate: kind,
    note: (row) => `Price ${text(row, prefix, kind)}`,
    hint: `Stocks whose latest close is near an active bullish ${kind} zone of the MRI marks (daily bars). ${BASE_HINT}`,
    filter: (row) => row[prefix.slice(0, -1)] === true && nearEnough(row, prefix) && pbOk(row),
    columns: columns(shared, prefix, false), sort: { key: `${prefix}noticed`, dir: "desc" },
  });
  return [
    // winRate: this list's trades in the Win rate tab (the `kind` of stock_entry/mri_zone_backtest.py)
    { ...base, id: "mrizone", label: "Near PV / SPV Zone", tabLabel: "All", toggle: aboveEma("zone_"), winRate: "Any",
      note: (row) => `Price ${text(row, "zone_", row.zone_kind)}${row.zone_both ? " · near both zones" : ""}`,
      hint: `Stocks whose latest close is near an active bullish SPV or PV zone of the MRI marks (daily bars); a stock near both is listed with the nearer one. ${BASE_HINT}`,
      filter: (row) => row.zone_near === true && nearEnough(row, "zone_") && pbOk(row),
      columns: columns(shared, "zone_", true), sort: { key: "zone_noticed", dir: "desc" } },
    kindView("SPV", "mrizonespv", "spv_near_"),
    kindView("PV", "mrizonepv", "pv_near_"),
  ];
}
