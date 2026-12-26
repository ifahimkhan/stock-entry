// EMA Ribbon Crossover (stock_entry/ema_ribbon.py): stocks whose 10, 20 and 50 day EMAs have just fallen
// into rising order. The numbers in the texts are that module's constants (a test compares them).

import { formatDate, formatPercent, formatPrice, isNumber } from "./format.js";

const MIN_PB = 2;          // MIN_PB of stock_entry/ema_ribbon.py: the rows carry the result as er_pb_ok
const NEAR_PCT = 2;        // NEAR_PCT of stock_entry/ema_ribbon.py: the rows carry the result as er_near
const NEW_SESSIONS = 5;    // NEW_SESSIONS of stock_entry/ema_ribbon.py (er_new, er4_new: not listed any more)
void NEW_SESSIONS;

export const EMA_RIBBON_RULES = [
  "EMAs of the daily close: 10 (white), 20 (green), 50 (yellow) and 200 (red).",
  "Signal: the first day all four are in order, 10 above 20 above 50 above 200. A stock needs more than 200 daily bars.",
  `Buy: the first later session that opens on or above the 10 EMA and at most ${NEAR_PCT}% above it, while the market is up (the average of all stored stocks above its own 50 EMA at the close before). Further away, or market down: wait. The four EMAs must stay in order on every close from the signal day to the buy: once the order is broken the stock is dropped, and only a new signal day brings it back.`,
  `Entry lists the stocks that are ready on the latest close: four lines in order after a signal, not bought yet, close on or above the 10 EMA and at most ${NEAR_PCT}% above it, market up. They are bought at the next open only if that open is in the same zone.`,
  "Sell: the open of the session after the first close where the 10 EMA is under the 20 EMA.",
  `Listed: non-financial stocks with a P/B above ${MIN_PB} (exactly ${MIN_PB}, below it, negative or unknown is left out) whose latest bar is on the scan's day.`,
  "The stored prices cover about 500 days, which is few for a 200 EMA: early in a stock's history it is only rough. No index is stored, so the market is the average of the stored stocks.",
];

const HINT_END = "The Win rate tab shows how this rule did in the past, and whether it beat the average stock. A list to research, not a buy signal. Not investment advice.";
const note = (row) => `4 lines in order since ${formatDate(row.er4_signal_date)} · close ${formatPercent(row.er_gap10_pct)} from the 10 EMA`
  + ` · P/B ${isNumber(row.pb_ratio) ? row.pb_ratio.toFixed(2) : "?"} · now ${formatPrice(row.close)}`;

/** What the Entry tab says above the list: the market, and how many stocks wait for what. */
export function entryStatus(rows, dataDate) {
  const listed = rows.filter((row) => ribbonListed(row, dataDate) && row.er_full === true && row.er4_signal_date);
  if (!rows.length || rows[0].er_buy === undefined) return "";
  const market = rows[0].er_market_up;
  const waiting = listed.filter((row) => !row.er_bought);
  const near = waiting.filter((row) => row.er_near === true).length;
  const parts = [`Market: ${market === true ? "up (above its 50 EMA)" : market === false ? "down (below its 50 EMA): the rule buys nothing until it turns up" : "unknown for this day"}.`,
    `${listed.length} stocks have all four lines in order: ${listed.length - waiting.length} already bought, ${near} with the close in the buy zone, ${waiting.length - near} waiting for the price to come near the 10 EMA.`];
  return parts.join(" ");
}

/** A row this list may show: not stale (its latest bar is the scan's day) and a P/B above the limit. */
export const ribbonListed = (row, dataDate) => row.er_pb_ok === true && row.date === dataDate;
/** Why a stock of the scan cannot be on this list whatever its EMAs; null when it can. */
export function ribbonUnlistedReason(row, dataDate) {
  if (row.er_pb_ok === undefined) return "the scan is older than this list: run the scan again";
  if (row.date !== dataDate) return "its prices stop before the scan's day";
  return row.er_pb_ok === true ? null : `P/B of ${MIN_PB} or below, or no P/B`;
}

/**
 * @param {{TICKER: object, CLOSE: object, CAP: object, PB: object}} shared  columns every list of the page uses
 * @returns {object[]} the Entry list; its tab group adds the Win rate tab
 */
export function emaRibbonViews({ TICKER, CLOSE, CAP, PB }) {
  const columns = [TICKER,
    { key: "er4_signal_date", label: "4 lines since", type: "dateyear", title: "Signal day: the first day all four EMAs were in order, 10 above 20 above 50 above 200" },
    { key: "er4_sessions", label: "Sessions ago", type: "int", title: "Sessions since the signal day; the signal day itself counts as 1" },
    { ...CLOSE, label: "Close" },
    { key: "er_ema10", label: "EMA 10", type: "price" },
    { key: "er_gap10_pct", label: "Close vs EMA 10", type: "pct", title: `Latest close against the 10 EMA: 0% to +${NEAR_PCT}% is the buy zone` },
    { key: "er_ema20", label: "EMA 20", type: "price" },
    { key: "er_ema50", label: "EMA 50", type: "price" },
    { key: "er_ema200", label: "EMA 200", type: "price" },
    PB,
    { key: "liq_value_cr", label: "Avg traded (Cr)", type: "num2", title: "Average daily traded value of the latest 20 sessions, in crore rupees" },
    CAP];
  // ribbonWinRate: the list has a Win rate tab; myStocks: it has the "My stocks" box
  return [{ mark: null, needsKey: "er_buy", chip: "EMA Ribbon Crossover", tabGroup: "emaribbon", rules: EMA_RIBBON_RULES, note, columns,
    ribbonWinRate: true, myStocks: true, sort: { key: "er4_signal_date", dir: "desc" },
    id: "emaribbon", label: "EMA Ribbon Crossover: Entry", tabLabel: "Entry",
    hint: `Non-financial stocks with a P/B above ${MIN_PB} that give a buy signal on the latest close: 10, 20, 50 and 200 EMA in order after a signal day, not bought yet, the close on or above the 10 EMA and at most ${NEAR_PCT}% above it, and the market up. Bought at the next open only if it opens in the same zone. Empty while the market is down. ${HINT_END}`,
    filter: (row, dataDate) => row.er_buy === true && ribbonListed(row, dataDate) }];
}
