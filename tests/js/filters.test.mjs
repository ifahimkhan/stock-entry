// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { activeFilters } from "../../web/filters.js";
import { START_TIMEFRAME, TIMEFRAMES } from "../../web/swingviews.js";

const NONE = Object.freeze({ capFilter: "all", patternFilter: "all", toggles: {} });
const OTHER_TF = TIMEFRAMES.find((tf) => tf.id !== START_TIMEFRAME);
const swing = { tf: START_TIMEFRAME, patternMatch: () => true };
const keys = (view, state) => activeFilters(view, state).map((filter) => filter.key);

test("nothing is in use on a fresh page", () => {
  assert.deepEqual(activeFilters({}, NONE), []);
  assert.deepEqual(activeFilters(swing, NONE), []);
});

test("a market cap other than All is a filter, named with the cap", () => {
  assert.deepEqual(activeFilters({}, { ...NONE, capFilter: "Small" }), [{ key: "cap", label: "Small cap" }]);
});

test("a timeframe other than the one the page opens with is a filter, on lists that have timeframes", () => {
  assert.deepEqual(activeFilters({ ...swing, tf: OTHER_TF.id }, NONE), [{ key: "timeframe", label: OTHER_TF.label }]);
  assert.deepEqual(keys({}, NONE), []);
});

test("the pattern only counts on a list that has patterns", () => {
  const state = { ...NONE, patternFilter: "3LL-HH" };
  assert.deepEqual(activeFilters(swing, state), [{ key: "pattern", label: "3LL-HH" }]);
  assert.deepEqual(keys({}, state), []);
});

test("a list's checkbox counts when ticked", () => {
  const view = { toggle: { id: "ema", label: "Above 200 EMA only" } };
  assert.deepEqual(activeFilters(view, { ...NONE, toggles: { ema: true } }), [{ key: "toggle", label: "Above 200 EMA only" }]);
  assert.deepEqual(keys(view, { ...NONE, toggles: { ema: false, other: true } }), []);
});

test("filters come in the order of the panel", () => {
  const view = { ...swing, tf: OTHER_TF.id, toggle: { id: "ema", label: "x" } };
  const state = { capFilter: "Mid", patternFilter: "4LL-HH", toggles: { ema: true } };
  assert.deepEqual(keys(view, state), ["cap", "timeframe", "pattern", "toggle"]);
});
