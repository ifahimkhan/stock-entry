/** Dashboard: the scan at a glance. Draws the numbers of dashboardstats.js; app.js says when and with which rows. */
import { changeHistogram, movers, rsiSplit, sectorCounts, summary, trendSplit } from "./dashboardstats.js";
import { DASH, el, formatDate, formatPercent, isNumber, signClass } from "./format.js";

const PERCENT = 100;
const COUNT_UP_MS = 700;
const LABEL_FITS_FROM = 0.14;   // a part of a split bar narrower than this share prints no figure inside
const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";
const TREND_CLASS = { Bullish: "part-up", Bearish: "part-down", "No trend": "part-flat" };
const RSI_CLASS = { "Below 30": "part-seq-1", "30 to 70": "part-seq-2", "Above 70": "part-seq-3" };   // by range, not by position

const share = (count, total) => (total ? count / total : 0);
const percentText = (ratio) => `${Math.round(ratio * PERCENT)}%`;
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** Counts a figure up from zero once; with reduced motion it is set at once. */
function countUp(node, target, format) {
  if (window.matchMedia(REDUCED_MOTION).matches || !target) {
    node.textContent = format(target);
    return;
  }
  const start = performance.now();
  const step = (now) => {
    const progress = Math.min(1, (now - start) / COUNT_UP_MS);
    const eased = 1 - (1 - progress) ** 3;
    node.textContent = format(target * eased);
    if (progress < 1 && node.isConnected) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function kpi({ label, value, format, note }) {
  const figure = el("p", { class: "kpi-value", text: format(0) });
  countUp(figure, value, format);
  return el("div", { class: "kpi" }, [el("p", { class: "kpi-label", text: label }), figure, el("p", { class: "kpi-note", text: note })]);
}

function kpiRow(stats) {
  const whole = (value) => String(Math.round(value));
  const ofAll = (count) => (stats.total ? `${percentText(share(count, stats.total))} of the stocks` : DASH);
  return el("div", { class: "kpis" }, [
    kpi({ label: "Stocks", value: stats.total, format: whole, note: "in this scan" }),
    kpi({ label: "Rose today", value: stats.advancing, format: whole, note: ofAll(stats.advancing) }),
    kpi({ label: "Fell today", value: stats.declining, format: whole, note: ofAll(stats.declining) }),
    kpi({
      label: "Above the 200-day EMA", value: share(stats.aboveEma200, stats.emaKnown) * PERCENT,
      format: (value) => (stats.emaKnown ? `${Math.round(value)}%` : DASH), note: `${stats.aboveEma200} of ${plural(stats.emaKnown, "stock")}`,
    }),
  ]);
}

function card(title, note, body, extraClass = "") {
  return el("section", { class: `dash-card ${extraClass}`.trim() }, [
    el("h3", { class: "dash-card-title", text: title }),
    note ? el("p", { class: "dash-card-note", text: note }) : null,
    ...body,
  ]);
}

/** A colour swatch and its name, kept together when the legend wraps. */
const legendItem = (colourClass, text) => el("span", { class: "legend-item" }, [
  el("span", { class: `swatch ${colourClass}`, "aria-hidden": "true" }), el("span", { text }),
]);

/** Columns of today's change: falls left of zero, rises right of it. The axis names the edges between the bins. */
function histogram(rows, stats) {
  const bins = changeHistogram(rows);
  const top = Math.max(1, ...bins.map((bin) => bin.count));
  const columns = bins.map((bin, index) => {
    const text = `${bin.label}: ${plural(bin.count, "stock")}`;
    return el("div", { class: "hist-col", title: text, role: "img", "aria-label": text, tabindex: "0" }, [
      el("span", { class: "hist-count", text: String(bin.count) }),
      el("span", { class: `hist-bar bar-${bin.side}`, style: `--size: ${bin.count / top}; --i: ${index}` }),
    ]);
  });
  const edges = ["-5%", "-3%", "-2%", "-1%", "0", "+1%", "+2%", "+3%", "+5%"];
  const axis = el("div", { class: "hist-axis", "aria-hidden": "true" }, edges.map((edge) => el("span", { text: edge })));
  const legend = el("p", { class: "legend" }, [
    legendItem("bar-down", `Fell (${stats.declining})`), legendItem("bar-up", `Rose or flat (${stats.advancing + stats.flat})`),
  ]);
  const middle = isNumber(stats.median) ? `Middle stock: ${formatPercent(stats.median)}.` : "";
  return card("Stocks by today's change", `Number of stocks in each range of change. ${middle}`.trim(), [
    el("div", { class: "hist" }, columns), axis, legend,
  ], "dash-wide");
}

/** One bar per row on a shared baseline, largest first. With onPick the row is a button. */
function rankedBars(items, onPick) {
  const top = Math.max(1, ...items.map((item) => item.count));
  return el("div", { class: "bars" }, items.map((item, index) => {
    const children = [
      el("span", { class: "bar-name", text: item.name }),
      el("span", { class: "bar-track" }, [
        el("span", { class: "bar-fill", style: `--size: ${item.count / top}; --i: ${index}` }),
        el("span", { class: "bar-value", text: String(item.count) }),
      ]),
    ];
    const label = item.tip || `${item.name}: ${plural(item.count, "stock")}`;
    return onPick
      ? el("button", { type: "button", class: "bar-row bar-pick", title: label, onclick: () => onPick(item) }, children)
      : el("div", { class: "bar-row", title: label }, children);
  }));
}

/** One whole split into parts: a figure inside each part that is wide enough, names and counts in the legend. */
function splitBar(heading, partsOf, classOf) {
  const total = partsOf.reduce((sum, part) => sum + part.count, 0);
  if (!total) return el("p", { class: "dash-empty", text: `${heading}: no data in this scan.` });
  const summaryText = partsOf.map((part) => `${part.name} ${plural(part.count, "stock")} (${percentText(share(part.count, total))})`).join(", ");
  const bar = el("div", { class: "split", role: "img", "aria-label": `${heading}: ${summaryText}` }, partsOf.map((part, index) => {
    const ratio = share(part.count, total);
    return el("span", {
      class: `split-part ${classOf(part, index)}`, style: `flex-grow: ${part.count}; --i: ${index}`,
      title: `${part.name}: ${plural(part.count, "stock")} (${percentText(ratio)})`,
    }, [ratio >= LABEL_FITS_FROM ? el("span", { text: percentText(ratio) }) : null]);
  }));
  const legend = el("p", { class: "legend" }, partsOf.map((part, index) => legendItem(classOf(part, index), `${part.name} (${part.count})`)));
  return el("div", { class: "split-block" }, [el("h4", { class: "split-title", text: heading }), bar, legend]);
}

function moverList(heading, stocks, onOpenStock) {
  const items = stocks.map((stock) => el("li", {}, [
    el("button", { type: "button", class: "mover", onclick: (event) => onOpenStock(stock.ticker, event.currentTarget) }, [
      el("span", { class: "mover-name" }, [
        el("span", { class: "ticker", text: stock.ticker }), el("span", { class: "mover-company", text: stock.name || "" }),
      ]),
      el("span", { class: `mover-change ${signClass(stock.pct_change)}`, text: formatPercent(stock.pct_change) }),
    ]),
  ]));
  return el("div", { class: "mover-block" }, [
    el("h4", { class: "split-title", text: heading }),
    items.length ? el("ul", { class: "movers" }, items) : el("p", { class: "dash-empty", text: "None today." }),
  ]);
}

/**
 * @param {HTMLElement} container the dashboard section
 * @param {{ rows: object[]|null, lists: Array<{ id: string, name: string, count: number }>, dataDate: string|null,
 *           scanId: string, loading: boolean, scope: string, extra: HTMLElement|null, onOpenList: (id: string) => void,
 *           onOpenStock: (ticker: string, opener: HTMLElement) => void }} data
 *        extra holds the cards built elsewhere (the Nifty volume profile, the sector rotation graph): the same node is put back on every redraw, so it keeps its state;
 *        rows is null while there is no scan; scanId changes with every scan (same day included); scope names a filter in force, e.g. "Large cap only"
 */
export function renderDashboard(container, { rows, lists, dataDate, scanId, loading, scope, extra, onOpenList, onOpenStock }) {
  // Drawn again only when what it shows changed: a render of the page must not restart the animations.
  const key = JSON.stringify([scanId, dataDate, loading, scope, rows ? rows.length : null, lists.map((list) => [list.id, list.count])]);
  if (container.dataset.shown === key) return;
  container.dataset.shown = key;
  const title = el("h2", { class: "dash-title", text: "Dashboard" });
  if (!rows || !rows.length) {
    const none = scope ? `No stocks to show for this scan (${scope}). Open a list to change the filter.` : "No stocks to show for this scan.";
    const text = loading ? "Loading…" : rows ? none : "Nothing to show yet. Run a scan first.";
    container.replaceChildren(el("div", { class: "dash" }, [title, el("p", { class: "dash-empty", text }), extra]));
    return;
  }
  const stats = summary(rows);
  const sectors = sectorCounts(rows).map((sector) => ({
    ...sector,
    tip: `${sector.name}: ${plural(sector.count, "stock")}, average change ${formatPercent(sector.avgChange)}`,
  }));
  const ranked = [...lists].sort((a, b) => b.count - a.count);
  const { gainers, losers } = movers(rows);
  const when = dataDate ? `Prices up to ${formatDate(dataDate, true)}` : "";
  container.replaceChildren(el("div", { class: "dash" }, [
    el("header", { class: "dash-head" }, [title, el("p", { class: "dash-sub", text: [when, scope].filter(Boolean).join(" · ") })]),
    kpiRow(stats),
    el("div", { class: "dash-grid" }, [
      extra,
      histogram(rows, stats),
      card("Stocks in each list", "Pick a bar to open the list.", [rankedBars(ranked, (list) => onOpenList(list.id))]),
      card("Stocks by sector", "Largest sectors first.", [rankedBars(sectors)]),
      card("Trend and momentum", "", [
        splitBar("Internal trend", trendSplit(rows), (part) => TREND_CLASS[part.name]),
        splitBar("RSI 14", rsiSplit(rows), (part) => RSI_CLASS[part.name]),
      ]),
      card("Largest moves today", "Pick a stock to open it.", [
        el("div", { class: "mover-columns" }, [moverList("Rises", gainers, onOpenStock), moverList("Falls", losers, onOpenStock)]),
      ]),
    ]),
  ]));
}
