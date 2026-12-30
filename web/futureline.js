// Future Line (stock_entry/future_line.py): stocks that crossed above the line on the latest day, and the
// Future entries. The numbers in the texts are that module's constants, in words.

import { formatDate, formatPrice, isNumber } from "./format.js";

export const FUTURE_LINE_RULES = [
  "Future line (FLD): the middle of the candle, (high + low) / 2, drawn 30 sessions to the right. Its value today is the middle of the candle 30 sessions ago.",
  "Breakout candle: the close is above the line, and the close of the day before was on or under it.",
  "Future entry: the very next candle closes above the high of the breakout candle. Entry price = that close. If the next candle does not, this cross gives no entry; a later candle does not count.",
  "Target: the rise before the breakout candle, repeated. The rise runs from the lowest low of the 10 sessions before the breakout candle to the high of the candle just before it; the breakout candle itself does not count. Target = close of the breakout candle + the same distance. Ignored: a stock that has already reached it (high of any candle after the breakout candle), because its run is done; a stock whose price first traded under the start of the rise; and a stock that closed back under the future line on any day since. Closing above the line again needs a new breakout candle and a new Future entry.",
];
const AHEAD_SHARE = 1 / 3;   // the line ahead takes at most this share of the bars shown, so a short period stays readable

/** The values of the line ahead that a chart of `shown` bars draws, nearest session first. */
export const lineAhead = (values, shown) => (values || []).slice(0, Math.round(shown * AHEAD_SHARE));

/** [slot, value] points of the line: `past` over the bars, `ahead` from the latest bar on (empty without values ahead). */
export function linePoints(bars, ahead) {
  const past = bars.map((bar, index) => [index, bar.future_line]).filter(([, value]) => isNumber(value));
  const joint = past.filter(([index]) => index === bars.length - 1);
  return { past, ahead: ahead.length ? [...joint, ...ahead.map((value, step) => [bars.length + step, value])] : [] };
}

const NOT_A_SIGNAL = " Daily bars of the latest scan. A list to research, not a buy signal. Not investment advice.";

/**
 * @param {{TICKER: object, CLOSE: object, CHANGE: object, RSI: object, CAP: object}} shared  columns every list of the page uses
 * @returns {object[]} the "Crossed today" list and its "Future Entry" tab
 */
export function futureLineViews({ TICKER, CLOSE, CHANGE, RSI, CAP }) {
  const base = { mark: null, needsKey: "fl_cross", chip: "Future Line (1D)", tabGroup: "futureline", rules: FUTURE_LINE_RULES };
  // ignored: a stock that already rose the same distance after the breakout candle, fell under the start of the rise, or closed back under the line
  const entered = (row, latest) => row.fl_entry === true && row.fl_state === "Open" && upToDate(row, latest);
  const targetColumns = [
    { key: "fl_move_low", label: "Rise from", type: "price", title: "Where the rise started: the lowest low of the 10 sessions before the breakout candle" },
    { key: "fl_move_high", label: "Rise to", type: "price", title: "High of the candle just before the breakout candle" },
    { key: "fl_move_pct", label: "Rise", type: "pct", title: "From that low to that high" },
    { key: "fl_target", label: "Target", type: "price", title: "Close of the breakout candle + the same distance again" },
    { key: "fl_room_pct", label: "Room left", type: "pct", title: "From the latest close up to the target" }];
  const upToDate = (row, latest) => row.date === latest;   // a stock whose prices stopped earlier is not listed
  return [
    { ...base, id: "futureline", label: "Future Line (1D): Crossed today", tabLabel: "Crossed today",
      hint: `Stocks whose latest close crossed above the future line. The next candle decides: a close above "Close needed" is the Future entry.${NOT_A_SIGNAL}`,
      note: (row) => `Crossed ${formatPrice(row.fl_line)} · Future entry if the next close is above ${formatPrice(row.fl_cross_high)}`,
      filter: (row, latest) => row.fl_cross === true && upToDate(row, latest),
      columns: [TICKER,
        { key: "fl_line", label: "Future line", type: "price", title: "Today's value of the line: the middle of the candle 30 sessions ago" },
        CLOSE,
        { key: "fl_gap_pct", label: "Above line", type: "pct", title: "Latest close against the line" },
        { key: "fl_cross_high", label: "Close needed", type: "price", title: "High of the breakout candle: the next candle has to close above it" },
        CHANGE, RSI, CAP],
      sort: { key: "fl_gap_pct", dir: "desc" } },
    { ...base, id: "futureentry", label: "Future Line (1D): Future Entry", tabLabel: "Future Entry", tabOf: "futureline",
      hint: `Stocks whose candle right after the breakout candle closed above its high, in the last 5 sessions, newest first. Entry = that close. Left out: stocks that already rose the same distance as before the breakout (target reached), fell under the start of that rise, or closed back under the future line.${NOT_A_SIGNAL}`,
      note: (row) => `Future entry ${formatPrice(row.fl_entry_price)} on ${formatDate(row.fl_entry_date)} · target ${formatPrice(row.fl_target)} · rise started at ${formatPrice(row.fl_move_low)}`,
      filter: entered,
      columns: [TICKER,
        { key: "fl_entry_date", label: "Entry day", type: "date", title: "Day of the candle that closed above the high of the breakout candle" },
        { key: "fl_entry_days_ago", label: "Days ago", type: "int", title: "Sessions since the entry (0 = the latest day)" },
        { key: "fl_entry_price", label: "Future entry", type: "price", title: "Close of the entry candle" },
        { key: "fl_entry_cross_date", label: "Crossed on", type: "date", title: "Day of the breakout candle" },
        { key: "fl_entry_cross_high", label: "Breakout high", type: "price", title: "High of the breakout candle, which the entry candle closed above" },
        { key: "fl_entry_line", label: "Line at cross", type: "price", title: "Value of the future line on the day of the breakout candle" },
        CLOSE,
        { key: "fl_since_entry_pct", label: "Since entry", type: "pct", title: "Latest close against the Future entry price" },
        ...targetColumns,
        RSI, CAP],
      sort: { key: "fl_entry_date", dir: "desc" } },
  ];
}
