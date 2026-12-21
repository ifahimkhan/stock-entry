import assert from "node:assert/strict";
import { test } from "node:test";
import { ALL_LISTED, BEFORE_PB, breakEven, summaryRows, tradesOf } from "../../web/mrizonestats.js";

const trade = (over) => ({ kind: "Any", ticker: "A.NS", outcome: "win", return_pct: 5, position: "Above", zone_above_ema: true, ...over });
const results = { trades: [
  trade({}), trade({ outcome: "loss", return_pct: -3, position: "Inside", zone_above_ema: false }),
  trade({ ticker: "B.NS", outcome: "loss", return_pct: -3, zone_above_ema: null }),
  trade({ ticker: "B.NS", outcome: "open", return_pct: null }),
  trade({ kind: "SPV", outcome: "timeout", return_pct: 1 }),
] };
const capOf = (ticker) => ({ "A.NS": "Large", "B.NS": "Small" }[ticker] || "");
const row = (rows, group) => rows.find((item) => item.group === group);

test("tradesOf keeps one list's trades and adds the cap", () => {
  const any = tradesOf(results, "Any", capOf);
  assert.equal(any.length, 4);
  assert.deepEqual(any.map((item) => item.cap), ["Large", "Large", "Small", "Small"]);
  assert.equal(tradesOf(results, "SPV", capOf).length, 1);
  assert.equal(tradesOf(results, "PV", capOf).length, 0);
});

test("summary rows count the listed trades by group, and every trade before the P/B filter", () => {
  const every = tradesOf(results, "Any", capOf);
  const rows = summaryRows(every.filter((item) => item.ticker === "A.NS"), every);
  const all = row(rows, ALL_LISTED);
  assert.deepEqual([all.trades, all.wins, all.losses, all.open, all.win_rate, all.avg_return], [2, 1, 1, 0, 50, 1]);
  assert.equal(row(rows, "Close inside the zone").losses, 1);
  assert.equal(row(rows, "Close above the zone").wins, 1);
  assert.equal(row(rows, "Zone above the 200 EMA").trades, 1);
  assert.equal(row(rows, "Zone not above the 200 EMA").trades, 1);
  assert.equal(row(rows, "Large cap").trades, 2);
  assert.equal(row(rows, "Small cap").trades, 0);
  const before = row(rows, BEFORE_PB);
  assert.deepEqual([before.trades, before.wins, before.losses, before.open, before.win_rate], [3, 1, 2, 1, 33.3]);
});

test("a trade without 200 days of prices is in neither EMA row", () => {
  const rows = summaryRows(tradesOf(results, "Any", capOf), []);
  assert.equal(row(rows, "Zone above the 200 EMA").trades + row(rows, "Zone not above the 200 EMA").trades, 2);
  assert.equal(row(rows, ALL_LISTED).trades, 3);
});

test("a group without finished trades has no win rate", () => {
  const rows = summaryRows([], []);
  assert.equal(row(rows, ALL_LISTED).win_rate, null);
  assert.equal(row(rows, ALL_LISTED).avg_return, null);
});

test("break-even win rate is the average loss / (average win + average loss) of the trades", () => {
  const trade = (outcome, return_pct) => ({ outcome, return_pct });
  assert.equal(breakEven([trade("win", 3), trade("loss", -5)]), 62.5);
  assert.equal(breakEven([trade("win", 3), trade("win", 3), trade("loss", -2), trade("loss", -4), trade("timeout", 9), trade("open", null)]), 50);
  assert.equal(breakEven([trade("win", 3)]), null);                 // no loss yet: nothing to weigh the wins against
  assert.equal(breakEven([]), null);
});
