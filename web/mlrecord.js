// ML Prediction accuracy: how the lists that were really published did (stock_entry/ml/live_record.py).
// One row per prediction day: how many of its stocks closed higher on the next session and after the
// model's horizon, next to the same numbers for every stock; then the stocks of one chosen day.

import { el, formatDate, formatPercent, isNumber } from "./format.js";
import { renderTable } from "./table.js";

const ALL_DAYS = "All days";
const DAY_BUTTONS = 10;            // the stocks of this many latest days can be opened
const panelState = { day: null };   // the prediction day whose stocks are listed (null = the latest checked one)

const dayColumns = (horizon) => [
  { key: "label", label: "List of", type: "text", title: "The day whose closing prices the scores were made from" },
  { key: "predicted_at", label: "Predicted on", type: "datetime", title: "When the model was run" },
  { key: "picks", label: "Stocks", type: "int", title: "Stocks the list showed that day" },
  { key: "next_hit", label: "Up next session", type: "pctplain", title: "Share of the list that closed higher on the next session" },
  { key: "next_avg", label: "Avg next session", type: "pct", title: "Average return of the list on the next session" },
  { key: "next_market", label: "All stocks", type: "pct", title: "Average return of every stock on that next session: the list is only good when it beats this" },
  { key: "hor_hit", label: `Up after ${horizon}`, type: "pctplain", title: `Share of the list that closed higher ${horizon} sessions later: the question the model answers` },
  { key: "hor_avg", label: `Avg after ${horizon}`, type: "pct", title: `Average return of the list ${horizon} sessions later` },
  { key: "hor_market", label: "All stocks", type: "pct", title: `Average return of every stock over the same ${horizon} sessions` },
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
  [`${prefix}_market`]: check ? check.market_ret_pct : null,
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
  const edge = isNumber(next.avg_ret_pct) && isNumber(next.market_ret_pct) ? next.avg_ret_pct - next.market_ret_pct : null;
  const verdict = edge === null ? "" : edge > 0 ? " The list did better than the average stock." : " The list did no better than the average stock.";
  return `List of ${formatDate(day.data_date)}: ${next.up} of ${next.known} stocks closed higher on ${formatDate(next.date)} `
    + `(${isNumber(next.hit_pct) ? next.hit_pct.toFixed(1) : "?"}%), average ${formatPercent(next.avg_ret_pct)}. `
    + `Every stock that day: ${isNumber(next.market_up_pct) ? next.market_up_pct.toFixed(1) : "?"}% higher, average ${formatPercent(next.market_ret_pct)}.${verdict}`;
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
  const dayButtons = el("div", { class: "segmented list-tabs" }, live.days.slice(0, DAY_BUTTONS).map((day) => el("button", {
    type: "button", "aria-pressed": String(day === chosen), text: formatDate(day.data_date),
    onclick: () => {
      panelState.day = day.data_date;
      renderMlRecord(container, mlData, mlError, onOpen);
    },
  })));
  const stocks = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  renderTable(stocks, {
    rows: chosen.stocks.map((stock) => ({ ...stock, score_pct: isNumber(stock.score) ? stock.score * 100 : null })),
    columns: stockColumns(horizon), onSelect: (row) => onOpen(row.ticker),
  });
  const rules = `Each day the ${live.list_top} stocks of this list are kept as they were shown. "Up next session" is the share that closed above that day's close one session later; `
    + `"Up after ${horizon}" is the share that closed above it ${horizon} sessions later, which is what the score predicts, so a list is fully checked only ${horizon} sessions after it was made (blank until then). `
    + `"All stocks" is the average return of every stock in the daily bars over the same sessions: on a day the whole market rises most lists look right, so compare with it. `
    + "A few days say little: wait for many before trusting or dismissing the scores. Past results do not predict future performance. Not investment advice.";
  container.replaceChildren(
    el("p", { class: "win-rate-head", text: recordHeadline(live) }),
    el("div", { class: "table-wrap" }, [table]),
    el("p", { class: "dim win-rate-rules", text: rules }),
    el("p", { class: "win-rate-head", text: `Stocks of the list of ${formatDate(chosen.data_date, true)}` }),
    dayButtons,
    el("div", { class: "table-wrap win-rate-trades" }, [stocks]),
  );
}
