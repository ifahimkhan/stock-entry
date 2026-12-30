/** Parallel Channel lists (1 day and 2 hours) and the Tight Range entry columns. */
import { TICKER, CLOSE, CAP, PB, days } from "./columns.js";
import { formatBarTime, formatDate, formatPrice, isNumber } from "./format.js";

// Parallel channel (daily bars): same numbers as stock_entry/channel.py
const CHANNEL_RULE = "Parallel channel on daily bars: two parallel lines through swing points (pivots with 5 bars on each side). "
  + "The base line joins the last two swing lows (rising or flat) or swing highs (falling or flat); the parallel line passes through the farthest swing point on the other side, "
  + "and a second swing point must touch it. Channel: 30 or more trading days long, 3% to 20% wide, no bar outside the lines while it formed. "
  + "Position: 0% = on the lower line, 100% = on the upper line. A channel is kept once it is found: later swing points do not redraw it. It ends on a Breakout up (the first close above the upper line; listed for 5 trading days) "
  + "or a Breakdown (a close more than 2% below the lower line; listed on its own day only). A close under the lower line by less than 2% keeps the channel. "
  + "Descending channels have their own Breakout up (see the Descending tab).";
// Breakout of a falling channel: same number as LL_HIGH_BARS in stock_entry/channel.py
const DESCENDING_BREAKOUT = "Breakout up in a Descending channel: the latest daily close is above the highest High of the 4 candles just before the latest LL "
  + "(the Clean swing label of the Swings 1D table). It shows while the close stays above that level; Break on = the first day of that run. "
  + "A close above the upper line alone is not a breakout here (Where = Above upper line). "
  + "Breakdown is still a close more than 2% below the lower line.";
// The "i" button of the Where column: every value it can show. Same numbers as NEAR_LINE_PCT, BREAK_MAX_AGE, BREAKDOWN_MAX_AGE
// and LL_HIGH_BARS in stock_entry/channel.py.
const WHERE_POSITION = "Position = where the latest close sits between the two lines: 0% on the lower line, 100% on the upper line.";
const WHERE_INSIDE_ROWS = [
  ["Near lower line", "The close is inside the channel, in its lowest quarter (position 25% or less)."],
  ["Middle", "The close is inside the channel, between 25% and 75%."],
  ["Near upper line", "The close is inside the channel, in its top quarter (position 75% to 100%)."],
];
const WHERE_LINE_BREAKOUT = ["Breakout up", "The first daily close above the upper line. Listed for 5 trading days, then the channel is dropped."];
const WHERE_LL_BREAKOUT = ["Breakout up", "The latest daily close is above the highest High of the 4 candles just before the latest LL. "
  + "Shows for as long as the close stays above it; Break on is the first day of that run."];
const WHERE_ABOVE_UPPER = ["Above upper line", "The close is over the upper line (position above 100%) but not above the highest High of the 4 candles just before the latest LL, so it is not a breakout yet. "
  + "The channel is dropped 5 trading days after that close."];
const WHERE_BREAKDOWN = ["Breakdown", "A daily close more than 2% below the lower line. Listed on that day only: the next trading day the channel is dropped. A close under the line by less than 2% keeps the channel."];
const whereInfo = (title, rows, lines = []) => ({ label: "What the values of the Where column mean", title, lines: [WHERE_POSITION, ...lines], columns: ["Where", "Meaning"], rows });
const WHERE_INFO = {
  Descending: whereInfo("Where: Descending channel", [...WHERE_INSIDE_ROWS, WHERE_ABOVE_UPPER, WHERE_LL_BREAKOUT, WHERE_BREAKDOWN]),
  other: whereInfo("Where: Ascending / Horizontal channel", [...WHERE_INSIDE_ROWS, WHERE_LINE_BREAKOUT, WHERE_BREAKDOWN]),
  all: whereInfo("Where: all channels", [...WHERE_INSIDE_ROWS,
    ["Breakout up", "Ascending / Horizontal: the first daily close above the upper line, listed for 5 trading days. "
      + "Descending: the latest daily close is above the highest High of the 4 candles just before the latest LL."],
    ["Above upper line", "Descending only: the close is over the upper line but not above that High, so it is not a breakout yet."],
    WHERE_BREAKDOWN]),
};
const whereColumn = (kind) => ({ ...CHANNEL_COLUMNS[1], title: null, info: WHERE_INFO[kind] || WHERE_INFO.other });
// P-Final of a daily channel (Descending, Horizontal): the rule of the rising 2-hour channel, on daily bars.
const CHANNEL_P_FINAL_RULE = "P-Final: touches of the lower line are counted from the channel's first anchor to its break (a close above the upper line, or more than 2% below the lower line). "
  + "A touch is a day whose Low is in the lowest quarter of the channel (touch 2, Entry 1: within 10% of its width of the lower line); between two touches a day's High must reach the middle line. "
  + "Touch 2 = Entry 1, touch 3 = Entry 2, touch 4 = Entry 3 and so on, for as long as the channel is not broken.";
const CHANNEL_P_FINAL_INFO = {
  label: "What P-Final means", title: "P-Final: entries at the lower line of the channel",
  lines: ["Touches of the lower line are counted from the channel's first anchor, up to its break: a close above the upper line, or more than 2% below the lower line.",
    "A touch: a bar whose Low is in the lowest quarter of the channel (within 25% of its width of the lower line).",
    "Touch 2 (Entry 1) must come closer: Low within 10% of the channel width of the lower line. A bar that only reaches the lowest quarter is passed over.",
    "After a touch the price must cross the middle: a later bar's High at or above the middle line. Only then the next touch counts.",
    "Descending and Horizontal channels use daily bars, Ascending ones 2-hour bars."],
  columns: ["P-Final", "Meaning"],
  rows: [["Entry 1", "Touch 2 of the lower line (Low within 10% of the width)."], ["Entry 2", "Touch 3 of the lower line."],
    ["Entry 3, Entry 4, …", "Each later touch, for as long as the channel is not broken. The column shows the latest one."],
    ["\u2014", "No touch or only one so far."]],
};
// Hint column: the entry the price is coming close to (stock_entry/channel.py entry_hint; same numbers as HINT_EXTRA).
const MAX_HINT_ENTRY = 40;   // "E1 near" .. "E40 near": more entries than a channel of the looked-at bars can hold
const HINT_KINDS = Object.fromEntries(Array.from({ length: MAX_HINT_ENTRY }, (_, index) => [`E${index + 1} near`, "wait"]));
const HINT_TITLE = "E1 near, E2 near, …: the next touch of the lower line would be that entry and the latest bar's Low is close to it. "
  + "E1 near: Low within 25% of the channel width of the lower line (Entry 1 itself needs 10%). E2 near and later: within 40% (the entry needs 25%). "
  + "Only after the price crossed the middle line since the last touch, and only while the channel is not broken.";
// Every tab of the section shows the same columns: stock, Where, P-Final, Hint, Entry bar, P/B, Break on.
const CHANNEL_ENTRY_KEY = "channel_final_at";
const CHANNEL_COLUMNS = [TICKER,
  { key: "channel_zone", label: "Where", title: "Near lower line: position 25% or less. Near upper line: 75% or more. Above upper line: a falling channel closed over its upper line. Or the break of the channel" },
  { key: "channel_final", label: "P-Final", type: "text", info: CHANNEL_P_FINAL_INFO },
  { key: "channel_hint", label: "Hint", type: "badge", kinds: HINT_KINDS, title: HINT_TITLE },
  { key: CHANNEL_ENTRY_KEY, label: "Entry bar", type: "date", title: "Daily bar (the day) of the entry shown in P-Final" },
  PB,
  { key: "channel_break_date", label: "Break on", type: "date", title: "Day of the break: the first close above the upper line, or more than 2% below the lower line" }];
// ---- Ascending: built on 2-hour bars, with the entries at the lower line (stock_entry/channel_2h.py; fields ch2_*)
const ASCENDING = "Ascending";
export const ASCENDING_VIEW_ID = "channelascending";
const TWO_HOUR_BARS_PER_DAY = 4;
// Small caps are listed in this section only with a price-to-book of SMALL_CAP_MIN_PB or more (one without a
// P/B is left out too); Mid and Large caps keep the page's own P/B filter.
export const SMALL_CAP_MIN_PB = 4;
export const smallCapPbOk = (row) => row.cap_category !== "Small" || (isNumber(row.pb_ratio) && row.pb_ratio >= SMALL_CAP_MIN_PB);
const SMALL_CAP_RULE = ` Small caps are listed only with a P/B of ${SMALL_CAP_MIN_PB} or more.`;
const isTwoHourAscending = (row) => row.ch2_channel === true && smallCapPbOk(row);
const BREAKDOWN_ZONE = "Breakdown";   // same word as BREAKDOWN in stock_entry/channel.py
/** Rows of the Ascending tab: a channel that broke down is listed in the All tab only. */
const isListedAscending = (row) => isTwoHourAscending(row) && row.ch2_zone !== BREAKDOWN_ZONE;
/** Daily channels of the section: the daily Ascending ones are replaced by the 2-hour ones. */
const isDailyChannel = (row) => row.channel === true && row.channel_type !== ASCENDING && smallCapPbOk(row);
/** A scan row as its 2-hour rising channel, under the field names of the daily channel columns. */
const asTwoHourChannel = (row) => ({
  ...row, channel: true, channel_type: ASCENDING, channel_zone: row.ch2_zone, channel_position_pct: row.ch2_position_pct,
  channel_lower: row.ch2_lower, channel_upper: row.ch2_upper, channel_width_pct: row.ch2_width_pct, channel_slope_pct: row.ch2_slope_pct,
  channel_since: row.ch2_since, channel_days: Math.ceil(row.ch2_bars / TWO_HOUR_BARS_PER_DAY), channel_break_date: row.ch2_break_at,
  channel_breakout_level: null, source_row: row,
  channel_final: row.ch2_final, channel_final_at: row.ch2_final_at, channel_touches: row.ch2_touches, channel_hint: row.ch2_hint,
  channel_final_days: isNumber(row.ch2_final_bars) ? Math.floor(row.ch2_final_bars / TWO_HOUR_BARS_PER_DAY) : null,
});
/** Since / Break on of a list that holds 2-hour channels: a 2-hour bar or a day, whichever the value is. */
const barTimes = (column) => (column.type === "date" && column.key.startsWith("channel_") ? { ...column, type: "swingtime" } : column);
const ASCENDING_RULE = "Rising parallel channel on 2-hour bars: the lower line joins the last two swing lows (pivots with 5 bars on each side), "
  + "the upper line is parallel through the farthest swing high and a second swing high must touch it. "
  + "Channel: 40 or more 2-hour bars long, 3% to 20% wide, rising more than 0.3% of the price per day, no bar outside the lines while it formed. "
  + "A channel is kept once it is found: later swing points do not redraw it. "
  + "P-Final: touch 2 of the lower line is Entry 1, touch 3 is Entry 2, and so on until the channel breaks. A touch = a bar whose Low is in the lowest quarter of the channel (touch 2, Entry 1: within 10% of its width of the lower line); "
  + "between two touches a bar's High must reach the middle line. "
  + "Breakout up = the first close above the upper line, listed for 20 bars (5 sessions). "
  + "Channels that broke down (a close more than 2% below the lower line) are not listed here; they are in the All tab for one session (4 bars), then dropped. "
  + "Sorted by Entry bar, newest first.";
const P_FINAL_INFO = {
  label: "What P-Final means", title: "P-Final: entries at the lower line of the rising 2-hour channel",
  lines: ["Touches of the lower line are counted from the channel's first anchor.",
    "A touch: a 2-hour bar whose Low is in the lowest quarter of the channel (within 25% of its width of the lower line).",
    "Touch 2 (Entry 1) must come closer: Low within 10% of the channel width of the lower line. A bar that only reaches the lowest quarter is passed over.",
    "After a touch the price must cross the middle: a later bar's High at or above the middle line. Only then the next touch counts."],
  columns: ["P-Final", "Meaning"],
  rows: [["Entry 1", "Touch 2 of the lower line (Low within 10% of the width)."], ["Entry 2", "Touch 3 of the lower line."],
    ["Entry 3, Entry 4, …", "Each later touch, for as long as the channel is not broken. The column shows the latest one."],
    ["\u2014", "Only one touch so far."]],
};
const ASCENDING_WHERE_INFO = whereInfo("Where: Ascending channel (2-hour bars)", [...WHERE_INSIDE_ROWS,
  ["Breakout up", "The first 2-hour close above the upper line. Listed for 20 bars (5 sessions), then the channel is dropped."]]);
const ASCENDING_COLUMNS = [TICKER,
  { key: "ch2_zone", label: "Where", info: ASCENDING_WHERE_INFO },
  { key: "ch2_final", label: "P-Final", type: "text", info: P_FINAL_INFO },
  { key: "ch2_hint", label: "Hint", type: "badge", kinds: HINT_KINDS, title: HINT_TITLE },
  { key: "ch2_final_at", label: "Entry bar", type: "bartime", title: "2-hour bar of the entry shown in P-Final" },
  PB,
  { key: "ch2_break_at", label: "Break on", type: "bartime", title: "Bar of the break: the first close above the upper line, or more than 2% below the lower line" }];
export const ASCENDING_VIEW = {
  id: ASCENDING_VIEW_ID, label: "Parallel Channel (2h): Ascending", mark: null, needsKey: "ch2_channel",
  chip: "Parallel Channel (1D)", tabGroup: "channel", tabLabel: ASCENDING, tabOf: "channelall",
  note: (row) => `Rising 2h channel since ${formatBarTime(row.ch2_since)} \u00b7 ${row.ch2_zone}${row.ch2_final ? ` \u00b7 ${row.ch2_final} ${formatBarTime(row.ch2_final_at)}` : ""}`,
  hint: ASCENDING_RULE + SMALL_CAP_RULE,
  filter: isListedAscending,
  columns: ASCENDING_COLUMNS,
  sort: { key: "ch2_final_at", dir: "desc" },   // newest entry bar first; stocks without an entry go last
};
/** The entry column of a list that mixes daily and 2-hour channels: a day or a 2-hour bar. */
const asEntryBar = (column) => (column.key === CHANNEL_ENTRY_KEY
  ? { ...column, title: "Day (daily channel) or 2-hour bar (Ascending) of the entry shown in P-Final" } : column);
// First tab of the section (the one its chip opens): every channel, whatever its direction.
export const CHANNEL_ALL = {
  id: "channelall", label: "Parallel Channel (1D): All", mark: null, needsKey: "channel",
  chip: "Parallel Channel (1D)", tabGroup: "channel", tabLabel: "All",
  note: (row) => `${row.channel_type} channel since ${formatDate(row.channel_since)} \u00b7 ${row.channel_zone} \u00b7 ${formatPrice(row.channel_lower)} to ${formatPrice(row.channel_upper)}`,
  hint: `${CHANNEL_RULE} All: ascending, descending and horizontal channels together (the other tabs show one direction each). `
    + "Ascending channels are built on 2-hour bars (see the Ascending tab); for them Entry bar / Break on show the bar. "
    + `Sorted by Entry bar, newest first.${SMALL_CAP_RULE}`,
  rowsOf: (scanRows) => [...scanRows.filter(isDailyChannel), ...scanRows.filter(isTwoHourAscending).map(asTwoHourChannel)],
  filter: (row) => isDailyChannel(row) || isTwoHourAscending(row),
  columns: [CHANNEL_COLUMNS[0], whereColumn("all"), ...CHANNEL_COLUMNS.slice(2).map(barTimes).map(asEntryBar)],
  sort: { key: CHANNEL_ENTRY_KEY, dir: "desc" },   // newest entry first; channels without an entry go last
};
// Tabs of the stock page left out when it is opened from a list: each channel is drawn on one timeframe,
// so the swings of the other one are hidden (Ascending: 2-hour bars; Descending and Horizontal: daily bars).
export const HIDDEN_DETAIL_TABS = {
  [ASCENDING_VIEW_ID]: ["swings1d"], channeldescending: ["swings2h"], channelhorizontal: ["swings2h"],
  fired: ["swings2h"],   // TBC Zone Entry 5+LL is a daily list
  before: ["swings2h"], before1d: ["swings2h"], beforeall: ["swings2h"],   // TBC Zone Entry (3LL & 4LL), every timeframe
  hhhl: ["swings2h"], hhhl1d: ["swings2h"], hhhlall: ["swings2h"],   // TBC Zone Entry Sequence, every timeframe
  dch: ["swings2h"], dchentry: ["swings2h"], dchall: ["swings2h"], dchzone: ["swings2h"],   // High Liquidity is built on daily bars
  futureline: ["swings2h"], futureentry: ["swings2h"],                // Future Line (1D)
  falltight: ["swings2h"], falltightentry: ["swings2h"],                // TBC Strict (1D)
  mrizone: ["swings2h"], mrizonespv: ["swings2h"], mrizonepv: ["swings2h"],   // Near PV / SPV Zone: daily zones
  mrizonewk: ["swings2h"], mrizonewkspv: ["swings2h"], mrizonewkpv: ["swings2h"],   // ... and the weekly ones
  mrizonedw: ["swings2h"], mrizonedwspv: ["swings2h"], mrizonedwpv: ["swings2h"],   // ... and the daily zones inside a weekly one
};
// Where values a channel tab lists (a tab not named here lists every one); the All tab always lists all.
const CHANNEL_SHOWN_ZONES = { Horizontal: ["Near lower line", "Middle"] };
export const channelView = (kind) => ({
  id: `channel${kind.toLowerCase()}`, label: `Parallel Channel (1D): ${kind}`, mark: null, needsKey: "channel",
  chip: "Parallel Channel (1D)", tabGroup: "channel", tabLabel: kind, tabOf: CHANNEL_ALL.id,
  note: (row) => `${kind} channel since ${formatDate(row.channel_since)} · ${row.channel_zone} · ${formatPrice(row.channel_lower)} to ${formatPrice(row.channel_upper)}`,
  hint: `${CHANNEL_RULE} ${kind}: ${kind === "Horizontal" ? "the lines move less than 0.3% of the price per day" : `the lines ${kind === "Ascending" ? "rise" : "fall"} more than 0.3% of the price per day`}.`
    + (kind === "Descending" ? ` ${DESCENDING_BREAKOUT}` : "")
    + (CHANNEL_SHOWN_ZONES[kind] ? ` Only stocks whose Where is ${CHANNEL_SHOWN_ZONES[kind].join(" or ")} are listed; the others are in the All tab.` : "")
    + ` ${CHANNEL_P_FINAL_RULE} Sorted by Entry bar, newest first.${SMALL_CAP_RULE}`,
  filter: (row) => row.channel === true && row.channel_type === kind && smallCapPbOk(row)
    && (!CHANNEL_SHOWN_ZONES[kind] || CHANNEL_SHOWN_ZONES[kind].includes(row.channel_zone)),
  columns: [CHANNEL_COLUMNS[0], whereColumn(kind), ...CHANNEL_COLUMNS.slice(2)],
  sort: { key: CHANNEL_ENTRY_KEY, dir: "desc" },   // newest entry first; channels without an entry go last
});
export const entryColumns = (fall) => [TICKER,
  { key: "tight_entry_date", label: "Breakout", type: "date", title: "Day the close broke above the range" },
  { key: "tight_entry_days_ago", label: "Days ago", type: "int", title: "Trading days since the breakout (0 = the latest day)" },
  { key: "tight_entry_pct", label: "Breakout %", type: "pct", title: "Close of the breakout day against the base close of the range" },
  { key: "tight_entry_volume_x", label: "Volume ×", type: "num2", title: "Breakout day's volume as a multiple of the average volume of the days of the range" },
  { key: "tight_entry_range_days", label: "Range days", type: "int", title: "Length of the tight range before the breakout" },
  ...(fall ? [{ key: "tight_entry_fall_pct", label: "Fall", type: "pct", title: "Base close of the range against the highest close of the 20 trading days before it" }, PB] : []),
  { key: "tight_entry_base_close", label: "Base close", type: "price" },
  CLOSE, { key: "tight_entry_now_pct", label: "From base", type: "pct", title: "Latest close against the base close" }, CAP];
