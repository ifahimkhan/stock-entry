import assert from "node:assert/strict";
import { test } from "node:test";
import { BLANKS, columnValues, filterLabels, filterRows, rangeKind, valueText } from "../../web/columnfilter.js";

const TICKER = { key: "ticker", label: "Stock", type: "ticker" };
const FLAG = { key: "flags", label: "AI Flag", type: "warnflag" };
const NEWS = { key: "news", label: "News Flag", type: "newsflag" };
const DIST = { key: "dist", label: "Distance %", type: "num2" };
const DATE = { key: "at", label: "Noticed on", type: "dateyear" };
const columns = [TICKER, FLAG, NEWS, DIST, DATE];
const rows = [
  { ticker: "A.NS", name: "Alpha", flags: 0, news: "Positive", dist: 0.794, at: "2026-12-29" },
  { ticker: "B.NS", name: "Beta", flags: 2, news: "Negative", dist: 10, at: "2026-12-02" },
  { ticker: "C.NS", flags: 4, news: null, dist: null, at: "2026-11-30" },
  { ticker: "D.NS", flags: 1, news: "Neutral", dist: 2, at: null },
];
const filter = (over) => ({ picked: null, from: null, to: null, ...over });
const kept = (filters, except) => filterRows(rows, columns, filters, except).map((row) => row.ticker[0]).join("");

test("values read as the table shows them, in the column's own order, blanks last", () => {
  assert.deepEqual(columnValues(DIST, rows).map((value) => value.text), ["0.79", "2.00", "10.00", BLANKS]);
  assert.deepEqual(columnValues(DATE, rows).map((value) => value.text), ["30 Nov 2026", "02 Dec 2026", "29 Dec 2026", BLANKS]);
  assert.deepEqual(columnValues(FLAG, rows).map((value) => [value.text.split(":")[0], value.count]), [["Green", 1], ["Red", 1], ["Yellow", 2]]);
  assert.equal(columnValues(TICKER, rows)[0].hint, "Alpha");
  assert.equal(valueText(NEWS, rows[0]), "Green: positive");
});

test("ticked values and ranges keep rows; filters of several columns add up", () => {
  assert.equal(kept({}), "ABCD");
  assert.equal(kept({ flags: filter({ picked: ["Yellow: 1 or 2 warnings"] }) }), "BD");
  assert.equal(kept({ news: filter({ picked: [BLANKS] }) }), "C");
  assert.equal(kept({ dist: filter({ to: 0.79 }) }), "A");                       // the value as shown; blanks are never in a range
  assert.equal(kept({ dist: filter({ from: 2 }) }), "BD");
  assert.equal(kept({ at: filter({ from: "2026-12-01", to: "2026-12-29" }) }), "AB");
  assert.equal(kept({ dist: filter({ from: 2 }), at: filter({ from: "2026-12-01" }) }), "B");
  assert.equal(kept({ dist: filter({ from: 2 }), at: filter({ from: "2026-12-01" }) }, "at"), "BD");   // the menu of "at"
});

test("only numbers and dates have a range", () => {
  assert.deepEqual(columns.map(rangeKind), [null, null, null, "number", "date"]);
});

test("pills name the column and what it keeps", () => {
  const filters = { news: filter({ picked: ["Green: positive"] }), ticker: filter({ picked: ["A.NS", "B.NS"] }),
    dist: filter({ from: 1, to: 2 }), at: filter({ from: "2026-12-01" }) };
  assert.deepEqual(filterLabels(columns, filters).map((pill) => pill.label),
    ["Stock: 2 values", "News Flag: Green: positive", "Distance %: 1 to 2", "Noticed on: from 01 Dec 2026"]);
});
