// "My stocks": the visitor's own ticker names, used to filter a list and its win rate.
// The names stay in this browser (localStorage). They are never sent to the server, put in the address
// bar, logged or written to a file: this repository and its live site are public.

import { el } from "./format.js";

const STORAGE_KEY = "stock-entry:my-stocks";
const DEFAULT_SUFFIX = ".NS";                       // as the server adds to a name typed without an exchange
const SYMBOL = /^[A-Z0-9][A-Z0-9&-]{0,19}(\.[A-Z]{1,4})?$/;   // same shape as stock_entry/tickers.py
const SEPARATORS = /[\s,;]+/;
const EMPTY = Object.freeze({ text: "", only: false });

/**
 * "cupid, TCS.NS foo!" -> { tickers: ["CUPID.NS", "TCS.NS"], invalid: ["FOO!"] } (no doubles, typed order).
 * @param {string} text
 * @returns {{ tickers: string[], invalid: string[] }}
 */
export function parseNames(text) {
  const words = String(text || "").toUpperCase().split(SEPARATORS).filter(Boolean);
  const valid = words.filter((word) => SYMBOL.test(word)).map((word) => (word.includes(".") ? word : word + DEFAULT_SUFFIX));
  return { tickers: [...new Set(valid)], invalid: [...new Set(words.filter((word) => !SYMBOL.test(word)))] };
}

/**
 * Which typed names are not usable: not in the scan at all, or in it but never listed (`reasonOf(row)`
 * gives the reason, or null for a stock that can be listed).
 * @returns {{ missing: string[], unlisted: { ticker: string, reason: string }[] }}
 */
export function checkNames({ tickers, invalid }, rows, reasonOf) {
  const byTicker = new Map(rows.map((row) => [row.ticker, row]));
  return {
    missing: [...invalid, ...tickers.filter((ticker) => !byTicker.has(ticker))],
    unlisted: tickers.filter((ticker) => byTicker.has(ticker)).map((ticker) => ({ ticker, reason: reasonOf(byTicker.get(ticker)) }))
      .filter((item) => item.reason),
  };
}

/** The browser's storage, or null where it is blocked (private mode, a sandboxed frame). */
export function browserStorage() {
  try {
    return globalThis.localStorage || null;
  } catch (error) {
    return null;
  }
}

/**
 * The saved names and the "My stocks only" tick. Works without storage too: then it lasts for this visit.
 * @param {Storage|null} storage
 * @returns {{ get: () => { text: string, only: boolean }, set: (changes: object) => { text: string, only: boolean }, saved: () => boolean }}
 */
export function createMyStocks(storage = browserStorage()) {
  let kept = Boolean(storage);
  let value = EMPTY;
  let text = null;
  try {
    text = storage ? storage.getItem(STORAGE_KEY) : null;
  } catch (error) {
    kept = false;   // blocked storage: start empty
  }
  try {
    const stored = JSON.parse(text || "null");
    if (stored && typeof stored.text === "string") value = { text: stored.text, only: stored.only === true };
  } catch (error) {
    value = EMPTY;  // damaged entry: start empty; the next change overwrites it
  }
  return {
    get: () => value,
    saved: () => kept,
    set: (changes) => {
      value = { ...value, ...changes };
      try {
        if (!storage) throw new Error("no storage");
        storage.setItem(STORAGE_KEY, JSON.stringify(value));
        kept = true;
      } catch (error) {
        kept = false;   // the box still works for this visit
      }
      return value;
    },
  };
}

/** What the bar says under the box. */
export function statusText(parsed, check, only, kept) {
  const parts = [];
  if (check.missing.length) parts.push(`Not in the data: ${check.missing.join(", ")}.`);
  if (check.unlisted.length) parts.push(`In the data, but not listed here: ${check.unlisted.map((item) => `${item.ticker} (${item.reason})`).join(", ")}.`);
  if (only && !parsed.tickers.length) parts.push("Type at least one name to filter.");
  parts.push(kept ? "Kept in this browser only." : "This browser blocks saving: the names last for this visit only.");
  return parts.join(" ");
}

/**
 * The bar: a box for the names and the "My stocks only" tick. Built once per `node`, then only refreshed,
 * so typing is never interrupted by a redraw.
 * @param {HTMLElement} node
 * @param {{ store: ReturnType<typeof createMyStocks>, rows: object[]|null, reasonOf: (row: object) => string|null, onChange: () => void }} options
 *   `rows`: the scan rows, or null while there is no scan (then no name is checked against it)
 */
export function renderMyStocksBar(node, { store, rows, reasonOf, onChange }) {
  if (!node.firstChild) {
    const input = el("input", { type: "text", id: "my-stocks-input", autocomplete: "off", spellcheck: "false",
      placeholder: "e.g. CUPID, TCS.NS", "aria-describedby": "my-stocks-status" });
    input.value = store.get().text;
    input.addEventListener("input", () => { store.set({ text: input.value }); onChange(); });
    const box = el("input", { type: "checkbox", id: "my-stocks-only" });
    box.addEventListener("change", () => { store.set({ only: box.checked }); onChange(); });
    node.replaceChildren(
      el("label", { class: "my-stocks-names", for: "my-stocks-input" }, [el("span", { text: "My stocks" })]), input,
      el("label", { class: "list-toggle" }, [box, el("span", { text: "My stocks only" })]),
      el("p", { class: "dim my-stocks-status", id: "my-stocks-status", role: "status" }),
    );
  }
  const { text, only } = store.get();
  const parsed = parseNames(text);
  node.querySelector("#my-stocks-only").checked = only;
  const check = rows ? checkNames(parsed, rows, reasonOf) : { missing: [], unlisted: [] };
  const status = node.querySelector("#my-stocks-status");
  const message = statusText(parsed, check, only, store.saved());
  if (status.textContent !== message) status.textContent = message;   // written only on a change: a status is read out
}

/** The tickers to keep, or null when the filter is off (not ticked, or no usable name typed). */
export function activeTickers(store) {
  const { text, only } = store.get();
  const { tickers } = parseNames(text);
  return only && tickers.length ? new Set(tickers) : null;
}
