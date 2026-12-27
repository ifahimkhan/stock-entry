/** List filters: market cap, timeframe, pattern and a list's own checkbox, behind one "Filters" button.
 *  The panel is a popover under the button, or a sheet from the bottom on phones (web/list.css).
 *  The filters in use show as pills above the list, each removable. app.js owns the state. */
import { CAP_FILTERS } from "./columns.js";
import { el } from "./format.js";
import { PATTERN_FILTERS, START_TIMEFRAME, TIMEFRAME_OPTIONS } from "./swingviews.js";

export const NO_FILTER = "all";   // the "everything" choice of the cap and the pattern filter
const OPEN_CLASS = "filters-open";
const labelOf = (options, id) => options.find((option) => option.id === id)?.label ?? String(id);

/**
 * The filters that narrow `view` right now, in the order the panel shows them.
 * @param {{ tf?: string, patternMatch?: Function, toggle?: { id: string, label: string, outside?: boolean }, zoneKind?: string, kinds?: object[] }} view
 * @param {{ capFilter: string, patternFilter: string, toggles: Record<string, boolean> }} state
 * @returns {Array<{ key: "cap" | "timeframe" | "pattern" | "kind" | "toggle", label: string }>}
 */
export function activeFilters(view, state) {
  return [
    state.capFilter !== NO_FILTER && { key: "cap", label: `${labelOf(CAP_FILTERS, state.capFilter)} cap` },
    view.tf && view.tf !== START_TIMEFRAME && { key: "timeframe", label: labelOf(TIMEFRAME_OPTIONS, view.tf) },
    view.patternMatch && state.patternFilter !== NO_FILTER && { key: "pattern", label: labelOf(PATTERN_FILTERS, state.patternFilter) },
    view.zoneKind && view.zoneKind !== view.kinds[0].id && { key: "kind", label: labelOf(view.kinds, view.zoneKind) },
    view.toggle && !view.toggle.outside && state.toggles[view.toggle.id] && { key: "toggle", label: view.toggle.label },   // an outside box is in sight already
  ].filter(Boolean);
}

const choices = (options, { pressed, text, onPick }) => options.map((option) => el("button", {
  type: "button", "aria-pressed": String(pressed === option.id), text: text(option), onclick: () => onPick(option.id),
}));

/**
 * Fills the groups of the panel for `view`, each choice with its stock count; a group the list does not use is hidden.
 * `rows` are the rows of the list before any filter, `timeframeCount(id)` the stock count of the same signal on a timeframe.
 */
export function renderFilterGroups(dom, { view, state, rows, capMatches, timeframeCount, kindCount, onChange, onTimeframe, onKind }) {
  const ready = Boolean(state.scan);
  // The group being used, to keep the keyboard there: a pick redraws its buttons.
  const focused = [dom.capFilter, dom.timeframeFilter, dom.patternFilter, dom.kindFilter].find((group) => group.contains(document.activeElement));
  dom.capFilter.hidden = !ready;
  dom.capFilter.replaceChildren(...choices(CAP_FILTERS, {
    pressed: state.capFilter, onPick: (id) => onChange({ capFilter: id }),
    text: (cap) => `${cap.label} (${rows.filter((row) => capMatches(row, cap.id)).length})`,
  }));
  dom.timeframeFilter.hidden = !(view.tf && ready);
  if (!dom.timeframeFilter.hidden) {
    dom.timeframeFilter.replaceChildren(...choices(TIMEFRAME_OPTIONS, {
      pressed: view.tf, onPick: onTimeframe, text: (tf) => `${tf.label} (${timeframeCount(tf.id)})`,
    }));
  }
  dom.patternFilter.hidden = !(view.patternMatch && ready);
  if (!dom.patternFilter.hidden) {
    const inCap = rows.filter((row) => capMatches(row, state.capFilter));
    dom.patternFilter.replaceChildren(...choices(PATTERN_FILTERS, {
      pressed: state.patternFilter, onPick: (id) => onChange({ patternFilter: id }),
      text: (option) => `${option.label} (${inCap.filter((row) => view.patternMatch(row, option.id)).length})`,
    }));
  }
  dom.kindFilter.hidden = !(view.zoneKind && ready);   // lists that come in kinds (Near PV / SPV Zone): all zones, PV, SPV
  if (!dom.kindFilter.hidden) {
    dom.kindFilter.replaceChildren(...choices(view.kinds, {
      pressed: view.zoneKind, onPick: onKind, text: (kind) => `${kind.label} (${kindCount(kind.id)})`,
    }));
  }
  dom.listToggle.hidden = !(view.toggle && !view.toggle.outside && ready);
  if (!dom.listToggle.hidden) {
    const { id, label, title } = view.toggle;
    dom.listToggle.title = title;
    dom.listToggleText.textContent = label;
    dom.listToggleBox.checked = Boolean(state.toggles[id]);
    dom.listToggleBox.onchange = () => onChange({ toggles: { ...state.toggles, [id]: dom.listToggleBox.checked } });
  }
  [dom.capFilter, dom.timeframeFilter, dom.patternFilter, dom.kindFilter].forEach((group) => { group.parentElement.hidden = group.hidden; });
  if (focused) focused.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
}

/** One removable pill per filter in use, and their number on the Filters button. */
export function renderActiveFilters(dom, active, onClear) {
  const hadFocus = dom.activeFilters.contains(document.activeElement);
  dom.activeFilters.replaceChildren(...active.map((filter) => el("button", {
    type: "button", class: "pill", "aria-label": `Remove the filter: ${filter.label}`, onclick: () => onClear(filter.key),
  }, [el("span", { text: filter.label }), el("span", { "aria-hidden": "true", text: "✕" })])));
  dom.filterCount.hidden = active.length === 0;
  dom.filterCount.textContent = String(active.length);
  dom.navFilter.classList.toggle("has-active", active.length > 0);
  if (hadFocus) (dom.activeFilters.querySelector("button") || dom.filterButton).focus({ preventScroll: true });
}

/**
 * Opens and closes the panel from `buttons`; a click outside it or on `done` closes it.
 * @returns {{ close: (options?: { refocus?: boolean }) => boolean }} close() tells whether the panel was open; it puts the focus
 *   back on the button that opened the panel unless `refocus` is false
 */
export function initFilterPanel({ panel, buttons, done }) {
  let opener = null;
  const isOpen = () => !panel.hidden;
  const show = (open) => {
    panel.hidden = !open;
    document.body.classList.toggle(OPEN_CLASS, open);
    buttons.forEach((button) => button.setAttribute("aria-expanded", String(open)));
  };
  const close = ({ refocus = true } = {}) => {
    if (!isOpen()) return false;
    show(false);
    if (refocus && opener) opener.focus({ preventScroll: true });
    opener = null;
    return true;
  };
  const open = (button) => {
    opener = button;
    show(true);
    const first = panel.querySelector('[aria-pressed="true"]') || panel.querySelector("button, input, select");
    if (first) first.focus({ preventScroll: true });
  };
  buttons.forEach((button) => button.addEventListener("click", () => (isOpen() ? close() : open(button))));
  done.addEventListener("click", () => close());
  // composedPath, not contains(): picking a choice redraws its group, so the clicked button is already out of the page.
  document.addEventListener("click", (event) => {
    const path = event.composedPath();
    if (isOpen() && !path.includes(panel) && !buttons.some((button) => path.includes(button))) close({ refocus: false });   // the focus stays on what was clicked
  });
  return { close };
}
