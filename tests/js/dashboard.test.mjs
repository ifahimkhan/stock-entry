// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CHANGE_BINS, NO_SECTOR, OTHER_SECTORS, changeHistogram, movers, rsiSplit, sectorCounts, summary, trendSplit,
} from "../../web/dashboardstats.js";

const row = (ticker, pct, extra = {}) => ({ ticker, name: ticker, pct_change: pct, ...extra });

test("summary counts stocks that rose, fell and did not move", () => {
  const rows = [row("A", 1.2), row("B", -0.4), row("C", 0), row("D", 3), row("E", null)];
  const result = summary(rows);
  assert.equal(result.total, 5);
  assert.equal(result.advancing, 2);
  assert.equal(result.declining, 1);
  assert.equal(result.flat, 1);   // E has no change: it is in none of the three
});

test("summary gives the middle change, and none when no stock has one", () => {
  assert.equal(summary([row("A", 1), row("B", -3), row("C", 2)]).median, 1);
  assert.equal(summary([row("A", 1), row("B", 3)]).median, 2);
  assert.equal(summary([row("A", null)]).median, null);
  assert.equal(summary([]).median, null);
});

test("summary counts closes above the 200-day EMA only among stocks that have one", () => {
  const rows = [
    row("A", 1, { close: 110, ema200: 100 }), row("B", 1, { close: 90, ema200: 100 }), row("C", 1, { close: 50, ema200: null }),
  ];
  const result = summary(rows);
  assert.equal(result.aboveEma200, 1);
  assert.equal(result.emaKnown, 2);
});

test("every change falls in exactly one bin, and the bins keep their order", () => {
  const rows = [-9, -5, -4.9999995, -1, -0.01, 0, 0.99, 1, 4.99, 5, 12].map((pct, index) => row(`S${index}`, pct));
  const bins = changeHistogram(rows);
  assert.deepEqual(bins.map((bin) => bin.label), CHANGE_BINS.map((bin) => bin.label));
  assert.equal(bins.reduce((sum, bin) => sum + bin.count, 0), rows.length);
  assert.equal(bins[0].count, 2);                  // -9 and -5: "-5% or less"
  assert.equal(bins[1].count, 1);                  // just above -5 is not "-5% or less"
  assert.equal(bins[bins.length - 1].count, 2);    // 5 and 12: "+5% or more"
  assert.equal(bins.find((bin) => bin.label === "0 to +1%").count, 2);   // 0 and 0.99
});

test("bins left of zero are falls and bins right of it are rises", () => {
  const bins = changeHistogram([]);
  assert.ok(bins.every((bin) => bin.count === 0));
  assert.deepEqual([...new Set(bins.map((bin) => bin.side))], ["down", "up"]);
});

test("a stock without a change is left out of the histogram", () => {
  const bins = changeHistogram([row("A", null), row("B", undefined), row("C", 2.5)]);
  assert.equal(bins.reduce((sum, bin) => sum + bin.count, 0), 1);
});

test("sectors are ranked by count, the tail is folded into one row and unnamed sectors come last", () => {
  const rows = [
    ...Array.from({ length: 5 }, (_, index) => row(`T${index}`, 1, { sector: "Technology" })),
    ...Array.from({ length: 3 }, (_, index) => row(`E${index}`, -1, { sector: "Energy" })),
    row("U1", 0, { sector: "Utilities" }), row("R1", 0, { sector: "Real Estate" }),
    ...Array.from({ length: 9 }, (_, index) => row(`N${index}`, 0, { sector: "" })),
  ];
  const sectors = sectorCounts(rows, 2);
  assert.deepEqual(sectors.map((sector) => [sector.name, sector.count]), [
    ["Technology", 5], ["Energy", 3], [OTHER_SECTORS, 2], [NO_SECTOR, 9],
  ]);
  assert.equal(sectors[0].avgChange, 1);
  assert.equal(sectors[1].avgChange, -1);
});

test("no tail row when every sector fits", () => {
  const sectors = sectorCounts([row("A", 1, { sector: "Energy" }), row("B", 1, { sector: "Utilities" })], 8);
  assert.deepEqual(sectors.map((sector) => sector.name), ["Energy", "Utilities"]);
});

test("the trend split has a part for each trend, and leaves out a part with no stock", () => {
  const rows = [row("A", 1, { smc_trend: "Bullish" }), row("B", 1, { smc_trend: "Bullish" }), row("C", 1, { smc_trend: "Bearish" })];
  assert.deepEqual(trendSplit(rows).map((part) => [part.name, part.count]), [["Bullish", 2], ["Bearish", 1]]);
  const withUnknown = trendSplit([...rows, row("D", 1, { smc_trend: "" })]);
  assert.deepEqual(withUnknown.map((part) => part.name), ["Bullish", "Bearish", "No trend"]);
});

test("the RSI split uses 30 and 70, and skips stocks without an RSI", () => {
  const rows = [29.9, 30, 50, 70, 70.1, null].map((rsi, index) => row(`S${index}`, 1, { rsi }));
  assert.deepEqual(rsiSplit(rows).map((part) => [part.name, part.count]), [
    ["Below 30", 1], ["30 to 70", 3], ["Above 70", 1],
  ]);
});

test("movers are the largest rises and falls, and never list a stock on the wrong side", () => {
  const rows = [row("A", 4), row("B", -6), row("C", 9), row("D", 0.5), row("E", -1), row("F", null)];
  const { gainers, losers } = movers(rows, 2);
  assert.deepEqual(gainers.map((stock) => stock.ticker), ["C", "A"]);
  assert.deepEqual(losers.map((stock) => stock.ticker), ["B", "E"]);
  assert.deepEqual(movers([row("A", 4)], 3).losers, []);
});

test("the inputs are not changed", () => {
  const rows = Object.freeze([Object.freeze(row("A", 4, { sector: "Energy" })), Object.freeze(row("B", -2, { sector: "Energy" }))]);
  assert.doesNotThrow(() => { summary(rows); changeHistogram(rows); sectorCounts(rows); movers(rows); trendSplit(rows); rsiSplit(rows); });
});
