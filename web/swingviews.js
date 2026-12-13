/** Swing lists: TBC Zone Entry, traps, LL then HH, LH breakout, the entry sequence, pullback. */
import { TICKER, CLOSE, CHANGE, RSI, CAP, PB, days, SWING_NOTE, withinBars } from "./columns.js";
import { DASH, formatAngle, formatBarTime, formatDate, formatPercent, formatPrice, isNumber } from "./format.js";

const BEFORE_ENTRY_MAX_BARS = 12;  // TBC Zone Entry (2h): only HHs at most this many 2-hour bars old
const ENTRY_FIRED_MIN_LL = 4;           // TBC Zone Entry 5+LL (1D): only stocks with more lower lows than this before the HH
const BEFORE_ENTRY_MAX_SESSIONS = 15;   // TBC Zone Entry (1D): HHs at most this many daily bars (sessions) old
const LL_HH_MAX_BARS = 12;         // 3 LL -> HH and 4 LL -> HH lists: same idea, a wider window
const LH_BREAKOUT_MAX_BARS = 3;    // LH breakout list: only fresh breakouts
const ANG_LL_LL = { key: "ang_ll_ll", label: "LL→LL", type: "angle", title: "Angle of the latest LL low to the next LL low (% change vs bars)" };
const ANG_LL_HL = { key: "ang_ll_hl", label: "LL→HL", type: "angle", title: "Angle of the latest LL low to the HL low, when an HH followed" };
// The trap rules of stock_entry/zone_traps.py, in words.
const TRAP_RULES = " Rules, on the swings since the previous HH: (1) 3 or more LHs, an LH breakout, then a close above the High of the 3rd LH candle back, before the HH; (2) 3 or more of the LHs were HHs before the clean-up; (3) after the LH breakout, a close above the High of the previous HH candle (also after this HH, until a next HH forms); (4) two LLs more than 50 days apart; (5) after the HH an HL formed and a later close is below that HL's close; (6) an HL between the last LL and the HH (the HH is the second leg up, a late signal).";
// The "Zone Entry traps" list is hidden (HIDDEN_VIEWS), so the hint names the rules itself.
const TRAP_NOTE = ` Setups that break a trap rule are left out.${TRAP_RULES}`;
export const PATTERN_FILTERS = [
  { id: "all", label: "All" }, { id: "3LL-HH", label: "3LL-HH" },
  { id: "4LL-HH", label: "4LL-HH" },
];
const LL_COUNTS = [3, 4];
// Swing fields of daily bars carry this prefix in a scan row (d1_before_entry_at, ...).
export const DAILY = "d1_";
const DAILY_SWING_NOTE = " Labels are confirmed 5 sessions after the pivot, and an HH can still turn into LH if price later closes below the previous LL.";

// Each swing signal is one chip; a 2 hours / 1 day switch picks which bars it reads.
export const TIMEFRAMES = [
  {
    id: "2h", label: "2 hours", short: "2h", prefix: "", timeType: "bartime", format: formatBarTime,
    barWord: "two-hour", candle: "2-hour candle", note: SWING_NOTE,
    barsTitle: "2-hour bars since the record (about 4 per session)",
  },
  {
    id: "1d", label: "1 day", short: "1D", prefix: DAILY, timeType: "date", format: formatDate,
    barWord: "daily", candle: "daily candle", note: DAILY_SWING_NOTE,
    barsTitle: "Sessions since the record",
  },
];
const DEFAULT_TIMEFRAME = "2h";   // the timeframe whose view ids carry no suffix ("before", not "before1d")
const ALL_TIMEFRAMES = "all";   // the "All" switch: the 2-hour and the daily list together, one row per stock and timeframe
export const START_TIMEFRAME = "1d";   // the switch position the page opens with: 1 day
export const TIMEFRAME_OPTIONS = [{ id: ALL_TIMEFRAMES, label: "All" }, ...TIMEFRAMES];
export const TF_COLUMN = { key: "tf_label", label: "Timeframe", type: "text", title: "Bars the signal was found on: 2h or 1D" };

const patternText = (row, prefix = "") => row[`${prefix}before_entry_pattern`] || `${row[`${prefix}before_entry_ll`] ?? "?"} LL (other)`;

/** Fields every swing view of one timeframe shares: id, chip, key helper, the timeframe switch. */
const swingBase = (group, chip, tf) => ({
  id: tf.id === DEFAULT_TIMEFRAME ? group : `${group}1d`, group, tf: tf.id, chip, mark: null,
  needsKey: `${tf.prefix}swing_bars`, prefix: tf.prefix,
});
const barsColumn = (key, tf) => ({ key, label: "Bars ago", type: "int", title: tf.barsTitle });
const angleColumns = (tf, both = true) => [{ ...ANG_LL_LL, key: `${tf.prefix}ang_ll_ll` },
  ...(both ? [{ ...ANG_LL_HL, key: `${tf.prefix}ang_ll_hl` }] : [])];

/** TBC Zone Entry: a clean HH that completes a 3LL-HH or 4LL-HH pattern. */
const beforeEntryView = (tf) => {
  const key = (name) => `${tf.prefix}${name}`;
  const maxBars = tf.prefix === DAILY ? BEFORE_ENTRY_MAX_SESSIONS : BEFORE_ENTRY_MAX_BARS;
  return {
    ...swingBase("before", "TBC Zone Entry (3LL & 4LL)", tf), label: `TBC Zone Entry (3LL & 4LL) (${tf.short})`,
    patternMatch: (row, id) => id === "all" || row[key("before_entry_pattern")] === id,
    note: (row) => `TBC Zone Entry ${tf.format(row[key("before_entry_at")])} · ${patternText(row, tf.prefix)} · LL→HL ${formatAngle(row[key("ang_ll_hl")])}`,
    hint: `TBC Zone Entry (the notebook's Final = "Before Entry"): a higher high (HH) that survived the clean-up (${tf.barWord} bars). Only HHs that complete a 3LL-HH or 4LL-HH pattern (3 or 4 lower lows before it), from the last ${maxBars} ${tf.barWord} bars. Stocks at a new closing high (latest close ≥ every close of the last 500 daily candles) get no swing analysis and are not listed.${tf.prefix === DAILY ? TRAP_NOTE : ""}${tf.note}`,
    filter: (row) => Boolean(row[key("before_entry_pattern")])   // 3LL-HH or 4LL-HH only
      && withinBars(row[key("before_entry_bars")], maxBars)
      && !row[key("before_entry_trap")],   // trap rules (1D only; stock_entry/zone_traps.py): listed under "Zone Entry traps"
    columns: [TICKER, { key: key("before_entry_at"), label: "Zone entry", type: tf.timeType },
      barsColumn(key("before_entry_bars"), tf),
      // Change % of the Zone entry HH on this timeframe's swings (HH close vs the close of the last LH before it)
      { key: key("before_entry_change_pct"), label: "Change %", type: "pct",
        title: `Change % of the Zone entry HH (${tf.short} swings): (HH close - last LH close) / last LH close` },
      PB,
      { key: key("before_entry_pattern"), label: "Pattern", type: "pattern", llKey: key("before_entry_ll"), title: "Lower lows since the previous HH: 3LL-HH, 4LL-HH or other" },
      { key: key("before_entry_close"), label: "HH close", type: "price" }, CLOSE,
      ...angleColumns(tf)],
    sort: { key: key("before_entry_change_pct"), dir: "desc" },   // biggest HH-over-LH move first
  };
};

// Pullback in an uptrend (stock_entry/pullback.py): the numbers below are that module's constants, in words.
export const PULLBACK_VIEW = {
  id: "pullback", label: "Pullback in Uptrend (1D)", mark: null, needsKey: "pullback",
  chip: "Pullback in Uptrend (1D)",
  note: (row) => `${row.pullback_state}${row.pullback_turn_date ? ` since ${formatDate(row.pullback_turn_date)}` : ""} · ${formatPercent(row.pullback_dip_pct)} from the close of ${formatDate(row.pullback_high_date)} · up ${formatPercent(row.pullback_gain_pct)} in 120 sessions`,
  hint: "Strong stocks in an uptrend that dipped. On the latest daily bar: the 50-day average close is above the 200-day one and above its own value 20 sessions ago, "
    + "the close is above the 200-day average and 30% or more above the close 120 sessions ago, "
    + "the close is 8% to 20% under the highest close of the last 20 sessions, and the stock trades 10 crore rupees or more a day (20-session average). "
    + "State: Turning up = the latest two closes were both up; Dipping = not yet. Turned up on = the day of the second up close of that run of up closes. "
    + "In a backtest on the stored daily bars (Sep 2025 to Oct 2026, buy at the next open, hold 20 sessions) these setups gained about one point more than the average stock and fewer than half of them won: "
    + "a list to research, not a buy signal. Sorted by the day the stock turned up, newest first; stocks still dipping come last.",
  filter: (row) => row.pullback === true,
  columns: [TICKER,
    { key: "pullback_state", label: "State", type: "text", title: "Turning up: the latest two closes were both up. Dipping: not yet" },
    { key: "pullback_turn_date", label: "Turned up on", type: "dateyear", title: "The day the stock turned up: the second up close of the run of up closes that reaches the latest day. Empty while Dipping" },
    { key: "pullback_dip_pct", label: "Dip", type: "pct", title: "Latest close against the highest close of the last 20 sessions" },
    { key: "pullback_high_date", label: "High on", type: "date", title: "Day of that highest close" },
    { key: "pullback_high_close", label: "High close", type: "price" },
    CLOSE,
    { key: "pullback_ma50_pct", label: "vs 50-day", type: "pct", title: "Latest close against the 50-day average close" },
    { key: "pullback_gain_pct", label: "120-session gain", type: "pct", title: "Latest close against the close 120 sessions ago" },
    { key: "pullback_turnover_cr", label: "Turnover (Cr)", type: "num2", title: "Average of close × volume of the last 20 sessions, in crore rupees a day" },
    RSI, CAP],
  sort: { key: "pullback_turn_date", dir: "desc" },   // newest turn first; stocks still dipping go last
};
const FINAL_ENTRIES = ["Entry1", "Entry2"];   // stock_entry/swings.py final_status
const firedEntry = (final) => typeof final === "string" && FINAL_ENTRIES.some((name) => final.split(", ").includes(name));
/** TBC Zone Entry 5+LL: the Zone Entry conditions with more than 4 LLs, and an Entry1 / Entry2 fired after the HH. */
export const ENTRY_FIRED_VIEW = {
  id: "fired", label: "TBC Zone Entry 5+LL (1D)", mark: null, needsKey: `${DAILY}swing_bars`, prefix: DAILY,
  chip: "TBC Zone Entry 5+LL (1D)",
  note: (row) => `${row[`${DAILY}final`]} on ${formatDate(row[`${DAILY}final_at`])}`,
  hint: `Stocks whose latest Final status on daily bars is Entry1 or Entry2 (the chip at the top of a stock's page), under the conditions of TBC Zone Entry (1D) but with more lower lows. `
    + "Entry1 = first 3-rule candle (higher high, higher low, close above the previous high) once the HH that followed an LH breakout is confirmed. "
    + "Entry2 = first 3-rule candle after LH, HH, HL, HH that closes below that last HH's close. "
    + `Conditions: more than ${ENTRY_FIRED_MIN_LL} lower lows before the latest daily HH (5 LL or more; the 3LL-HH / 4LL-HH setups are in TBC Zone Entry), that HH from the last ${BEFORE_ENTRY_MAX_SESSIONS} sessions, the entry on or after it, and no trap rule broken.${TRAP_RULES} `
    + "A later HH after a breakout or a new LH breakout replaces the status, and the stock leaves the list.",
  // The conditions of TBC Zone Entry (1D) with more LLs: an HH from the last sessions, no trap rule broken;
  // plus an entry fired on or after that HH.
  filter: (row) => firedEntry(row[`${DAILY}final`])
    && isNumber(row[`${DAILY}before_entry_ll`]) && row[`${DAILY}before_entry_ll`] > ENTRY_FIRED_MIN_LL
    && withinBars(row[`${DAILY}before_entry_bars`], BEFORE_ENTRY_MAX_SESSIONS)
    && withinBars(row[`${DAILY}final_bars`], row[`${DAILY}before_entry_bars`])
    && !row[`${DAILY}before_entry_trap`],
  columns: [TICKER,
    { key: `${DAILY}final`, label: "Final", type: "text", title: "Final status of the daily bars: Entry1, Entry2 or both on the same day" },
    { key: `${DAILY}final_at`, label: "Entry day", type: "date" },
    { key: `${DAILY}final_bars`, label: "Sessions ago", type: "int", title: "Daily bars since the entry candle (0 = the latest day)" },
    { key: `${DAILY}before_entry_pattern`, label: "Pattern", type: "pattern", llKey: `${DAILY}before_entry_ll`,
      title: "Lower lows between the previous HH and the latest daily HH" },
    RSI],
  sort: { key: `${DAILY}final_bars`, dir: "asc" },
};

/** Zone Entry traps: the 3LL-HH / 4LL-HH setups the trap rules took out of TBC Zone Entry (daily bars only). */
const zoneTrapView = (tf) => {
  const key = (name) => `${tf.prefix}${name}`;
  const maxBars = tf.prefix === DAILY ? BEFORE_ENTRY_MAX_SESSIONS : BEFORE_ENTRY_MAX_BARS;
  return {
    ...swingBase("trap", "Zone Entry traps", tf), label: `Zone Entry traps (${tf.short})`,
    patternMatch: (row, id) => id === "all" || row[key("before_entry_pattern")] === id,
    note: (row) => `Ignored: ${row[key("before_entry_trap")]}`,
    hint: `3LL-HH / 4LL-HH setups left out of TBC Zone Entry by a trap rule. The rules are checked on daily bars only, so the 2-hour list is empty.${TRAP_RULES}`,
    filter: (row) => Boolean(row[key("before_entry_pattern")]) && withinBars(row[key("before_entry_bars")], maxBars)
      && Boolean(row[key("before_entry_trap")]),
    columns: [TICKER, { key: key("before_entry_at"), label: "Zone entry", type: tf.timeType },
      barsColumn(key("before_entry_bars"), tf),
      { key: key("before_entry_trap"), label: "Ignored because", type: "text", title: "The trap rules this setup breaks" },
      { key: key("before_entry_pattern"), label: "Pattern", type: "pattern", llKey: key("before_entry_ll") },
      { key: key("before_entry_close"), label: "HH close", type: "price" }, CLOSE],
    sort: { key: key("before_entry_at"), dir: "desc" },
  };
};

/** 3 or 4 LL then HH in one list: the latest of the two (fields added by withLlHh). */
const llThenHhView = (tf) => {
  const key = (name) => `${tf.prefix}${name}`;
  const inWindow = (row, count) => withinBars(row[key(`ll${count}_hh_bars`)], LL_HH_MAX_BARS);
  return {
    ...swingBase("llhh", "LL → HH", tf), label: `3 / 4 LL then HH (${tf.short})`,
    patternMatch: (row, id) => id === "all" || LL_COUNTS.some((count) => id === `${count}LL-HH` && inWindow(row, count)),
    note: (row) => `HH ${tf.format(row[key("llhh_at")])} after ${row[key("llhh_count")]} lower lows · LL→LL ${formatAngle(row[key("ang_ll_ll")])}`,
    hint: `Exactly 3 or 4 lower lows (LL) since the previous higher high, then a new HH (${tf.barWord} bars), in the last ${LL_HH_MAX_BARS} ${tf.barWord} bars. Use 3LL-HH / 4LL-HH to see one count.${tf.note}`,
    filter: (row) => LL_COUNTS.some((count) => inWindow(row, count)),
    columns: [TICKER, { key: key("llhh_at"), label: "HH bar", type: tf.timeType }, barsColumn(key("llhh_bars"), tf),
      { key: key("llhh_pattern"), label: "Pattern", type: "pattern", title: "Lower lows since the previous HH" },
      CLOSE, CHANGE, ...angleColumns(tf)],
    sort: { key: key("llhh_at"), dir: "desc" },
  };
};

/** LH breakout: after 3+ LLs or LHs, the first close above the last LH high. */
const lhBreakoutView = (tf) => {
  const key = (name) => `${tf.prefix}${name}`;
  return {
    ...swingBase("lhbreak", "LH breakout", tf), label: `LH breakout (${tf.short})`,
    note: (row) => `Closed above LH high ${formatPrice(row[key("lh_breakout_level")])} on ${tf.format(row[key("lh_breakout_at")])}`,
    hint: `3 or more LLs or LHs since the last HH, then a ${tf.candle} closed above the high of the last LH, in the last ${LH_BREAKOUT_MAX_BARS} ${tf.barWord} bars.${tf.note}`,
    filter: (row) => withinBars(row[key("lh_breakout_bars")], LH_BREAKOUT_MAX_BARS),
    columns: [TICKER, { key: key("lh_breakout_at"), label: "Breakout bar", type: tf.timeType },
      barsColumn(key("lh_breakout_bars"), tf),
      { key: key("lh_breakout_level"), label: "LH high", type: "price", title: "High of the last LH that the close broke" },
      CLOSE, CHANGE, ...angleColumns(tf, false)],
    sort: { key: key("lh_breakout_at"), dir: "desc" },
  };
};

// The "i" next to the Stage column of TBC Zone Entry Sequence: what each stage means.
const STAGE_INFO = {
  label: "What the stages mean",
  title: "Stage: how far the stock is in the sequence LH → HH → HL → HH",
  columns: ["Stage", "Latest Clean labels", "Meaning"],
  rows: [
    ["HH1", "LH, HH", "A higher high has formed right after a lower high. This is the start of the sequence; nothing to act on yet."],
    ["HL1", "LH, HH, HL", "A higher low followed. The stock is now waiting for an Entry 1 candle."],
    ["Entry 1 fired", "LH, HH, HL", "Same labels as HL1, and a 3-rule candle has already appeared since the HL was confirmed."],
    ["HH2", "LH, HH, HL, HH", "A second higher high followed. The stock is now waiting for an Entry 2 candle."],
    ["Entry 2 fired", "LH, HH, HL, HH", "Same labels as HH2, and the Entry 2 candle has already appeared."],
  ],
};

/** TBC Zone Entry Sequence: stocks in an LH → HH → HL → HH sequence right now, by stage (2-hour or daily bars). */
export const zoneEntry2View = (tf) => {
  const key = (name) => `${tf.prefix}${name}`;
  return {
    ...swingBase("hhhl", "TBC Zone Entry Sequence", tf), label: `TBC Zone Entry Sequence (${tf.short})`,
    note: (row) => `Stage: ${row[key("hhhl_status")] || DASH}${row[key("hhhl_noticed")] ? ` · noticed ${tf.format(row[key("hhhl_noticed")])}` : ""}`,
    hint: `Stocks in an LH → HH → HL → HH sequence right now (Clean labels in a row, ${tf.barWord} bars), by stage: HH1 (LH, HH), HL1, HH2, or an entry already fired. `
      + "Entry 1 (assumed rule) = first 3-rule candle after HL1 is confirmed; Entry 2 = first 3-rule candle after HH2 is confirmed that closes below HH2's close. "
      + "The Results tab shows how these entries did in the past.",
    filter: (row) => Boolean(row[key("hhhl_status")]),
    columns: [TICKER, { key: key("hhhl_status"), label: "Stage", type: "text", info: STAGE_INFO },
      { key: key("hhhl_noticed"), label: "Noticed", type: tf.timeType,
        title: `The ${tf.candle} on which the stock first showed its current stage` },
      CAP, CLOSE, CHANGE, RSI],
    sort: { key: key("hhhl_rank"), dir: "desc" },
  };
};

/** A scan row as one timeframe's hit in an "All" list: that timeframe's swing fields without prefix, plus tf_label. */
function asTimeframe(row, tf) {
  if (!tf.prefix) return { ...row, tf_label: tf.short, source_row: row };
  const own = Object.entries(row).filter(([name]) => name.startsWith(tf.prefix))
    .map(([name, value]) => [name.slice(tf.prefix.length), value]);
  return { ...row, ...Object.fromEntries(own), tf_label: tf.short, source_row: row };
}

/** The "All" list of a swing signal: the rows of its 2-hour list and of its daily list, each marked with its timeframe. */
export const allTimeframesView = (make) => {
  const parts = TIMEFRAMES.map((tf) => ({ tf, view: make(tf) }));
  const base = parts[0].view;   // 2-hour view: its fields carry no prefix, as the rows of asTimeframe
  const [ticker, ...rest] = base.columns;
  const noteOf = new Map(parts.map(({ tf, view }) => [tf.short, view.note]));
  return {
    ...base, id: `${base.group}all`, tf: ALL_TIMEFRAMES, label: `${base.chip} (All)`,
    hint: `2 hours and 1 day together: a stock is listed once for each timeframe it qualifies on (see the Timeframe column). ${base.hint}`,
    rowsOf: (scanRows, dataDate) => parts.flatMap(({ tf, view }) => scanRows
      .filter((row) => view.filter(row, dataDate)).map((row) => asTimeframe(row, tf))),
    filter: (row, dataDate) => parts.some(({ view }) => view.filter(row, dataDate)),
    note: (row) => `${row.tf_label} · ${noteOf.get(row.tf_label)(row.source_row)}`,
    columns: [ticker, TF_COLUMN, ...rest.map((column) => (column.type === "bartime" ? { ...column, type: "swingtime" } : column))],
  };
};

const SWING_MAKERS = [beforeEntryView, zoneTrapView, llThenHhView, lhBreakoutView];
export const SWING_VIEWS = SWING_MAKERS.flatMap((make) => [...TIMEFRAMES.map((tf) => make(tf)), allTimeframesView(make)]);

/** The latest 3 LL or 4 LL then HH of one timeframe as llhh_* fields (null when there is none). */
function llHhFields(row, prefix) {
  const hits = LL_COUNTS
    .map((count) => ({ count, at: row[`${prefix}ll${count}_hh_at`], bars: row[`${prefix}ll${count}_hh_bars`] }))
    .filter((hit) => isNumber(hit.bars))
    .sort((a, b) => a.bars - b.bars);
  const latest = hits[0];
  return {
    [`${prefix}llhh_at`]: latest ? latest.at : null,
    [`${prefix}llhh_bars`]: latest ? latest.bars : null,
    [`${prefix}llhh_count`]: latest ? latest.count : null,
    [`${prefix}llhh_pattern`]: latest ? `${latest.count}LL-HH` : null,
  };
}

/** The scan with the combined LL → HH fields added to each row (a new object; the input is unchanged). */
export function withLlHh(scan) {
  if (!scan) return scan;
  return { ...scan, rows: scan.rows.map((row) => ({ ...row, ...llHhFields(row, ""), ...llHhFields(row, DAILY) })) };
}
