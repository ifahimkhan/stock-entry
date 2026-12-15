// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ALL_CAPS, CENTRE, QUADRANTS, axisRange, capCounts, fitRange, stocksOfCap, moveOf, placeLabels, pointAt, quadrantOf, tableRows, ticksIn, ticksOf, trailAt, turnsOf,
} from "../../web/rrgmath.js";

const point = (ratio, momentum) => ({ date: "2026-01-02", ratio, momentum });
const sector = (name, ...points) => ({ symbol: name, name, points: points.map(([ratio, momentum]) => point(ratio, momentum)) });

test("the four quadrants, with the lines counted as the stronger side", () => {
  assert.equal(quadrantOf(101, 101), "Leading");
  assert.equal(quadrantOf(101, 99), "Weakening");
  assert.equal(quadrantOf(99, 99), "Lagging");
  assert.equal(quadrantOf(99, 101), "Improving");
  assert.equal(quadrantOf(CENTRE, CENTRE), "Leading");
  assert.deepEqual(QUADRANTS.map((quadrant) => quadrant.name), ["Leading", "Weakening", "Lagging", "Improving"]);
});

test("the axis range is centred on 100 and holds every point of every sector", () => {
  const range = axisRange([sector("A", [104, 99], [101, 92.5]), sector("B", [98, 100.5])]);
  assert.equal((range.min + range.max) / 2, CENTRE);
  assert.ok(range.min < 92.5 && range.max > 107.5);
  assert.deepEqual(axisRange([sector("A", [100.2, 99.9])]), { min: 98, max: 102 });   // never narrower than this
});

test("ticks are round, few, and include 100", () => {
  for (const half of [2, 3, 9, 14, 37]) {
    const ticks = ticksOf({ min: CENTRE - half, max: CENTRE + half });
    assert.ok(ticks.includes(CENTRE), `half ${half}`);
    assert.ok(ticks.length <= 7 && ticks.length >= 3, `half ${half}: ${ticks}`);
    assert.ok(ticks.every((tick) => tick >= CENTRE - half && tick <= CENTRE + half));
  }
  assert.deepEqual(ticksOf({ min: 98, max: 102 }), [98, 99, 100, 101, 102]);
});

test("a position between two weeks lies between their points", () => {
  const points = [point(100, 100), point(104, 98)];
  assert.deepEqual(pointAt(points, 0), { ratio: 100, momentum: 100 });
  assert.deepEqual(pointAt(points, 0.5), { ratio: 102, momentum: 99 });
  assert.deepEqual(pointAt(points, 9), { ratio: 104, momentum: 98 });   // past the end: the last week
});

test("the trail ends at the position and reaches the tail back", () => {
  const points = [0, 1, 2, 3, 4, 5].map((week) => point(100 + week, 100));
  assert.deepEqual(trailAt(points, 5, 3).map((spot) => spot.ratio), [102, 103, 104, 105]);
  assert.deepEqual(trailAt(points, 1, 3).map((spot) => spot.ratio), [100, 101]);          // not before the first week
  assert.deepEqual(trailAt(points, 4.5, 2).map((spot) => spot.ratio), [102.5, 103, 104, 104.5]);
  assert.deepEqual(trailAt(points, 0, 3).map((spot) => spot.ratio), [100]);
});

test("a move names the quadrant then and now", () => {
  const points = [point(99, 99), point(99, 101), point(101, 101)];
  assert.deepEqual(moveOf(points, 2, 2), { from: "Lagging", to: "Leading", turned: true });
  assert.deepEqual(moveOf(points, 2, 0), { from: "Leading", to: "Leading", turned: false });
  assert.deepEqual(moveOf(points, 1, 5), { from: "Lagging", to: "Improving", turned: true });   // look-back past the start
});

test("turns list the sectors that changed quadrant, by direction", () => {
  const sectors = [
    sector("Up", [99, 99], [99, 101]), sector("Down", [101, 101], [101, 99]),
    sector("Same", [101, 101], [102, 102]), sector("Fell", [99, 101], [98, 99]),
  ];
  assert.deepEqual(turnsOf(sectors, 1, 1), { up: ["Up"], down: ["Down", "Fell"] });
  assert.deepEqual(turnsOf(sectors, 0, 1), { up: [], down: [] });
});

test("table rows put the strongest reading first and the higher ratio first within a quadrant", () => {
  const sectors = [sector("Lag", [95, 95]), sector("Lead low", [101, 101]), sector("Imp", [99, 103]), sector("Lead high", [105, 101]), sector("Weak", [102, 98])];
  const rows = tableRows(sectors, 0, 3);
  assert.deepEqual(rows.map((row) => row.name), ["Lead high", "Lead low", "Imp", "Weak", "Lag"]);
  assert.equal(rows[0].ratio, 105);
  assert.equal(rows[0].to, "Leading");
});

test("labels are kept off each other and inside the plot", () => {
  const box = { left: 0, right: 200, top: 0, bottom: 200, gap: 8, height: 12 };
  const rectOf = (spot, width) => {
    const left = spot.anchor === "start" ? spot.x : spot.anchor === "end" ? spot.x - width : spot.x - width / 2;
    return { left, right: left + width, top: spot.y - box.height, bottom: spot.y };
  };
  const heads = [{ x: 100, y: 100, width: 40 }, { x: 102, y: 101, width: 40 }, { x: 190, y: 50, width: 40 }];
  const spots = placeLabels(heads, box);
  const rects = spots.map((spot, index) => rectOf(spot, heads[index].width));
  assert.equal(spots[0].anchor, "start");
  assert.notEqual(spots[1].anchor, "start");     // the first label is there
  assert.equal(spots[2].anchor, "end");          // no room on the right of the plot
  const overlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  assert.ok(!overlap(rects[0], rects[1]));
  assert.ok(rects.every((rect) => rect.left >= box.left && rect.right <= box.right));
});

test("fitRange hugs the values, holds 100 and is not centred on it", () => {
  assert.deepEqual(fitRange([62, 81, 95, 106]), { min: 59, max: 109 });
  const weak = fitRange([80.2, 91, 97.5]);
  assert.ok(weak.min < 80.2 && weak.max >= 100 && weak.max <= 102, JSON.stringify(weak));
  assert.deepEqual(fitRange([100.2, 99.9]), { min: 98, max: 103 });   // never a sliver
  assert.deepEqual(fitRange([]), { min: 98, max: 102 });
});

test("ticksIn gives round values with 100 among them, in an off-centre range too", () => {
  assert.deepEqual(ticksIn({ min: 59, max: 109 }), [60, 70, 80, 90, 100]);
  assert.deepEqual(ticksIn({ min: 96, max: 104 }), [96, 98, 100, 102, 104]);
  assert.deepEqual(ticksIn({ min: 77, max: 102 }), [80, 85, 90, 95, 100]);
  for (const range of [{ min: 59, max: 109 }, { min: 98, max: 141 }, { min: 97, max: 103 }]) {
    const ticks = ticksIn(range);
    assert.ok(ticks.includes(CENTRE) && ticks.length <= 7 && ticks[0] >= range.min && ticks.at(-1) <= range.max, JSON.stringify(ticks));
  }
});

test("stocksOfCap keeps one market-cap group, or every stock", () => {
  const stocks = [{ name: "A", cap: "Large" }, { name: "B", cap: "Mid" }, { name: "C", cap: "" }, { name: "D", cap: "Large" }, { name: "E" }];
  assert.deepEqual(stocksOfCap(stocks, "Large").map((stock) => stock.name), ["A", "D"]);
  assert.deepEqual(stocksOfCap(stocks, "Small"), []);
  assert.equal(stocksOfCap(stocks, ALL_CAPS), stocks);
  assert.deepEqual(capCounts(stocks), { Large: 2, Mid: 1, Small: 0, unknown: 2 });
  assert.deepEqual(capCounts([{ cap: "unknown" }]), { Large: 0, Mid: 0, Small: 0, unknown: 1 });
});
