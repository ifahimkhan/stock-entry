// The menu behind the funnel button of a column header: sort, a range for numbers and dates, and the ticked values.
// It lies on the page itself (position: fixed), so the scrolling table cannot cut it off.

import { columnValues, rangeKind } from "./columnfilter.js";
import { el } from "./format.js";

const GAP = 4;      // px between the button and the menu
const MARGIN = 8;   // px kept free at the window edges
let open = null;    // { box, key }

function close(refocus = false) {
  if (!open) return;
  const { box, key } = open;
  open = null;
  box.remove();
  // the header may have been drawn again since: its button is found by the column's key
  const button = [...document.querySelectorAll("button.column-filter")].find((node) => node.dataset.key === key);
  if (button) {
    button.setAttribute("aria-expanded", "false");
    if (refocus) button.focus({ preventScroll: true });
  }
}

function place(box, button) {
  const at = button.getBoundingClientRect();
  const { width, height } = box.getBoundingClientRect();
  box.style.left = `${Math.max(MARGIN, Math.min(at.left, window.innerWidth - width - MARGIN))}px`;
  box.style.top = `${Math.max(MARGIN, Math.min(at.bottom + GAP, window.innerHeight - height - MARGIN))}px`;
}

document.addEventListener("click", (event) => {
  if (open && !event.composedPath().includes(open.box)) close();
});
document.addEventListener("keydown", (event) => {   // capture: Escape closes the menu only, not the stock detail as well
  if (!open || event.key !== "Escape") return;
  event.stopPropagation();
  close(true);
}, true);
window.addEventListener("resize", () => close());

/** The tick list with its search box. @returns {{ nodes: Node[], picked: () => string[] | null }} picked: null = all */
function valueList(values, filter, onChange) {
  const ticked = new Set(filter?.picked ? values.filter((value) => filter.picked.includes(value.text)).map((value) => value.text) : values.map((value) => value.text));
  const search = el("input", { type: "search", placeholder: "Search values", "aria-label": "Search values" });
  const all = el("input", { type: "checkbox" });
  const list = el("div", { class: "column-menu-values" });
  const matches = () => {
    const needle = search.value.trim().toLowerCase();
    return values.filter((value) => `${value.text} ${value.hint}`.toLowerCase().includes(needle));
  };
  const showAll = () => {
    const shown = matches();
    const on = shown.filter((value) => ticked.has(value.text)).length;
    all.checked = shown.length > 0 && on === shown.length;
    all.indeterminate = on > 0 && on < shown.length;
    onChange();
  };
  const draw = () => {
    list.replaceChildren(...matches().map(({ text, hint, count }) => {
      const box = el("input", { type: "checkbox" });
      box.checked = ticked.has(text);
      box.addEventListener("change", () => { if (box.checked) ticked.add(text); else ticked.delete(text); showAll(); });
      return el("label", { title: hint || null }, [box, el("span", { class: "column-menu-text", text }), el("span", { class: "dim", text: String(count) })]);
    }));
    showAll();
  };
  all.addEventListener("change", () => {
    matches().forEach(({ text }) => { if (all.checked) ticked.add(text); else ticked.delete(text); });
    draw();
  });
  search.addEventListener("input", draw);
  const picked = () => {   // as in Excel: with a search, only the ticked matches stay
    const kept = matches().map((value) => value.text).filter((text) => ticked.has(text));
    return kept.length === values.length ? null : kept;
  };
  return { nodes: [search, el("label", { class: "column-menu-all" }, [all, el("span", { text: "Select all" })]), list], picked, draw };
}

function rangeInputs(kind, filter) {
  const input = (label, value) => {
    const node = el("input", { type: kind, step: kind === "number" ? "any" : null, "aria-label": label });
    node.value = value ?? "";
    return node;
  };
  const from = input("From", filter?.from);
  const to = input("To", filter?.to);
  const read = (node) => (node.value === "" ? null : kind === "number" ? Number(node.value) : node.value);
  return { node: el("div", { class: "column-menu-range" }, [el("label", {}, [el("span", { text: "From" }), from]), el("label", {}, [el("span", { text: "To" }), to])]),
    read: () => ({ from: read(from), to: read(to) }) };
}

/**
 * Opens the menu of `column` under `button`; a second click on the same button closes it.
 * @param {{ rows: object[], filter?: object, onApply: (filter: object | null) => void, onSort: (dir: "asc" | "desc") => void }} options
 *   rows: the rows the other columns' filters keep; onApply gets null when nothing is filtered any more
 */
export function openColumnMenu(button, column, { rows, filter, onApply, onSort }) {
  const again = open && open.key === column.key;
  close();
  if (again) return;
  const kind = rangeKind(column);
  const range = kind ? rangeInputs(kind, filter) : null;
  const apply = el("button", { type: "submit", class: "primary", text: "Apply" });
  const values = valueList(columnValues(column, rows), filter, () => { apply.disabled = values?.picked()?.length === 0; });
  const done = (act) => () => { close(true); act(); };
  const box = el("form", { class: "column-menu", role: "dialog", "aria-label": `Filter ${column.label}` }, [
    el("div", { class: "column-menu-sort" }, [
      el("button", { type: "button", text: "↑ Ascending", onclick: done(() => onSort("asc")) }),
      el("button", { type: "button", text: "↓ Descending", onclick: done(() => onSort("desc")) }),
    ]),
    range && range.node,
    ...values.nodes,
    el("div", { class: "column-menu-actions" }, [
      el("button", { type: "button", text: "Clear filter", disabled: !filter, onclick: done(() => onApply(null)) }),
      apply,
    ]),
  ]);
  box.addEventListener("submit", (event) => {
    event.preventDefault();
    if (apply.disabled) return;
    const next = { picked: values.picked(), from: null, to: null, ...(range ? range.read() : {}) };
    done(() => onApply(next.picked || next.from !== null || next.to !== null ? next : null))();
  });
  values.draw();
  document.body.append(box);
  place(box, button);
  button.setAttribute("aria-expanded", "true");
  open = { box, key: column.key };
  box.querySelector('input[type="search"]').focus({ preventScroll: true });
}
