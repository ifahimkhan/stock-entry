/** Shared by every list: common columns, filters, thresholds and the notes built from them. */
import { DASH, isNumber } from "./format.js";

export const RECENT_SESSIONS = 5;
export const MRI_SESSIONS = 10;  // how far back a confirmed SPV / PV still counts as fresh

export const TICKER = { key: "ticker", label: "Stock", type: "ticker" };
export const SECTOR = { key: "sector", label: "Sector", type: "text" };
export const CLOSE = { key: "close", label: "Close", type: "price" };
export const CHANGE = { key: "pct_change", label: "Chg %", type: "pct" };
export const CCI = { key: "cci", label: "CCI", type: "num2" };
export const RSI = { key: "rsi", label: "RSI", type: "num2" };
export const CAP = { key: "cap_category", label: "Cap", type: "text" };
// Low price-to-book stocks of these market-cap groups are left out of every list (Large caps are not filtered).
// A stock without a P/B stays; search still opens a hidden stock. Empty the set to list them all again.
export const ML_TOP = 10;            // ML Prediction: this many best-scored stocks are listed
export const ML_MIN_RSI = 45;        // ML Prediction: only stocks with a daily RSI above this are listed
export const ML_T_RELIABLE = 2;      // |t| of the rank correlation below this: no better than chance
export const MIN_PB = 2;
const MIN_PB_CAPS = new Set(["Small", "Mid"]);
export const pbShown = (row) => !(MIN_PB_CAPS.has(row.cap_category) && isNumber(row.pb_ratio) && row.pb_ratio < MIN_PB);
// Every list has the P/B ratio, so each one can be sorted by it (header click, or the sort picker on phones):
// at the end, unless the list places it itself.
export const PB = { key: "pb_ratio", label: "P/B", type: "num2",
  title: "P/B ratio: latest close \u00f7 book value per share (Yahoo Finance). Negative = liabilities above assets. Click to sort; stocks without a book value go last" };
export const MARKET_CAP = { key: "market_cap_cr", label: "Mkt cap (Cr)", type: "crore" };
export const DEBT = { key: "debt_to_equity", label: "Debt/Eq", type: "num2" };
export const CAP_FILTERS = [
  { id: "all", label: "All caps" }, { id: "Large", label: "Large" },
  { id: "Mid", label: "Mid" }, { id: "Small", label: "Small" },
];
export const fixed = (value) => (isNumber(value) ? value.toFixed(2) : DASH);
export const days = (count) => `${count} day${count === 1 ? "" : "s"}`;
export const NO_FUNDAMENTALS = " Market cap and debt/equity are not loaded for this scan, so those filters were skipped: run the scan again.";
export const NO_SWINGS = " 2-hour prices did not load from TradingView for this scan (check TV_USERNAME / TV_PASSWORD), so this list is empty: run the scan again.";
export const NO_DAILY_SWINGS = " No stock had enough daily prices for swing labels in this scan, so this list is empty.";
export const OLD_SCAN = " This scan was made before this screen was added: run the scan again.";

// Swing lists (TradingView.ipynb on 2-hour bars). A swing label is only known 5 bars after its pivot,
// so each list keeps records up to a fixed number of 2-hour bars old (NSE has about 4 per session).
export const SWING_NOTE = " Labels are confirmed 5 bars (about 1 session) after the pivot, and an HH can still turn into LH if price later closes below the previous LL.";
/** True when a record `bars` 2-hour bars old is at most `maxBars` old. */
export const withinBars = (bars, maxBars) => isNumber(bars) && bars <= maxBars;
export const TIGHT_DAYS = 7;   // Tight Range: same numbers as stock_entry/tight_range.py
export const TIGHT_PCT = 2;
export const FALL_DAYS = 20;   // TBC Strict: the fall is looked for in this many trading days before the range
export const FALL_PCT = 8;
const TIGHT_ENTRY_DAYS = 5;     // Entry: breakouts of the last this many trading days are listed
const WAIT_RSI_MAX = 45;   // Wait tabs: only stocks with RSI below this and CCI below WAIT_CCI_MAX
const WAIT_CCI_MAX = 0;
export const waitMomentum = (row) => isNumber(row.rsi) && row.rsi < WAIT_RSI_MAX && isNumber(row.cci) && row.cci < WAIT_CCI_MAX;
export const WAIT_RULE = ` Wait tab: only stocks with RSI below ${WAIT_RSI_MAX} and CCI below ${WAIT_CCI_MAX} on the latest day.`;
export const TIGHT_TABS = "Wait";      // tab name of the lists of stocks still inside the range
// Entry tab of the two tight-range lists: a breakout up from the range, on volume.
export const ENTRY_RULE = `Entry: the close broke more than ${TIGHT_PCT}% above the base close of a tight range (${TIGHT_DAYS} or more days), `
  + "and that day's volume was above the average volume of the days of the range. "
  + `Breakouts of the last ${TIGHT_ENTRY_DAYS} trading days are listed, newest first.`;
