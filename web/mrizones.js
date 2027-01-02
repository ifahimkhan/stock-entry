// Near PV / SPV Zone (stock_entry/mri_zones.py): stocks whose price is inside, or just above, an active
// bullish SPV or PV zone, on daily or weekly bars. The numbers in the texts are that module's constants, in words.

import { BLANKS } from "./columnfilter.js";
import { formatDate, formatPrice, isNumber } from "./format.js";
import { MIN_OVERLAP, NEAR_PCT, nestedRow } from "./nestedzones.js";

// Within NEAR_PCT of the zone: asked here as well, so a stock further above its zone is never listed.
const nearEnough = (row, prefix) => isNumber(row[`${prefix}distance_pct`]) && row[`${prefix}distance_pct`] <= NEAR_PCT;
const EMA_DAYS = 200;   // same number as EMA_DAYS in stock_entry/mri_zones.py
// The checkbox of these lists (shown beside the tabs): ticked, only the stocks whose listed zone lies above the 200-day EMA stay
// (the zone's low is above the latest value of the average). `prefix`: the zone the list shows.
const aboveEma = (prefix) => ({
  id: "zoneAboveEma", label: `Zone above ${EMA_DAYS} EMA only`,
  title: `Show only the stocks whose zone is above the ${EMA_DAYS}-day exponential average of the close: the zone's low is above the latest value of the average`,
  match: (row) => isNumber(row.zone_ema200) && isNumber(row[`${prefix}low`]) && row[`${prefix}low`] > row.zone_ema200,
});
// Lowest price-to-book a stock of each cap group may have to be listed here; a stock without a P/B stays.
const MIN_PB = { Small: 4, Mid: 2, Large: 2 };
export const pbOk = (row) => !(isNumber(row.pb_ratio) && isNumber(MIN_PB[row.cap_category]) && row.pb_ratio < MIN_PB[row.cap_category]);
// The Daily lists open with Small unticked in the filter of the CAP column; a stock without a known cap stays.
const OPENING_FILTERS = { cap_category: { picked: ["Large", "Mid", BLANKS], from: null, to: null, label: "without Small" } };
const MOVE_KINDS = { Approaching: "wait", Inside: "entry", Leaving: "breakout" };
const FAKE_KINDS = { Fake: "exit" };
const RULES = [
  "SPV zone: the range (low to high) of a bullish SPV candle, an order block candle that starts a fair value gap after a structure break up. PV zone: the range of the first fair-value-gap candle after it.",
  "Active zone: no later day has traded below the zone's low. A zone that was traded through is dropped.",
  `Near: the latest close is inside the zone, or above its high by ${NEAR_PCT}% of the price or less. Of all active zones of a kind, the one nearest to the price is used.`,
  "Move: Approaching = the price is closer to the zone than 5 sessions ago; Leaving = it has moved away; Inside = it is in the zone.",
  "Notice On: the day the stock got near this zone (the first day of the latest unbroken run of near days). The list is sorted by it, newest first.",
  "CAP filter: on the Daily tab Small is unticked when the page opens; tick it in the filter of the CAP column to list the Small caps as well. The Weekly and Daily in Weekly tabs open with every cap.",
  "Not listed: Small caps with a P/B under 4, Mid and Large caps with a P/B under 2.",
  `Zone above ${EMA_DAYS} EMA only (checkbox): keeps the stocks whose listed zone lies above the ${EMA_DAYS}-day exponential average of the close, that is, the zone's low is above the latest value of the average. A stock with fewer than ${EMA_DAYS} days of prices has no such average and is left out while the box is ticked.`,
  "AI Flag: green = no warning, yellow = 1 or 2, red = 3 or more. One warning each for Market not down (the median stock's 5-session return is above -1.8%), Slow stock (average daily range, ATR 14, under 3.1% of the price), No pullback (the stock's own 5-session return is above -2.2%) and Fresh zone (the zone candle is 7 sessions old or less; daily zones only). They are worked out on the latest close, so they can change while a stock stays listed; the win rates use the flags of the day it came into the list. Past trades with more warnings lost more often; a stock with a green flag can still lose.",
  "Fake (daily zones): price is expected to fall through the zone. The Future Line calculation, downwards: the close crosses under the future line and the very next candle closes under the low of that crossover candle. The fall before it (highest high of the 10 sessions before the crossover candle, to the low of the candle just before it) is taken off the close of the crossover candle: that is the target. A zone whose low is above the target is marked Fake once a close comes within 1 ATR (the average daily range, 14 days) of that low; a zone still far from the price is not marked. The mark goes away when price has reached the target, trades over the start of the fall, or closes back above the future line. In the past 81% of the marked zones were traded through within 20 sessions and 19% held; zones as near to the price without the mark broke as often.",
  "News Flag: green = more positive than negative stories in the last 30 days, red = more negative than positive, yellow = level or only neutral, dash = no news found. The stories are sorted by the words they use, so read them (News tab) before relying on the colour. The win rates do not use this flag.",
];
const WEEKLY_RULE = `Weekly tab: the same rules on weekly bars (Monday to Friday), with sessions counted in weeks; the running week counts as far as it has got. The ${EMA_DAYS} EMA of the checkbox is the daily one: the stored prices are too few for a ${EMA_DAYS}-week average.`;
const BASE_HINT = `Active = no later day traded below the zone's low. Near = the close is inside the zone or ${NEAR_PCT}% or less above its high. `
  + "Small caps with a P/B under 4 and Mid / Large caps with a P/B under 2 are left out. "
  + "Bullish zones only (demand under the price). The Win rate tab shows how past stocks of this list did: a list to research, not a buy signal. Not investment advice. Sorted by the day the stock was noticed, newest first.";

const text = (row, prefix, kind) => {
  const where = row[`${prefix}position`] === "Inside" ? "inside" : `${row[`${prefix}distance_pct`].toFixed(2)}% above`;
  return `${where} the ${kind} zone ${formatPrice(row[`${prefix}low`])} to ${formatPrice(row[`${prefix}high`])} of ${formatDate(row[`${prefix}date`])} · ${row[`${prefix}move`]}`;
};

/** Columns of one list; `prefix`: "zone_" (the nearer zone), "spv_near_" or "pv_near_", with "wk_" in front for the weekly zones. */
const columns = ({ TICKER, CLOSE, RSI, CAP, PB }, prefix, withKind, tf) => [
  { ...TICKER, label: "Stocks" },
  { key: `${prefix}noticed`, label: "Notice On", type: "dateyear", title: `The day the stock got near this zone: first day of the latest unbroken run of days within ${NEAR_PCT}% of it` },
  { key: `${prefix}move`, label: "Move", type: "badge", kinds: MOVE_KINDS, title: `Against the close 5 ${tf.unit} ago: Approaching the zone, Leaving it, or Inside it` },
  ...(withKind ? [{ key: `${tf.fields}zone_kind`, label: "Zone", type: "text", title: "SPV or PV: the nearer of the two active zones" }] : []),
  ...(tf.unit === "weeks" ? [] : [{ key: `${prefix}fake`, label: "Fake", type: "badge", kinds: FAKE_KINDS, title: "Fake: the open fall under the future line has its target below this zone, and a close came within 1 ATR of the zone's low, so the zone will probably break. Dash: not so" }]),
  // the warning flags (stock_entry/zone_flags.py); a weekly zone has no "Fresh zone" flag
  { key: `${prefix}flag_count`, label: "AI Flag", type: "warnflag", namesKey: `${prefix}flags`, title: `Warnings as of the latest close, 0 to ${tf.unit === "weeks" ? 3 : 4}: green = none, yellow = 1 or 2, red = 3 or more. Hover a flag for its warnings. The Win rate tab scores the flags of the day a stock came into the list` },
  { key: "news_flag", label: "News Flag", type: "newsflag", countsKey: "news_counts", title: "Stories of the last 30 days: green = more positive than negative, red = more negative than positive, yellow = level or only neutral, dash = no news found. Hover a flag for the counts; the stories are in the News tab" },
  PB, RSI, { ...CAP, label: "CAP" }, CLOSE,
  { key: `${prefix}distance_pct`, label: "Distance", type: "num2", title: "Latest close above the zone's high, as % of the price (0 inside the zone)" },
  { key: `${prefix}flags`, label: "Warning", type: "text", title: "The warnings behind the flag" },
  { key: `${prefix}date`, label: "Zone Candle", type: "dateyear", title: "Day of the SPV / PV candle" },
  { key: `${prefix}sessions`, label: "Zone Age", type: "int", title: `${tf.unit === "weeks" ? "Weeks" : "Sessions"} since the zone was confirmed` },
  { key: `${prefix}low`, label: "Zone Low", type: "price", title: "The zone stays active while price does not trade below this" },
  { key: `${prefix}high`, label: "Zone High", type: "price" },
  { key: "d1_final", label: "Final", type: "text", title: "Latest Final status of the daily bars (Swings 1D): Before Entry, Entry1, Entry2 or LH breakout" },
  { key: "d1_mfinal", label: "MFinal", type: "moon", title: "Moon phase of the latest day: Red from a new moon to the full moon, Blue from the full moon to the next new moon" },
];

/** The "Zone" filter of the section: every active zone, or one kind. The ids are the `kind` of the win rate. */
export const ZONE_KINDS = [{ id: "Any", label: "All zones" }, { id: "PV", label: "PV zone" }, { id: "SPV", label: "SPV zone" }];
const KIND_PREFIX = { Any: "zone_", SPV: "spv_near_", PV: "pv_near_" };
// Daily: the zones of the daily bars. Weekly: the same rules on weekly bars (fields with "wk_" in front,
// stock_entry/mri_zones.py); its sessions and its move are counted in weeks.
const TIMEFRAMES = [
  { id: "daily", label: "Daily", suffix: "", fields: "", bars: "daily bars", unit: "sessions" },
  { id: "weekly", label: "Weekly", suffix: "wk", fields: "wk_", bars: "weekly bars (Monday to Friday; the running week counts as far as it has got)", unit: "weeks" },
  // Daily in Weekly: the daily zones that sit in an active weekly zone, with the price near either (web/nestedzones.js).
  { id: "nested", label: "Daily in Weekly", suffix: "dw", fields: "", bars: "daily bars", unit: "sessions", nested: true },
];
const OVERLAP_TEXT = `${Math.round(MIN_OVERLAP * 100)}%`;
const NESTED_RULE = `Daily in Weekly tab: ${OVERLAP_TEXT} or more of the height of the daily zone lies inside an active weekly SPV or PV zone, and the latest close is near (inside, or ${NEAR_PCT}% or less above) the daily zone or that weekly zone. So a stock can be listed while it is further above its daily zone: Weekly distance then tells how near it is to the weekly one, and Notice On is the day it got near that one. Of the zones of a stock, the active one of each kind nearest to the price is looked at; when both weekly zones count, the narrower one is shown.`;
const NESTED_COLUMNS = [
  { key: "wkin_kind", label: "Weekly zone", type: "text", title: "Kind of the weekly zone the daily zone sits in: SPV or PV" },
  { key: "wkin_date", label: "Weekly candle", type: "dateyear", title: "Last trading day of the week of the weekly SPV / PV candle" },
  { key: "wkin_high", label: "Weekly high", type: "price" },
  { key: "wkin_low", label: "Weekly low", type: "price", title: "The weekly zone stays active while price does not trade below this" },
  { key: "wkin_distance", label: "Weekly distance", type: "num2", title: "Latest close above the weekly zone's high, as % of the price (0 inside the zone)" },
  { key: "wkin_overlap", label: "Overlap %", type: "int", title: `How much of the daily zone's height lies inside the weekly zone: ${OVERLAP_TEXT} or more to be listed` },
];
const NESTED_NOTICED = "The day the stock got near its daily zone; for a stock near its weekly zone only, the week it got near that one (its last trading day)";
const weeklyText = (row) => ` · ${row.wkin_distance > 0 ? `${row.wkin_distance.toFixed(2)}% above` : "inside"} the weekly ${row.wkin_kind} zone ${formatPrice(row.wkin_low)} to ${formatPrice(row.wkin_high)}`;
const KIND_ID = { Any: "", SPV: "spv", PV: "pv" };

/**
 * @param {{TICKER: object, CLOSE: object, RSI: object, CAP: object, PB: object}} shared  columns every list of the page uses
 * @returns {object[]} one list per timeframe and zone kind. The tabs are the timeframes (Daily, Weekly) of
 *   the kind in use (`tabSet`); the kind is picked in the Filters panel (`zoneKind`, `kinds`). The daily
 *   lists come first: All, SPV, PV.
 */
export function mriZoneViews(shared) {
  const view = (tf, kind) => {
    const prefix = `${tf.fields}${KIND_PREFIX[kind]}`;
    const any = kind === "Any";
    const name = any ? "PV / SPV" : kind;
    const weekly = tf.id === "weekly";
    const id = `mrizone${tf.suffix}${KIND_ID[kind]}`;
    const nested = (row) => (pbOk(row) ? nestedRow(row, any ? ["SPV", "PV"] : [kind], prefix) : null);   // the row with its weekly zone, or null
    const listColumns = columns(shared, prefix, any, tf);
    return {
      mark: null, needsKey: tf.nested ? "wk_zone_near" : `${tf.fields}zone_near`, chip: "Near PV / SPV Zone", tabGroup: "mrizone", columnFilters: true, defaultColumnFilters: tf.id === "daily" ? OPENING_FILTERS : {},
      rules: weekly ? [...RULES, WEEKLY_RULE] : tf.nested ? [...RULES, NESTED_RULE] : RULES,
      id, ...(id === "mrizone" ? {} : { tabOf: "mrizone" }), tabSet: kind, zoneKind: kind, zoneTf: tf.id, kinds: ZONE_KINDS,
      label: `Near ${name} Zone${weekly ? " · Weekly" : tf.nested ? " · Daily in Weekly" : ""}`, tabLabel: tf.label,
      toggle: { ...aboveEma(prefix), outside: true },          // outside: the box sits beside the tabs, not in the Filters panel
      // winRate: this list's trades in the Win rate tab (the `kind` of stock_entry/mri_zone_backtest.py)
      ...(tf.nested ? { winRateInWeekly: true } : {}),         // its Win rate tab: the trades of this list (the DW kinds)
      // the Win rate tab names the tab it belongs to: "Win rate (Daily in Weekly · All zones)"
      winRate: kind, winRateLabel: `${tf.label} · ${ZONE_KINDS.find((item) => item.id === kind).label}`,
      ...(weekly ? { winRateWeekly: true } : {}),              // its trades: those of the weekly zones (mri_zone_weekly_backtest.py)
      note: (row) => `Price ${text(row, prefix, any ? row[`${tf.fields}zone_kind`] : kind)}${any && row[`${tf.fields}zone_both`] ? " · near both zones" : ""}${tf.nested ? weeklyText(row) : ""}`,
      hint: `${tf.nested ? `Stocks with an active bullish daily ${any ? "SPV or PV" : kind} zone that lies ${OVERLAP_TEXT} or more inside an active weekly SPV or PV zone, and whose latest close is near either of the two`
        : `Stocks whose latest close is near an active bullish ${any ? "SPV or PV" : kind} zone of the MRI marks (${tf.bars})`}${any ? "; a stock with both daily zones is listed with the nearer one" : ""}. ${BASE_HINT}${weekly ? " Zone Age and the move are counted in weeks." : ""}${tf.nested ? " The last columns show the weekly zone. Its own win rate: the Win rate (Daily in Weekly) tab." : ""}`,
      filter: tf.nested ? (row) => nested(row) !== null
        : (row) => row[any ? `${tf.fields}zone_near` : prefix.slice(0, -1)] === true && nearEnough(row, prefix) && pbOk(row),
      // the daily zone and the weekly one around it, as fields the columns can show
      ...(tf.nested ? { rowsOf: (scanRows) => scanRows.map(nested).filter(Boolean) } : {}),
      columns: tf.nested ? [...listColumns.map((column) => (column.key === `${prefix}noticed` ? { ...column, title: NESTED_NOTICED } : column)), ...NESTED_COLUMNS] : listColumns, sort: { key: `${prefix}noticed`, dir: "desc" },
    };
  };
  return TIMEFRAMES.flatMap((tf) => ["Any", "SPV", "PV"].map((kind) => view(tf, kind)));
}
