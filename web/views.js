/** Every list of the page, in sidebar order: which rows it shows, its columns and default sort. */
import { ASCENDING_VIEW, CHANNEL_ALL, channelView, entryColumns } from "./channelviews.js";
import {
  RECENT_SESSIONS,
  MRI_SESSIONS,
  TICKER,
  SECTOR,
  CLOSE,
  CHANGE,
  CCI,
  RSI,
  CAP,
  ML_TOP,
  ML_MIN_RSI,
  MIN_PB,
  pbShown,
  PB,
  MARKET_CAP,
  DEBT,
  fixed,
  days,
  TIGHT_DAYS,
  TIGHT_PCT,
  FALL_DAYS,
  FALL_PCT,
  waitMomentum,
  WAIT_RULE,
  TIGHT_TABS,
  ENTRY_RULE,
} from "./columns.js";
import { DASH, formatDate, formatPercent, formatPrice, isNumber } from "./format.js";
import { emaRibbonViews } from "./emaribbon.js";
import { futureLineViews } from "./futureline.js";
import { gapUpViews } from "./gapup.js";
import { mriZoneViews } from "./mrizones.js";
import { sweepViews } from "./sweepviews.js";
import { descChannelViews } from "./descchannel.js";
import { DAILY, TIMEFRAMES, PULLBACK_VIEW, ENTRY_FIRED_VIEW, zoneEntry2View, allTimeframesView, SWING_VIEWS } from "./swingviews.js";

// Old bookmark ids, from when each timeframe and LL count had its own chip.
export const LEGACY_LINKS = {
  before1d: { list: "before1d" },
  ll3: { list: "llhh", pattern: "3LL-HH" }, ll4: { list: "llhh", pattern: "4LL-HH" },
  ll31d: { list: "llhh1d", pattern: "3LL-HH" }, ll41d: { list: "llhh1d", pattern: "4LL-HH" },
};

/** Each list: which rows it shows (given the latest market date), its columns and default sort. */
// Lists kept in the code but not shown as chips (turn one back on by removing its id here).
const HIDDEN_VIEWS = new Set(["recent", "cci", "spv", "pv", "llhh", "llhh1d", "llhhall", "tight", "tightentry",
  "trap", "trap1d", "trapall",   // Zone Entry traps: the list is hidden; the trapped setups still stay out of TBC Zone Entry
  "entry", "wait", "breakout", "screen",
  "lhbreak", "lhbreak1d", "lhbreakall"]);   // LH breakout: hidden; the breakout still shows in a stock's Final status
const ALL_VIEWS = [
  {
    id: "entry", label: "Entry today", mark: "entry",
    chip: "Entry today",
    note: (row) => (row.screens ? `Entry on the latest bar · also passes ${row.screens}` : "Entry on the latest bar: first up day after the pullback"),
    hint: "Reversal on the latest bar: first up day after a breakout and pullback.",
    filter: (row, dataDate) => row.status === "entry" && row.date === dataDate,
    columns: [TICKER, { key: "close", label: "Entry price", type: "price" }, CHANGE,
      { key: "screen_count", label: "Also passes", type: "screens" }, RSI, CCI],
    sort: { key: "screen_count", dir: "desc" },
  },
  {
    id: "recent", label: `Entries, last ${RECENT_SESSIONS} sessions`, mark: "entry",
    chip: `Entries (${RECENT_SESSIONS} sess)`,
    note: (row) => `Entry ${formatDate(row.last_entry_date)} at ${formatPrice(row.last_entry_price)}, ${formatPercent(row.since_entry_pct)} since`,
    hint: "Entry signals from the last few sessions and how price has moved since.",
    filter: (row) => row.last_entry_date !== null && row.sessions_since_entry < RECENT_SESSIONS,
    columns: [TICKER, { key: "last_entry_date", label: "Entry date", type: "date" },
      { key: "last_entry_price", label: "Entry price", type: "price" }, CLOSE,
      { key: "since_entry_pct", label: "Since entry", type: "pct" }],
    sort: { key: "last_entry_date", dir: "desc" },
  },
  {
    id: "wait", label: "Waiting", mark: "wait",
    chip: "Waiting",
    note: (row) => `Waiting ${days(row.wait_days)}, ${formatPercent(row.pullback_pct)} from breakout`,
    hint: "Breakout done, pullback running. The first up day becomes the entry: watch these.",
    filter: (row) => row.status === "wait",
    columns: [TICKER, SECTOR, CLOSE, CHANGE, { key: "wait_days", label: "Days waiting", type: "int" },
      { key: "pullback_pct", label: "From breakout", type: "pct" }],
    sort: { key: "wait_days", dir: "asc" },
  },
  {
    id: "breakout", label: "TBC Trigger Day", mark: "breakout",
    chip: "TBC Trigger Day",
    note: (row) => `Closed above the 4-day high of ${formatPrice(row.prev4_max_close)}`,
    hint: "Valid = True on the latest bar: up day closing above the previous 4-day high.",
    filter: (row, dataDate) => row.valid === true && row.date === dataDate,
    columns: [TICKER, SECTOR, CLOSE, CHANGE, { key: "prev4_max_close", label: "Prev 4-day high", type: "price" }],
    sort: { key: "pct_change", dir: "desc" },
  },
  {
    id: "cci", label: "CCI up-cross", mark: null, usesFundamentals: true,
    chip: "CCI up-cross",
    note: (row) => `CCI ${fixed(row.cci)} · RSI ${fixed(row.rsi)} · ATR ${fixed(row.atr_pct)}% (${row.volatility || DASH})`,
    hint: "CCI crossed above its EMA 9 today while CCI ≤ 0, close above EMA 7, gap ≥ 4, debt/equity ≤ 0.4.",
    filter: (row, dataDate) => row.cci_setup === true && row.date === dataDate,
    columns: [TICKER, CLOSE, CHANGE, CCI, { key: "cci_gap", label: "Above EMA", type: "num2" }, RSI,
      { key: "atr_pct", label: "ATR %", type: "num2" }, { key: "volatility", label: "Volatility", type: "text" }],
    sort: { key: "cci", dir: "asc" },
  },
  {
    id: "screen", label: "TBC 5-Day Breakout", mark: null, usesFundamentals: true,
    chip: "TBC 5-Day Breakout",
    note: (row) => `${row.cap_category || DASH} cap · debt/equity ${fixed(row.debt_to_equity)}${row.top_pick ? " · Top pick" : ""}`,
    hint: "Close above the previous 5 closes, CCI above its EMA (gap ≥ 2, CCI ≤ 100), RSI ≥ 40, 3-rule candle, close above EMA 7, debt/equity ≤ 0.3. Top pick: small cap, RSI ≥ 45, CCI ≤ 0, debt/equity ≤ 0.2.",
    filter: (row, dataDate) => row.breakout_setup === true && row.date === dataDate,
    columns: [TICKER, CLOSE, CCI, RSI, CAP, MARKET_CAP, DEBT,
      { key: "top_pick", label: "Top pick", type: "flag" }, { key: "status", label: "Entry status", type: "status" }],
    sort: { key: "market_cap_cr", dir: "desc" },
  },
  {
    id: "spv", label: "MRI SPV", mark: null, needsKey: "spv_position",
    chip: "MRI SPV",
    note: (row) => `SPV ${formatDate(row.spv_date)} · LTP ${(row.spv_position || DASH).toLowerCase()} (${fixed(row.spv_distance_pct)}%)`,
    hint: `Bullish SPV from the MRI Scan indicator, confirmed in the last ${MRI_SESSIONS} sessions and still active: an order block candle that starts a fair value gap after an internal structure break up. Active = price has not traded below the SPV low.`,
    filter: (row) => isNumber(row.spv_sessions) && row.spv_sessions < MRI_SESSIONS,
    columns: [TICKER, { key: "spv_date", label: "SPV candle", type: "date" }, CLOSE,
      { key: "spv_position", label: "LTP is", type: "text", title: "Last price against the SPV candle's range" },
      { key: "spv_distance_pct", label: "By %", type: "num2", title: "Distance of the last price from the SPV range, as % of price" },
      { key: "spv_low", label: "SPV low", type: "price", title: "SPV stays active while price does not trade below this" }],
    sort: { key: "spv_distance_pct", dir: "asc" },
  },
  {
    id: "pv", label: "MRI PV", mark: null, needsKey: "spv_position",
    chip: "MRI PV",
    note: (row) => `PV ${formatDate(row.pv_date)} · trend ${row.smc_trend || DASH}`,
    hint: `Bullish PV from the MRI Scan indicator, confirmed in the last ${MRI_SESSIONS} sessions: the first fair value gap candle after the order block of an internal structure break up.`,
    filter: (row) => row.pv_kind === "PV bull" && isNumber(row.pv_sessions) && row.pv_sessions < MRI_SESSIONS,
    columns: [TICKER, { key: "pv_date", label: "PV candle", type: "date" }, CLOSE, CHANGE,
      { key: "smc_trend", label: "Trend", type: "text", title: "Internal structure: direction of the last BOS / CHoCH" },
      { key: "pv_high", label: "PV high", type: "price" }, { key: "pv_low", label: "PV low", type: "price" }],
    sort: { key: "pv_date", dir: "desc" },
  },
  ...SWING_VIEWS,
  ...TIMEFRAMES.map((tf) => zoneEntry2View(tf)), allTimeframesView(zoneEntry2View),
  {
    id: "tight", label: `Tight Range (${TIGHT_DAYS} days, ±${TIGHT_PCT}%)`, mark: null, needsKey: "tight_range",
    chip: "Tight Range", tabGroup: "tight", tabLabel: TIGHT_TABS,
    note: (row) => `${row.tight_days} days within ±${TIGHT_PCT}% of ${formatPrice(row.tight_base_close)} (${formatDate(row.tight_base_date)})`,
    hint: `The close has stayed within ±${TIGHT_PCT}% of a base close for ${TIGHT_DAYS} or more trading days in a row, up to the latest day (daily bars). `
      + "The base is the close of the first day of the run. Days = length of the run, base day included. "
      + "Lowest / Highest = the lowest and highest close of the run against the base; From base = the latest close against it."
      + WAIT_RULE,
    filter: (row) => row.tight_range === true && waitMomentum(row),
    columns: [TICKER, { key: "tight_days", label: "Days", type: "int", title: "Trading days in a row inside the range, the base day included" },
      { key: "tight_base_date", label: "Since", type: "date", title: "First day of the run: its close is the base" },
      { key: "tight_base_close", label: "Base close", type: "price" },
      { key: "tight_low_pct", label: "Lowest", type: "pct", title: "Lowest close of the run against the base close" },
      { key: "tight_high_pct", label: "Highest", type: "pct", title: "Highest close of the run against the base close" },
      CLOSE, { key: "tight_change_pct", label: "From base", type: "pct", title: "Latest close against the base close" }, RSI, CCI, CAP],
    sort: { key: "tight_days", dir: "desc" },
  },
  {
    id: "tightentry", label: "Tight Range: Entry", mark: null, needsKey: "tight_entry",
    chip: "Tight Range", tabGroup: "tight", tabLabel: "Entry", tabOf: "tight",
    note: (row) => `Broke out ${formatPercent(row.tight_entry_pct)} on ${formatDate(row.tight_entry_date)} · volume ${fixed(row.tight_entry_volume_x)}× the range average`,
    hint: ENTRY_RULE,
    filter: (row) => row.tight_entry === true,
    columns: entryColumns(false),
    sort: { key: "tight_entry_date", dir: "desc" },
  },
  {
    id: "falltight", label: "TBC Strict (1D)", mark: null, needsKey: "tight_after_fall",
    chip: "TBC Strict (1D)", tabGroup: "falltight", tabLabel: TIGHT_TABS,
    note: (row) => `Fell ${formatPercent(row.tight_fall_pct)} from ${formatPrice(row.tight_peak_close)} (${formatDate(row.tight_peak_date)}), then ${row.tight_days} days within ±${TIGHT_PCT}%`,
    hint: `A downtrend that has gone flat (daily closes). First the close fell ${FALL_PCT}% or more: from the highest close of the ${FALL_DAYS} trading days before the range to the base close. `
      + `Then the close stayed within ±${TIGHT_PCT}% of that base close for ${TIGHT_DAYS} or more trading days in a row, up to the latest day. `
      + "Fall = base close against that highest close; Days = length of the tight range."
      + WAIT_RULE,
    filter: (row) => row.tight_after_fall === true && waitMomentum(row),
    columns: [TICKER, { key: "tight_fall_pct", label: "Fall", type: "pct", title: "Base close of the range against the highest close of the 20 trading days before it" },
      PB,
      { key: "tight_peak_date", label: "High on", type: "date", title: "Day of that highest close" },
      { key: "tight_peak_close", label: "High close", type: "price" },
      { key: "tight_base_date", label: "Range since", type: "date", title: "First day of the tight range: its close is the base" },
      { key: "tight_base_close", label: "Base close", type: "price" },
      { key: "tight_days", label: "Days", type: "int", title: "Trading days in a row inside the range, the base day included" },
      CLOSE, { key: "tight_change_pct", label: "From base", type: "pct", title: "Latest close against the base close" }, RSI, CCI, CAP],
    sort: { key: "tight_fall_pct", dir: "asc" },
  },
  {
    id: "falltightentry", label: "TBC Strict (1D): Entry", mark: null, needsKey: "tight_entry",
    chip: "TBC Strict (1D)", tabGroup: "falltight", tabLabel: "Entry", tabOf: "falltight",
    note: (row) => `Fell ${formatPercent(row.tight_entry_fall_pct)}, ranged ${row.tight_entry_range_days} days, broke out ${formatPercent(row.tight_entry_pct)} on ${formatDate(row.tight_entry_date)}`,
    hint: `${ENTRY_RULE} Only ranges that came after a fall of ${FALL_PCT}% or more (from the highest close of the ${FALL_DAYS} trading days before the range).`,
    filter: (row) => row.tight_entry === true && row.tight_entry_after_fall === true,
    columns: entryColumns(true),
    sort: { key: "tight_entry_date", dir: "desc" },
  },
  CHANNEL_ALL, ASCENDING_VIEW, channelView("Descending"), channelView("Horizontal"),
  ENTRY_FIRED_VIEW,
  PULLBACK_VIEW,
  ...futureLineViews({ TICKER, CLOSE, CHANGE, RSI, CAP }),
  ...gapUpViews({ TICKER, CLOSE, RSI, CAP }),
  ...mriZoneViews({ TICKER, CLOSE, RSI, CAP, PB }),
  ...emaRibbonViews({ TICKER, CLOSE, CAP, PB }),
  ...sweepViews({ TICKER, CLOSE }),
  ...descChannelViews({ TICKER, CLOSE, RSI, CAP, PB }),
  {
    id: "ml", label: `ML Prediction: top ${ML_TOP}`, mark: null,
    chip: "ML Prediction",
    note: (row) => `Up probability ${isNumber(row.ml_score) ? `${row.ml_score.toFixed(1)}%` : DASH} · rank ${row.ml_place ?? DASH} (${row.ml_rank ?? DASH} of all scored)`,
    hint: "The stocks a random forest scores highest for closing higher 5 sessions from now.",
    // The RSI and P/B filters run first, the ranking after: ml_place 1 is the best score among the stocks that pass.
    rowsOf: (all) => all.filter((row) => isNumber(row.ml_rank) && pbShown(row) && isNumber(row.rsi) && row.rsi > ML_MIN_RSI)
      .sort((a, b) => a.ml_rank - b.ml_rank).slice(0, ML_TOP).map((row, index) => ({ ...row, ml_place: index + 1 })),
    columns: [TICKER,
      { key: "ml_place", label: "Rank", type: "int", title: `Place among the stocks that pass the filters (RSI above ${ML_MIN_RSI}, not hidden by the P/B filter): 1 = highest score of those.` },
      { key: "ml_rank", label: "Of all scored", type: "int", title: "Place among every scored stock, before the RSI and P/B filters" },
      { key: "ml_score", label: "Up probability", type: "pctplain",
        title: "The model's probability that the close 5 sessions from now is above the latest close. Not a price target." },
      { key: "ml_predicted_at", label: "Predicted on", type: "datetime",
        title: "When the model was run on this machine to make this score (the time of this computer)" },
      { key: "ml_data_date", label: "Bars up to", type: "date", title: "Latest daily bar the score was made from" },
      CAP, CLOSE, CHANGE, RSI],
    sort: { key: "ml_place", dir: "asc" },
  },
  {
    id: "all", label: "All stocks", mark: null,
    chip: "All",
    note: (row) => [row.sector, row.cap_category && `${row.cap_category} cap`].filter(Boolean).join(" · ") || "Scanned",
    hint: `Every stock from the last scan, except Small and Mid caps with a P/B below ${MIN_PB} (left out of every list).`,
    filter: () => true,
    columns: [TICKER, SECTOR, CAP, MARKET_CAP, DEBT, CLOSE, CHANGE,
      { key: "status", label: "Status", type: "status" }, { key: "last_entry_date", label: "Last entry", type: "date" }],
    sort: { key: "ticker", dir: "asc" },
  },
];
// List columns kept in the code but not shown (remove a type here to show them again): the LL\u2192LL and LL\u2192HL angles.
const MFINAL = { key: `${DAILY}mfinal`, label: "MFinal", type: "moon",
  title: "Moon phase of the latest day: Red from a new moon to the full moon, Blue from the full moon to the next new moon. The same for every stock on the same day." };
const HIDDEN_COLUMN_TYPES = new Set(["angle"]);
export const LIST_VIEWS = ALL_VIEWS.filter((view) => !HIDDEN_VIEWS.has(view.id))
  .map((view) => {
    const shown = view.columns.filter((column) => !HIDDEN_COLUMN_TYPES.has(column.type));
    const withPb = shown.includes(PB) ? shown : [...shown, PB];
    // Every list of the 1-day swing analysis ends with MFinal, the moon phase of the latest day.
    return { ...view, columns: view.prefix === DAILY ? [...withPb, MFINAL] : withPb };
  });
