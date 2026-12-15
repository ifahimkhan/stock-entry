/** Arithmetic of the sector rotation graph (rrg.js draws it). No page access here. */

export const CENTRE = 100;
/** In the order sectors usually pass through them, clockwise from the top right. */
export const QUADRANTS = Object.freeze([
  { name: "Leading", reading: "Stronger than the Nifty 50, and still gaining on it." },
  { name: "Weakening", reading: "Still stronger than the Nifty 50, but losing momentum." },
  { name: "Lagging", reading: "Weaker than the Nifty 50, and still losing ground." },
  { name: "Improving", reading: "Still weaker than the Nifty 50, but gaining momentum." },
]);
const TABLE_ORDER = ["Leading", "Improving", "Weakening", "Lagging"];   // strongest reading first
const TURNING_UP = new Set(["Improving", "Leading"]);
const MIN_HALF_RANGE = 2;
const RANGE_PADDING = 1.1;
const MAX_TICKS = 7;
const TICK_STEPS = [1, 2, 5, 10, 20, 50];

/** A value exactly on a line counts as the stronger side, as on the server. */
export function quadrantOf(ratio, momentum) {
  if (ratio >= CENTRE) return momentum >= CENTRE ? "Leading" : "Weakening";
  return momentum >= CENTRE ? "Improving" : "Lagging";
}

/**
 * One scale for both axes, centred on 100, wide enough for every point of every sector: the picture does
 * not rescale while the weeks are stepped through.
 * @returns {{ min: number, max: number }}
 */
export function axisRange(sectors) {
  const values = sectors.flatMap((sector) => sector.points.flatMap((point) => [point.ratio, point.momentum]));
  const farthest = values.reduce((most, value) => Math.max(most, Math.abs(value - CENTRE)), 0);
  const half = Math.max(MIN_HALF_RANGE, Math.ceil(farthest * RANGE_PADDING));
  return { min: CENTRE - half, max: CENTRE + half };
}

export const ALL_CAPS = "all";

/**
 * The stocks of one market-cap group.
 * @param {Array<{cap?: string}>} stocks each with "Large", "Mid", "Small", or "" when its market cap is not known
 * @param {string} cap one of those groups, or ALL_CAPS for every stock, those of unknown cap too
 */
export const stocksOfCap = (stocks, cap) => (cap === ALL_CAPS ? stocks : stocks.filter((stock) => stock.cap === cap));

/** How many stocks each group has, e.g. { Large: 3, Mid: 5, Small: 0, unknown: 2 }. */
export function capCounts(stocks) {
  const counts = { Large: 0, Mid: 0, Small: 0, unknown: 0 };
  return stocks.reduce((sum, stock) => {
    const key = stock.cap in sum && stock.cap !== "unknown" ? stock.cap : "unknown";
    return { ...sum, [key]: sum[key] + 1 };
  }, counts);
}

const FIT_PADDING = 0.06;   // of the span, added on each side
const FIT_MIN_SPAN = 4;

/**
 * A scale for one axis that fits `values` closely: it always holds 100 but is not centred on it, so a graph
 * whose points all lie on one side (many stocks of a weak sector) does not leave half the plot empty.
 * @param {number[]} values every value drawn on this axis, at any week
 * @returns {{ min: number, max: number }} whole numbers
 */
export function fitRange(values) {
  const low = Math.min(CENTRE, ...values);
  const high = Math.max(CENTRE, ...values);
  const pad = Math.max((high - low) * FIT_PADDING, (FIT_MIN_SPAN - (high - low)) / 2, 0.5);
  return { min: Math.floor(low - pad), max: Math.ceil(high + pad) };
}

/** Round tick values inside any range that holds 100 (centred on it or not), 100 always among them. */
export function ticksIn(range) {
  const span = range.max - range.min;
  const step = TICK_STEPS.find((candidate) => span / candidate + 1 <= MAX_TICKS) || TICK_STEPS[TICK_STEPS.length - 1];
  const first = CENTRE - Math.floor((CENTRE - range.min) / step) * step;
  return Array.from({ length: Math.floor((range.max - first) / step) + 1 }, (_, index) => first + index * step);
}

/** Round tick values inside the range, 100 always among them. */
export function ticksOf(range) {
  const half = range.max - CENTRE;
  const step = TICK_STEPS.find((candidate) => (2 * half) / candidate + 1 <= MAX_TICKS) || TICK_STEPS[TICK_STEPS.length - 1];
  const count = Math.floor(half / step);
  return Array.from({ length: 2 * count + 1 }, (_, index) => CENTRE + (index - count) * step);
}

const between = (a, b, share) => ({ ratio: a.ratio + (b.ratio - a.ratio) * share, momentum: a.momentum + (b.momentum - a.momentum) * share });

/** The point at a position that may lie between two weeks (e.g. 7.4), for a smooth move from week to week. */
export function pointAt(points, position) {
  const clamped = Math.min(points.length - 1, Math.max(0, position));
  const before = Math.floor(clamped);
  return before === clamped ? { ratio: points[before].ratio, momentum: points[before].momentum }
    : between(points[before], points[before + 1], clamped - before);
}

/** The trail that ends at `position` and reaches `tail` weeks back, oldest point first. */
export function trailAt(points, position, tail) {
  const end = Math.min(points.length - 1, Math.max(0, position));
  const start = Math.max(0, end - tail);
  const whole = [];
  for (let week = Math.ceil(start); week <= Math.floor(end); week += 1) whole.push(week);
  const positions = [...(start < whole[0] ? [start] : []), ...whole, ...(end > whole[whole.length - 1] ? [end] : [])];
  return positions.map((at) => pointAt(points, at));
}

/** @returns {{ from: string, to: string, turned: boolean }} the quadrant `lookback` weeks before `index` and at it */
export function moveOf(points, index, lookback) {
  const earlier = points[Math.max(0, index - lookback)];
  const now = points[index];
  const from = quadrantOf(earlier.ratio, earlier.momentum);
  const to = quadrantOf(now.ratio, now.momentum);
  return { from, to, turned: from !== to };
}

/** Sectors that changed quadrant over the look-back: into Improving or Leading (up), into Weakening or Lagging (down). */
export function turnsOf(sectors, index, lookback) {
  const moved = sectors.map((sector) => ({ name: sector.name, ...moveOf(sector.points, index, lookback) })).filter((move) => move.turned);
  return {
    up: moved.filter((move) => TURNING_UP.has(move.to)).map((move) => move.name),
    down: moved.filter((move) => !TURNING_UP.has(move.to)).map((move) => move.name),
  };
}

/** Rows of the table at one week: the strongest reading first, and the higher RS-Ratio first within a quadrant. */
export function tableRows(sectors, index, lookback) {
  return sectors.map((sector) => {
    const point = sector.points[index];
    return { symbol: sector.symbol, name: sector.name, ratio: point.ratio, momentum: point.momentum, ...moveOf(sector.points, index, lookback) };
  }).sort((a, b) => TABLE_ORDER.indexOf(a.to) - TABLE_ORDER.indexOf(b.to) || b.ratio - a.ratio);
}

const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

/**
 * Where each label goes so that labels do not sit on each other: right of its point, else left, above, below,
 * then the four corners. When nothing is free the label goes to the right.
 * @param {Array<{ x: number, y: number, width: number }>} heads the point of each label and the label's width
 * @param {{ left: number, right: number, top: number, bottom: number, gap: number, height: number }} box plot area and label metrics
 * @returns {Array<{ x: number, y: number, anchor: "start"|"end"|"middle" }>} text position of each label, in the order of heads
 */
export function placeLabels(heads, box) {
  const dot = box.gap - 2;   // every point is taken from the start: a label never covers another sector's point
  const placed = heads.map((head) => ({ left: head.x - dot, right: head.x + dot, top: head.y - dot, bottom: head.y + dot }));
  return heads.map((head) => {
    const rectOf = (x, y, anchor) => {
      const left = anchor === "start" ? x : anchor === "end" ? x - head.width : x - head.width / 2;
      return { left, right: left + head.width, top: y - box.height, bottom: y };
    };
    const lift = box.height / 3;   // text sits on its baseline: this centres it on the point
    const candidates = [
      { x: head.x + box.gap, y: head.y + lift, anchor: "start" },
      { x: head.x - box.gap, y: head.y + lift, anchor: "end" },
      { x: head.x, y: head.y - box.gap, anchor: "middle" },
      { x: head.x, y: head.y + box.gap + box.height, anchor: "middle" },
      { x: head.x + box.gap, y: head.y - box.gap / 2, anchor: "start" },
      { x: head.x + box.gap, y: head.y + box.gap / 2 + box.height, anchor: "start" },
      { x: head.x - box.gap, y: head.y - box.gap / 2, anchor: "end" },
      { x: head.x - box.gap, y: head.y + box.gap / 2 + box.height, anchor: "end" },
    ];
    const fits = (spot) => {
      const rect = rectOf(spot.x, spot.y, spot.anchor);
      return rect.left >= box.left && rect.right <= box.right && rect.top >= box.top && rect.bottom <= box.bottom
        && !placed.some((other) => overlaps(rect, other));
    };
    const spot = candidates.find(fits) || candidates[0];
    placed.push(rectOf(spot.x, spot.y, spot.anchor));
    return spot;
  });
}
