// Single-stock panel: headline, plain-language status, chart, and the bars as a table.

import { infoButton } from "./infotip.js";
import { TILE_INFO } from "./overviewinfo.js";
import { inWindow, isFakeZone, PLOT_MARGIN, renderChart, SHOW_CYCLE_MARKS } from "./chart.js";
import { attachZoom, fitWindow, sliceWindow, zoomWindow, ZOOM_STEP } from "./chartzoom.js";
import { DASH, el, formatAngle, formatBarTime, formatDate, formatPercent, formatPrice, isNumber, signClass } from "./format.js";
import { sweepItems } from "./sweepviews.js";
import { fakePlotFuture, shownPlot } from "./fakeplot.js";
import { lineAhead } from "./futureline.js";
import { createStockNews } from "./stocknews.js";
import { renderTable } from "./table.js";
import { descChannelEntries, descChartChannel } from "./descchannel.js";

const HISTORY_ROWS = 40;
// Sessions per period (about 21 a month); 12M shows every bar the page was given (Settings.detail_rows).
const RANGES = [{ label: "1M", bars: 22 }, { label: "3M", bars: 66 }, { label: "6M", bars: 126 }, { label: "9M", bars: 189 }, { label: "12M", bars: null }];
const DEFAULT_RANGE = "6M";
// Chart of the 2-hour bars (a stock opened from the Ascending list): 4 bars a session
const TWO_HOUR_RANGES = [{ label: "1W", bars: 20 }, { label: "2W", bars: 40 }, { label: "All", bars: null }];
const TWO_HOUR_DEFAULT_RANGE = "All";
/** P-Final of a bar ("Entry 3"), as written on the chart ("P-Final E3"); null without one. */
const entryShort = (text) => {
  if (typeof text !== "string") return null;
  if (text.startsWith("L.E") || text.startsWith("P.E")) return text;   // an entry of the High Liquidity channel (P.E: an older scan)
  return text.startsWith("Entry ") ? `P-Final E${text.slice(6)}` : null;
};
const CHANNEL_AHEAD = 10;   // sessions the channel lines are drawn on after the latest bar
const TWO_HOUR_BARS_PER_DAY = 4;   // 2-hour bars of one NSE session
const BREAK_MARKS = new Set(["Breakout up", "Breakdown"]);   // channel statuses written at the bar of the break
const MODES = [{ label: "Candles", mode: "candles" }, { label: "Line", mode: "line" }];
const DEFAULT_MODE = "candles";
const FULL_VIEW_MIN_HEIGHT = 320;   // px: the chart is never shorter than outside the full view
const FULL_VIEW_SPARE = 62;         // px kept for the card padding and the zoom hint under the chart
const HISTORY_COLUMNS = [
  { key: "Date", label: "Date", type: "date" },
  { key: "Open", label: "Open", type: "price" },
  { key: "High", label: "High", type: "price" },
  { key: "Low", label: "Low", type: "price" },
  { key: "Close", label: "Close", type: "price" },
  { key: "pct_change", label: "Chg %", type: "pct" },
  { key: "prev4_max_close", label: "4D high", type: "price", title: "Highest close of the previous 4 days" },
  { key: "valid", label: "Valid", type: "valid" },
  { key: "status", label: "Status", type: "status" },
  { key: "entry_price", label: "Entry", type: "price", title: "Entry price (close of the entry day)" },
];

const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** Legend items for the chart type actually drawn ("candles" or "line"). */
/** History whose bars from the channel's first anchor on carry the two line values (straight lines per bar). */
function withChannel(history, summary) {
  if (summary.channel !== true || !isNumber(summary.channel_start_lower) || !isNumber(summary.channel_lower)) return history;
  const since = String(summary.channel_since).slice(0, 10);   // a 2-hour channel starts on a bar: its day
  const first = history.findIndex((bar) => String(bar.Date).slice(0, 10) >= since);
  const last = history.length - 1;
  if (first < 0 || first >= last) return history;
  const width = summary.channel_upper - summary.channel_lower;
  const step = (summary.channel_lower - summary.channel_start_lower) / (last - first);
  return history.map((bar, index) => {
    if (index < first) return bar;
    const lower = summary.channel_start_lower + step * (index - first);
    const zone = isNumber(summary.channel_zone_share) ? { channel_zone_top: lower + width * summary.channel_zone_share } : {};
    return { ...bar, channel_lower: lower, channel_upper: lower + width, ...zone };
  });
}

/** The Final names of one bar of a Swings table (stock_entry/swings.py swing_points), as chart fields. */
function finalFields(point) {
  const before = point.before_entry_1 === true;
  return {
    ...(before ? { final_before: true } : {}),
    ...(point.entry === true && !before ? { final_entry1: true } : {}),
    ...(point.entry_2 === true ? { final_entry2: true } : {}),
    ...(point.lh_breakout === true ? { final_breakout: true } : {}),
  };
}

/** History whose days carry the Final names of the Swings 1D table: Before Entry, Entry1, Entry2, LH breakout. */
function withFinalTags(history, dailyBars) {
  const tags = new Map((dailyBars || []).map((bar) => [String(bar.time).slice(0, 10), finalFields(bar)])
    .filter(([, fields]) => Object.keys(fields).length));
  if (!tags.size) return history;
  return history.map((bar) => {
    const fields = tags.get(String(bar.Date).slice(0, 10));
    return fields ? { ...bar, ...fields } : bar;
  });
}

/** History whose bar of the channel break carries "Breakout up" / "Breakdown". `when`: a day, or a 2-hour bar time. */
function withBreakMark(history, when, status) {
  if (typeof when !== "string" || !BREAK_MARKS.has(status)) return history;
  return history.map((bar) => (String(bar.Date).slice(0, when.length) === when ? { ...bar, break_mark: status } : bar));
}

/** History whose latest bar carries the hint of the channel ("E1 near" / "E2 near"), when there is one. */
function withHint(history, hint) {
  if (typeof hint !== "string" || !history.length) return history;
  return history.map((bar, index) => (index === history.length - 1 ? { ...bar, hint_mark: hint } : bar));
}

/** History whose days carry the cleaned daily swing label (HH / HL / LH / LL) of the Swings 1D tab, for the chart. */
function withSwingLabels(history, dailyBars) {
  const labels = new Map((dailyBars || []).filter((bar) => bar.label).map((bar) => [String(bar.time).slice(0, 10), bar.label]));
  if (!labels.size) return history;
  return history.map((bar) => {
    const label = labels.get(String(bar.Date).slice(0, 10));
    return label ? { ...bar, swing_label: label } : bar;
  });
}

/** The 2-hour bars of the Swings 2h table as chart bars, with the rising 2-hour channel's lines on the bars
 *  it covers (exact per bar: the lower line rises evenly from its first anchor to the latest bar). */
function twoHourHistory(bars, summary) {
  const last = bars.length - 1;
  const span = summary.ch2_bars - 1;                      // bars from the first anchor to the latest bar
  const step = span > 0 ? (summary.ch2_lower - summary.ch2_start_lower) / span : 0;
  const width = summary.ch2_upper - summary.ch2_lower;
  return bars.map((bar, index) => {
    const lower = summary.ch2_lower - step * (last - index);
    const previous = index > 0 ? bars[index - 1].close : null;
    return {
      Date: bar.time, Open: bar.open, High: bar.high, Low: bar.low, Close: bar.close, Volume: bar.volume,
      pct_change: isNumber(previous) && previous !== 0 ? ((bar.close - previous) / previous) * 100 : null,
      swing_label: bar.label || null, entry_mark: entryShort(bar.p_final), entry_text: bar.p_final || null,
      ...finalFields(bar),
      ...(last - index <= span ? { channel_lower: lower, channel_upper: lower + width } : {}),
    };
  });
}

const hasDailyChannel = (summary) => summary.channel === true && isNumber(summary.channel_start_lower);
const ASCENDING_TYPE = "Ascending";   // a daily Ascending channel is replaced by the 2-hour one: no daily P-Final
/** The entries of a channel in order, as [when, "Entry 1"], [when, "Entry 2"], ...: from the list of all of them,
 *  or from the two fields a scan saved before that list existed. */
const entryList = (all, first, second) => (Array.isArray(all) ? all : [first, second])
  .map((when, index) => [when, `Entry ${index + 1}`]).filter(([when]) => typeof when === "string");
/** {day: "Entry 1", "Entry 2", ...} of the stock's daily Descending / Horizontal channel (stock_entry/channel.py). */
function dailyEntries(summary) {
  if (!hasDailyChannel(summary) || summary.channel_type === ASCENDING_TYPE) return new Map();
  return new Map(entryList(summary.channel_entry_dates, summary.channel_entry1_at, summary.channel_entry2_at)
    .map(([day, text]) => [day.slice(0, 10), text]));
}
/** Daily history whose entry days carry the E1, E2, ... mark of the chart. */
function withDailyEntries(history, entries) {
  if (!entries.size) return history;
  return history.map((bar) => {
    const text = entries.get(String(bar.Date).slice(0, 10));
    return text ? { ...bar, entry_mark: entryShort(text), entry_text: text } : bar;
  });
}
const hasTwoHourChannel = (summary) => summary.ch2_channel === true && isNumber(summary.ch2_start_lower);
/** The channel the chart draws, as the fields of a daily channel plus its legend text, or null.
 *  `preferTwoHour` (the stock was opened from the Ascending list): the rising 2-hour channel comes first;
 *  it is also drawn when the stock has no daily channel. On the daily chart its lines run from the day of
 *  its first anchor to the latest day. `descChannel` (opened from a High Liquidity list): that channel. */
function chartChannel(summary, preferTwoHour, descChannel = false) {
  const desc = descChannel ? descChartChannel(summary) : null;
  if (desc) return desc;
  const twoHour = hasTwoHourChannel(summary) && (preferTwoHour || !hasDailyChannel(summary));
  if (twoHour) {
    return { channel: true, channel_since: summary.ch2_since, channel_start_lower: summary.ch2_start_lower,
      channel_lower: summary.ch2_lower, channel_upper: summary.ch2_upper, legend: "Ascending channel (2h): lower, middle, upper line" };
  }
  return hasDailyChannel(summary) ? { ...summary, legend: `${summary.channel_type} channel: lower, middle, upper line` } : null;
}

function legendItems(drawn, channel, swings, twoHour = false, entries = twoHour, more = {}) {
  const item = (mark, text) => el("span", { class: "badge" }, [mark, el("span", { text })]);
  const unit = twoHour ? "2h bar" : "day";
  const price = drawn === "candles"
    ? [item(el("span", { class: "candle up" }), `Up ${unit}`), item(el("span", { class: "candle down" }), `Down ${unit}`)]
    : [item(el("span", { class: "line" }), "Close")];
  return [
    ...price,
    ...(SHOW_CYCLE_MARKS ? [item(el("span", { class: "mark breakout" }), "Breakout (valid)"),
      item(el("span", { class: "mark wait" }), "Wait"), item(el("span", { class: "mark entry" }), "Entry")] : []),
    ...(drawn === "candles" && !twoHour ? [item(el("span", { class: "tag", text: "SPV" }), "MRI SPV / PV candle")] : []),
    ...(swings ? [item(el("span", { class: "tag", text: "HH" }), `HH / HL / LH / LL swing label (${twoHour ? "2h" : "1D"}, Clean)`)] : []),
    ...(more.final ? [item(el("span", { class: "tag", text: "Final" }), "Before Entry / Entry1 / Entry2 / LH breakout (Final column)")] : []),
    ...(entries ? [item(el("span", { class: "tag", text: "P-Final" }), "P-Final E1, E2, …: the entries at the lower line, in order")] : []),
    ...(more.zones ? [item(el("span", { class: "zone-swatch spv" }), "Active bullish SPV zone"), item(el("span", { class: "zone-swatch pv" }), "Active bullish PV zone")] : []),
    ...(more.fakeZones ? [item(el("span", { class: "zone-swatch fake" }), "FAKE: the fall under the future line points below this zone and price came within 1 ATR of its low. A box that stops: the zone broke there")] : []),
    ...(more.fakePlot ? [item(el("span", { class: "line fake-reach" }), "Fake steps: 1. the fall before the crossover, 2. the same fall down from its close = target; blue dashes: 1 ATR above the zone low")] : []),
    ...(channel ? [item(el("span", { class: "line channel" }), `${channel}; dashed: the next ${CHANNEL_AHEAD} sessions at the same slope`)] : []),
    ...(more.futureLine ? [item(el("span", { class: "line future" }), "Future line (FLD): middle of the candle 30 sessions before; dashed: the next sessions")] : []),
    ...(!twoHour ? [item(el("span", { class: "mark moon-blue" }), "MFinal Blue: first day after a full moon (under the candle); blue background until the new moon"),
      item(el("span", { class: "mark moon-red" }), "MFinal Red: first day after a new moon (pink, above the candle); pink background until the full moon")] : []),
  ];
}

const passFail = (value) => (value === true ? "Pass" : "Fail");
const fixed = (value) => (isNumber(value) ? value.toFixed(2) : DASH);

/** MRI Scan values: structure, EMA signal, active SPV zone and latest PV. Empty for scans made before MRI. */
function smcItems(summary) {
  if (summary.spv_position === undefined) return [];
  const breaks = [summary.smc_event && `${summary.smc_event} (internal)`, summary.smc_swing_event && `${summary.smc_swing_event} (swing)`].filter(Boolean);
  const cross = summary.ma_signal_last ? `${summary.ma_signal_last} · ${formatDate(summary.ma_signal_date)}` : DASH;
  const spv = summary.spv_date ? formatDate(summary.spv_date) : "None active";
  const range = isNumber(summary.spv_high) ? `${formatPrice(summary.spv_high)} / ${formatPrice(summary.spv_low)}` : DASH;
  const position = summary.spv_position
    ? summary.spv_position + (summary.spv_position === "Inside" ? "" : ` (${fixed(summary.spv_distance_pct)}%)`)
    : DASH;
  const pv = summary.pv_kind ? `${summary.pv_kind} · ${formatDate(summary.pv_date)}` : "None";
  return [
    ["Internal trend", summary.smc_trend || DASH],
    ["Swing trend", summary.smc_swing_trend || DASH],
    ["Structure today", breaks.join(", ") || "No break"],
    ["EMA 9 / 20 signal", cross],
    ["Active bullish SPV", spv],
    ["SPV high / low", range],
    ["LTP vs SPV", position],
    ["Last PV", pv],
  ];
}

function rsiNote(rsi) {
  if (!isNumber(rsi)) return "";
  if (rsi < 30) return "Oversold (below 30)";
  return rsi > 70 ? "Overbought (above 70)" : "Neutral (30 to 70)";
}

function cciNote(cci) {
  if (!isNumber(cci)) return "";
  if (cci < -100) return "Below -100: oversold zone";
  return cci > 100 ? "Above 100: overbought zone" : "Between -100 and 100";
}

function cciEmaNote(cci, ema) {
  if (!isNumber(cci) || !isNumber(ema)) return "";
  return cci >= ema ? "CCI is above its EMA" : "CCI is below its EMA";
}

/** Colour class for a value against its low / high bands: "down" below, "up" above, "" between. */
function tone(value, low, high) {
  if (!isNumber(value)) return "";
  if (value < low) return "down";
  return value > high ? "up" : "";
}

/** Indicator values and screen results from the Mid Cap notebook strategy, for the latest bar. */
function indicators(summary) {
  if (summary.screen_count === undefined) return null;
  const check = (value, yes, no) => [passFail(value), value === true ? yes : no, value === true ? "pass" : "fail"];
  const items = [
    ["P/B ratio", isNumber(summary.pb_ratio) ? summary.pb_ratio.toFixed(2) : DASH,
      isNumber(summary.pb_ratio) ? `Price ${formatPrice(summary.close)} ÷ book value ${formatPrice(summary.book_value)} per share`
        + (summary.pb_ratio < 0 ? " · negative: liabilities exceed assets" : "")
        : "Book value per share not available", isNumber(summary.pb_ratio) && summary.pb_ratio < 0 ? "warn" : ""],
    ["RSI 14", fixed(summary.rsi), rsiNote(summary.rsi), tone(summary.rsi, 30, 70)],
    ["CCI 60", fixed(summary.cci), cciNote(summary.cci), tone(summary.cci, -100, 100)],
    ["CCI EMA 9", fixed(summary.cci_ma), cciEmaNote(summary.cci, summary.cci_ma), ""],
    ["ATR %", isNumber(summary.atr_pct) ? `${summary.atr_pct.toFixed(2)}%` : DASH,
      summary.volatility ? `${summary.volatility} · daily range vs price` : "Daily range vs price", "warn"],
    ["Close > EMA 7", ...check(summary.ema7_pass, "Close is above EMA 7", "Close is under EMA 7")],
    ["3-rule candle", ...check(summary.candle_3rule, "Candle rules met", "Candle rules not met")],
    ["Above prev 5 closes", ...check(summary.close_breakout, "Close beat the last 5", "Close did not beat the last 5")],
    ["Screens passed", summary.screens || "None", summary.top_pick ? "Top pick" : `${summary.screen_count || 0} of 2 (CCI up-cross, Breakout)`,
      summary.screens ? "pass" : "muted"],
  ];
  const tile = ([label, value, note, kind]) => el("div", { class: "metric" }, [
    el("dt", {}, [el("span", { text: label }), TILE_INFO[label] ? infoButton(TILE_INFO[label]) : null]),
    el("dd", {}, [
      el("span", { class: `metric-value ${kind ? `tone-${kind}` : ""}`, text: value }),
      note ? el("span", { class: "metric-note", text: note }) : null,
    ]),
  ]);
  const mri = smcItems(summary);
  const sweep = sweepItems(summary);
  return el("div", {}, [
    el("dl", { class: "indicators" }, items.map(tile)),
    mri.length ? el("h3", { class: "section-title", text: "MRI Scan" }) : null,
    mri.length ? el("dl", { class: "indicators" }, mri.map(([label, value]) => tile([label, value, "", ""]))) : null,
    sweep.length ? el("h3", { class: "section-title", text: "Liquidity sweep (2-hour bars)" }) : null,
    sweep.length ? el("dl", { class: "indicators" }, sweep.map(tile)) : null,
  ]);
}

// The swing table of the 2-hour bars and of the daily bars: same fields, daily ones prefixed d1_ in the summary.
const SWING_FRAMES = {
  twoHour: { prefix: "", title: "Swings (2-hour bars)", short: "2h", timeType: "bartime", format: formatBarTime, bar: "bar", swingsKey: "swings", barsKey: "bars_2h" },
  daily: { prefix: "d1_", title: "Swings (1-day bars)", short: "daily", timeType: "date", format: formatDate, bar: "session", swingsKey: "swings_1d", barsKey: "bars_1d" },
};

// Columns of the Swings 2h / Swings 1D tables kept in the code but not shown (remove a key here to show it again).
const HIDDEN_SWING_COLUMNS = new Set(["ang_ll_ll", "ang_ll_hl", "ll3_hh", "ll4_hh"]);
const shownColumns = (columns) => columns.filter((column) => !HIDDEN_SWING_COLUMNS.has(column.key));

const swingColumns = (frame) => [
  { key: "time", label: frame.prefix ? "Day" : "2h bar", type: frame.timeType },
  { key: "label", label: "Swing", type: "text" },
  { key: "low", label: "Low", type: "price" },
  { key: "high", label: "High", type: "price" },
  { key: "close", label: "Close", type: "price" },
  { key: "ang_ll_ll", label: "LL→LL", type: "angle", title: "LL low to next LL low, written on the first LL" },
  { key: "ang_ll_hl", label: "LL→HL", type: "angle", title: "LL low to HL low, when an HH followed" },
  { key: "signal", label: "Signal", type: "text" },
];

// Every 2-hour bar, with the columns of TBC_all_stocks_bars.csv (status, status_clean, angles, Final, flags).
const BEFORE_ENTRY = "Before Entry";
const FINAL_TITLE = "Final: Before Entry on an HH that comes right after an LH breakout (LH, LH breakout, HH); "
  + "Entry1 on the first 3-rule candle once that HH is confirmed (5 bars after it); "
  + "Entry2 on the first 3-rule candle after the Clean labels LH, HH, HL, HH in a row, once the last HH is confirmed, closing below that HH's close; "
  + "LH breakout > level when the close breaks the last LH (comma separated when a bar has more than one)";
const P_FINAL_COLUMN = { key: "p_final", label: "P-Final", type: "text",
  title: "Rising 2-hour parallel channel: Entry 1 = touch 2 of its lower line, Entry 2 = touch 3, and so on until the channel breaks (a bar's High must reach the middle line between two touches)" };
const DAILY_P_FINAL_COLUMN = { ...P_FINAL_COLUMN,
  title: "Daily parallel channel (Descending / Horizontal): Entry 1 = touch 2 of its lower line, Entry 2 = touch 3, and so on until the channel breaks (a day's High must reach the middle line between two touches)" };
// Daily table only: the moon phase of the day (stock_entry/moon.py), a confirmation next to Final.
// Written on the first day of a phase only; the days after it keep that colour until the next one.
const MFINAL_COLUMN = { key: "mfinal_first", label: "MFinal", type: "moon",
  title: "Moon phase, written on its first day: Red on the first day that closes after a new moon, Blue on the first day that closes after a full moon. The days after it stay in that phase until the next one." };
const CLOSE_CHANGE = "close_change";
/** `bars` (oldest first) with each bar's close minus the close of the bar before it; null on the first bar. */
export const withCloseChange = (bars) => bars.map((bar, index) => {
  const previous = index > 0 ? bars[index - 1].close : null;
  return { ...bar, [CLOSE_CHANGE]: isNumber(bar.close) && isNumber(previous) ? bar.close - previous : null };
});
const barColumns = (frame, pFinal = false) => [
  { key: "time", label: frame.prefix ? "Day" : "2h bar", type: frame.timeType },
  { key: "open", label: "Open", type: "price" },
  { key: "high", label: "High", type: "price" },
  { key: "low", label: "Low", type: "price" },
  // The close is green on a bar that closed above the bar before it, red on one that closed below
  { key: "close", label: "Close", type: "pricetrend", trendKey: CLOSE_CHANGE,
    title: `Green: closed above the ${frame.prefix ? "day" : "2-hour bar"} before. Red: closed below it.` },
  // Daily table only: on an HH, % from the close of the latest LH before it to the HH's close.
  ...(frame.prefix ? [{ key: "hh_change_pct", label: "Change %", type: "pct", title: "On an HH: (HH close - last LH close) / last LH close" }] : []),
  { key: "raw_label", label: "Status", type: "text", title: "status: the raw HH / HL / LH / LL label" },
  { key: "label", label: "Clean", type: "text", title: "status_clean: the label after the clean-up" },
  { key: "final", label: "Final", type: "text", title: FINAL_TITLE },
  ...(frame.prefix ? [MFINAL_COLUMN] : []),
  ...(pFinal ? [frame.prefix ? DAILY_P_FINAL_COLUMN : P_FINAL_COLUMN] : []),
  { key: "ang_ll_ll", label: "LL→LL", type: "angle", title: "ang_LL_LL" },
  { key: "ang_ll_hl", label: "LL→HL", type: "angle", title: "ang_LL_HL" },
  { key: "ll3_hh", label: "3LL_HH", type: "flag" },
  { key: "ll4_hh", label: "4LL_HH", type: "flag" },
  { key: "volume", label: "Volume", type: "crore", title: "Shares traded in the bar" },
];

const ENTRY = "Entry1";
const ENTRY_2 = "Entry2";   // first 3-rule candle after LH, HH, HL, HH (stock_entry/swings.py entry_2_after_hh2)
// Final of the daily and the 2-hour table: Before Entry or Entry1, Entry2 and the LH breakout share one cell,
// comma separated when a bar has several.
const barRow = (bar) => {
  const merged = [
    bar.before_entry_1 ? BEFORE_ENTRY : (bar.entry ? ENTRY : null),
    bar.entry_2 && ENTRY_2,
    bar.lh_breakout && `LH breakout > ${formatPrice(bar.lh_breakout_level)}`,
  ].filter(Boolean);
  return { ...bar, final: merged.length ? merged.join(", ") : null, mfinal_first: bar.moon_event ? bar.mfinal : null };
};

/** The stock's Final status of the daily bars: the latest day whose Final cell (Swings 1D) is filled.
 *  @returns {{text: string, kind: string, date: string, sessions: number} | null} */
function dailyFinal(bars) {
  const rows = (bars || []).map(barRow);
  const at = rows.findLastIndex((row) => row.final);
  if (at < 0) return null;
  const row = rows[at];
  // chip colour: an entry is green, the Before Entry HH amber, an LH breakout alone blue
  const kind = row.entry || row.entry_2 ? "entry" : row.before_entry_1 ? "wait" : "breakout";
  return { text: row.final, kind, date: row.time, sessions: rows.length - 1 - at };
}

function finalBadge(final) {
  return el("span", { class: `badge badge-${final.kind}`, title: `Final status of the daily bars (Swings 1D), on ${formatDate(final.date, true)}` }, [
    el("span", { class: `mark ${final.kind}`, "aria-hidden": "true" }),
    el("span", { text: `${final.text} · ${formatDate(final.date)}` }),   // with its day: the status can be old
  ]);
}

/** The box at the top of the Overview: the Final status of the daily bars in a sentence. */
function finalFacts(final, summary) {
  if (!final) {
    return [summary.at_closing_high === true
      ? "No Final status: the stock is at a new closing high, so its daily swings are not analysed."
      : "No Final status in the loaded daily bars."];
  }
  const ago = final.sessions === 0 ? "the latest day" : `${plural(final.sessions, "session")} ago`;
  return [`Final status (1D): ${final.text} on ${formatDate(final.date, true)} (${ago}).`,
    "From the Final column of the Swings 1D tab: the latest day with a Before Entry, Entry1, Entry2 or LH breakout."];
}

function swingSignal(point) {
  const before = point.before_entry && `TBC Zone Entry (${point.pattern || `${point.ll_count} LL, other`})`;
  return [
    before,
    point.lh_breakout && `LH breakout > ${formatPrice(point.lh_breakout_level)}`,
    point.raw_label && point.raw_label !== point.label && `was ${point.raw_label}`,
  ].filter(Boolean).join(" · ");
}

const SOURCE_TEXT = {
  tradingview: "2-hour prices from TradingView.",
  "tradingview-nologin": "2-hour prices from TradingView without login (the sign-in failed, so the latest bars may be missing).",
  "tbc-csv": "2-hour prices from TBC_all_stocks_bars.csv (the TradingView notebook run).",
};

function swingFacts(summary, frame) {
  const get = (key) => summary[`${frame.prefix}${key}`];
  const source = SOURCE_TEXT[get("swing_source")] || null;
  const when = frame.format;
  const ago = (bars) => (isNumber(bars) ? ` (${plural(bars, frame.bar)} ago)` : "");
  const signal = (at, bars, text) => (at ? `${text} on ${when(at)}${ago(bars)}.` : null);
  return [
    get("swing_last_label")
      ? `Last swing: ${get("swing_last_label")} on ${when(get("swing_last_label_at"))}. Latest ${frame.short} bar ${when(get("swing_last_bar"))}.`
      : `No swing label in the loaded ${frame.short} bars.`,
    get("before_entry_at")
      ? `TBC Zone Entry on ${when(get("before_entry_at"))}${ago(get("before_entry_bars"))}: HH after ${plural(get("before_entry_ll"), "lower low")} → ${get("before_entry_pattern") || "not a 3LL / 4LL pattern"}.`
      : `No TBC Zone Entry (confirmed HH) in the loaded ${frame.short} bars.`,
    source,
    signal(get("ll3_hh_at"), get("ll3_hh_bars"), "3 LL then HH"),
    signal(get("ll4_hh_at"), get("ll4_hh_bars"), "4 LL then HH"),
    get("lh_breakout_at")
      ? `LH breakout on ${when(get("lh_breakout_at"))}${ago(get("lh_breakout_bars"))}: closed above the LH high of ${formatPrice(get("lh_breakout_level"))}.`
      : null,
    isNumber(get("ang_ll_ll")) ? `Latest LL→LL angle ${formatAngle(get("ang_ll_ll"))} (from the LL on ${when(get("ang_ll_ll_at"))}).` : null,
    isNumber(get("ang_ll_hl")) ? `Latest LL→HL angle ${formatAngle(get("ang_ll_hl"))} (from the LL on ${when(get("ang_ll_hl_at"))}).` : null,
  ].filter(Boolean);
}

/** TradingView.ipynb swings on 2-hour or daily bars. Nothing for scans / servers without them. */
/** Daily table only: what the Change % column means, with the latest HH's value. */
function changeFact(frame, everyBar) {
  if (!frame.prefix || !Array.isArray(everyBar)) return null;
  const latest = [...everyBar].reverse().find((bar) => isNumber(bar.hh_change_pct));
  const value = latest ? ` Latest: ${formatPercent(latest.hh_change_pct)} on the HH of ${frame.format(latest.time)}.` : "";
  return `Change % (HH days only): how far the HH's close is above the close of the last LH before it, (HH close − LH close) ÷ LH close.${value}`;
}

const CLOSING_HIGH_NOTE = "it closed at a new high, and the scan does no swing analysis for a stock at a new closing high";

/** Make `box` a one-line summary that opens on click (or Enter / Space) and folds again on the next one. Folded at first. */
export function makeCollapsible(box) {
  box.classList.add("collapsible");
  box.setAttribute("role", "button");
  box.setAttribute("tabindex", "0");
  const show = (expanded) => {
    box.setAttribute("aria-expanded", String(expanded));
    box.title = expanded ? "Show less" : "Show all";
  };
  const toggle = () => show(box.getAttribute("aria-expanded") !== "true");
  box.addEventListener("click", () => {
    if (String(window.getSelection()) === "") toggle();   // selecting text to copy does not fold it
  });
  box.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    toggle();
  });
  show(false);
  return box;
}

/** The text facts above a Swings table: one line with an ellipsis until clicked, then every line. */
function collapsibleFacts(texts) {
  return makeCollapsible(el("div", { class: "facts facts-none" }, texts.map((text) => el("p", { text }))));
}

/** The rising 2-hour channel and its entries in a sentence (above the Swings 2h table). */
function channelFact(summary) {
  if (summary.ch2_channel !== true) return "P-Final: Entry 1, Entry 2, … at the lower line of the rising 2-hour channel.";
  const entries = entryList(summary.ch2_entry_times, summary.ch2_entry1_at, summary.ch2_entry2_at)
    .map(([when, text]) => `${text} on ${formatBarTime(when)}`);
  return `Rising 2-hour channel since ${formatBarTime(summary.ch2_since)} (${plural(summary.ch2_bars, "bar")}, ${formatPrice(summary.ch2_lower)} to ${formatPrice(summary.ch2_upper)}, ${summary.ch2_zone}): `
    + `${entries.length ? entries.join(", ") : "one touch of the lower line so far, no entry yet"}. See the P-Final column.`;
}

/** The daily Descending / Horizontal channel and its entries in a sentence (above the Swings 1D table). */
function dailyChannelFact(summary) {
  const entries = entryList(summary.channel_entry_dates, summary.channel_entry1_at, summary.channel_entry2_at)
    .map(([when, text]) => `${text} on ${formatDate(when, true)}`);
  const none = summary.channel_touches ? "one touch of the lower line so far, no entry yet" : "no touch of the lower line yet";
  return `${summary.channel_type} daily channel since ${formatDate(summary.channel_since, true)} (${plural(summary.channel_days, "day")}, ${formatPrice(summary.channel_lower)} to ${formatPrice(summary.channel_upper)}, ${summary.channel_zone}): `
    + `${entries.length ? entries.join(", ") : none}. See the P-Final column.`;
}

function swingSection(summary, swings, frame, everyBar = null) {
  const bars = summary[`${frame.prefix}swing_bars`];
  if (bars === undefined) return null;
  const title = el("h3", { class: "section-title", text: frame.title });
  const allBars = Array.isArray(everyBar) && everyBar.length > 0;
  // A stock at a new closing high gets no swing summary in the scan (so it is in no swing list), but its bars are still loaded.
  const skipped = !bars && summary.at_closing_high === true;
  if (!bars && !allBars) {
    const why = skipped ? CLOSING_HIGH_NOTE : `${frame.short} prices were not available`;
    return el("div", {}, [title, el("p", { class: "dim", text: `No ${frame.short} swing data for this stock (${why}).` })]);
  }
  const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  // P-Final: the 2-hour table of a stock in a rising 2-hour channel; the daily table of one in a daily
  // Descending / Horizontal channel (its entry days come with the scan fields, not with the bars)
  const dailyChannel = Boolean(frame.prefix) && hasDailyChannel(summary) && summary.channel_type !== ASCENDING_TYPE;
  const entries = dailyChannel ? dailyEntries(summary) : new Map();
  const rows = allBars
    ? withCloseChange(everyBar).reverse().map(barRow)   // newest first, every bar as in the CSV
      .map((bar) => (dailyChannel ? { ...bar, p_final: entries.get(String(bar.time).slice(0, 10)) || null } : bar))
    : [...(swings || [])].reverse().map((point) => ({ ...point, signal: swingSignal(point) }));
  const pFinal = allBars && (dailyChannel || (!frame.prefix && (summary.ch2_channel === true || everyBar.some((bar) => bar.p_final))));
  renderTable(table, { rows, columns: shownColumns(allBars ? barColumns(frame, pFinal) : swingColumns(frame)) });
  return el("div", {}, [
    title,
    collapsibleFacts(
      [...(bars ? swingFacts(summary, frame) : [`No swing summary for this stock today (${skipped ? CLOSING_HIGH_NOTE : "it was not part of the last scan"}). The bars and their labels are shown below.`]),
        changeFact(frame, everyBar), pFinal ? (dailyChannel ? dailyChannelFact(summary) : channelFact(summary)) : null].filter(Boolean)),
    rows.length ? el("div", { class: "table-wrap" }, [table]) : null,
  ]);
}

/** A row of pick-one buttons above the chart. `onChange` receives the chosen option. */
function picker(options, selectedLabel, groupLabel, onChange) {
  const buttons = options.map((option) => el("button", {
    type: "button", text: option.label, "aria-pressed": String(option.label === selectedLabel),
    onclick: (event) => {
      buttons.forEach((button) => button.setAttribute("aria-pressed", String(button === event.currentTarget)));
      onChange(option);
    },
  }));
  return el("div", { class: "ranges", role: "group", "aria-label": groupLabel }, buttons);
}

// The detail is split into tabs so each section shows on its own instead of one long scroll.
// The chosen tab is kept while moving between stocks.
let currentTab = "overview";

/** Tab bar + panels. `tabs`: [{id, label, body, onShow?}]; tabs without a body are left out. */
// Detail tabs kept in the code but not shown (turn one back on by removing its id here).
const HIDDEN_TABS = new Set(["sessions"]);

function tabbed(tabs, hidden = []) {
  const shown = tabs.filter((tab) => tab.body && !HIDDEN_TABS.has(tab.id) && !hidden.includes(tab.id));
  const active = shown.some((tab) => tab.id === currentTab) ? currentTab : shown[0].id;
  const buttons = shown.map((tab) => el("button", {
    type: "button", role: "tab", id: `detail-tab-${tab.id}`, "aria-controls": `detail-panel-${tab.id}`,
    "aria-selected": String(tab.id === active), text: tab.label,
  }));
  const panels = shown.map((tab) => el("div", {
    role: "tabpanel", id: `detail-panel-${tab.id}`, "aria-labelledby": `detail-tab-${tab.id}`,
    class: "detail-tabpanel", hidden: tab.id !== active,
  }, [tab.body]));
  const select = (index) => {
    currentTab = shown[index].id;
    buttons.forEach((button, i) => button.setAttribute("aria-selected", String(i === index)));
    panels.forEach((panel, i) => { panel.hidden = i !== index; });
    shown[index].onShow?.();
  };
  buttons.forEach((button, index) => {
    button.addEventListener("click", () => select(index));
    button.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      const next = (index + step + buttons.length) % buttons.length;
      select(next);
      buttons[next].focus();
    });
  });
  return { bar: el("div", { class: "detail-tabs", role: "tablist", "aria-label": "Stock detail sections" }, buttons), panels,
    open: (id) => { const index = shown.findIndex((tab) => tab.id === id); if (index >= 0) { select(index); buttons[index].focus(); } } };
}

// TradingView chart page for a Yahoo ticker, same rules as stock_entry/tradingview.py tv_symbol:
// "BAJAJ-AUTO.NS" -> NSE:BAJAJ_AUTO, "M&M.NS" -> NSE:M_M, ".BO" -> BSE.
const TV_EXCHANGES = { NS: "NSE", BO: "BSE" };
const TV_CHART_URL = "https://www.tradingview.com/chart/?symbol=";

export function tradingViewUrl(ticker) {
  const [base, suffix = ""] = String(ticker || "").toUpperCase().split(".");
  if (!base) return null;
  const symbol = `${TV_EXCHANGES[suffix] || "NSE"}:${base.replace(/[-&]/g, "_")}`;
  return TV_CHART_URL + encodeURIComponent(symbol);
}

function tradingViewButton(ticker) {
  const href = tradingViewUrl(ticker);
  if (!href) return null;
  return el("a", { class: "button-link", href, target: "_blank", rel: "noopener noreferrer",
    title: `Open ${ticker} on TradingView (new tab)`, text: "TradingView chart ↗" });
}

export function renderDetailMessage(panel, text) {
  panel.replaceChildren(el("p", { class: "empty", text }));
}

/**
 * @param {HTMLElement} panel
 * @param {{summary: object, history: object[], swings?: object[], swings_1d?: object[]}} detail
 * @returns {() => void} cleanup that stops the chart's resize tracking
 */
export function renderDetail(panel, detail, { hiddenTabs = [], twoHourChannel = false, descChannel = false, getNews = null } = {}) {
  const { summary } = detail;
  // Opened from the Ascending list with a rising 2-hour channel: the chart shows the 2-hour bars, not the days.
  const twoHourBars = detail[SWING_FRAMES.twoHour.barsKey] || [];
  const twoHourChart = twoHourChannel && hasTwoHourChannel(summary) && twoHourBars.length > 1;
  const drawnChannel = chartChannel(summary, twoHourChannel, descChannel);
  const descDrawn = descChannel && drawnChannel !== null && descChartChannel(summary) !== null;
  const chartEntries = descDrawn ? descChannelEntries(summary) : dailyEntries(summary);   // marks at the lower line
  const dailyBars = detail[SWING_FRAMES.daily.barsKey];
  const dailyBreak = !descDrawn && drawnChannel && drawnChannel.channel_since === summary.channel_since;   // the daily channel is the one drawn
  const dailyHistory = twoHourChart ? detail.history
    : withBreakMark(withFinalTags(withDailyEntries(withSwingLabels(drawnChannel ? withChannel(detail.history, drawnChannel) : detail.history, dailyBars), chartEntries), dailyBars),
      dailyBreak ? summary.channel_break_date : null, summary.channel_status);
  const history = twoHourChart ? withHint(withBreakMark(twoHourHistory(twoHourBars, summary), summary.ch2_break_at, summary.ch2_zone), summary.ch2_hint)
    : withHint(dailyHistory, dailyBreak ? summary.channel_hint : null);
  const zones = twoHourChart ? [] : (detail.zones || []);   // the SPV / PV zones are daily zones
  const hasZones = zones.some((zone) => zone.bullish && !zone.end);
  const fakePlot = twoHourChart ? null : (detail.fake_plot || null);   // the calculation behind the Fake marks
  let showFakePlot = fakePlot !== null;
  const hasFutureLine = history.some((bar) => isNumber(bar.future_line));   // daily bars only
  const hasFinal = history.some((bar) => bar.final_before || bar.final_entry1 || bar.final_entry2 || bar.final_breakout);
  const ranges = twoHourChart ? TWO_HOUR_RANGES : RANGES;
  const defaultRange = twoHourChart ? TWO_HOUR_DEFAULT_RANGE : DEFAULT_RANGE;
  const hasSwingLabels = history.some((bar) => bar.swing_label);
  const subtitle = [summary.name, summary.sector].filter(Boolean).join(" · ");
  const final = dailyFinal(detail[SWING_FRAMES.daily.barsKey]);   // replaces the breakout / wait / entry chip
  const chart = el("div", { class: "chart" });
  const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  const recent = dailyHistory.slice(-HISTORY_ROWS).reverse().map((bar) => ({ ...bar, status: bar.entry_status }));
  const legend = makeCollapsible(el("div", { class: "legend" }));   // one line until clicked
  let visibleBars = ranges.find((range) => range.label === defaultRange).bars;
  let chartMode = DEFAULT_MODE;
  let zoom = null;   // null: the whole period; else { count, offset } (see chartzoom.js)
  const zoomInfo = el("span", { class: "zoom-info dim" });
  // Full view: the chart with its controls over the whole screen (see toggleFullView below).
  let fullView = false;
  const controls = el("div", { class: "chart-controls" });
  const chartView = el("div", { class: "chart-view" });
  const fullHeight = () => Math.max(FULL_VIEW_MIN_HEIGHT, chartView.clientHeight - controls.offsetHeight - FULL_VIEW_SPARE);
  const periodBars = () => (visibleBars ? history.slice(-visibleBars) : history);
  let barShare = 1;   // share of the plot the bars take; the rest is kept for the future line ahead
  const drawChart = () => {
    if (!chart.clientWidth) return;   // chart tab hidden: drawn when it is shown
    const period = periodBars();
    const shown = sliceWindow(period, zoom);
    const latestShown = shown.length > 0 && shown[shown.length - 1] === history[history.length - 1];   // the channel is drawn on only from the latest bar
    const futureLine = latestShown && hasFutureLine ? lineAhead(detail.future_line_ahead, shown.length) : [];
    const drawnPlot = showFakePlot && chartMode === "candles" ? shownPlot(shown, fakePlot) : null;
    const plotSlots = fakePlotFuture(drawnPlot, shown.length, chart.clientWidth - PLOT_MARGIN.left - PLOT_MARGIN.right);
    barShare = shown.length / ((shown.length + Math.max(futureLine.length, plotSlots)) || 1);
    const drawn = renderChart(chart, shown, chartMode, fullView ? fullHeight() : undefined,
      { zones, futureLine, fakePlot: drawnPlot, future: latestShown ? CHANNEL_AHEAD * (twoHourChart ? TWO_HOUR_BARS_PER_DAY : 1) : 0 });
    legend.replaceChildren(...legendItems(drawn, drawnChannel ? drawnChannel.legend : null, hasSwingLabels, twoHourChart, twoHourChart || (!descDrawn && chartEntries.size > 0), { zones: hasZones, fakeZones: zones.some((zone) => isFakeZone(zone) && inWindow(zone, shown)), fakePlot: drawnPlot !== null, final: hasFinal, futureLine: hasFutureLine }));  // matches what was drawn, e.g. line when OHLC is missing
    const zoomed = fitWindow(zoom, period.length).count < period.length;
    zoomInfo.textContent = zoomed
      ? `${shown.length} of ${period.length} ${twoHourChart ? "2-hour bars" : "days"} · drag to move, wheel to zoom`
      : `${twoHourChart ? "2-hour bars · " : ""}Wheel or + to zoom in`;
  };
  const setZoom = (view) => {
    zoom = view;
    drawChart();
  };
  const zoomBy = (factor) => setZoom(zoomWindow(zoom, periodBars().length, factor, 1));   // keep the latest day
  const stopZoom = attachZoom(chart, () => ({
    view: zoom, total: periodBars().length, plotLeft: PLOT_MARGIN.left,
    plotWidth: (chart.clientWidth - PLOT_MARGIN.left - PLOT_MARGIN.right) * barShare,
  }), setZoom);
  const zoomButtons = el("div", { class: "ranges zoom", role: "group", "aria-label": "Zoom the chart" }, [
    el("button", { type: "button", text: "−", title: "Zoom out", "aria-label": "Zoom out", onclick: () => zoomBy(1 / ZOOM_STEP) }),
    el("button", { type: "button", text: "+", title: "Zoom in", "aria-label": "Zoom in", onclick: () => zoomBy(ZOOM_STEP) }),
    el("button", { type: "button", text: "Reset", title: "Show the whole period", onclick: () => setZoom(null) }),
  ]);
  // The chart view is moved to <body> while it is full: the detail pane is a transformed sheet on phones,
  // and a fixed element inside it would only cover the sheet. The browser's own full screen is asked for
  // on top of that; where it is refused (iPhone, some embedded pages) the view still fills the window.
  const fullButton = el("button", { type: "button", class: "full-view-button" });
  const placeholder = document.createComment("chart view");
  const nativeFull = () => document.fullscreenElement || document.webkitFullscreenElement;
  const showFullState = () => {
    fullButton.textContent = fullView ? "Exit full view" : "Full view";
    fullButton.title = fullView ? "Back to the stock page (Esc)" : "Open the chart on the full screen";
    fullButton.setAttribute("aria-pressed", String(fullView));
  };
  const setFullView = (on) => {
    if (on === fullView) return;
    fullView = on;
    if (on) {
      chartView.replaceWith(placeholder);
      document.body.append(chartView);
    } else {
      placeholder.replaceWith(chartView);
    }
    chartView.classList.toggle("full", on);
    document.body.classList.toggle("chart-full-open", on);
    showFullState();
    drawChart();
  };
  const toggleFullView = () => {
    const on = !fullView;
    setFullView(on);
    const root = document.documentElement;
    const request = root.requestFullscreen || root.webkitRequestFullscreen;
    const leave = document.exitFullscreen || document.webkitExitFullscreen;
    try {
      const done = on ? (request && !nativeFull() ? request.call(root) : null) : (leave && nativeFull() ? leave.call(document) : null);
      if (done && done.catch) done.catch(() => {});   // refused: the view already fills the window
    } catch {
      // older browsers throw instead of rejecting; same fallback
    }
  };
  const onFullscreenChange = () => {
    if (!nativeFull() && fullView) setFullView(false);   // left with Esc or the browser's own button
    else drawChart();                                    // the screen size changed
  };
  const onKey = (event) => {
    if (event.key === "Escape" && fullView && !nativeFull()) setFullView(false);
  };
  const onResize = () => { if (fullView) drawChart(); };
  fullButton.addEventListener("click", toggleFullView);
  document.addEventListener("fullscreenchange", onFullscreenChange);
  document.addEventListener("webkitfullscreenchange", onFullscreenChange);
  document.addEventListener("keydown", onKey);
  window.addEventListener("resize", onResize);
  showFullState();
  if (fakePlot) {
    const stepsButton = el("button", { type: "button", text: "Fake steps", title: "Show or hide how the Fake zone was calculated", "aria-pressed": "true",
      onclick: () => {
        showFakePlot = !showFakePlot;
        stepsButton.setAttribute("aria-pressed", String(showFakePlot));
        drawChart();
      } });
    zoomButtons.append(stepsButton);
  }
  zoomButtons.append(fullButton);

  const news = getNews ? createStockNews(() => getNews(summary.ticker), () => tabs.open("news")) : null;
  const tabs = tabbed([
    { id: "overview", label: "Overview", body: el("div", {}, [
      el("div", { class: `facts facts-${final ? final.kind : "none"}` },
        finalFacts(final, summary).map((text) => el("p", { text, title: FINAL_TITLE }))),
      indicators(summary),
      news && news.overview,
    ]) },
    { id: "news", label: "News", body: news && news.tab },
    { id: "chart", label: "Chart", onShow: () => drawChart(), body: (() => {
      controls.append(legend, el("div", { class: "pickers" }, [
        picker(MODES, DEFAULT_MODE === "candles" ? "Candles" : "Line", "Chart type", (option) => {
          chartMode = option.mode;
          drawChart();
        }),
        picker(ranges, defaultRange, "Chart period", (option) => {
          visibleBars = option.bars;
          setZoom(null);   // a new period starts unzoomed
        }),
        zoomButtons,
      ]));
      chartView.append(controls, el("div", { class: "chart-card" }, [chart, zoomInfo]));
      return el("div", {}, [chartView]);
    })() },
    { id: "swings2h", label: "Swings 2h",
      body: swingSection(summary, detail[SWING_FRAMES.twoHour.swingsKey], SWING_FRAMES.twoHour, detail[SWING_FRAMES.twoHour.barsKey]) },
    { id: "swings1d", label: "Swings 1D", body: swingSection(summary, detail[SWING_FRAMES.daily.swingsKey], SWING_FRAMES.daily, detail[SWING_FRAMES.daily.barsKey]) },
    { id: "sessions", label: `Last ${recent.length} sessions`, body: el("div", { class: "table-wrap" }, [table]) },
  ], hiddenTabs);

  panel.replaceChildren(
    el("div", { class: "detail-head" }, [
      el("div", {}, [
        el("div", { class: "detail-title" }, [
          el("h2", { text: summary.ticker }),
          final ? finalBadge(final) : null,
          tradingViewButton(summary.ticker),
        ]),
        subtitle ? el("p", { class: "detail-name", text: subtitle }) : null,
      ]),
      el("div", { class: "hero" }, [
        el("div", { class: "hero-value", text: formatPrice(summary.close) }),
        el("div", { class: signClass(summary.pct_change), text: formatPercent(summary.pct_change) }),
        el("div", { class: "dim", text: `Close on ${formatDate(summary.date, true)}` }),
      ]),
    ]),
    tabs.bar,
    ...tabs.panels,
  );
  renderTable(table, { rows: recent, columns: HISTORY_COLUMNS });
  drawChart();

  let lastWidth = chart.clientWidth;
  const observer = new ResizeObserver(() => {
    if (Math.abs(chart.clientWidth - lastWidth) < 2) return;
    lastWidth = chart.clientWidth;
    drawChart();
  });
  observer.observe(chart);
  return () => {
    observer.disconnect();
    stopZoom();
    // leave the full view with the stock: the chart must not stay over the page
    if (fullView && nativeFull()) (document.exitFullscreen || document.webkitExitFullscreen)?.call(document)?.catch?.(() => {});
    chartView.remove();
    document.body.classList.remove("chart-full-open");
    document.removeEventListener("fullscreenchange", onFullscreenChange);
    document.removeEventListener("webkitfullscreenchange", onFullscreenChange);
    document.removeEventListener("keydown", onKey);
    window.removeEventListener("resize", onResize);
  };
}
