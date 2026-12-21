import assert from "node:assert/strict";
import { test } from "node:test";
import { mriZoneViews } from "../../web/mrizones.js";

const column = (key) => ({ key });
const [all, spv, pv] = mriZoneViews({ TICKER: column("ticker"), CLOSE: column("close"), RSI: column("rsi"), CAP: column("cap"), PB: column("pb") });
const row = (distance) => ({ ticker: "A.NS", zone_near: true, zone_distance_pct: distance, spv_near: true, spv_near_distance_pct: distance,
  pv_near: true, pv_near_distance_pct: distance });

test("Near PV / SPV Zone lists a stock 1.8% or less above its zone, and no stock further above", () => {
  for (const view of [all, spv, pv]) {
    assert.deepEqual([0, 1.8, 1.81, 2.9, null].filter((distance) => view.filter(row(distance))), [0, 1.8]);
  }
});

test("a stock that the scan does not mark as near is not listed, however close", () => {
  assert.equal(all.filter({ ...row(0.5), zone_near: false }), false);
  assert.equal(spv.filter({ ...row(0.5), spv_near: false }), false);
});
