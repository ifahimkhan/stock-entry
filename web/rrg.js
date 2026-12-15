/** Sector rotation graph of the dashboard: NSE sector indices against the Nifty 50, week by week or day by day.
 *  The server works out the numbers (stock_entry/rrg.py); rrgmath.js holds the arithmetic of the drawing. */
import { el, formatDate } from "./format.js";
import { CENTRE, QUADRANTS, axisRange, placeLabels, pointAt, quadrantOf, tableRows, ticksOf, trailAt, turnsOf } from "./rrgmath.js";

const SVG_NS = "http://www.w3.org/2000/svg";
// Drawing sizes in the graph's own units. On a narrow card a smaller drawing is used, so its text is not scaled down to nothing.
const WIDE = { width: 640, height: 460, left: 46, right: 626, top: 14, bottom: 418 };
const NARROW = { width: 360, height: 372, left: 34, right: 352, top: 12, bottom: 332 };
const NARROW_BELOW_PX = 520;
const TAIL_WEEKS = 6;         // how far back each trail reaches, in weeks (or days)
const INTRO_WEEKS = 10;       // played once when the graph first shows
const STEP_MS = 420;          // one week (or day) of play
/** The time units of the graph, the default first: `value` is what the server is asked for. */
const TIME_UNITS = [
  { value: "weekly", option: "Weekly", one: "week", many: "weeks", slider: "Week", when: (date) => `Week ending ${date}`, spoken: (date) => `week ending ${date}` },
  { value: "daily", option: "Daily", one: "day", many: "days", slider: "Day", when: (date) => date, spoken: (date) => date },
];
const unitOf = (timeframe) => TIME_UNITS.find((unit) => unit.value === timeframe) || TIME_UNITS[0];
/** The formulas of the graph, the default first: `value` is what the server is asked for. */
const FORMULAS = [
  { value: "ratio", option: "Ratio to average",
    method: (window, many) => `RS-Ratio and RS-Momentum are the relative strength against its own ${window}-${many.slice(0, -1)} average, in percent: `
      + "a volatile sector moves farther from 100 than a calm one. The published JdK formulas are not public, so values are close to a licensed RRG chart, not identical." },
  { value: "zscore", option: "Z-score",
    method: (window, many) => `RS-Ratio and RS-Momentum are z-scores over ${window} ${many}: how many standard deviations the relative strength is from its own average, `
      + "plus 100. Calm and volatile sectors share one scale; the size of the out-performance is not shown. Not the licensed JdK formula." },
];
const formulaOf = (value) => FORMULAS.find((formula) => formula.value === value) || FORMULAS[0];
const BREADTH_DAYS = ["50", "200"];   // the averages of the two breadth columns
/** Text of one breadth cell: "8 of 10 · 80%". @param {{state: string, bySymbol?: object}} breadth */
function breadthText(breadth, symbol, days) {
  if (breadth.state === "loading") return "…";
  const count = breadth.state === "ready" && breadth.bySymbol[symbol] ? breadth.bySymbol[symbol].averages[days] : null;
  if (!count || count.pct === null || count.pct === undefined) return "–";
  return `${count.above} of ${count.counted} · ${Math.round(count.pct)}%`;
}
/** The line under the table that says what the breadth columns are, or why they are empty. */
function breadthNote(breadth) {
  if (breadth.state === "loading") return "Sector breadth: loading the prices of the member stocks…";
  if (breadth.state === "failed") return `Sector breadth could not be loaded: ${breadth.error}`;
  const missing = breadth.data.missing.length ? ` No data for: ${breadth.data.missing.join(", ")}.` : "";
  return `Above 50-day / 200-day: member stocks of the NSE sector index that closed above their own 50- and 200-day average on ${formatDate(breadth.data.as_of, true)} `
    + `(always daily, whatever the time unit). A strong sector with few members above rests on a few heavy stocks.${missing}`;
}
const LABEL = { gap: 9, height: 12, charWidth: 6.3, pad: 4 };
const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";
/** Where each quadrant's name sits in the plot. */
const cornersOf = (PLOT) => ({
  Improving: { x: PLOT.left + 8, y: PLOT.top + 16, anchor: "start" }, Leading: { x: PLOT.right - 8, y: PLOT.top + 16, anchor: "end" },
  Lagging: { x: PLOT.left + 8, y: PLOT.bottom - 8, anchor: "start" }, Weakening: { x: PLOT.right - 8, y: PLOT.bottom - 8, anchor: "end" },
});

function svg(tag, attrs = {}, children = []) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "text") node.textContent = value;
    else if (value !== null && value !== undefined) node.setAttribute(key, value);
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

const fixed2 = (value) => value.toFixed(2);
const klass = (quadrant) => `q-${quadrant.toLowerCase()}`;
const listText = (names) => (names.length ? names.join(", ") : "none");

/** The plot without the sectors: quadrant fields and names, grid, centre lines, tick values and axis names. */
function frame(range, toX, toY, PLOT) {
  const centreX = toX(CENTRE);
  const centreY = toY(CENTRE);
  const field = (quadrant, x, y, width, height) => svg("rect", { class: `rrg-field ${klass(quadrant)}`, x, y, width, height });
  const ticks = ticksOf(range);
  return [
    field("Improving", PLOT.left, PLOT.top, centreX - PLOT.left, centreY - PLOT.top),
    field("Leading", centreX, PLOT.top, PLOT.right - centreX, centreY - PLOT.top),
    field("Lagging", PLOT.left, centreY, centreX - PLOT.left, PLOT.bottom - centreY),
    field("Weakening", centreX, centreY, PLOT.right - centreX, PLOT.bottom - centreY),
    ...ticks.filter((tick) => tick !== CENTRE).flatMap((tick) => [
      svg("line", { class: "rrg-grid", x1: toX(tick), x2: toX(tick), y1: PLOT.top, y2: PLOT.bottom }),
      svg("line", { class: "rrg-grid", y1: toY(tick), y2: toY(tick), x1: PLOT.left, x2: PLOT.right }),
    ]),
    svg("line", { class: "rrg-centre", x1: centreX, x2: centreX, y1: PLOT.top, y2: PLOT.bottom }),
    svg("line", { class: "rrg-centre", y1: centreY, y2: centreY, x1: PLOT.left, x2: PLOT.right }),
    ...ticks.flatMap((tick) => [
      svg("text", { class: "rrg-tick", x: toX(tick), y: PLOT.bottom + 15, "text-anchor": "middle", text: String(tick) }),
      svg("text", { class: "rrg-tick", x: PLOT.left - 7, y: toY(tick) + 4, "text-anchor": "end", text: String(tick) }),
    ]),
    ...Object.entries(cornersOf(PLOT)).map(([name, spot]) => svg("text", { class: "rrg-corner", x: spot.x, y: spot.y, "text-anchor": spot.anchor, text: name })),
    svg("text", { class: "rrg-axis-name", x: (PLOT.left + PLOT.right) / 2, y: PLOT.height - 6, "text-anchor": "middle", text: "RS-Ratio: strength against the Nifty 50 →" }),
    svg("text", { class: "rrg-axis-name", transform: `translate(12 ${(PLOT.top + PLOT.bottom) / 2}) rotate(-90)`, "text-anchor": "middle", text: "RS-Momentum →" }),
  ];
}

/** Builds the graph for `data` inside `card`: its controls keep it going.
 *  `pickers` are the time unit and formula dropdowns, put next to the play controls; `getBreadth` gives the
 *  sector breadth as it is now ({ state: "loading" | "ready" | "failed", ... }).
 *  @returns {() => void} draws the table again, for when the breadth has arrived */
function drawGraph(card, data, pickers, getBreadth) {
  const unit = unitOf(data.timeframe);
  const formula = formulaOf(data.formula);
  const sectors = data.sectors;
  const lastWeek = data.dates.length - 1;
  const range = axisRange(sectors);
  const PLOT = card.clientWidth > 0 && card.clientWidth < NARROW_BELOW_PX ? NARROW : WIDE;   // sized once, for the card as it is now
  const toX = (ratio) => PLOT.left + ((ratio - range.min) / (range.max - range.min)) * (PLOT.right - PLOT.left);
  const toY = (momentum) => PLOT.bottom - ((momentum - range.min) / (range.max - range.min)) * (PLOT.bottom - PLOT.top);
  const reduced = () => window.matchMedia(REDUCED_MOTION).matches;
  let position = lastWeek;   // may lie between two weeks while it plays
  let focus = null;          // symbol of the sector picked in the table: the others fade
  let frameId = 0;           // of the running animation frame, 0 when none
  let timerId = 0;           // of the running week-by-week timer (reduced motion), 0 when none
  let labelSpots = [];

  const marks = sectors.map((sector) => {
    const trail = svg("polyline", { class: "rrg-trail" });
    const dots = svg("g", { class: "rrg-dots" });
    const tip = svg("title");
    const head = svg("circle", { class: "rrg-head", r: 5 }, [tip]);
    const label = svg("text", { class: "rrg-label", text: sector.name });
    return { sector, trail, dots, head, tip, label, group: svg("g", { class: "rrg-sector" }, [trail, dots, head, label]) };
  });
  const plot = svg("svg", { class: "rrg-plot", viewBox: `0 0 ${PLOT.width} ${PLOT.height}`, role: "img" }, [
    ...frame(range, toX, toY, PLOT), ...marks.map((mark) => mark.group),
  ]);

  const playButton = el("button", { type: "button", class: "rrg-play" });
  const slider = el("input", { type: "range", class: "rrg-slider", min: "0", max: String(lastWeek), step: "1", "aria-label": unit.slider });
  const weekText = el("span", { class: "rrg-week", "aria-live": "off" });
  const turnsText = el("p", { class: "rrg-turns" });
  const tableBody = el("tbody");
  const breadthLine = el("p", { class: "rrg-method rrg-breadth-note" });

  const placeAll = () => {
    const heads = marks.map((mark) => {
      const at = pointAt(mark.sector.points, Math.round(position));   // placed for the nearest week, see drawMarks
      return { x: toX(at.ratio), y: toY(at.momentum), width: mark.sector.name.length * LABEL.charWidth + LABEL.pad };
    });
    labelSpots = placeLabels(heads, { ...PLOT, gap: LABEL.gap, height: LABEL.height });
  };

  /** Moves every sector to `position`. Labels keep their side of the point between two weeks, so they do not jump. */
  const drawMarks = () => {
    marks.forEach((mark, index) => {
      const trail = trailAt(mark.sector.points, position, TAIL_WEEKS);
      const at = trail[trail.length - 1];
      const x = toX(at.ratio);
      const y = toY(at.momentum);
      mark.trail.setAttribute("points", trail.map((spot) => `${toX(spot.ratio).toFixed(1)},${toY(spot.momentum).toFixed(1)}`).join(" "));
      mark.dots.replaceChildren(...trail.slice(0, -1).map((spot) => svg("circle", { r: 2, cx: toX(spot.ratio).toFixed(1), cy: toY(spot.momentum).toFixed(1) })));
      mark.head.setAttribute("cx", x.toFixed(1));
      mark.head.setAttribute("cy", y.toFixed(1));
      mark.group.setAttribute("class", `rrg-sector ${klass(quadrantOf(at.ratio, at.momentum))}${focus && focus !== mark.sector.symbol ? " is-faded" : ""}`);
      const spot = labelSpots[index];
      const head = pointAt(mark.sector.points, Math.round(position));
      mark.label.setAttribute("x", (spot.x + x - toX(head.ratio)).toFixed(1));
      mark.label.setAttribute("y", (spot.y + y - toY(head.momentum)).toFixed(1));
      mark.label.setAttribute("text-anchor", spot.anchor);
    });
  };

  /** What changes only from week to week: the date, the table, the turns and the texts read by assistive tools. */
  const drawWeek = () => {
    const week = Math.round(position);
    const rows = tableRows(sectors, week, TAIL_WEEKS);
    slider.value = String(week);
    slider.setAttribute("aria-valuetext", unit.when(formatDate(data.dates[week], true)));
    weekText.textContent = unit.when(formatDate(data.dates[week], true));
    const turns = turnsOf(sectors, week, TAIL_WEEKS);
    turnsText.replaceChildren(
      el("span", {}, [el("strong", { text: "Turned up " }), el("span", { text: `(into Improving or Leading in ${TAIL_WEEKS} ${unit.many}): ${listText(turns.up)}.` })]),
      el("span", {}, [el("strong", { text: "Turned down " }), el("span", { text: `(into Weakening or Lagging): ${listText(turns.down)}.` })]),
    );
    plot.setAttribute("aria-label", `Sector rotation against the ${data.benchmark}, ${unit.spoken(formatDate(data.dates[week], true))}. `
      + rows.map((row) => `${row.name}: ${row.to}`).join(", "));
    marks.forEach((mark) => {
      const at = mark.sector.points[week];
      mark.tip.textContent = `${mark.sector.name}: RS-Ratio ${fixed2(at.ratio)}, RS-Momentum ${fixed2(at.momentum)} (${quadrantOf(at.ratio, at.momentum)})`;
    });
    // The rows are built again: the sector button that had the keyboard focus gets it back.
    const focused = tableBody.contains(document.activeElement) ? document.activeElement.dataset.symbol : null;
    const breadth = getBreadth();
    breadthLine.textContent = breadthNote(breadth);
    tableBody.replaceChildren(...rows.map((row) => el("tr", { class: focus === row.symbol ? "is-picked" : "" }, [
      el("th", { scope: "row" }, [el("button", {
        type: "button", class: "rrg-pick", "data-symbol": row.symbol, "aria-pressed": String(focus === row.symbol), title: "Show this sector alone in the graph",
        onclick: () => { focus = focus === row.symbol ? null : row.symbol; drawMarks(); drawWeek(); },
      }, [el("span", { text: row.name })])]),
      el("td", {}, [el("span", { class: `rrg-swatch ${klass(row.to)}`, "aria-hidden": "true" }), el("span", { text: row.to })]),
      el("td", { class: "num", text: fixed2(row.ratio) }),
      el("td", { class: "num", text: fixed2(row.momentum) }),
      el("td", { text: row.turned ? `${row.from} → ${row.to}` : `Stayed ${row.to}` }),
      ...BREADTH_DAYS.map((days) => el("td", { class: "num", text: breadthText(breadth, row.symbol, days) })),
    ])));
    const again = focused ? [...tableBody.querySelectorAll(".rrg-pick")].find((button) => button.dataset.symbol === focused) : null;
    if (again) again.focus({ preventScroll: true });
  };

  const show = (next) => {
    const weekChanged = Math.round(next) !== Math.round(position);
    position = next;
    if (weekChanged || Number.isInteger(next)) placeAll();
    drawMarks();
    if (weekChanged || Number.isInteger(next)) drawWeek();
  };

  const playing = () => frameId !== 0 || timerId !== 0;
  const onScreen = () => card.isConnected && card.offsetParent !== null;   // not removed, and its dashboard not hidden
  const setPlayText = () => {
    playButton.textContent = playing() ? "Pause" : position >= lastWeek ? "Replay" : "Play";
  };
  const stop = () => {
    if (frameId) cancelAnimationFrame(frameId);
    if (timerId) clearTimeout(timerId);
    frameId = 0;
    timerId = 0;
    show(Math.round(position));
    setPlayText();
  };
  /** Plays from `from` to the latest week: smoothly, or week by week when motion is reduced. */
  const play = (from) => {
    stop();
    show(from);
    if (reduced()) {
      const tick = () => {
        if (onScreen()) show(position + 1);
        if (position >= lastWeek || !onScreen()) { stop(); return; }
        timerId = setTimeout(tick, STEP_MS);
      };
      timerId = setTimeout(tick, STEP_MS);
    } else {
      const startedAt = performance.now();
      const tick = (now) => {
        const next = Math.min(lastWeek, from + Math.max(0, now - startedAt) / STEP_MS);
        if (!onScreen()) { stop(); return; }
        if (next >= lastWeek) { position = lastWeek; stop(); return; }   // stop draws the week it ends on
        show(next);
        frameId = requestAnimationFrame(tick);
      };
      frameId = requestAnimationFrame(tick);
    }
    setPlayText();
  };
  playButton.addEventListener("click", () => {
    if (playing()) stop();
    else play(position >= lastWeek ? 0 : Math.round(position));
  });
  slider.addEventListener("input", () => {
    const week = Number(slider.value);   // read first: stopping redraws the week and puts the slider back on it
    stop();
    show(week);
    setPlayText();
  });

  const missing = data.missing.length ? ` No data for: ${data.missing.join(", ")}.` : "";
  card.replaceChildren(
    el("h3", { class: "dash-card-title", text: `Sector rotation against the ${data.benchmark}` }),
    el("p", { class: "dash-card-note", text: `NSE sector indices, ${unit.value}. Each trail is the last ${TAIL_WEEKS} ${unit.many}; the dot is the ${unit.one} shown.${missing}` }),
    el("div", { class: "rrg-controls" }, [...pickers, playButton, slider, weekText]),
    el("div", { class: "rrg-body" }, [
      plot,
      el("div", { class: "rrg-side" }, [
        turnsText,
        el("dl", { class: "rrg-guide" }, QUADRANTS.flatMap((quadrant) => [
          el("dt", {}, [el("span", { class: `rrg-swatch ${klass(quadrant.name)}`, "aria-hidden": "true" }), el("span", { text: quadrant.name })]),
          el("dd", { text: quadrant.reading }),
        ])),
        el("p", { class: "rrg-method", text: "Sectors tend to move clockwise: Leading, Weakening, Lagging, Improving. "
          + `${formula.method(data.window, unit.many)} A reading aid, not a recommendation.` }),
      ]),
    ]),
    el("div", { class: "table-wrap rrg-table-wrap" }, [el("table", { class: "rrg-table" }, [
      el("thead", {}, [el("tr", {}, ["Sector", "Quadrant", "RS-Ratio", "RS-Momentum", `Over ${TAIL_WEEKS} ${unit.many}`,
        ...BREADTH_DAYS.map((days) => `Above ${days}-day`)].map((text, index) => (
        el("th", { scope: "col", class: index === 2 || index === 3 || index > 4 ? "num" : "", text }))))]),
      tableBody,
    ])]),
    breadthLine,
  );
  placeAll();
  drawMarks();
  drawWeek();
  setPlayText();
  if (!reduced() && lastWeek >= INTRO_WEEKS) play(lastWeek - INTRO_WEEKS);   // once: the trails rotate into place
  return drawWeek;
}

/**
 * @param {(timeframe: string, formula: string) => Promise<object>} load asks the server for the graph's data in a
 *        time unit ("weekly" or "daily") and formula ("ratio" or "zscore")
 * @param {() => Promise<object>} loadBreadth asks the server for the sector breadth; asked once, with the first graph
 * @returns {{ node: HTMLElement, show: () => void }} the card to put in the dashboard, and what to call when the
 *          dashboard is shown: the data is asked for once, the first time
 */
export function createRrgCard(load, loadBreadth) {
  const node = el("section", { class: "dash-card dash-wide rrg-card", "aria-label": "Sector rotation" });
  let asked = false;
  const chosen = { timeframe: TIME_UNITS[0].value, formula: FORMULAS[0].value };
  let request = 0;   // of the latest load: an answer to an earlier one is dropped
  let breadth = { state: "loading" };
  let redrawTable = null;   // of the graph on the card, null while a message shows
  /** One dropdown. Built again with each drawing; `refocus` names the one that gets the keyboard focus back. */
  const picker = (name, label, options, refocus) => {
    const select = el("select", { onchange: () => { chosen[name] = select.value; fetchData(name); } },
      options.map((option) => el("option", { value: option.value, text: option.option })));
    select.value = chosen[name];
    if (refocus === name) queueMicrotask(() => select.focus({ preventScroll: true }));
    return el("label", { class: "rrg-timeframe" }, [el("span", { text: label }), select]);
  };
  const pickers = (refocus) => [picker("timeframe", "Time unit", TIME_UNITS, refocus), picker("formula", "Formula", FORMULAS, refocus)];
  const message = (text, retry, refocus) => {
    redrawTable = null;
    node.replaceChildren(
      el("h3", { class: "dash-card-title", text: "Sector rotation against the Nifty 50" }),
      el("p", { class: "dash-empty", role: retry ? "alert" : null, text }),
      retry ? el("div", { class: "rrg-controls" }, [...pickers(refocus), el("button", { type: "button", onclick: () => retry(null), text: "Try again" })]) : null,
    );
  };
  const fetchData = async (refocus = null) => {
    request += 1;
    const mine = request;
    message("Loading sector index prices…");
    try {
      const data = await load(chosen.timeframe, chosen.formula);
      if (mine === request) redrawTable = drawGraph(node, data, pickers(refocus), () => breadth);
    } catch (error) {
      if (mine === request) message(error instanceof Error ? error.message : "The sector rotation graph could not be loaded.", fetchData, refocus);
    }
  };
  /** The breadth does not depend on the time unit or formula: asked for once, the table is filled in when it comes. */
  const fetchBreadth = async () => {
    try {
      const data = await loadBreadth();
      breadth = { state: "ready", data, bySymbol: Object.fromEntries(data.sectors.map((sector) => [sector.symbol, sector])) };
    } catch (error) {
      breadth = { state: "failed", error: error instanceof Error ? error.message : "no answer from the server." };
    }
    if (redrawTable) redrawTable();
  };
  return {
    node,
    show: () => {
      if (asked) return;
      asked = true;
      fetchData();
      if (loadBreadth) fetchBreadth();
      else breadth = { state: "failed", error: "not available here." };
    },
  };
}
