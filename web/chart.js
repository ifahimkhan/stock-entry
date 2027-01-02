// Daily price chart (candlesticks or close line) with breakout / wait / entry marks, crosshair and tooltip.

import { el, formatBarTime, formatDate, formatPercent, formatPrice, isNumber, signClass, statusKind } from "./format.js";
import { drawFakePlot, fakePlotFuture, fakePlotLayout, fakePlotPrices, shownPlot, zoneNameFits } from "./fakeplot.js";
import { linePoints } from "./futureline.js";
import { drawProfiles, profileSlots } from "./volumeprofile.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const HEIGHT = 320;   // default chart height; the full view passes its own
const MARGIN = { top: 28, right: 18, bottom: 26, left: 58 };
export const PLOT_MARGIN = MARGIN;   // where the plot sits inside the chart, for zoom and pan
const Y_TICKS = 4;            // price lines of the default height; a taller chart (full view) gets more
const Y_TICK_SPACING = 80;    // px of plot height per price line
const X_TICKS = 5;
const X_TICK_WIDTH = 48;       // px one date needs: bars squeezed beside a volume profile get fewer dates
const LABEL_HALF_WIDTH = 44;   // keeps the "Entry 1,234.50" label inside the plot
const LABEL_CHAR_WIDTH = 6.4;  // approximate width of one 11px bold character
const CANDLE_MAX_WIDTH = 14;
const CANDLE_MIN_WIDTH = 2;
const CANDLE_FILL_SHARE = 0.62;  // share of each day's slot taken by the candle body
const MARK_GAP = 11;             // px between a candle's high and its status mark
const SWING_GAP_ABOVE = 5;       // px between a candle's high and its HH / LH text
const SWING_GAP_BELOW = 13;      // px between a candle's low and its HL / LL text (text sits on its baseline)
const TIME_LENGTH = 16;           // "2026-11-25 13:15": a bar with a time of day (2-hour bars)
const SWING_ABOVE = new Set(["HH", "LH"]);   // swing highs are written above the candle, swing lows below
const SWING_UP = new Set(["HH", "HL"]);      // higher high / higher low: the up colour
const MOON_FILL = { Blue: "var(--moon-blue, #3b82f6)", Red: "var(--moon-red, #ff4fa3)" };   // MFinal of a daily bar
const MOON_TINT = 0.07;          // opacity of the background behind the bars of a moon phase
const MOON_RADIUS = 5;           // the circle on the first bar of a moon phase
const MOON_GAP = 10;             // px between the candle and the centre of its moon circle
const TEXT_LINE = 12;            // px between two texts stacked at the same candle
const TEXT_COLOR = { up: "var(--good)", down: "var(--critical)", before: "var(--warning)", breakout: "var(--series)",
  entry: "var(--good)", channel: "var(--channel, #7c5cff)", ink: "var(--ink)" };
const ZONE_FILL = { SPV: "var(--good)", PV: "var(--series)" };   // bullish SPV / PV zones
const FAKE_ZONE_FILL = "var(--critical)";   // a zone the open fall is expected to go through
const ZONE_OPACITY = 0.16;
const STATUS_TEXT ={ entry: "Entry", wait: "Wait", breakout: "Breakout (valid)" };
// The breakout / wait / entry marks of the daily cycle: kept in the code, not drawn (as the hidden
// Entry today / Waiting lists). Set to true to draw them and their legend again.
export const SHOW_CYCLE_MARKS = false;

function svg(tag, attrs = {}, style = "") {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (style) node.setAttribute("style", style);
  return node;
}

/** Round tick values covering [min, max]. */
function niceTicks(min, max, count) {
  const rawStep = (max - min) / count || 1;
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rawStep);
  const ticks = [];
  for (let value = Math.ceil(min / step) * step; value <= max + step * 1e-9; value += step) ticks.push(value);
  return ticks;
}

const hasCandle = (bar) => isNumber(bar.Open) && isNumber(bar.High) && isNumber(bar.Low);

/** Scales for the plot. Candles get one equal slot per day; the line runs edge to edge.
 *  `future`: empty slots kept after the latest bar, for the lines drawn on into the next sessions.
 *  `others`: further prices the plot has to hold (the future line). */
function buildScales(bars, width, candles, height = HEIGHT, future = 0, others = []) {
  const low = Math.min(...bars.map((bar) => (candles ? bar.Low : bar.Close)), ...others);
  const high = Math.max(...bars.map((bar) => (candles ? bar.High : bar.Close)), ...others);
  const pad = (high - low) * (candles ? 0.12 : 0.08) || high * 0.02 || 1;
  const yMin = low - pad;
  const yMax = high + pad;
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = height - MARGIN.top - MARGIN.bottom;
  const slots = bars.length + future;
  const slot = plotWidth / slots;
  const lineX = (index) => (slots === 1 ? plotWidth / 2 : (index / (slots - 1)) * plotWidth);
  return {
    yMin, yMax, plotWidth, plotHeight, slot, height, future,
    x: (index) => MARGIN.left + (candles ? (index + 0.5) * slot : lineX(index)),
    y: (value) => MARGIN.top + (1 - (value - yMin) / (yMax - yMin)) * plotHeight,
    indexAt: (pixelX) => {
      const ratio = (pixelX - MARGIN.left) / plotWidth;
      const index = candles ? Math.floor(ratio * slots) : Math.round(ratio * (slots - 1));
      return Math.min(bars.length - 1, Math.max(0, index));
    },
  };
}

function drawAxes(root, bars, scales, width) {
  for (const tick of niceTicks(scales.yMin, scales.yMax, Math.max(Y_TICKS, Math.round(scales.plotHeight / Y_TICK_SPACING)))) {
    const y = scales.y(tick);
    root.append(svg("line", { x1: MARGIN.left, x2: width - MARGIN.right, y1: y, y2: y }, "stroke: var(--grid); stroke-width: 1"));
    const label = svg("text", { x: MARGIN.left - 8, y: y + 4, "text-anchor": "end" });
    label.textContent = formatPrice(tick).replace(/\.00$/, "");
    root.append(label);
  }
  const baseline = scales.height - MARGIN.bottom;
  root.append(svg("line", { x1: MARGIN.left, x2: width - MARGIN.right, y1: baseline, y2: baseline }, "stroke: var(--axis); stroke-width: 1"));
  const count = Math.min(X_TICKS, bars.length, Math.max(2, Math.floor((bars.length * scales.slot) / X_TICK_WIDTH)));
  for (let i = 0; i < count; i += 1) {
    const index = count === 1 ? 0 : Math.round((i / (count - 1)) * (bars.length - 1));
    const anchor = i === 0 ? "start" : i === count - 1 ? "end" : "middle";
    const label = svg("text", { x: scales.x(index), y: baseline + 16, "text-anchor": anchor });
    label.textContent = formatDate(bars[index].Date);
    root.append(label);
  }
}

function drawLine(root, bars, scales) {
  const path = bars.map((bar, index) => `${index === 0 ? "M" : "L"}${scales.x(index).toFixed(1)},${scales.y(bar.Close).toFixed(1)}`).join(" ");
  root.append(svg("path", { d: path }, "fill: none; stroke: var(--series); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round"));
}

/** Top of the entry zone of a channel (bars that carry channel_zone_top): a dotted line above the lower line. */
function drawZoneTop(root, inside, scales) {
  const zoned = inside.filter(({ bar }) => isNumber(bar.channel_zone_top));
  if (zoned.length < 2) return;
  const path = zoned.map(({ bar, index }, at) => `${at === 0 ? "M" : "L"}${scales.x(index).toFixed(1)},${scales.y(bar.channel_zone_top).toFixed(1)}`).join(" ");
  root.append(svg("path", { d: path, class: "channel-zone" }, "fill: none; stroke: var(--good, #089981); stroke-width: 1.2; stroke-dasharray: 2 4;"));
}

/** Parallel channel: the bars that carry channel_lower / channel_upper get the two lines and a dashed middle.
 *  When the latest bar is in the channel, the lines are drawn on, dashed, over the `future` sessions
 *  ahead at the same slope, with the two line prices at the end. */
function drawChannel(root, bars, scales, future) {
  const inside = bars.map((bar, index) => ({ bar, index })).filter(({ bar }) => isNumber(bar.channel_lower) && isNumber(bar.channel_upper));
  if (inside.length < 2) return;
  const stroke = "fill: none; stroke: var(--channel, #7c5cff); stroke-width: 1.5;";
  const line = (value, dash) => {
    const path = inside.map(({ bar, index }, at) => `${at === 0 ? "M" : "L"}${scales.x(index).toFixed(1)},${scales.y(value(bar)).toFixed(1)}`).join(" ");
    root.append(svg("path", { d: path, class: "channel-line" }, `${stroke}${dash ? " stroke-dasharray: 4 4; opacity: 0.6;" : ""}`));
  };
  line((bar) => bar.channel_upper, false);
  line((bar) => bar.channel_lower, false);
  line((bar) => (bar.channel_upper + bar.channel_lower) / 2, true);
  drawZoneTop(root, inside, scales);
  const latest = inside[inside.length - 1];
  if (!future || latest.index !== bars.length - 1) return;
  const before = inside[inside.length - 2];
  const rise = ((latest.bar.channel_lower - before.bar.channel_lower) / (latest.index - before.index)) * future;
  const end = latest.index + future;
  const ahead = (value, middle) => {
    root.append(svg("line", { x1: scales.x(latest.index), y1: scales.y(value), x2: scales.x(end), y2: scales.y(value + rise), class: "channel-ahead" },
      `${stroke} stroke-dasharray: ${middle ? "2 5" : "6 4"};${middle ? " opacity: 0.6;" : ""}`));
    if (middle) return;
    const label = svg("text", { x: scales.x(end), y: scales.y(value + rise) - 4, "text-anchor": "end", class: "label" }, "fill: var(--channel, #7c5cff)");
    label.textContent = formatPrice(value + rise);
    root.append(label);
  };
  ahead(latest.bar.channel_upper, false);
  ahead(latest.bar.channel_lower, false);
  ahead((latest.bar.channel_upper + latest.bar.channel_lower) / 2, true);
}

/** Future line (stock_entry/future_line.py): solid over the bars, dashed over the sessions ahead. */
function drawFutureLine(root, points, scales) {
  const draw = (list, dash) => {
    if (list.length < 2) return;
    const path = list.map(([slot, value], at) => `${at === 0 ? "M" : "L"}${scales.x(slot).toFixed(1)},${scales.y(value).toFixed(1)}`).join(" ");
    root.append(svg("path", { d: path, class: "future-line" }, `fill: none; stroke: var(--ink); stroke-width: 1.3; stroke-linejoin: round;${dash ? " stroke-dasharray: 4 3;" : ""}`));
  };
  draw(points.past, false);
  draw(points.ahead, true);
}

/** Marked fake now, or marked when price went through it (was_fake: that fall is over). */
export const isFakeZone = (zone) => Boolean(zone.fake || zone.was_fake);
/** The zones the chart draws: active bullish ones, and fake ones even after price went through them. */
export const shownZones = (zones) => zones.filter((zone) => zone.bullish && (!zone.end || isFakeZone(zone)));
/** Whether a zone reaches the bars shown: it had not broken before the first of them. */
export const inWindow = (zone, bars) => !zone.end || (bars.length > 0 && zone.end >= String(bars[0].Date).slice(0, 10));
/** Text on a zone's box: "SPV - FAKE 306.70 - 309.40", or without the word for a zone that is not fake. */
export const zoneLabel = (zone) => `${zone.kind}${isFakeZone(zone) ? " - FAKE" : ""} ${formatPrice(zone.low)} - ${formatPrice(zone.high)}`;

/** Bullish SPV / PV zones (shownZones) as boxes: from the zone candle (or the left edge, when that is before the
 *  first bar shown) to the right edge of the plot; one that broke ends on that day. `zones`: stock_entry/mri_zones.py chart_zones.
 *  `explained`: the fake calculation is drawn too; the name of a fake zone moves to the left when it would cover the sums.
 *  @returns {SVGElement[]} the names, to be put over the candles */
function drawZones(root, bars, scales, zones, explained = false) {
  const day = (bar) => String(bar.Date).slice(0, 10);
  const right = MARGIN.left + scales.plotWidth;
  const top = MARGIN.top;
  const bottom = MARGIN.top + scales.plotHeight;
  return shownZones(zones).filter((zone) => isNumber(zone.high) && isNumber(zone.low)).flatMap((zone) => {
    if (zone.high < scales.yMin || zone.low > scales.yMax) return [];   // outside the prices shown
    const first = bars.findIndex((bar) => day(bar) >= zone.date);
    if (first < 0) return [];
    if (!inWindow(zone, bars)) return [];
    const brokeAt = zone.end ? bars.findIndex((bar) => day(bar) >= zone.end) : -1;
    const boxRight = brokeAt < 0 ? right : scales.x(brokeAt) + scales.slot / 2;
    const fake = isFakeZone(zone);
    const x = day(bars[first]) === zone.date ? scales.x(first) - scales.slot / 2 : MARGIN.left;
    const y1 = Math.max(top, scales.y(zone.high));
    const y2 = Math.min(bottom, scales.y(zone.low));
    const fill = fake ? FAKE_ZONE_FILL : ZONE_FILL[zone.kind] || ZONE_FILL.PV;
    root.append(svg("rect", { x, y: y1, width: Math.max(0, boxRight - x), height: Math.max(1, y2 - y1), class: "zone-box" },
      `fill: ${fill}; fill-opacity: ${ZONE_OPACITY}; stroke: ${fill}; stroke-opacity: 0.6; stroke-width: 1${fake ? "; stroke-dasharray: 5 3" : ""}`));
    const leftName = brokeAt >= 0 || (explained && zone.fake && !zoneNameFits(scales.future * scales.slot));
    const label = svg("text", { x: leftName ? x + 4 : right - 4, y: Math.min(bottom - 2, (y1 + y2) / 2 + 4), "text-anchor": leftName ? "start" : "end", class: "label" }, `fill: ${fill}${fake ? "; font-weight: 700" : ""}${leftName ? "; paint-order: stroke; stroke: var(--surface); stroke-width: 3" : ""}`);
    label.textContent = zoneLabel(zone);
    return [label];
  });
}

/** One candle per day, filled: green on an up day, red on a down day. */
function drawCandles(root, bars, scales) {
  const bodyWidth = Math.max(CANDLE_MIN_WIDTH, Math.min(CANDLE_MAX_WIDTH, scales.slot * CANDLE_FILL_SHARE));
  bars.forEach((bar, index) => {
    const x = scales.x(index);
    const up = bar.Close >= bar.Open;
    const color = up ? "var(--good)" : "var(--critical)";
    const top = scales.y(Math.max(bar.Open, bar.Close));
    const height = Math.max(1, Math.abs(scales.y(bar.Open) - scales.y(bar.Close)));
    root.append(svg("line", { x1: x, x2: x, y1: scales.y(bar.High), y2: scales.y(bar.Low) }, `stroke: ${color}; stroke-width: 1`));
    root.append(svg("rect", { x: x - bodyWidth / 2, y: top, width: bodyWidth, height },
      `fill: ${color}; stroke: ${color}; stroke-width: 1`));
  });
}

function drawMark(root, kind, x, y) {
  if (kind === "entry") {
    const points = `${x},${y - 8} ${x + 7},${y + 5} ${x - 7},${y + 5}`;
    root.append(svg("polygon", { points }, "fill: var(--good); stroke: var(--surface); stroke-width: 2; stroke-linejoin: round"));
  } else if (kind === "wait") {
    root.append(svg("rect", { x: x - 4.5, y: y - 4.5, width: 9, height: 9 }, "fill: var(--warning); stroke: var(--ink-2); stroke-width: 1"));
  } else if (kind === "breakout") {
    root.append(svg("circle", { cx: x, cy: y, r: 4.5 }, "fill: var(--series); stroke: var(--surface); stroke-width: 2"));
  }
}

function drawMarks(root, bars, scales, width, markY) {
  let lastEntry = -1;
  bars.forEach((bar, index) => {
    const kind = statusKind(bar.entry_status, bar.valid);
    if (!kind) return;
    drawMark(root, kind, scales.x(index), markY(bar));
    if (kind === "entry") lastEntry = index;
  });
  if (lastEntry < 0) return;
  // Direct-label only the most recent entry; older ones are read from the tooltip and the table.
  const text = `Entry ${formatPrice(bars[lastEntry].Close)}`;
  const halfWidth = Math.max(LABEL_HALF_WIDTH, text.length * LABEL_CHAR_WIDTH / 2);  // long prices need more room
  const x = Math.min(Math.max(scales.x(lastEntry), MARGIN.left + halfWidth), width - MARGIN.right - halfWidth);
  const label = svg("text", { x, y: Math.max(markY(bars[lastEntry]) - 14, 12), "text-anchor": "middle", class: "label" });
  label.textContent = text;
  root.append(label);
}

/** The texts written at a candle, nearest first: {above: [{text, fill}], below: [...]}.
 *  Above: HH / LH, Before Entry, Breakout up, a bearish SPV / PV. Below: HL / LL, a bullish SPV / PV, LH breakout,
 *  Entry1, Entry2, P-Final E1 / E2, Breakdown. Each gets its own line, so none covers another. */
function barTexts(bar, candles) {
  const above = [];
  const below = [];
  const add = (list, text, kind) => list.push({ text, fill: TEXT_COLOR[kind] });
  if (bar.swing_label) add(SWING_ABOVE.has(bar.swing_label) ? above : below, bar.swing_label, SWING_UP.has(bar.swing_label) ? "up" : "down");
  if (bar.final_before) add(above, "Before Entry", "before");
  if (bar.break_mark === "Breakout up") add(above, bar.break_mark, "channel");
  if (candles && bar.mri_mark) add(bar.mri_mark.endsWith("bull") ? below : above, bar.mri_mark.split(" ")[0], "ink");
  if (bar.final_breakout) add(below, "LH breakout", "breakout");
  if (bar.final_entry1) add(below, "Entry1", "entry");
  if (bar.final_entry2) add(below, "Entry2", "entry");
  if (bar.entry_mark) add(below, bar.entry_mark, "channel");
  if (bar.hint_mark) add(below, bar.hint_mark, "before");   // E1 near / E2 near, on the latest bar
  if (bar.break_mark === "Breakdown") add(below, bar.break_mark, "channel");
  return { above, below };
}

/** Centre of the moon circle of a bar: above its high after a new moon, under its low after a full moon,
 *  beyond the texts stacked on that side. */
function moonY(bar, scales, candles) {
  const texts = barTexts(bar, candles);
  if (bar.moon_event === "New Moon") {
    return Math.max(MOON_RADIUS + 1, scales.y(candles ? bar.High : bar.Close) - MOON_GAP - texts.above.length * TEXT_LINE);
  }
  return Math.min(scales.height - MOON_RADIUS - 1, scales.y(candles ? bar.Low : bar.Close) + MOON_GAP + texts.below.length * TEXT_LINE);
}

/** Every text of every candle (see barTexts), stacked away from the candle and kept inside the plot. */
function drawBarTexts(root, bars, scales, candles, width) {
  bars.forEach((bar, index) => {
    const { above, below } = barTexts(bar, candles);
    const write = ({ text, fill }, y) => {
      const half = (text.length * LABEL_CHAR_WIDTH) / 2;
      const x = Math.min(Math.max(scales.x(index), MARGIN.left + half), width - MARGIN.right - half);
      const label = svg("text", { x, y, "text-anchor": "middle", class: "label swing" }, `fill: ${fill}`);
      label.textContent = text;
      root.append(label);
    };
    above.forEach((item, line) => write(item, scales.y(candles ? bar.High : bar.Close) - SWING_GAP_ABOVE - line * TEXT_LINE));
    below.forEach((item, line) => write(item, scales.y(candles ? bar.Low : bar.Close) + SWING_GAP_BELOW + line * TEXT_LINE));
  });
}

/** Moon phases of daily bars (bar.mfinal, bar.moon_event): a faint red background from a new moon to the
 *  full moon and a blue one after it; a red circle above the high of the first bar after a new moon, a blue one
 *  under the low of the first bar after a full moon (beyond any text written at that candle). Bars without mfinal (2-hour bars) draw nothing. */
function drawMoon(root, bars, scales, candles) {
  const left = MARGIN.left;
  const right = MARGIN.left + scales.plotWidth;
  bars.forEach((bar, index) => {
    const fill = MOON_FILL[bar.mfinal];
    if (!fill) return;
    const from = Math.max(left, scales.x(index) - scales.slot / 2);
    const to = Math.min(right, scales.x(index) + scales.slot / 2);
    root.append(svg("rect", { x: from, y: MARGIN.top, width: Math.max(0, to - from), height: scales.plotHeight },
      `fill: ${fill}; opacity: ${MOON_TINT}; stroke: none`));
    if (!bar.moon_event) return;
    const cy = moonY(bar, scales, candles);
    const circle = svg("circle", { cx: scales.x(index), cy, r: MOON_RADIUS }, `fill: ${fill}; opacity: 0.85; stroke: var(--surface); stroke-width: 1`);
    root.append(circle);
  });
}

/** Day of a daily bar, day and time of a 2-hour bar. */
const barWhen = (bar) => (typeof bar.Date === "string" && bar.Date.length >= TIME_LENGTH ? `${formatDate(bar.Date, true)}, ${formatBarTime(bar.Date).split(", ")[1]}` : formatDate(bar.Date, true));

/** "Before Entry, Entry2, LH breakout": the Final names of a bar, as the Final column writes them. */
const finalText = (bar) => [bar.final_before && "Before Entry", bar.final_entry1 && "Entry1", bar.final_entry2 && "Entry2",
  bar.final_breakout && "LH breakout"].filter(Boolean).join(", ");

function tooltipContent(bar, candles) {
  const kind = SHOW_CYCLE_MARKS ? statusKind(bar.entry_status, bar.valid) : "";
  const ohlc = candles && el("div", { class: "tip-ohlc" }, [
    el("span", { text: `O ${formatPrice(bar.Open)}` }), el("span", { text: `H ${formatPrice(bar.High)}` }),
    el("span", { text: `L ${formatPrice(bar.Low)}` }), el("span", { text: `C ${formatPrice(bar.Close)}` }),
  ]);
  return [
    el("div", { class: "tip-date", text: barWhen(bar) }),
    el("div", { class: "tip-value", text: formatPrice(bar.Close) }),
    ohlc,
    el("div", { class: signClass(bar.pct_change), text: `${formatPercent(bar.pct_change)} vs previous close` }),
    kind && el("div", { class: "badge" }, [el("span", { class: `mark ${kind}` }), el("span", { text: STATUS_TEXT[kind] })]),
    isNumber(bar.future_line) && el("div", { class: "tip-date", text: `Future line ${formatPrice(bar.future_line)}` }),
    bar.swing_label && el("div", { class: "tip-date", text: `Swing ${bar.swing_label}` }),
    finalText(bar) && el("div", { class: "tip-date", text: `Final ${finalText(bar)}` }),
    bar.entry_text && el("div", { class: "tip-date", text: `P-Final ${bar.entry_text}` }),
    bar.break_mark && el("div", { class: "tip-date", text: `Channel ${bar.break_mark}` }),
    bar.hint_mark && el("div", { class: "tip-date", text: `Hint ${bar.hint_mark}: close to the lower line` }),
    bar.mfinal && el("div", { class: "tip-date", text: `MFinal ${bar.mfinal}${bar.moon_event ? ` · ${bar.moon_event}` : ""}` }),
    [bar.mri_mark && `MRI ${bar.mri_mark}`, bar.smc_event, bar.ma_signal && `EMA ${bar.ma_signal}`].some(Boolean)
      && el("div", { class: "tip-date", text: [bar.mri_mark && `MRI ${bar.mri_mark}`, bar.smc_event, bar.ma_signal && `EMA ${bar.ma_signal}`].filter(Boolean).join(" · ") }),
  ];
}

function addHover(container, root, bars, scales, width, candles) {
  const crosshair = svg("line", { y1: MARGIN.top, y2: scales.height - MARGIN.bottom, visibility: "hidden" }, "stroke: var(--axis); stroke-width: 1");
  const focus = svg("circle", { r: 5, visibility: "hidden" }, "fill: none; stroke: var(--ink); stroke-width: 1.5");
  const tooltip = el("div", { class: "tooltip", hidden: true });
  const hitArea = svg("rect", { x: MARGIN.left, y: 0, width: scales.plotWidth, height: scales.height }, "fill: transparent");
  root.append(crosshair, focus, hitArea);
  container.append(tooltip);

  const hide = () => {
    crosshair.setAttribute("visibility", "hidden");
    focus.setAttribute("visibility", "hidden");
    tooltip.hidden = true;
  };
  hitArea.addEventListener("pointerleave", hide);
  hitArea.addEventListener("pointermove", (event) => {
    const bounds = root.getBoundingClientRect();
    const index = scales.indexAt((event.clientX - bounds.left) * (width / bounds.width));
    const x = scales.x(index);
    const y = scales.y(bars[index].Close);
    crosshair.setAttribute("x1", x);
    crosshair.setAttribute("x2", x);
    crosshair.setAttribute("visibility", "visible");
    focus.setAttribute("cx", x);
    focus.setAttribute("cy", y);
    focus.setAttribute("visibility", candles ? "hidden" : "visible");
    tooltip.replaceChildren(...tooltipContent(bars[index], candles).filter(Boolean));
    tooltip.hidden = false;
    const scale = bounds.width / width;
    const flip = x > width / 2;
    tooltip.style.left = flip ? "" : `${x * scale + 14}px`;
    tooltip.style.right = flip ? `${(width - x) * scale + 14}px` : "";
    tooltip.style.top = `${Math.max(4, y * scale - 40)}px`;
  });
}

/**
 * Draw the chart into `container`.
 * @param {HTMLElement} container
 * @param {Array<{Date: string, Open: number|null, High: number|null, Low: number|null, Close: number,
 *                pct_change: number|null, valid: boolean|null, entry_status: string}>} history
 * @param {"candles"|"line"} mode  candles fall back to the line when open/high/low are missing
 * @param {number} [height]  chart height in px (default 320); the full view passes the room it has
 * @param {{future?: number, zones?: object[], futureLine?: number[], fakePlot?: object|null, profiles?: object[], kind?: string, dataNote?: string}} [extras]  future: sessions the channel lines are drawn on
 *   after the latest bar (only when that bar is in the channel); zones: the SPV / PV zones (chart_zones);
 *   futureLine: values of the future line on the sessions after the latest bar (its past ones are bar.future_line);
 *   profiles: volume profiles (stock_entry/volume_profile.py), drawn in empty room kept right of the latest bar;
 *   kind: what the chart is, for screen readers (default "Daily candlestick chart"); dataNote: where they find the numbers;
 *   fakePlot: the calculation behind the Fake marks (stock_entry/fake_plot.py), drawn when its crossover is not after the bars shown
 * @returns {"candles"|"line"|null} the mode actually drawn, or null when there are too few bars
 */
export function renderChart(container, history, mode = "candles", height = HEIGHT, extras = {}) {
  const bars = history.filter((bar) => isNumber(bar.Close));
  container.replaceChildren();
  if (bars.length < 2) {
    container.append(el("p", { class: "empty", text: "Not enough price bars to draw a chart." }));
    return null;
  }
  const candles = mode === "candles" && bars.every(hasCandle);
  const width = Math.max(320, Math.round(container.clientWidth));
  const inChannel = isNumber(bars[bars.length - 1].channel_lower) && isNumber(bars[bars.length - 1].channel_upper);
  const channelAhead = inChannel ? Math.max(0, Math.round(extras.future || 0)) : 0;
  const futureLine = linePoints(bars, extras.futureLine || []);
  const fakePlot = candles ? shownPlot(bars, extras.fakePlot || null) : null;
  const scales = buildScales(bars, width, candles, height,
    Math.max(profileSlots(extras.profiles, bars.length), channelAhead, (extras.futureLine || []).length, fakePlotFuture(fakePlot, bars.length, width - MARGIN.left - MARGIN.right)),
    [...[...futureLine.past, ...futureLine.ahead].map(([, value]) => value), ...fakePlotPrices(fakePlot)]);
  const kind = candles ? extras.kind || "Daily candlestick chart" : "Closing price";
  const root = svg("svg", {
    viewBox: `0 0 ${width} ${height}`, height, role: "img",
    "aria-label": `${kind} from ${formatDate(bars[0].Date, true)} to ${formatDate(bars[bars.length - 1].Date, true)} ${SHOW_CYCLE_MARKS ? " with breakout, wait and entry marks" : ""}. ${extras.dataNote || "The same data is in the table below."}`,
  });
  drawMoon(root, bars, scales, candles);   // behind everything else
  drawAxes(root, bars, scales, width);
  const zoneNames = drawZones(root, bars, scales, extras.zones || [], fakePlot !== null);   // behind the candles
  if (candles) drawCandles(root, bars, scales);
  else drawLine(root, bars, scales);
  root.append(...zoneNames);
  drawFutureLine(root, futureLine, scales);
  drawChannel(root, bars, scales, channelAhead);
  // On candles the marks sit above the day's high so they never cover the candle.
  if (SHOW_CYCLE_MARKS) drawMarks(root, bars, scales, width, (bar) => (candles ? scales.y(bar.High) - MARK_GAP : scales.y(bar.Close)));
  drawBarTexts(root, bars, scales, candles, width);
  drawFakePlot(root, svg, fakePlotLayout(bars, fakePlot, scales,
    { left: MARGIN.left, right: MARGIN.left + scales.plotWidth, top: MARGIN.top, bottom: MARGIN.top + scales.plotHeight }));
  container.append(root);
  addHover(container, root, bars, scales, width, candles);
  drawProfiles(root, svg, extras.profiles, scales, bars.length, MARGIN.left);   // last: its rows answer the pointer themselves
  return candles ? "candles" : "line";
}
