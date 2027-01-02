// A sortable table of stock rows. Column `type` picks the cell renderer.

import { infoButton } from "./infotip.js";
import { DASH, el, flagTone, formatAngle, formatBarTime, formatDate, formatDateTime, formatPercent, formatPrice, isNumber, signClass, statusBadge } from "./format.js";

const NUMERIC_TYPES = new Set(["price", "pricetrend", "pct", "int", "num2", "crore", "angle", "pctplain"]);
const OUTCOME_LABEL = { win: "Win", loss: "Loss", timeout: "Timeout", open: "Open", unfilled: "Not bought", waiting: "Waiting" };
const OUTCOME_CLASS = { win: "up", loss: "down", timeout: "", open: "dim" };
const CRORE = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

function pickCell(column, row) {
  const box = el("input", { type: "checkbox", "aria-label": `Select ${row.ticker}`, checked: column.isPicked(row) });
  const stop = (event) => event.stopPropagation();   // ticking never opens the stock
  box.addEventListener("click", stop);
  box.addEventListener("keydown", stop);
  box.addEventListener("change", () => column.onToggle(row, box.checked));
  return el("td", { class: "pick", onclick: stop }, [box]);
}

const SVG_NS = "http://www.w3.org/2000/svg";
const FLAG_SHAPE = "M3 1.5h1.5V2.5H13L10.8 5.75 13 9H4.5v5.5H3z";   // a pole with a pennant, on a 16 x 16 grid

/** The warnings of a stock as one coloured flag; their number and names (column.namesKey) are its tooltip. */
function flagCell(column, row) {
  const count = row[column.key];
  if (!isNumber(count)) return el("td", { class: "warn-flag dim", text: DASH });
  const names = column.namesKey ? row[column.namesKey] : "";
  return iconCell(flagTone(count), `${count || "No"} warning${count === 1 ? "" : "s"}${names ? `: ${names}` : ""}`);
}

const NEWS_COLOURS = { Positive: "green", Neutral: "yellow", Negative: "red" };

/** News Flag: green, yellow or red for "Positive", "Neutral" or "Negative" news; the story counts on hover. */
function newsFlagCell(column, row) {
  const colour = NEWS_COLOURS[row[column.key]];
  if (!colour) return el("td", { class: "warn-flag dim", text: DASH, title: "No news found" });
  return iconCell(colour, `${row[column.key]} news: ${row[column.countsKey]}`);
}

const FUNNEL_SHAPE = "M2 3h12L9.5 8.5V13l-3 1.5v-6z";

/** The funnel of a column header: opens the column's filter menu; filled while the column is filtered. */
function filterButton(column, filter) {
  const used = filter.isUsed(column.key);
  const button = el("button", { type: "button", class: `column-filter${used ? " used" : ""}`, "data-key": column.key, "aria-haspopup": "dialog", "aria-expanded": "false",
    "aria-label": `Filter ${column.label}${used ? " (in use)" : ""}`, title: `Filter ${column.label}` });
  const icon = document.createElementNS(SVG_NS, "svg");
  icon.setAttribute("viewBox", "0 0 16 16");
  icon.setAttribute("aria-hidden", "true");
  const shape = document.createElementNS(SVG_NS, "path");
  shape.setAttribute("d", FUNNEL_SHAPE);
  icon.append(shape);
  button.append(icon);
  button.addEventListener("click", (event) => { event.stopPropagation(); filter.open(button, column); });
  return button;
}

function iconCell(colour, label) {
  const icon = document.createElementNS(SVG_NS, "svg");
  Object.entries({ viewBox: "0 0 16 16", class: `flag-icon flag-${colour}`, role: "img", "aria-label": label })
    .forEach(([name, value]) => icon.setAttribute(name, value));
  const shape = document.createElementNS(SVG_NS, "path");
  shape.setAttribute("d", FLAG_SHAPE);
  icon.append(shape);
  return el("td", { class: "warn-flag", title: label }, [icon]);
}

function cell(column, row) {
  const value = row[column.key];
  if (column.type === "pick") return pickCell(column, row);
  switch (column.type) {
    case "ticker":
      return el("td", { class: "ticker-cell" }, [
        el("span", { class: "ticker", text: row.ticker }),
        row.name ? el("span", { class: "sub", text: row.name, title: row.name }) : null,
      ]);
    case "warnflag": return flagCell(column, row);
    case "newsflag": return newsFlagCell(column, row);
    case "price": return el("td", { class: "num", text: formatPrice(value) });
    // a price coloured by the sign of another field of the row (column.trendKey): green up, red down
    case "pricetrend": return el("td", { class: `num ${signClass(row[column.trendKey])}`, text: formatPrice(value) });
    case "pct": return el("td", { class: `num ${signClass(value)}`, text: formatPercent(value) });
    case "int": return el("td", { class: "num", text: isNumber(value) ? String(value) : DASH });
    case "crore": return el("td", { class: "num", text: isNumber(value) ? CRORE.format(value) : DASH });
    case "num2": return el("td", { class: "num", text: isNumber(value) ? value.toFixed(2) : DASH });
    case "screens": return el("td", { text: row.screens || DASH, class: row.screens ? "" : "dim" });
    case "badge": return el("td", {}, value ? [el("span", { class: `badge badge-${column.kinds[value] || "breakout"}`, text: value })] : [el("span", { class: "dim", text: DASH })]);
    case "moon": return el("td", { text: value || DASH, class: value ? `moon-${String(value).toLowerCase()}` : "dim" });
    case "yesno": return el("td", { text: value === true ? "Yes" : value === false ? "No" : DASH, class: typeof value === "boolean" ? "" : "dim" });
    case "flag": return el("td", { text: value === true ? "Yes" : DASH, class: value === true ? "" : "dim" });
    case "date": return el("td", { text: formatDate(value) });
    case "dateyear": return el("td", { text: formatDate(value, true), class: value ? "" : "dim" });
    case "datetime": return el("td", { text: formatDateTime(value), class: value ? "" : "dim" });
    case "pctplain": return el("td", { class: "num", text: isNumber(value) ? `${value.toFixed(1)}%` : DASH });
    case "outcome": return el("td", { class: OUTCOME_CLASS[value] || "dim", text: OUTCOME_LABEL[value] || DASH });
    case "pattern": return el("td", { text: value || `${row[column.llKey || "before_entry_ll"] ?? "?"} LL (other)`, class: value ? "" : "dim" });
    case "bartime": return el("td", { text: formatBarTime(value), class: value ? "" : "dim" });
    // a 2-hour bar time ("2026-11-16 09:15") or a daily date, in lists that mix both timeframes
    case "swingtime": return el("td", { text: typeof value === "string" && value.length >= 16 ? formatBarTime(value) : formatDate(value), class: value ? "" : "dim" });
    case "angle": return el("td", { class: `num ${signClass(value)}`, text: formatAngle(value) });
    case "status": return el("td", {}, [statusBadge(row.status ?? row.entry_status, row.valid)]);
    case "valid": return el("td", { text: value === true ? "True" : value === false ? "False" : DASH, class: value === null ? "dim" : "" });
    default: return el("td", { class: "clip", text: value || DASH, title: value || null });
  }
}

/** Sorted copy of rows; empty values always go last. */
export function sortRows(rows, sort) {
  const direction = sort.dir === "asc" ? 1 : -1;
  const isEmpty = (value) => value === null || value === undefined || value === "";
  return [...rows].sort((a, b) => {
    const left = a[sort.key];
    const right = b[sort.key];
    if (isEmpty(left) || isEmpty(right)) return isEmpty(left) - isEmpty(right);
    if (typeof left === "number" && typeof right === "number") return (left - right) * direction;
    return String(left).localeCompare(String(right)) * direction;
  });
}

/**
 * @param {HTMLTableElement} table
 * A column with `info` ({label, title?, columns, rows}) gets an "i" button in its header that shows that table.
 * @param {{rows: object[], columns: {key: string, label: string, type: string}[], sort?: {key: string, dir: string},
 *          selected?: string, onSort?: (key: string) => void, onSelect?: (row: object) => void,
 *          filter?: {isUsed: (key: string) => boolean, open: (button: HTMLElement, column: object) => void}}} options
 *          filter: gives every column header a funnel button (see columnfiltermenu.js)
 */
export function renderTable(table, { rows, columns, sort, selected, onSort, onSelect, filter }) {
  const headerCells = columns.map((column) => {
    const numeric = NUMERIC_TYPES.has(column.type);
    const active = sort && sort.key === column.key;
    const th = el("th", {
      class: numeric ? "num" : column.type === "ticker" ? "ticker-cell" : "", scope: "col", title: column.title || null,
      "aria-sort": active ? (sort.dir === "asc" ? "ascending" : "descending") : null,
    });
    const info = column.info ? infoButton(column.info) : null;
    if (!onSort || column.type === "pick") {
      th.textContent = column.label;
      if (info) th.append(info);
      return th;
    }
    const arrow = active ? (sort.dir === "asc" ? " ▲" : " ▼") : "";
    th.append(el("button", { type: "button", text: column.label + arrow, onclick: () => onSort(column.key) }));
    if (info) th.append(info);
    if (filter) th.append(filterButton(column, filter));
    return th;
  });
  table.tHead.replaceChildren(el("tr", {}, headerCells));

  const bodyRows = rows.map((row) => {
    const tr = el("tr", {}, columns.map((column) => cell(column, row)));
    if (onSelect) {
      tr.className = "clickable";
      tr.tabIndex = 0;
      tr.setAttribute("aria-selected", String(row.ticker === selected));
      tr.addEventListener("click", () => onSelect(row));
      tr.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect(row);
        }
      });
    }
    return tr;
  });
  table.tBodies[0].replaceChildren(...bodyRows);
}
