import assert from "node:assert/strict";
import { test } from "node:test";

import { LIST_VIEWS } from "../../web/views.js";

const DAY = "2026-12-30";
const [crossed, entry] = ["futureline", "futureentry"].map((id) => LIST_VIEWS.find((view) => view.id === id));

test("the Future Line section is one chip with a Future Entry tab", () => {
  assert.equal(crossed.tabOf, undefined);
  assert.equal(entry.tabOf, "futureline");
  assert.equal(entry.tabLabel, "Future Entry");
  assert.equal(crossed.rules.length, 4);
});

test("each tab lists its own stocks", () => {
  const row = { date: DAY, fl_cross: true, fl_entry: false };
  assert.deepEqual([crossed.filter(row, DAY), entry.filter(row, DAY)], [true, false]);
  const entered = { date: DAY, fl_cross: false, fl_entry: true, fl_state: "Open" };
  assert.deepEqual([crossed.filter(entered, DAY), entry.filter(entered, DAY)], [false, true]);
});

test("a stock whose prices stopped before the latest day is not listed", () => {
  const old = { date: "2026-12-29", fl_cross: true, fl_entry: true, fl_state: "Open" };
  assert.deepEqual([crossed.filter(old, DAY), entry.filter(old, DAY)], [false, false]);
});

test("the notes name the level to beat and the entry price", () => {
  assert.match(crossed.note({ fl_line: 100, fl_cross_high: 103 }), /next close is above .*103/);
  assert.match(entry.note({ fl_entry_price: 104, fl_entry_date: DAY, fl_target: 109 }), /Future entry .*104.*109/);
});

test("the chart keeps room for the line ahead: a third of the bars shown, at most all of its values", async () => {
  const { lineAhead } = await import("../../web/futureline.js");
  const values = Array.from({ length: 40 }, (_, index) => 100 + index);
  assert.equal(lineAhead(values, 126).length, 40);
  assert.deepEqual(lineAhead(values, 22), values.slice(0, 7));   // the nearest sessions
  assert.deepEqual(lineAhead(undefined, 126), []);
});

test("the line of the chart is one path over the bars and a second one ahead, joined at the latest bar", async () => {
  const { linePoints } = await import("../../web/futureline.js");
  const bars = [{ future_line: null }, { future_line: 10 }, { future_line: 11 }];
  assert.deepEqual(linePoints(bars, [12, 13]), { past: [[1, 10], [2, 11]], ahead: [[2, 11], [3, 12], [4, 13]] });
  assert.deepEqual(linePoints([{}, {}], []), { past: [], ahead: [] });
});

test("Future Entry ignores a stock whose run is done or whose rise has failed", () => {
  const row = { date: DAY, fl_entry: true };
  assert.equal(entry.filter({ ...row, fl_state: "Open" }, DAY), true);
  assert.equal(entry.filter({ ...row, fl_state: "Target reached" }, DAY), false);
  assert.equal(entry.filter({ ...row, fl_state: "Failed" }, DAY), false);
  assert.equal(entry.filter({ ...row, fl_state: "Back under the line" }, DAY), false);
});
