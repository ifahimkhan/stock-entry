// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { pocReading, profileLayout, profileSlots } from "../../web/volumeprofile.js";

const scales = { y: (price) => 200 - price };   // 1 px per point
const area = { left: 100, right: 200 };
const profile = (part, poc, ...rows) => ({ part, poc, rows: rows.map(([low, volume]) => ({ low, high: low + 20, volume })) });

test("room is kept right of the bars only when there is a profile", () => {
  assert.equal(profileSlots(undefined, 280), 0);
  assert.equal(profileSlots([], 280), 0);
  const slots = profileSlots([{}], 280);
  assert.ok(Math.abs(slots / (280 + slots) - 0.28) < 0.01);
});

test("rows end at the right edge, are as wide as their volume, and empty rows are left out", () => {
  const [drawn] = profileLayout([profile("whole", 50, [20, 25], [40, 100], [60, 0])], scales, area);
  assert.equal(drawn.rows.length, 2);
  assert.deepEqual(drawn.rows.map((row) => [row.x, row.width]), [[175, 25], [100, 100]]);
  assert.equal(drawn.rows[1].y, 140);   // the row's upper price
  assert.equal(drawn.poc.y, 150);
  assert.equal(drawn.poc.tagY, 150);   // alone: on its line
});

test("two profiles share one volume scale", () => {
  const [before, after] = profileLayout([profile("before", 30, [20, 50]), profile("after", 90, [80, 100])], scales, area);
  assert.equal(before.rows[0].width, 50);
  assert.equal(after.rows[0].width, 100);
});

test("the price tags of two POC lines close together do not cover each other", () => {
  for (const [a, b] of [[50, 50], [50, 54], [54, 50]]) {
    const [first, second] = profileLayout([profile("before", a, [40, 5]), profile("after", b, [40, 5])], scales, area);
    assert.ok(Math.abs(first.poc.tagY - second.poc.tagY) >= 16, `${a} and ${b}`);
  }
});

test("no volume draws nothing", () => {
  assert.deepEqual(profileLayout([profile("whole", 30, [20, 0])], scales, area), []);
});

test("the reading compares the latest price with the POC of the latest profile", () => {
  const data = (Close) => ({ bars: [{ Close }], profiles: [{ poc: 10 }, { poc: 25370 }] });
  assert.equal(pocReading(data(25371)), "The future, at 25,371.00, is 1.00 points above the POC (25,370.00).");
  assert.match(pocReading(data(25300)), /70\.00 points below the POC/);
  assert.match(pocReading(data(25370)), /is at the POC/);
});
