// Excel-like column filters of a table: which values a column has, and which rows its filter keeps.
// A filter is { picked: string[] | null, from: number|string|null, to: number|string|null }: the ticked values
// (null = every one) and, for numbers and dates, a range. columnfiltermenu.js draws the menu.
// A filter a list opens with (`defaultColumnFilters` of the list) also has a `label`, the text of its pill.

import { flagTone, formatDate, isNumber } from "./format.js";

export const BLANKS = "(Blanks)";
const NUMBERS = new Set(["price", "pricetrend", "pct", "int", "num2", "crore", "pctplain", "angle"]);
const DATES = new Set(["date", "dateyear"]);
const WARNING_TEXT = { green: "Green: no warning", yellow: "Yellow: 1 or 2 warnings", red: "Red: 3 or more warnings" };
const NEWS_TEXT = { Positive: "Green: positive", Neutral: "Yellow: neutral", Negative: "Red: negative" };

/** "number", "date" or null: the kind of range a column can be filtered by. */
export const rangeKind = (column) => (NUMBERS.has(column.type) ? "number" : DATES.has(column.type) ? "date" : null);

/** The value as the range compares it: a number as shown (2 decimals), a date as "YYYY-MM-DD"; null without one. */
function comparable(column, row) {
  const value = row[column.key];
  if (rangeKind(column) === "number") return isNumber(value) ? Number(value.toFixed(2)) : null;
  return typeof value === "string" && value ? value.slice(0, 10) : null;
}

/** The text of a cell in the menu's list of values. */
export function valueText(column, row) {
  const value = row[column.key];
  if (value === null || value === undefined || value === "") return BLANKS;
  if (column.type === "warnflag") return WARNING_TEXT[flagTone(value)];
  if (column.type === "newsflag") return NEWS_TEXT[value] || BLANKS;
  if (DATES.has(column.type)) return formatDate(value, true);
  if (NUMBERS.has(column.type) && isNumber(value)) return column.type === "int" ? String(value) : value.toFixed(2);
  return String(value);
}

/** The column's values in `rows` as [{text, hint, count}], in the order of the column, blanks last. */
export function columnValues(column, rows) {
  const found = rows.reduce((acc, row) => {
    const text = valueText(column, row);
    const seen = acc.get(text);
    const hint = column.type === "ticker" ? row.name || "" : "";
    return acc.set(text, seen ? { ...seen, count: seen.count + 1 } : { text, hint, count: 1, order: rangeKind(column) ? comparable(column, row) : text });
  }, new Map());
  return [...found.values()].sort((a, b) => {
    if (a.text === BLANKS || b.text === BLANKS) return (a.text === BLANKS) - (b.text === BLANKS);
    return typeof a.order === "number" ? a.order - b.order : String(a.order).localeCompare(String(b.order));
  }).map(({ text, hint, count }) => ({ text, hint, count }));
}

const hasRange = (filter) => filter.from !== null || filter.to !== null;

export function keeps(column, filter, row) {
  if (filter.picked && !filter.picked.includes(valueText(column, row))) return false;
  if (!hasRange(filter)) return true;
  const value = comparable(column, row);
  return value !== null && (filter.from === null || value >= filter.from) && (filter.to === null || value <= filter.to);
}

/** The rows every column filter keeps. `filters`: {column key: filter}; `except`: a column whose own filter is left out. */
export function filterRows(rows, columns, filters, except = null) {
  const used = columns.filter((column) => filters[column.key] && column.key !== except);
  return used.length ? rows.filter((row) => used.every((column) => keeps(column, filters[column.key], row))) : rows;
}

/** The filters in force: the chosen ones, or those the list opens with while none was chosen. With a cap picked in the
 *  Filters panel, a cap filter the list opens with steps aside: together they could hide every stock. */
export function activeColumnFilters(chosen, defaults, capPicked) {
  const filters = chosen || defaults || {};
  const { cap_category: cap, ...others } = filters;
  return capPicked && cap && cap.label ? others : filters;
}

/** The filters in use as pills: [{key, label}]. */
export function filterLabels(columns, filters) {
  const shown = (column, value) => (rangeKind(column) === "date" ? formatDate(value, true) : String(value));
  return columns.filter((column) => filters[column.key]).map((column) => {
    const { picked, from, to, label } = filters[column.key];
    if (label) return { key: column.key, label: `${column.label}: ${label}` };
    const range = from !== null && to !== null ? `${shown(column, from)} to ${shown(column, to)}`
      : from !== null ? `from ${shown(column, from)}` : to !== null ? `up to ${shown(column, to)}` : "";
    const values = picked ? (picked.length === 1 ? picked[0] : `${picked.length} values`) : "";
    return { key: column.key, label: `${column.label}: ${[range, values].filter(Boolean).join(", ")}` };
  });
}
