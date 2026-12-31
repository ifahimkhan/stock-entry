// The drawing that explains a Fake mark: which texts, lines and arrows, and where.
import test from "node:test";
import assert from "node:assert/strict";
import { fakePlotFuture, fakePlotLayout, fakePlotPrices, FAKE_PLOT_ROOM, shownPlot, zoneNameFits } from "../../web/fakeplot.js";

const DAYS = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"];
const bars = DAYS.map((Date) => ({ Date, Open: 2450, High: 2480, Low: 2400, Close: 2440 }));
const MARK = { kind: "SPV", low: 2361, high: 2409, date: "2026-12-18", close: 2388.6, above: 27.6, atr: 73.61, broke: { date: "2026-12-22", low: 2310 } };
const PLOT = { start: { date: "2026-12-14", price: 2723.9 }, end: { date: "2026-12-16", price: 2454.9 },
  cross: { date: "2026-12-17", close: 2445, low: 2423, line: 2447.5 }, confirmed: { date: "2026-12-18", close: 2388.6 },
  move: 269, target: 2176, marks: [MARK] };
const area = { left: 58, right: 1058, top: 28, bottom: 428 };
const scales = { x: (index) => 100 + index * 60, y: (price) => 28 + (2800 - price) * 0.6, slot: 60 };
const layout = (plot = PLOT, shown = bars, where = area) => fakePlotLayout(shown, plot, scales, where);
const words = (drawn) => drawn.notes.map((note) => note.lines.join(" | "));

test("the notes give the steps with their days and prices", () => {
  const [cross, marked, broke] = words(layout());
  assert.match(cross, /^Crossover 17 Dec \| closes .*2,445\.00, line .*2,447\.50$/);
  assert.match(marked, /^Confirmed and marked FAKE 18 Dec \| closes .*2,388\.60, under .*2,423\.00 \| .*27\.60 above the zone low, 1 ATR = .*73\.61$/);
  assert.match(broke, /^Zone broke 22 Dec \| low .*2,310\.00$/);
});

test("a zone marked later than the confirmation has its own note", () => {
  const later = { ...PLOT, marks: [{ ...MARK, date: "2026-12-21", broke: null }] };
  const notes = words(layout(later));
  assert.equal(notes.length, 3);
  assert.match(notes[1], /^Confirmed 18 Dec \| closes/);
  assert.match(notes[2], /^Marked FAKE 21 Dec \|/);
});

test("zones marked on one day share the note and are told apart by their low", () => {
  const two = { ...PLOT, marks: [{ ...MARK, broke: null }, { ...MARK, kind: "PV", low: 2350, above: 38.6, broke: null }] };
  const notes = words(layout(two));
  assert.equal(notes.length, 2);
  assert.match(notes[1], /SPV .*2,361\.00: .*27\.60 .*\| PV .*2,350\.00: .*38\.60/);
});

test("the two arrows have the same length, right of the latest candle: the fall before, and the same fall from the crossover close", () => {
  const { arrows, sums } = layout();
  assert.deepEqual(arrows.map(({ from, to }) => [from, to]), [[scales.y(2723.9), scales.y(2454.9)], [scales.y(2445), scales.y(2176)]]);
  assert.ok(Math.abs((arrows[0].to - arrows[0].from) - (arrows[1].to - arrows[1].from)) < 1e-6);
  assert.ok(arrows.every((arrow) => arrow.x > scales.x(bars.length - 1) + scales.slot / 2));
  assert.match(sums[0].lines.join(" "), /Fall before .*2,723\.90 − .*2,454\.90 = .*269\.00/);
  assert.match(sums[1].lines.join(" "), /Same fall down .*2,445\.00 − .*269\.00 = target .*2,176\.00/);
  assert.ok(sums[1].y >= sums[0].y + sums[0].height);        // never over each other
});

test("the 1 ATR line runs from the day of the mark to the day the zone broke, one ATR above its low", () => {
  const { reaches, dots } = layout();
  assert.deepEqual(reaches.map(({ y }) => y), [scales.y(2361 + 73.61)]);
  assert.ok(reaches[0].x1 <= scales.x(4) && reaches[0].x2 >= scales.x(6) && reaches[0].x2 < scales.x(7));
  assert.deepEqual(dots, [{ x: scales.x(4), y: scales.y(2388.6) }]);
});

test("notes do not cover each other and stay inside the plot", () => {
  const { notes } = layout();
  notes.forEach((note, index) => {
    assert.ok(note.x >= area.left && note.x + note.width <= area.right && note.y >= area.top && note.y + note.height <= area.bottom);
    notes.slice(index + 1).forEach((other) => assert.ok(note.x + note.width <= other.x || other.x + other.width <= note.x
      || note.y + note.height <= other.y || other.y + other.height <= note.y));
  });
});

test("candles left of the shown period get no note, and a level that starts there runs from the edge", () => {
  const drawn = layout(PLOT, bars.slice(4));                 // from 18 Dec on
  assert.ok(!words(drawn).some((text) => text.startsWith("Crossover")));
  assert.equal(drawn.levels[0].x1, area.left);
});

test("nothing is drawn without a plot or when the chart shows only days before the crossover", () => {
  assert.equal(layout(null), null);
  assert.equal(layout(PLOT, bars.slice(0, 3)), null);
});

test("the plot makes room for its prices and for the arrows on the right", () => {
  assert.deepEqual(fakePlotPrices(PLOT), [2723.9, 2176, 2361 + 73.61]);
  assert.deepEqual(fakePlotPrices(null), []);
  const slots = fakePlotFuture(PLOT, 60, 900);
  assert.ok((900 * slots) / (60 + slots) >= FAKE_PLOT_ROOM);
  assert.equal(fakePlotFuture(null, 60, 900), 0);
  assert.ok(fakePlotFuture(PLOT, 60, 250) <= 60);           // a phone keeps at least half of the plot for the candles
});

test("the name of the zone goes beside the sums only when there is room for both", () => {
  assert.equal(zoneNameFits(FAKE_PLOT_ROOM), false);
  assert.equal(zoneNameFits(FAKE_PLOT_ROOM + 250), true);
});

test("a window that ends before later steps draws them from the latest candle shown, not from the left edge", () => {
  const holding = { ...PLOT, marks: [{ ...MARK, date: "2026-12-22", broke: null }] };
  const drawn = layout(holding, bars.slice(0, 5));           // ends on 18 Dec, the mark comes on 22 Dec
  assert.deepEqual([drawn.reaches, drawn.dots], [[], []]);
  const onCross = layout(PLOT, bars.slice(0, 4));            // ends on the crossover day
  assert.ok(onCross.levels[3].x1 >= scales.x(3));
});

test("a zone that broke after the window keeps its 1 ATR line, up to the latest candle", () => {
  const { reaches } = layout(PLOT, bars.slice(0, 5));
  assert.equal(reaches.length, 1);
  assert.equal(reaches[0].x2, scales.x(4) + scales.slot / 2);
});

test("the plot is shown only on windows that reach the crossover candle", () => {
  assert.equal(shownPlot(bars, PLOT), PLOT);
  assert.equal(shownPlot(bars.slice(0, 3), PLOT), null);
  assert.equal(shownPlot(bars, null), null);
  assert.equal(shownPlot([], PLOT), null);
});
