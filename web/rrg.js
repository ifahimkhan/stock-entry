/** Sector rotation graph of the dashboard: NSE sector indices against the Nifty 50, week by week or day by day.
 *  The server works out the numbers (stock_entry/rrg.py); rrgmath.js holds the arithmetic of the drawing. */
import { el, formatDate } from "./format.js";
import { ALL_CAPS, CENTRE, QUADRANTS, axisRange, capCounts, fitRange, stocksOfCap, placeLabels, pointAt, quadrantOf, tableRows, ticksIn, ticksOf, trailAt, turnsOf } from "./rrgmath.js";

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
/** The card's heading, with a Close button when the card can be closed. */
const titleRow = (text, onClose) => el("div", { class: "rrg-title-row" }, [
  el("h3", { class: "dash-card-title", text }),
  onClose ? el("button", { type: "button", class: "rrg-close", onclick: onClose, text: "Close" }) : null,
]);
const klass = (quadrant) => `q-${quadrant.toLowerCase()}`;
const listText = (names) => (names.length ? names.join(", ") : "none");

/** The plot without the sectors: quadrant fields and names, grid, centre lines, tick values and axis names.
 *  `ticks` holds the tick values of each axis: { x: number[], y: number[] }. */
function frame(ticks, toX, toY, PLOT, benchmark) {
  const centreX = toX(CENTRE);
  const centreY = toY(CENTRE);
  const field = (quadrant, x, y, width, height) => svg("rect", { class: `rrg-field ${klass(quadrant)}`, x, y, width, height });
  return [
    field("Improving", PLOT.left, PLOT.top, centreX - PLOT.left, centreY - PLOT.top),
    field("Leading", centreX, PLOT.top, PLOT.right - centreX, centreY - PLOT.top),
    field("Lagging", PLOT.left, centreY, centreX - PLOT.left, PLOT.bottom - centreY),
    field("Weakening", centreX, centreY, PLOT.right - centreX, PLOT.bottom - centreY),
    ...ticks.x.filter((tick) => tick !== CENTRE).map((tick) => svg("line", { class: "rrg-grid", x1: toX(tick), x2: toX(tick), y1: PLOT.top, y2: PLOT.bottom })),
    ...ticks.y.filter((tick) => tick !== CENTRE).map((tick) => svg("line", { class: "rrg-grid", y1: toY(tick), y2: toY(tick), x1: PLOT.left, x2: PLOT.right })),
    svg("line", { class: "rrg-centre", x1: centreX, x2: centreX, y1: PLOT.top, y2: PLOT.bottom }),
    svg("line", { class: "rrg-centre", y1: centreY, y2: centreY, x1: PLOT.left, x2: PLOT.right }),
    ...ticks.x.map((tick) => svg("text", { class: "rrg-tick", x: toX(tick), y: PLOT.bottom + 15, "text-anchor": "middle", text: String(tick) })),
    ...ticks.y.map((tick) => svg("text", { class: "rrg-tick", x: PLOT.left - 7, y: toY(tick) + 4, "text-anchor": "end", text: String(tick) })),
    ...Object.entries(cornersOf(PLOT)).map(([name, spot]) => svg("text", { class: "rrg-corner", x: spot.x, y: spot.y, "text-anchor": spot.anchor, text: name })),
    svg("text", { class: "rrg-axis-name", x: (PLOT.left + PLOT.right) / 2, y: PLOT.height - 6, "text-anchor": "middle", text: `RS-Ratio: strength against the ${benchmark} →` }),
    svg("text", { class: "rrg-axis-name", transform: `translate(12 ${(PLOT.top + PLOT.bottom) / 2}) rotate(-90)`, "text-anchor": "middle", text: "RS-Momentum →" }),
  ];
}

/** Builds the graph for `data` inside `card`: its controls keep it going.
 *  `pickers` are the dropdowns, put next to the play controls. `view` says what is drawn (SECTOR_VIEW or
 *  STOCK_VIEW) and may add: getBreadth() for the breadth columns ({ state: "loading" | "ready" | "failed", ... }),
 *  initialFocus() for the row picked from the start, onPick(row | null) called when a row is picked or the pick is
 *  taken back, onClose() for a Close button.
 *  @returns {{ redraw: () => void, setFocus: (symbol: string|null) => void }} redraw draws the table again (the
 *           breadth has arrived); setFocus picks a row from outside */
function drawGraph(card, data, pickers, view) {
  const getBreadth = view.getBreadth || null;
  const capOf = Object.fromEntries(data.sectors.map((sector) => [sector.symbol, sector.cap]));
  const unit = unitOf(data.timeframe);
  const formula = formulaOf(data.formula);
  const sectors = data.sectors;
  const lastWeek = data.dates.length - 1;
  // Sectors: one scale for both axes, centred on 100. Stocks (view.fit): each axis fitted to its own values.
  const square = axisRange(sectors);
  const values = (key) => sectors.flatMap((sector) => sector.points.map((point) => point[key]));
  const rangeX = view.fit ? fitRange(values("ratio")) : square;
  const rangeY = view.fit ? fitRange(values("momentum")) : square;
  const ticks = view.fit ? { x: ticksIn(rangeX), y: ticksIn(rangeY) } : { x: ticksOf(square), y: ticksOf(square) };
  const PLOT = card.clientWidth > 0 && card.clientWidth < NARROW_BELOW_PX ? NARROW : WIDE;   // sized once, for the card as it is now
  const toX = (ratio) => PLOT.left + ((ratio - rangeX.min) / (rangeX.max - rangeX.min)) * (PLOT.right - PLOT.left);
  const toY = (momentum) => PLOT.bottom - ((momentum - rangeY.min) / (rangeY.max - rangeY.min)) * (PLOT.bottom - PLOT.top);
  const reduced = () => window.matchMedia(REDUCED_MOTION).matches;
  let position = lastWeek;   // may lie between two weeks while it plays
  let focus = view.initialFocus ? view.initialFocus() : null;   // symbol of the row picked in the table: the others fade
  if (focus && !sectors.some((sector) => sector.symbol === focus)) focus = null;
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
    ...frame(ticks, toX, toY, PLOT, data.benchmark), ...marks.map((mark) => mark.group),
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
    plot.setAttribute("aria-label", `${view.spoken(data)}, ${unit.spoken(formatDate(data.dates[week], true))}. `
      + rows.map((row) => `${row.name}: ${row.to}`).join(", "));
    marks.forEach((mark) => {
      const at = mark.sector.points[week];
      mark.tip.textContent = `${mark.sector.name}: RS-Ratio ${fixed2(at.ratio)}, RS-Momentum ${fixed2(at.momentum)} (${quadrantOf(at.ratio, at.momentum)})`;
    });
    // The rows are built again: the sector button that had the keyboard focus gets it back.
    const focused = tableBody.contains(document.activeElement) ? document.activeElement.dataset.symbol : null;
    const breadth = getBreadth ? getBreadth() : null;
    if (breadth) breadthLine.textContent = breadthNote(breadth);
    tableBody.replaceChildren(...rows.map((row) => el("tr", { class: focus === row.symbol ? "is-picked" : "" }, [
      el("th", { scope: "row" }, [el("button", {
        type: "button", class: "rrg-pick", "data-symbol": row.symbol, "aria-pressed": String(focus === row.symbol), title: view.pickTitle,
        onclick: () => {
          focus = focus === row.symbol ? null : row.symbol;
          drawMarks();
          drawWeek();
          if (view.onPick) view.onPick(focus ? { symbol: row.symbol, name: row.name } : null);
        },
      }, [el("span", { text: row.name })])]),
      ...(view.capColumn ? [el("td", { text: capOf[row.symbol] || "—" })] : []),
      el("td", {}, [el("span", { class: `rrg-swatch ${klass(row.to)}`, "aria-hidden": "true" }), el("span", { text: row.to })]),
      el("td", { class: "num", text: fixed2(row.ratio) }),
      el("td", { class: "num", text: fixed2(row.momentum) }),
      el("td", { text: row.turned ? `${row.from} → ${row.to}` : `Stayed ${row.to}` }),
      ...(breadth ? BREADTH_DAYS.map((days) => el("td", { class: "num", text: breadthText(breadth, row.symbol, days) })) : []),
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
    titleRow(view.title(data), view.onClose),
    el("p", { class: "dash-card-note", text: `${view.note(data, unit, view.chosen || {})} Each trail is the last ${TAIL_WEEKS} ${unit.many}; the dot is the ${unit.one} shown.${missing}` }),
    el("div", { class: "rrg-controls" }, [...pickers, playButton, slider, weekText]),
    el("div", { class: "rrg-body" }, [
      plot,
      el("div", { class: "rrg-side" }, [
        turnsText,
        el("dl", { class: "rrg-guide" }, QUADRANTS.flatMap((quadrant) => [
          el("dt", {}, [el("span", { class: `rrg-swatch ${klass(quadrant.name)}`, "aria-hidden": "true" }), el("span", { text: quadrant.name })]),
          el("dd", { text: quadrant.reading.replace("the Nifty 50", `the ${data.benchmark}`) }),
        ])),
        el("p", { class: "rrg-method", text: `${view.plural} tend to move clockwise: Leading, Weakening, Lagging, Improving. `
          + `${formula.method(data.window, unit.many)} A reading aid, not a recommendation.` }),
      ]),
    ]),
    el("div", { class: "table-wrap rrg-table-wrap" }, [el("table", { class: "rrg-table" }, [
      el("thead", {}, [el("tr", {}, [view.head, ...(view.capColumn ? ["Cap"] : []), "Quadrant", "RS-Ratio", "RS-Momentum", `Over ${TAIL_WEEKS} ${unit.many}`,
        ...(getBreadth ? BREADTH_DAYS.map((days) => `Above ${days}-day`) : [])].map((text, index) => (
        el("th", { scope: "col", class: index === 2 || index === 3 || index > 4 ? "num" : "", text }))))]),
      tableBody,
    ])]),
    getBreadth ? breadthLine : null,
  );
  placeAll();
  drawMarks();
  drawWeek();
  setPlayText();
  if (!reduced() && lastWeek >= INTRO_WEEKS) play(lastWeek - INTRO_WEEKS);   // once: the trails rotate into place
  return {
    redraw: drawWeek,
    setFocus: (symbol) => { focus = symbol; drawMarks(); drawWeek(); },
  };
}

const CAP_OPTIONS = [
  { value: ALL_CAPS, option: "All caps" }, { value: "Large", option: "Large cap" },
  { value: "Mid", option: "Mid cap" }, { value: "Small", option: "Small cap" },
];
/** "Large 3, Mid 5, Small 2." with the stocks of unknown market cap named last. */
const capSummary = (stocks) => {
  const counts = capCounts(stocks);
  return `Large ${counts.Large}, Mid ${counts.Mid}, Small ${counts.Small}${counts.unknown ? `, market cap not known ${counts.unknown}` : ""}.`;
};
/** First words of the note under the stock graph's title: which stocks show. `data.all` holds every stock. */
const capNote = (data, cap) => {
  const all = data.all || data.sectors;
  const index = `the Nifty ${data.sector.name} index`;
  return cap && cap !== ALL_CAPS
    ? `${data.sectors.length} ${cap} cap of the ${all.length} member stocks of ${index} (${capSummary(all).slice(0, -1)})`
    : `Member stocks of ${index} (${capSummary(all).slice(0, -1)})`;
};

/** What the two graphs differ in. `title`, `note` and `spoken` take the data; the rest are fixed texts. */
const SECTOR_VIEW = {
  title: (data) => `Sector rotation against the ${data.benchmark}`,
  note: (data, unit) => `NSE sector indices, ${unit.value}.`,
  spoken: (data) => `Sector rotation against the ${data.benchmark}`,
  head: "Sector", plural: "Sectors", pickTitle: "Show the stocks of this sector in a graph below",
};
const STOCK_VIEW = {
  title: (data) => `${data.sector.name} stocks against the ${data.benchmark}`,
  note: (data, unit, chosen) => `${capNote(data, chosen.cap)}, ${unit.value}.`,
  shownData: (data, chosen) => ({ ...data, sectors: stocksOfCap(data.sectors, chosen.cap) }),
  emptyText: (data, chosen) => `No ${chosen.cap} cap stock in the Nifty ${data.sector.name} index. ${capSummary(data.all || data.sectors)}`,
  capColumn: true,
  spoken: (data) => `${data.sector.name} stocks against the ${data.benchmark}`,
  head: "Stock", plural: "Stocks", pickTitle: "Show this stock alone in the graph", fit: true,
};

/**
 * One card with a rotation graph: its dropdowns, its loading and error texts, and the graph itself.
 * @param {{ ariaLabel: string, plainTitle: string, loadingText: string, choices: Array<{name: string, label: string, options: Array<{value: string, option: string}>}>,
 *           load: (chosen: object) => Promise<object>, view: object, initial?: object }} options `chosen` holds the value of each
 *        dropdown by its name; `initial` gives the values to start with (else the first option of each)
 * @returns {{ node: HTMLElement, chosen: object, fetchData: () => void, redraw: () => void, setFocus: (symbol: string|null) => void }}
 */
function rotationCard({ ariaLabel, plainTitle, loadingText, choices, load, view, initial = {} }) {
  const node = el("section", { class: "dash-card rrg-card", "aria-label": ariaLabel });
  const chosen = Object.fromEntries(choices.map((choice) => [choice.name, initial[choice.name] || choice.options[0].value]));
  let request = 0;    // of the latest load: an answer to an earlier one is dropped
  let graph = null;   // of the graph on the card, null while a message shows
  let answer = null;  // the server's latest answer: a `local` dropdown (a filter) draws it again without asking
  /** The dropdowns. Built again with each drawing; `refocus` names the one that gets the keyboard focus back. */
  const pickers = (refocus) => choices.map((choice) => {
    const select = el("select", { onchange: () => {
      chosen[choice.name] = select.value;
      if (choice.local && answer) draw(choice.name);
      else fetchData(choice.name);
    } },
      choice.options.map((option) => el("option", { value: option.value, text: option.option })));
    select.value = chosen[choice.name];
    if (refocus === choice.name) queueMicrotask(() => select.focus({ preventScroll: true }));
    return el("label", { class: "rrg-timeframe" }, [el("span", { text: choice.label }), select]);
  });
  const message = (text, retry, refocus) => {
    graph = null;
    node.replaceChildren(
      titleRow(plainTitle, view.onClose),
      el("p", { class: "dash-empty", role: retry ? "alert" : null, text }),
      retry ? el("div", { class: "rrg-controls" }, [...pickers(refocus), el("button", { type: "button", onclick: () => retry(null), text: "Try again" })]) : null,
    );
  };
  /** Draws the kept answer, filtered by the view when it has a filter. Nothing left to show: a text with the dropdowns. */
  const draw = (refocus) => {
    const shown = view.shownData ? { ...view.shownData(answer, chosen), all: answer.sectors } : answer;
    if (shown.sectors.length) {
      graph = drawGraph(node, shown, pickers(refocus), { ...view, chosen });
      return;
    }
    graph = null;
    node.replaceChildren(
      titleRow(view.title(shown), view.onClose),
      el("p", { class: "dash-empty", text: view.emptyText(shown, chosen) }),
      el("div", { class: "rrg-controls" }, pickers(refocus)),
    );
  };
  const fetchData = async (refocus = null) => {
    request += 1;
    const mine = request;
    answer = null;
    message(loadingText);
    try {
      const data = await load(chosen);
      if (mine !== request) return;
      answer = data;
      draw(refocus);
    } catch (error) {
      if (mine === request) message(error instanceof Error ? error.message : "The graph could not be loaded.", fetchData, refocus);
    }
  };
  return {
    node, chosen, fetchData,
    redraw: () => { if (graph) graph.redraw(); },
    setFocus: (symbol) => { if (graph) graph.setFocus(symbol); },
  };
}

/**
 * @param {(timeframe: string, formula: string) => Promise<object>} load asks the server for the sector graph's data in a
 *        time unit ("weekly" or "daily") and formula ("ratio" or "zscore")
 * @param {() => Promise<object>} loadBreadth asks the server for the sector breadth; asked once, with the first graph
 * @param {(sector: string, timeframe: string, formula: string, against: string) => Promise<object>} loadStocks asks the
 *        server for the graph of one sector's stocks, against the Nifty 50 ("nifty") or the sector index ("sector")
 * @returns {{ node: HTMLElement, show: () => void }} what to put in the dashboard (the sector card, and under it the
 *          stocks of the sector picked in its table), and what to call when the dashboard is shown: the data is
 *          asked for once, the first time
 */
export function createRrgCard(load, loadBreadth, loadStocks) {
  const node = el("div", { class: "dash-wide rrg-stack" });
  let asked = false;
  let breadth = { state: "loading" };
  let open = null;   // the sector whose stocks show: { symbol, card }
  const closeStocks = () => {
    if (!open) return;
    open.card.node.remove();
    open = null;
  };
  /** Shows the stocks of the sector picked in the table, or closes them when the pick was taken back (null). */
  const showStocks = (sector) => {
    closeStocks();
    if (!sector || !loadStocks) return;
    const card = rotationCard({
      ariaLabel: `${sector.name} stocks`, plainTitle: `${sector.name} stocks`, loadingText: `Loading the prices of the ${sector.name} stocks…`,
      choices: [
        { name: "timeframe", label: "Time unit", options: TIME_UNITS },
        { name: "formula", label: "Formula", options: FORMULAS },
        { name: "against", label: "Against", options: [{ value: "sector", option: `${sector.name} index` }, { value: "nifty", option: "Nifty 50" }] },
        { name: "cap", label: "Cap", options: CAP_OPTIONS, local: true },
      ],
      load: (chosen) => loadStocks(sector.symbol, chosen.timeframe, chosen.formula, chosen.against),
      view: { ...STOCK_VIEW, onClose: () => { closeStocks(); sectors.setFocus(null); } },
      initial: { timeframe: sectors.chosen.timeframe, formula: sectors.chosen.formula },   // starts like the sector graph
    });
    open = { symbol: sector.symbol, card };
    node.append(card.node);
    card.fetchData();
    card.node.scrollIntoView({ behavior: window.matchMedia(REDUCED_MOTION).matches ? "auto" : "smooth", block: "nearest" });
  };
  const sectors = rotationCard({
    ariaLabel: "Sector rotation", plainTitle: "Sector rotation against the Nifty 50", loadingText: "Loading sector index prices…",
    choices: [{ name: "timeframe", label: "Time unit", options: TIME_UNITS }, { name: "formula", label: "Formula", options: FORMULAS }],
    load: (chosen) => load(chosen.timeframe, chosen.formula),
    view: { ...SECTOR_VIEW, getBreadth: () => breadth, initialFocus: () => (open ? open.symbol : null), onPick: loadStocks ? showStocks : null },
  });
  node.append(sectors.node);
  /** The breadth does not depend on the time unit or formula: asked for once, the table is filled in when it comes. */
  const fetchBreadth = async () => {
    try {
      const data = await loadBreadth();
      breadth = { state: "ready", data, bySymbol: Object.fromEntries(data.sectors.map((sector) => [sector.symbol, sector])) };
    } catch (error) {
      breadth = { state: "failed", error: error instanceof Error ? error.message : "no answer from the server." };
    }
    sectors.redraw();
  };
  return {
    node,
    show: () => {
      if (asked) return;
      asked = true;
      sectors.fetchData();
      if (loadBreadth) fetchBreadth();
      else breadth = { state: "failed", error: "not available here." };
    },
  };
}
