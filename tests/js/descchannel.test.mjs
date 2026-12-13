import assert from "node:assert/strict";
import { test } from "node:test";
import { descChannelViews } from "../../web/descchannel.js";

const column = (key) => ({ key, label: key, type: "text" });
const views = descChannelViews({ TICKER: column("ticker"), CLOSE: column("close"), RSI: column("rsi"), CAP: column("cap_category"), PB: column("pb_ratio") });
const view = (id) => views.find((item) => item.id === id);
const row = (over) => ({ ticker: "A.NS", dch: true, liq_high: true, dch_entry: "P.E1", dch_entry_date: "2026-12-04", ...over });

test("High liquidity lists only channels that have a P.E date", () => {
  assert.equal(view("dch").filter(row({})), true);
  assert.equal(view("dch").filter(row({ dch_entry: null, dch_entry_date: null })), false);
  assert.equal(view("dch").filter(row({ liq_high: false })), false);
});

test("Any liquidity still lists channels waiting for their first P.E", () => {
  assert.equal(view("dchall").filter(row({ dch_entry: null, dch_entry_date: null, liq_high: false })), true);
});

test("every tab is sorted by the P.E date, newest first", () => {
  for (const item of views) assert.deepEqual(item.sort, { key: "dch_entry_date", dir: "desc" });
});
