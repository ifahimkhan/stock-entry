// ML Prediction accuracy: how the lists that were really published did (stock_entry/ml/live_record.py).
// One row per prediction day: how many of its stocks closed higher on the next session and after the
// model's horizon; then the stocks of one chosen day. Only the listed stocks are shown: the all-stock
// numbers of data/ml_live.json are not.

import { el, formatDate, formatPercent, isNumber } from "./format.js";
import { renderTable } from "./table.js";

const ALL_DAYS = "All days";
const STRIP_STEP = 0.8;            // an arrow moves the date strip by this share of its width
const panelState = { day: null };   // the prediction day whose stocks are listed (null = the latest checked one)

const dayColumns = (horizon) => [
  { key: "label", label: "List of", type: "text", title: "The day whose closing prices the scores were made from" },
  { key: "predicted_at", label: "Predicted on", type: "datetime", title: "When the model was run" },
  { key: "picks", label: "Stocks", type: "int", title: "Stocks the list showed that day" },
  { key: "next_hit", label: "Up next session", type: "pctplain", title: "Share of the list that closed higher on the next session" },
  { key: "next_avg", label: "Avg next session", type: "pct", title: "Average return of the list on the next session" },
  { key: "hor_hit", label: `Up after ${horizon}`, type: "pctplain", title: `Share of the list that closed higher ${horizon} sessions later: the question the model answers` },
  { key: "hor_avg", label: `Avg after ${horizon}`, type: "pct", title: `Average return of the list ${horizon} sessions later` },
];

const stockColumns = (horizon) => [
  { key: "ticker", label: "Stock", type: "ticker" },
  { key: "place", label: "Rank", type: "int", title: "Place in that day's list: the stocks that passed the RSI and P/B filters, best score first" },
  { key: "rank", label: "Of all scored", type: "int", title: "Place among every scored stock, before the filters" },
  { key: "score_pct", label: "Up probability", type: "pctplain" },
  { key: "close", label: "Close that day", type: "price" },
  { key: "next_ret_pct", label: "Next session", type: "pct" },
  { key: "horizon_ret_pct", label: `After ${horizon} sessions`, type: "pct" },
];

const checkFields = (prefix, check) => ({
  [`${prefix}_hit`]: check ? check.hit_pct : null, [`${prefix}_avg`]: check ? check.avg_ret_pct : null,
});

/** Table rows: one per prediction day (newest first), then every day together. */
export function recordRows(live) {
  const days = live.days.map((day) => ({
    label: formatDate(day.data_date, true), predicted_at: day.predicted_at, picks: day.picks,
    ...checkFields("next", day.next_day), ...checkFields("hor", day.horizon),
  }));
  const total = { label: ALL_DAYS, predicted_at: null, picks: live.days.reduce((sum, day) => sum + day.picks, 0),
    ...checkFields("next", live.total.next_day), ...checkFields("hor", live.total.horizon) };
  return [...days, total];
}

/** One sentence on the latest list whose next session is known. */
export function recordHeadline(live) {
  const day = live.days.find((item) => item.next_day && item.next_day.known);
  if (!day) return "No list has a next session to check yet. The first result shows after the next daily scan.";
  const next = day.next_day;
  return `List of ${formatDate(day.data_date)}: ${next.up} of ${next.known} stocks closed higher on ${formatDate(next.date)} `
    + `(${isNumber(next.hit_pct) ? next.hit_pct.toFixed(1) : "?"}%), average ${formatPercent(next.avg_ret_pct)}.`;
}

/** Every prediction day, newest first, for the date strip and the "All dates" menu. */
export const dayOptions = (live) => live.days.map((day) => ({ value: day.data_date, label: formatDate(day.data_date, true) }));

/** The date strip: every kept day in a row that scrolls, arrows to move it, and a menu of all dates. */
function dayStrip(live, chosen, choose) {
  const options = dayOptions(live);
  const buttons = options.map((option) => el("button", {
    type: "button", class: "day-chip", "aria-pressed": String(option.value === chosen.data_date),
    text: formatDate(option.value), title: option.label, onclick: () => choose(option.value),
  }));
  const scroller = el("div", { class: "day-strip-days" }, buttons);
  const arrow = (text, label, direction) => el("button", { type: "button", class: "day-strip-arrow", text, "aria-label": label,
    onclick: () => scroller.scrollBy({ left: direction * scroller.clientWidth * STRIP_STEP, behavior: "smooth" }) });
  const menu = el("select", { class: "day-strip-menu", "aria-label": `All dates (${options.length})`,
    onchange: (event) => choose(event.target.value) },
  options.map((option) => el("option", { value: option.value, selected: option.value === chosen.data_date, text: option.label })));
  const pressed = buttons.find((button) => button.getAttribute("aria-pressed") === "true");
  // once the strip is on the page: bring the chosen day into view (an older one sits off to the right)
  if (pressed) requestAnimationFrame(() => { scroller.scrollLeft = pressed.offsetLeft - scroller.offsetLeft - scroller.clientWidth / 2 + pressed.offsetWidth / 2; });
  return el("div", { class: "day-strip" }, [
    arrow("‹", "Newer dates", -1), scroller, arrow("›", "Older dates", 1),
    el("label", { class: "day-strip-all" }, [el("span", { text: `All dates (${options.length})` }), menu]),
  ]);
}

/** Fill `container` with the record of the published ML lists. `onOpen(ticker)` opens a stock. */
export function renderMlRecord(container, mlData, mlError, onOpen) {
  if (mlError) {
    container.replaceChildren(el("p", { class: "dim", text: `ML predictions not available: ${mlError}` }));
    return;
  }
  if (!mlData) {
    container.replaceChildren(el("p", { class: "dim", text: "Loading the ML predictions…" }));
    return;
  }
  const live = mlData.live;
  if (!live || !live.days.length) {
    container.replaceChildren(el("p", { class: "dim",
      text: "No published list is kept yet. Run python -m stock_entry.ml.predict_job after a scan: each day's list is then kept and checked on the following days." }));
    return;
  }
  const horizon = live.horizon;
  const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  renderTable(table, { rows: recordRows(live), columns: dayColumns(horizon) });

  const chosen = live.days.find((day) => day.data_date === panelState.day)
    || live.days.find((day) => day.next_day && day.next_day.known) || live.days[0];
  const dayButtons = dayStrip(live, chosen, (day) => {
    panelState.day = day;
    renderMlRecord(container, mlData, mlError, onOpen);
  });
  const stocks = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  renderTable(stocks, {
    rows: chosen.stocks.map((stock) => ({ ...stock, score_pct: isNumber(stock.score) ? stock.score * 100 : null })),
    columns: stockColumns(horizon), onSelect: (row) => onOpen(row.ticker),
  });
  const rules = `Each day the ${live.list_top} stocks of this list are kept as they were shown. "Up next session" is the share that closed above that day's close one session later; `
    + `"Up after ${horizon}" is the share that closed above it ${horizon} sessions later, which is what the score predicts, so a list is fully checked only ${horizon} sessions after it was made (blank until then). `
    + "A few days say little: wait for many before trusting or dismissing the scores. Past results do not predict future performance. Not investment advice.";
  container.replaceChildren(
    el("p", { class: "win-rate-head", text: recordHeadline(live) }),
    el("div", { class: "table-wrap ml-days" }, [table]),
    el("p", { class: "dim win-rate-rules", text: rules }),
    el("p", { class: "win-rate-head", text: `Stocks of the list of ${formatDate(chosen.data_date, true)}` }),
    dayButtons,
    el("div", { class: "table-wrap win-rate-trades" }, [stocks]),
  );
}
