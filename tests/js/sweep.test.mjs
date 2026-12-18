import assert from "node:assert/strict";
import { test } from "node:test";

import { NO_SETUP, sweepFields, sweepItems, sweepNote, sweepViews } from "../../web/sweepviews.js";

const shared = { TICKER: { key: "ticker" }, CLOSE: { key: "close" } };
const ready = { ticker: "A.NS", sw_state: "ENTRY_READY", sw_status: "Entry ready", sw_step: "4 · Entry ready", sw_direction: "Bullish",
  sw_trend: "Bullish", sw_level: 97, sw_sweep_price: 96, sw_sweep_at: "2026-03-06 15:15", sw_wick_pct: 44.4, sw_mss: true,
  sw_mss_price: 103, sw_mss_at: "2026-03-09 11:15", sw_fvg_low: 100.6, sw_fvg_high: 102.5, sw_fvg_at: "2026-03-09 13:15",
  sw_entry: 101.55, sw_stop: 95.5, sw_t1: 107.6, sw_t2: 113.65, sw_qty: 70, sw_capital: 7119.2, sw_planned_loss: 497.1,
  sw_signal_at: "2026-03-09 13:15", sw_score: 71, sw_reason: null };
const sweepOnly = { ticker: "B.NS", sw_state: "LIQUIDITY_SWEEP_DETECTED", sw_status: "Setup detected", sw_step: "1 · Sweep",
  sw_direction: "Bearish", sw_trend: "Sideways", sw_level: 250, sw_sweep_price: 252, sw_sweep_at: "2026-03-09 09:15", sw_wick_pct: 60,
  sw_mss: false, sw_signal_at: "2026-03-09 09:15", sw_score: 40, sw_entry: null, sw_qty: null };
const over = { ticker: "C.NS", sw_state: "STOP_LOSS_HIT", sw_status: "Closed", sw_step: "Stop-loss hit", sw_direction: "Bullish",
  sw_outcome: "Stop-loss", sw_entry: 50, sw_stop: 48, sw_level: 49, sw_sweep_price: 48.5 };
const rows = [ready, sweepOnly, over, { ticker: "D.NS", sw_state: NO_SETUP }, { ticker: "OLD.NS" }];

test("the list and its tabs split the stocks by status, never listing a stock without a setup", () => {
  const views = sweepViews(shared);
  const tickers = (id) => rows.filter(views.find((view) => view.id === id).filter).map((row) => row.ticker);
  assert.deepEqual(views.map((view) => view.tabLabel), ["Open setups", "Entry ready", "Setup detected", "Trade active", "Invalidated / closed"]);
  assert.deepEqual(tickers("sweep"), ["A.NS", "B.NS"]);                 // what is over is not in the list itself
  assert.deepEqual(sweepFields({ ticker: "A.NS", close: 1, sw_state: "x", sw_qty: 2 }), { sw_state: "x", sw_qty: 2 });
  assert.deepEqual(sweepFields(undefined), {});
  assert.deepEqual(tickers("sweepready"), ["A.NS"]);
  assert.deepEqual(tickers("sweepsetup"), ["B.NS"]);     // a sweep alone is a setup to watch, not an entry
  assert.deepEqual(tickers("sweepactive"), []);
  assert.deepEqual(tickers("sweepover"), ["C.NS"]);
  assert.ok(views.every((view) => view.chip === "Liquidity Sweep (2h)" && view.needsKey === "sw_state"));
  assert.equal(views.filter((view) => !view.tabOf).length, 1);
});

test("the columns hold every value the list must show", () => {
  const keys = sweepViews(shared)[0].columns.map((column) => column.key);
  for (const key of ["ticker", "sw_trend", "sw_direction", "sw_sweep_price", "sw_level", "sw_mss", "sw_fvg_low", "sw_fvg_high",
    "sw_entry", "sw_stop", "sw_t1", "sw_t2", "sw_rr", "sw_qty", "sw_signal_at", "sw_score", "sw_status"]) {
    assert.ok(keys.includes(key), key);
  }
});

test("the detail tiles show a plan only for a long setup that has one", () => {
  const labels = (row) => sweepItems(row).map((item) => item[0]);
  assert.deepEqual(labels(ready), ["Sweep status", "Liquidity level", "Structure shift", "Fair value gap", "Entry / stop", "Quantity", "Sweep quality"]);
  assert.deepEqual(labels(sweepOnly), ["Sweep status", "Liquidity level", "Structure shift", "Fair value gap", "Sweep quality"]);
  assert.equal(sweepItems(sweepOnly).find((item) => item[0] === "Structure shift")[1], "Not yet");
  assert.equal(sweepItems(ready)[0][3], "good");
  assert.deepEqual(sweepItems({ sw_state: NO_SETUP }), []);
  assert.deepEqual(sweepItems({}), []);
});

test("the card note says the step and never offers a quantity for a setup that is only detected", () => {
  assert.match(sweepNote(ready), /Bullish entry ready .* entry 101\.55, stop 95\.50 · 70 shares/);
  assert.equal(sweepNote(sweepOnly).includes("shares"), false);
  assert.match(sweepNote(sweepOnly), /^Bearish sweep · level 250\.00 swept to 252\.00$/);
});
