// Liquidity Sweep (2h) (stock_entry/sweep): a swing low taken out and reclaimed on the 2-hour bars, then a
// structure shift, a fair value gap and an entry on the retrace. The numbers in the texts are the defaults of
// stock_entry/sweep/config.py, in words. A sweep alone is never a buy: only "Entry ready" is a signal.

import { formatBarTime, formatPrice, isNumber } from "./format.js";

export const NO_SETUP = "NO_SETUP";
const CHIP = "Liquidity Sweep (2h)";
const GROUP = "sweep";
const STATUS_KINDS = { "Entry ready": "entry", "Trade active": "breakout", "Setup detected": "wait", Invalidated: "exit", Closed: "exit" };
const OPEN_STATUSES = ["Entry ready", "Trade active", "Setup detected"];
const SWEEP_PREFIX = "sw_";
/** The sweep fields of a scan row: the stock detail is built from the bars again and does not carry them. */
export const sweepFields = (row) => Object.fromEntries(Object.entries(row || {}).filter(([key]) => key.startsWith(SWEEP_PREFIX)));
const RULES = [
  "Daily context: Bullish = close above the 20-day EMA, that above the 50-day EMA, and the 50-day EMA rising. Reversing up = close above the 50-day EMA while the 20 is still under the 50. A long entry needs one of the two.",
  "1 · Sweep: a 2-hour candle trades below a confirmed swing low (3 bars on each side) and closes back above it, with a lower wick of 40% of its range or more. Volume is compared with earlier bars of the same time of day.",
  "2 · Structure shift: within 12 bars a 2-hour candle closes above the latest confirmed minor swing high. A wick above it does not count.",
  "3 · Gap found: a fair value gap left by that move (the low of the third candle above the high of the first), at least 0.1 ATR wide and not yet filled, within 6 bars of the structure shift.",
  "4 · Entry ready: entry at the middle of the gap, stop under the sweep low by 0.25 ATR, Target 1 at 1R and Target 2 at 2R. Needs the daily context, at least 1.5 R of room to the nearest daily resistance, and a quantity of one share or more.",
  "5 · Trade active: the entry price traded on a later bar. After Target 1 a second stop sits at the entry; the first stop is never moved. Exit after 5 trading sessions at the latest.",
  "Invalidated: price trades below the sweep low, no structure shift or gap in time, the gap is filled before the setup qualifies, price reaches Target 1 without a retrace, or no retrace within 12 bars.",
  "Quantity: risk of 1% of Rs 50,000 (Rs 500) a trade, after 0.1% charges and 0.05% slippage a side and 0.25% of the price for an overnight gap; never more than the capital.",
  "Bearish setups (a swing high swept, then a close under the minor swing low) are shown as information only: shares cannot be held short overnight, so they get no entry and no quantity.",
  "Only finished 2-hour bars are read, a swing counts only 3 bars after it formed, and a level signals once. A finished setup stays listed for 8 bars.",
  "Quality (0 to 100): wick of the sweep candle 25, its volume 20, daily trend 25, size of the gap 15, room to the daily resistance 15. A step not reached yet gives no points, so the number rises as a setup moves on.",
];
const HINT = "Liquidity sweeps on the 2-hour bars, read with the daily trend. Setup detected = a sweep, a structure shift or a gap was seen: something to watch, not a buy. "
  + "Entry ready = every rule is met and the entry price has not traded yet. A rule-based list to research; stops can be jumped by an overnight gap. Not investment advice.";

const range = (low, high) => (isNumber(low) && isNumber(high) ? `${formatPrice(low)} to ${formatPrice(high)}` : null);

/** One line for the stock's card on a phone. */
export const sweepNote = (row) => [
  `${row.sw_direction} ${String(row.sw_step || "").replace(/^\d · /, "").toLowerCase()}`,
  `level ${formatPrice(row.sw_level)} swept to ${formatPrice(row.sw_sweep_price)}`,
  isNumber(row.sw_entry) ? `entry ${formatPrice(row.sw_entry)}, stop ${formatPrice(row.sw_stop)}` : null,
  isNumber(row.sw_qty) ? `${row.sw_qty} shares` : null,
  row.sw_reason,
].filter(Boolean).join(" · ");

const columns = ({ TICKER, CLOSE }) => [TICKER,
  { key: "sw_status", label: "Status", type: "badge", kinds: STATUS_KINDS, title: "Setup detected: watch only. Entry ready: every rule is met. Trade active: the entry price traded. Invalidated / Closed: over" },
  { key: "sw_step", label: "Step", type: "text", title: "How far the setup got: 1 Sweep, 2 Structure shift, 3 Gap found, 4 Entry ready, 5 Trade active" },
  { key: "sw_score", label: "Quality", type: "int", title: "0 to 100 from the wick of the sweep candle, its volume, the daily trend, the size of the gap and the room to the daily resistance" },
  { key: "sw_trend", label: "Daily trend", type: "text", title: "From the 20-day and 50-day EMA of the daily bars" },
  { key: "sw_direction", label: "Sweep", type: "text", title: "Bullish: a swing low was swept. Bearish: a swing high was swept (information only)" },
  { key: "sw_level", label: "Liquidity level", type: "price", title: "The confirmed swing low (or high) that was swept" },
  { key: "sw_sweep_price", label: "Sweep price", type: "price", title: "The low (or high) of the sweep candle" },
  { key: "sw_mss", label: "MSS", type: "flag", title: "Market structure shift: a 2-hour close beyond the minor swing after the sweep" },
  { key: "sw_fvg_low", label: "FVG low", type: "price", title: "Lower edge of the fair value gap" },
  { key: "sw_fvg_high", label: "FVG high", type: "price", title: "Upper edge of the fair value gap" },
  CLOSE,
  { key: "sw_entry", label: "Entry", type: "price", title: "The middle of the gap. Long setups only" },
  { key: "sw_stop", label: "Stop-loss", type: "price", title: "Under the sweep low by 0.25 ATR. Never moved" },
  { key: "sw_t1", label: "Target 1", type: "price", title: "Entry + 1 R (R = entry minus stop)" },
  { key: "sw_t2", label: "Target 2", type: "price", title: "Entry + 2 R" },
  { key: "sw_rr", label: "Room (R)", type: "num2", title: "Reward to risk: distance from the entry to the nearest daily resistance, in R. Empty: no resistance above" },
  { key: "sw_qty", label: "Qty", type: "int", title: "Shares for a risk of Rs 500 after costs, within Rs 50,000. Only for an entry that is ready or a trade that was taken" },
  { key: "sw_signal_at", label: "Signal at", type: "bartime", title: "Start of the 2-hour bar of the latest step" },
  { key: "sw_reason", label: "Why not / why over", type: "text", title: "Why the setup is not an entry, or how it ended" }];

/**
 * @param {{TICKER: object, CLOSE: object}} shared columns every list of the page uses
 * @returns {object[]} the list of open setups and one tab per status
 */
export function sweepViews(shared) {
  const base = { mark: null, needsKey: "sw_state", chip: CHIP, tabGroup: GROUP, rules: RULES, hint: HINT,
    note: sweepNote, columns: columns(shared), sort: { key: "sw_signal_at", dir: "desc" } };
  const has = (row) => typeof row.sw_state === "string" && row.sw_state !== NO_SETUP;
  const tab = (id, tabLabel, statuses) => ({ ...base, id, label: `${CHIP}: ${tabLabel}`, tabLabel, tabOf: GROUP,
    filter: (row) => has(row) && statuses.includes(row.sw_status) });
  return [
    // the list itself: setups that are still open, best quality first. What is over has its own tab.
    { ...base, id: GROUP, label: CHIP, tabLabel: "Open setups", sort: { key: "sw_score", dir: "desc" },
      filter: (row) => has(row) && OPEN_STATUSES.includes(row.sw_status) },
    tab("sweepready", "Entry ready", ["Entry ready"]),
    tab("sweepsetup", "Setup detected", ["Setup detected"]),
    tab("sweepactive", "Trade active", ["Trade active"]),
    tab("sweepover", "Invalidated / closed", ["Invalidated", "Closed"]),
  ];
}

/** Tiles of the stock detail: [label, value, note, tone]. Empty when the stock has no setup. */
export function sweepItems(row) {
  if (typeof row.sw_state !== "string" || row.sw_state === NO_SETUP) return [];
  const tone = STATUS_KINDS[row.sw_status] === "entry" ? "good" : STATUS_KINDS[row.sw_status] === "exit" ? "bad" : "";
  const long = isNumber(row.sw_entry);
  return [
    ["Sweep status", row.sw_status, `${row.sw_direction} · ${row.sw_step} · ${formatBarTime(row.sw_signal_at)}`, tone],
    ["Liquidity level", formatPrice(row.sw_level), `Swept to ${formatPrice(row.sw_sweep_price)} on ${formatBarTime(row.sw_sweep_at)} · wick ${row.sw_wick_pct}%`, ""],
    ["Structure shift", row.sw_mss ? `Above ${formatPrice(row.sw_mss_price)}` : "Not yet", row.sw_mss ? formatBarTime(row.sw_mss_at) : "Needs a 2-hour close beyond the minor swing", ""],
    ["Fair value gap", range(row.sw_fvg_low, row.sw_fvg_high) || "None yet", row.sw_fvg_at ? formatBarTime(row.sw_fvg_at) : "", ""],
    long ? ["Entry / stop", `${formatPrice(row.sw_entry)} / ${formatPrice(row.sw_stop)}`, `Targets ${formatPrice(row.sw_t1)} and ${formatPrice(row.sw_t2)}`, ""] : null,
    isNumber(row.sw_qty) ? ["Quantity", `${row.sw_qty} shares`, `About Rs ${Math.round(row.sw_capital)} · planned loss Rs ${Math.round(row.sw_planned_loss)}`, ""] : null,
    ["Sweep quality", `${row.sw_score} / 100`, `Daily trend: ${row.sw_trend}`, ""],
    row.sw_reason || row.sw_outcome ? ["Note", row.sw_outcome || "Not an entry", row.sw_reason || "", "bad"] : null,
    row.sw_warning ? ["Warning", "Exit warning", row.sw_warning, "bad"] : null,
  ].filter(Boolean);
}
