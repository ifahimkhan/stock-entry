// The calculation behind a Fake mark, drawn on the daily chart: the fall before the crossover candle, the same
// fall taken down from its close (the target), the crossover / confirmation / broken candles and the 1 ATR line.
// `plot` is stock_entry/fake_plot.py chart_plot. fakePlotLayout only works out places; drawFakePlot draws them.

import { formatDate, formatPrice } from "./format.js";

export const FAKE_PLOT_ROOM = 168;   // px right of the latest candle: two arrows and their sums
const MAX_ROOM_SHARE = 0.5;          // of the plot, so a phone still shows candles
const COMPACT_WIDTH = 560;           // px: on a narrower plot a note is its first line only
const ARROW_GAP = 12;                // px from the latest candle to the first arrow, and between the two
const ARROW_HEAD = 5;
const LINE_HEIGHT = 14;
const CHAR_WIDTH = 6.1;              // approximate width of one 11px character
const NOTE_PAD = 4;
const NOTE_STEPS_Y = [26, 48, 74, 104, 138];   // px between a candle and its note, nearest first
const NOTE_STEPS_X = [0, -70, 70, -140, 140];
const NOTE_OVERLAP_COST = 1000;      // per px² of another note; candles cost less, so a note stays near its candle
const CANDLE_OVERLAP_COST = 0.04;
const OTHER_SIDE_COST = 40;
const ZONE_NAME_WIDTH = 210;         // px of "SPV - FAKE 2,361.00 - 2,409.00"
const FALL_COLOR = "var(--series)";
const TARGET_COLOR = "var(--channel, #7c5cff)";
const ZONE_COLOR = "var(--critical)";
const HALO = "paint-order: stroke; stroke: var(--surface); stroke-width: 4; stroke-linejoin: round;";

const dayOf = (bar) => String(bar.Date).slice(0, 10);

/** `plot` when the bars shown reach its crossover candle, else null: an earlier window has nothing to explain. */
export const shownPlot = (bars, plot) => (plot && bars.length && dayOf(bars[bars.length - 1]) >= plot.cross.date ? plot : null);

/** Prices the plot has to hold beside the candles. */
export const fakePlotPrices = (plot) => (plot ? [plot.start.price, plot.target, ...plot.marks.map((mark) => mark.low + mark.atr)] : []);

/** Empty slots needed after `count` bars on a plot of `width` px, for the arrows and their sums. */
export function fakePlotFuture(plot, count, width) {
  if (!plot) return 0;
  const share = Math.min(MAX_ROOM_SHARE, FAKE_PLOT_ROOM / width);
  return Math.min(count, Math.ceil((count * share) / (1 - share)));
}

/** Whether the name of a fake zone still fits right of the sums, in the `room` px after the latest candle. */
export const zoneNameFits = (room) => room >= FAKE_PLOT_ROOM + ZONE_NAME_WIDTH;

const box = (lines) => ({ width: Math.max(...lines.map((line) => line.length)) * CHAR_WIDTH + 2 * NOTE_PAD, height: lines.length * LINE_HEIGHT + NOTE_PAD });
const overlap = (a, b) => Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));
const inside = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

/** The place for a note at (x, y): the nearest one that covers no other note and the fewest candles. */
function placeNote(note, taken, candles, area) {
  const size = box(note.lines);
  const places = [note.above ? -1 : 1, note.above ? 1 : -1].flatMap((side, turn) => NOTE_STEPS_Y.flatMap((dy) => NOTE_STEPS_X.map((dx) => {
    const x = inside(note.x + dx - size.width / 2, area.left, area.right - size.width);
    const y = inside(side < 0 ? note.top - dy - size.height : note.bottom + dy, area.top, area.bottom - size.height);
    const place = { x, y, ...size };
    const covered = taken.reduce((sum, other) => sum + overlap(place, other), 0) * NOTE_OVERLAP_COST
      + candles.reduce((sum, candle) => sum + overlap(place, candle), 0) * CANDLE_OVERLAP_COST;
    return { place, cost: covered + Math.hypot(dx, dy) / 2 + turn * OTHER_SIDE_COST };
  })));
  const best = places.reduce((found, next) => (next.cost < found.cost ? next : found));
  return { ...note, ...best.place };
}

const groupBy = (items, key) => [...items.reduce((groups, item) => groups.set(key(item), [...(groups.get(key(item)) || []), item]), new Map())];

function noteTexts(plot) {
  const { cross, confirmed, marks } = plot;
  const near = (list) => list.map((mark) => `${list.length > 1 ? `${mark.kind} ${formatPrice(mark.low)}: ` : ""}${formatPrice(mark.above)} above the zone low, 1 ATR = ${formatPrice(mark.atr)}`);
  const atOnce = marks.filter((mark) => mark.date === confirmed.date);
  const broken = marks.filter((mark) => mark.broke);
  return [
    { date: cross.date, above: true, lines: [`Crossover ${formatDate(cross.date)}`, `closes ${formatPrice(cross.close)}, line ${formatPrice(cross.line)}`] },
    { date: confirmed.date, bold: atOnce.length > 0, lines: [`Confirmed ${atOnce.length ? "and marked FAKE " : ""}${formatDate(confirmed.date)}`,
      `closes ${formatPrice(confirmed.close)}, under ${formatPrice(cross.low)}`, ...near(atOnce)] },
    ...groupBy(marks.filter((mark) => mark.date !== confirmed.date), (mark) => mark.date)
      .map(([date, list]) => ({ date, bold: true, lines: [`Marked FAKE ${formatDate(date)}`, ...near(list)] })),
    ...groupBy(broken, (mark) => mark.broke.date)
      .map(([date, list]) => ({ date, lines: [`${list.length > 1 ? `${list.length} zones` : "Zone"} broke ${formatDate(date)}`, `low ${formatPrice(list[0].broke.low)}`] })),
  ];
}

/** The two sums beside the arrows, moved apart when they would touch. */
function placeSums(plot, x, scales, area) {
  const texts = [
    { price: (plot.start.price + plot.end.price) / 2, lines: ["1. Fall before", `${formatPrice(plot.start.price)} − ${formatPrice(plot.end.price)}`, `= ${formatPrice(plot.move)}`] },
    { price: (plot.cross.close + plot.target) / 2, lines: ["2. Same fall down", `${formatPrice(plot.cross.close)} − ${formatPrice(plot.move)}`, `= target ${formatPrice(plot.target)}`] },
  ].map((text) => ({ ...text, x, ...box(text.lines) }));
  const [first, second] = texts.map((text) => ({ ...text, y: inside(scales.y(text.price) - text.height / 2, area.top, area.bottom - text.height) }));
  const lower = Math.min(Math.max(second.y, first.y + first.height), area.bottom - second.height);
  return [{ ...first, y: Math.min(first.y, lower - first.height) }, { ...second, y: lower }];
}

/**
 * Places of everything drawn, or null when there is nothing to draw on these bars.
 * @param {object[]} bars  the bars shown
 * @param {object|null} plot  chart_plot of the stock
 * @param {{x: Function, y: Function, slot: number}} scales
 * @param {{left: number, right: number, top: number, bottom: number}} area  the plot in px
 */
export function fakePlotLayout(bars, plot, scales, area) {
  if (!shownPlot(bars, plot)) return null;
  const lastDay = dayOf(bars[bars.length - 1]);
  const indexOf = (date) => (date < dayOf(bars[0]) ? -1 : bars.findIndex((bar) => dayOf(bar) >= date));   // -1: not shown
  const last = scales.x(bars.length - 1) + scales.slot / 2;
  const from = (date) => (date > lastDay ? last : indexOf(date) < 0 ? area.left : scales.x(indexOf(date)));   // before the window: its left edge
  const arrowX = last + ARROW_GAP;
  const targetX = arrowX + ARROW_GAP;
  const compact = area.right - area.left < COMPACT_WIDTH;
  const candles = bars.map((bar, index) => ({ x: scales.x(index) - scales.slot / 2, width: scales.slot, y: scales.y(bar.High), height: scales.y(bar.Low) - scales.y(bar.High) }));
  const sums = placeSums(plot, targetX + ARROW_GAP / 2, scales, area);
  const notes = noteTexts(plot).filter((note) => indexOf(note.date) >= 0).reduce((placed, note) => {
    const at = indexOf(note.date);
    const lines = compact ? note.lines.slice(0, 1) : note.lines;
    const candle = { x: scales.x(at), top: scales.y(bars[at].High), bottom: scales.y(bars[at].Low) };
    return [...placed, placeNote({ ...note, ...candle, anchor: candle, lines }, [...sums, ...placed], candles, { ...area, right: last })];
  }, []);
  const shownMarks = plot.marks.filter((mark) => mark.date <= lastDay && (!mark.broke || mark.broke.date >= dayOf(bars[0])));
  return {
    levels: [
      { x1: from(plot.start.date), x2: arrowX, y: scales.y(plot.start.price) }, { x1: from(plot.end.date), x2: arrowX, y: scales.y(plot.end.price) },
      { x1: from(plot.cross.date), x2: targetX, y: scales.y(plot.cross.close) }, { x1: from(plot.confirmed.date), x2: targetX, y: scales.y(plot.target) }],
    arrows: [{ x: arrowX, from: scales.y(plot.start.price), to: scales.y(plot.end.price), color: FALL_COLOR },
      { x: targetX, from: scales.y(plot.cross.close), to: scales.y(plot.target), color: TARGET_COLOR }],
    reaches: shownMarks.map((mark) => ({ x1: Math.max(area.left, from(mark.date) - scales.slot / 2),
      x2: mark.broke ? Math.min(last, from(mark.broke.date) + scales.slot / 2) : last, y: scales.y(mark.low + mark.atr) })),
    dots: plot.marks.filter((mark) => indexOf(mark.date) >= 0).map((mark) => ({ x: from(mark.date), y: scales.y(mark.close) })),
    sums, notes,
  };
}

/** Draw the layout into `root`. `svg`: the element maker of chart.js. */
export function drawFakePlot(root, svg, layout) {
  if (!layout) return;
  const group = svg("g", { class: "fake-plot" });
  const line = (x1, y1, x2, y2, style) => group.append(svg("line", { x1, y1, x2, y2 }, style));
  const write = ({ x, y, lines, bold }) => lines.forEach((text, row) => {
    const label = svg("text", { x: x + NOTE_PAD, y: y + (row + 1) * LINE_HEIGHT - 2, class: "label" }, `${HALO} fill: var(--ink); font-weight: ${bold ? 700 : 500}`);
    label.textContent = text;
    group.append(label);
  });
  layout.levels.forEach(({ x1, x2, y }) => line(x1, y, x2, y, "stroke: var(--ink-2); stroke-width: 1; stroke-dasharray: 2 3"));
  layout.reaches.forEach(({ x1, x2, y }) => line(x1, y, x2, y, `stroke: ${FALL_COLOR}; stroke-width: 2; stroke-dasharray: 6 3`));
  layout.arrows.forEach(({ x, from, to, color }) => {
    line(x, from, x, to, `stroke: ${color}; stroke-width: 2.5`);
    group.append(svg("polygon", { points: `${x},${to} ${x - ARROW_HEAD},${to - 2 * ARROW_HEAD} ${x + ARROW_HEAD},${to - 2 * ARROW_HEAD}` }, `fill: ${color}`));
  });
  layout.notes.forEach((note) => {
    const below = note.y > note.anchor.bottom;
    line(note.anchor.x, below ? note.anchor.bottom + 2 : note.anchor.top - 2, note.x + note.width / 2, below ? note.y : note.y + note.height, "stroke: var(--ink-2); stroke-width: 1");
  });
  layout.dots.forEach(({ x, y }) => group.append(svg("circle", { cx: x, cy: y, r: 4.5 }, `fill: ${ZONE_COLOR}; stroke: var(--surface); stroke-width: 1.5`)));
  [...layout.notes, ...layout.sums].forEach(write);
  root.append(group);
}
