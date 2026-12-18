import assert from "node:assert/strict";
import { test } from "node:test";

globalThis.document ??= { createElement: () => ({}), documentElement: { dataset: {} }, addEventListener: () => {} };
globalThis.window ??= { matchMedia: () => ({ matches: false }), addEventListener: () => {} };
const { dayOptions, recordRows } = await import("../../web/mlrecord.js");

const day = (data_date) => ({ data_date, predicted_at: `${data_date}T17:00:00`, picks: 10, next_day: null, horizon: null, stocks: [] });
const dates = Array.from({ length: 13 }, (_, i) => `2026-12-${String(17 - i).padStart(2, "0")}`);
const live = { horizon: 5, days: dates.map(day), total: { next_day: null, horizon: null } };

test("the date strip offers every kept prediction day, newest first, not only the latest ten", () => {
  const options = dayOptions(live);
  assert.equal(options.length, 13);
  assert.deepEqual(options.map((option) => option.value), dates);
  assert.equal(options.at(-1).value, "2026-12-05");
  assert.ok(options.every((option) => typeof option.label === "string" && option.label.length > 0));
});

test("the day table has one row a day and a total", () => {
  const rows = recordRows(live);
  assert.equal(rows.length, 14);
  assert.equal(rows.at(-1).picks, 130);
});
