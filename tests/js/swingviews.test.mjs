import assert from "node:assert/strict";
import { test } from "node:test";
import { DAILY, TIMEFRAMES, allTimeframesView, zoneEntry2View } from "../../web/swingviews.js";

const STAGES = ["HH1", "HL1", "Entry 1 fired", "HH2", "Entry 2 fired", null];
const FIRED = ["Entry 1 fired", "Entry 2 fired"];

test("TBC Zone Entry Sequence lists only stocks whose Entry 1 or Entry 2 has fired", () => {
  for (const tf of TIMEFRAMES) {
    const view = zoneEntry2View(tf);
    const kept = STAGES.filter((stage) => view.filter({ ticker: "A.NS", [`${tf.prefix}hhhl_status`]: stage }));
    assert.deepEqual(kept, FIRED);
  }
});

test("the All list keeps a stock for each timeframe on which an entry has fired, and no other", () => {
  const view = allTimeframesView(zoneEntry2View);
  const rows = [
    { ticker: "A.NS", hhhl_status: "HH2", [`${DAILY}hhhl_status`]: "Entry 1 fired" },
    { ticker: "B.NS", hhhl_status: "HL1", [`${DAILY}hhhl_status`]: "HH1" },
    { ticker: "C.NS", hhhl_status: "Entry 2 fired", [`${DAILY}hhhl_status`]: "Entry 2 fired" },
  ];
  assert.deepEqual(view.rowsOf(rows, null).map((row) => `${row.ticker} ${row.tf_label} ${row.hhhl_status}`),
    ["C.NS 2h Entry 2 fired", "A.NS 1D Entry 1 fired", "C.NS 1D Entry 2 fired"]);
});
