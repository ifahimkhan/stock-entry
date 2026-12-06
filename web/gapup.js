// Positive Gap-Up Screener (stock_entry/gap_up.py): the two lists of the section, their columns and the
// strategy rules shown above them. The numbers in the texts are that module's constants, in words.

import { formatDate, formatPercent, formatPrice, isNumber } from "./format.js";

const PULLBACK = "Pullback in Progress";
const BOUNCE = "Actionable Bounce";
const WEAK_MARKET = "Bounce in Weak Market";
const HOLDING = "Holding above 9 EMA";
// Badge colour of each value (the classes of the page's status badges).
const STATUS_KINDS = { [PULLBACK]: "wait", [BOUNCE]: "entry", [WEAK_MARKET]: "breakout" };
const TRAIL_KINDS = { [HOLDING]: "entry", "Exit alert: close below 9 EMA": "exit", "Initial stop hit": "exit" };

export const GAP_UP_RULES = [
  "5%+ gap and close: the stock opened more than 5% above the previous close and closed more than 5% above it, on a volume of 1.5 times its 20-session average or more, and closed in the top quarter of the day's range. The latest such day of the last 30 sessions counts.",
  "Wait for the pullback: price comes back to the 9 EMA or the 15 EMA (a day's low reaches the higher of the two, within 0.5%).",
  "Enter on the green bounce: on that day or the next, a strong green candle (close above the open, the previous close and the 9 EMA; body of half the day's range or more). Entry = its close. Initial stop-loss = the swing low of the pullback. Only when the market is up that day (the average of all stocks is above its 50-day average); otherwise the stock shows Bounce in Weak Market and is not Ready to Buy.",
  "Trail with the 9 EMA close: the first close under the 9 EMA is the exit alert; place the exit stop under that candle's low.",
];

const trailText = (row) => {
  if (!row.gap_trail) return "";
  if (row.gap_trail === HOLDING) return ` · ${HOLDING}`;
  return ` · ${row.gap_trail} on ${formatDate(row.gap_trail_date)}, stop ${formatPrice(row.gap_trail_stop)}`;
};
const note = (row) => (row.gap_status !== PULLBACK
  ? `${row.gap_status} ${formatDate(row.gap_entry_date)} · entry ${formatPrice(row.gap_entry_price)} · stop ${formatPrice(row.gap_stop)}${trailText(row)}`
  : `${PULLBACK} · gap ${formatPercent(row.gap_open_pct)} on ${formatDate(row.gap_date)} · ${formatPercent(row.gap_ema9_pct)} from the 9 EMA · stop ${formatPrice(row.gap_stop)}`);

const HINT = "Stocks that gapped up more than 5% and closed more than 5% up on high volume in the last 30 sessions, and where they stand in the setup. "
  + "Entry, stop and trailing status are worked out from the daily bars of the latest scan. A close under the close of the day before the gap (the gap is filled) before the bounce drops the stock. "
  + "Backtest on the stored daily bars (Nov 2024 to Dec 2026, entry at the bounce close, costs not counted): 94 trades, 40% won, +3.5% a trade on average, but the median trade lost 1.7%: a few big winners carry the result, and the close-in-range and market rules were picked on this same history. "
  + "Past results do not predict future ones. A list to research, not a buy signal. Not investment advice.";
const READY_HINT = "Stocks whose bounce candle is the latest daily bar: a strong green candle off the 9 / 15 EMA after a 5%+ gap-up. "
  + "Entry = the close of that candle; stop = the swing low of the pullback. A list to research, not a buy signal. Not investment advice.";

/**
 * @param {{TICKER: object, CLOSE: object, RSI: object, CAP: object}} shared  columns every list of the page uses
 * @returns {object[]} the "All Setups" list and its "Ready to Buy Today" tab
 */
export function gapUpViews({ TICKER, CLOSE, RSI, CAP }) {
  const columns = [TICKER,
    { key: "gap_open_pct", label: "Gap-Up %", type: "pct", title: "Open of the gap day against the close of the day before" },
    { key: "gap_date", label: "Gap day", type: "date" },
    { ...CLOSE, label: "Current price" },
    { key: "gap_ema9_pct", label: "vs 9 EMA", type: "pct", title: "Latest close against the 9-day EMA of the close (how far the pullback still has to go)" },
    { key: "gap_ema15_pct", label: "vs 15 EMA", type: "pct", title: "Latest close against the 15-day EMA of the close" },
    { key: "gap_status", label: "Setup", type: "badge", kinds: STATUS_KINDS, title: "Pullback in Progress: waiting for price to come back to the 9 / 15 EMA. Actionable Bounce: a strong green candle bounced off it in an up market. Bounce in Weak Market: the same candle, but the market was down" },
    { key: "gap_market", label: "Market", type: "text", title: "Up: the average of all stocks was above its 50-day average on the bounce day (on the latest day, while the pullback is in progress). Down: a bounce is not counted" },
    { key: "gap_entry_price", label: "Entry", type: "price", title: "Close of the bounce candle" },
    { key: "gap_entry_date", label: "Bounce day", type: "date" },
    { key: "gap_stop", label: "Stop-loss", type: "price", title: "Initial stop: the swing low (lowest low from the high of the move to the bounce candle; so far, while the pullback is in progress)" },
    { key: "gap_risk_pct", label: "Risk", type: "pctplain", title: "Entry (or the latest close, before the bounce) down to the stop-loss" },
    { key: "gap_trail", label: "Trailing SL", type: "badge", kinds: TRAIL_KINDS, title: "After the entry: Holding above 9 EMA, or the exit alert (first close under the 9 EMA) or the initial stop being hit" },
    { key: "gap_trail_stop", label: "Exit stop", type: "price", title: "On an exit alert: the low of the candle that closed under the 9 EMA (place the stop under it)" },
    { key: "gap_close_pct", label: "Gap-day close", type: "pct", title: "Close of the gap day against the close of the day before" },
    { key: "gap_volume_x", label: "Volume ×", type: "num2", title: "Volume of the gap day against the average of the 20 sessions before it" },
    RSI, CAP];
  const base = { mark: null, needsKey: "gap_up", chip: "Positive Gap-Up", tabGroup: "gapup", rules: GAP_UP_RULES, note, columns };
  return [
    { ...base, id: "gapup", label: "Positive Gap-Up Screener", tabLabel: "All Setups", hint: HINT,
      filter: (row) => row.gap_up === true, sort: { key: "gap_date", dir: "desc" } },
    { ...base, id: "gapupready", label: "Positive Gap-Up Screener: Ready to Buy Today", tabLabel: "Ready to Buy Today", tabOf: "gapup",
      hint: READY_HINT, filter: (row) => row.gap_up === true && row.gap_ready === true && isNumber(row.gap_entry_price),
      sort: { key: "gap_risk_pct", dir: "asc" } },
  ];
}
