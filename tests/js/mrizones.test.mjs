import assert from "node:assert/strict";
import { test } from "node:test";
import { mriZoneViews } from "../../web/mrizones.js";

const column = (key) => ({ key });
const views = mriZoneViews({ TICKER: column("ticker"), CLOSE: column("close"), RSI: column("rsi"), CAP: column("cap"), PB: column("pb") });
const [, , , weekly, weeklySpv] = views;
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

test("the tabs are Daily and Weekly; the zone kind is a filter, not a tab", async () => {
  const { ZONE_KINDS } = await import("../../web/mrizones.js");
  const { activeFilters } = await import("../../web/filters.js");
  assert.deepEqual(views.map((view) => view.id), ["mrizone", "mrizonespv", "mrizonepv", "mrizonewk", "mrizonewkspv", "mrizonewkpv", "mrizonedw", "mrizonedwspv", "mrizonedwpv"]);
  assert.deepEqual(views.filter((view) => !view.tabOf).map((view) => view.id), ["mrizone"]);      // one chip
  // the tabs of a list: the lists of its group with the same tabSet (the kind in use)
  const tabsOf = (view) => views.filter((other) => other.tabGroup === view.tabGroup && other.tabSet === view.tabSet).map((other) => other.tabLabel);
  for (const view of views) assert.deepEqual(tabsOf(view), ["Daily", "Weekly", "Daily in Weekly"]);
  assert.deepEqual(ZONE_KINDS.map((kind) => kind.label), ["All zones", "PV zone", "SPV zone"]);
  assert.deepEqual(views.map((view) => view.zoneKind), ["Any", "SPV", "PV", "Any", "SPV", "PV", "Any", "SPV", "PV"]);
  const state = { capFilter: "all", patternFilter: "all", toggles: { zoneAboveEma: true } };
  assert.deepEqual(activeFilters(all, state), []);                                   // the 200 EMA box is in sight: no pill
  assert.deepEqual(activeFilters(weeklySpv, state), [{ key: "kind", label: "SPV zone" }]);
});

test("the 200 EMA box sits beside the tabs and compares each list's own zone with the daily average", () => {
  for (const view of views) assert.equal(view.toggle.outside, true);
  const stock = { zone_ema200: 100, zone_low: 90, wk_zone_low: 105, wk_spv_near_low: 99 };
  assert.deepEqual([all, weekly, weeklySpv].map((view) => view.toggle.match(stock)), [false, true, false]);
  assert.equal(weekly.toggle.match({ wk_zone_low: 105 }), false);                    // no 200-day average: left out
});

test("the weekly lists read the wk_ fields, and every list has its own win rate", () => {
  const near = { wk_zone_near: true, wk_zone_distance_pct: 1.2, wk_spv_near: true, wk_spv_near_distance_pct: 1.2 };
  assert.equal(weekly.filter(near), true);
  assert.equal(weeklySpv.filter(near), true);
  assert.equal(all.filter(near), false);                                             // not near a daily zone
  assert.equal(weekly.filter({ ...near, wk_zone_distance_pct: 2.5 }), false);
  assert.equal(weekly.needsKey, "wk_zone_near");
  assert.ok(weekly.columns.some((item) => item.key === "wk_zone_kind") && weeklySpv.columns.some((item) => item.key === "wk_spv_near_low"));
  assert.deepEqual(views.map((view) => view.winRate), ["Any", "SPV", "PV", "Any", "SPV", "PV", "Any", "SPV", "PV"]);
  assert.deepEqual(views.map((view) => Boolean(view.winRateWeekly)), [false, false, false, true, true, true, false, false, false]);
  assert.equal(weekly.winRateLabel, "Weekly · All zones");
  assert.deepEqual([views[0], views[7]].map((view) => view.winRateLabel), ["Daily · All zones", "Daily in Weekly · SPV zone"]);
  assert.deepEqual(views.map((view) => Boolean(view.winRateInWeekly)), [false, false, false, false, false, false, true, true, true]);
});

test("Daily in Weekly keeps a daily zone only when it lies inside an active weekly zone, and shows that zone", async () => {
  const { weeklyZoneAround } = await import("../../web/mrizones.js");
  const [nested, nestedSpv] = views.slice(6);
  const stock = (over) => ({ ticker: "A.NS", zone_near: true, zone_distance_pct: 0.5, zone_kind: "PV", zone_low: 100, zone_high: 104,
    wk_spv_near_low: 95, wk_spv_near_high: 110, wk_spv_near_date: "2026-04-02", wk_pv_near_low: 99, wk_pv_near_high: 104, wk_pv_near_date: "2026-11-13", ...over });
  assert.deepEqual(weeklyZoneAround(stock({}), "zone_"), { kind: "PV", low: 99, high: 104, date: "2026-11-13" });   // both hold it: the narrower
  assert.equal(weeklyZoneAround(stock({ wk_pv_near_low: 101 }), "zone_").kind, "SPV");
  assert.equal(weeklyZoneAround(stock({ zone_high: 111 }), "zone_"), null);            // pokes out above both weekly zones
  assert.equal(weeklyZoneAround(stock({ zone_low: 94 }), "zone_"), null);              // and below
  assert.equal(weeklyZoneAround(stock({ wk_spv_near_low: null, wk_pv_near_low: null }), "zone_"), null);   // no weekly zone
  const rows = nested.rowsOf([stock({}), stock({ ticker: "OUT.NS", zone_high: 111 }), stock({ ticker: "FAR.NS", zone_distance_pct: 2.5 }),
    stock({ ticker: "NOT.NS", zone_near: false })]);
  assert.deepEqual(rows.map((item) => [item.ticker, item.wkin_kind, item.wkin_low, item.wkin_high]), [["A.NS", "PV", 99, 104]]);
  assert.equal(nested.filter(stock({})), true);
  assert.equal(nested.filter(stock({ zone_high: 111 })), false);
  assert.deepEqual(nestedSpv.rowsOf([stock({})]), []);                                  // no daily SPV zone on this stock
  assert.deepEqual(nested.columns.slice(-4).map((item) => item.key), ["wkin_kind", "wkin_date", "wkin_high", "wkin_low"]);
  assert.equal(nested.toggle.match({ zone_ema200: 90, zone_low: 100 }), true);          // the 200 EMA box reads the daily zone
});

test("every list shows the flags of its own zone", () => {
  const keys = (view) => view.columns.map((item) => item.key).filter((key) => key.includes("flag") && key !== "news_flag");
  assert.deepEqual(keys(all), ["zone_flag_count", "zone_flags"]);
  assert.deepEqual(keys(spv), ["spv_near_flag_count", "spv_near_flags"]);
  assert.deepEqual(keys(views[6]), ["zone_flag_count", "zone_flags"]);
  assert.deepEqual(keys(weekly), ["wk_zone_flag_count", "wk_zone_flags"]);
  assert.deepEqual(keys(weeklySpv), ["wk_spv_near_flag_count", "wk_spv_near_flags"]);
});

test("the flag comes before the stock's name: green without warnings, yellow for 1 or 2, red for more", async () => {
  const { flagTone } = await import("../../web/format.js");
  for (const view of views) assert.ok(!view.columns.some((item) => item.key.endsWith("position")));   // no "Price is" column
  for (const view of views) assert.deepEqual(view.columns.slice(0, 3).map((item) => item.type || item.key), ["warnflag", "newsflag", "ticker"]);
  assert.deepEqual([0, 1, 2, 3, 4].map(flagTone), ["green", "yellow", "yellow", "red", "red"]);
});

test("the daily lists have a Fake column for their own zone, the weekly ones none", () => {
  const fake = (view) => view.columns.filter((item) => item.label === "Fake").map((item) => item.key);
  assert.deepEqual(views.map(fake), [["zone_fake"], ["spv_near_fake"], ["pv_near_fake"], [], [], [], ["zone_fake"], ["spv_near_fake"], ["pv_near_fake"]]);
});

test("the chart writes FAKE on a fake zone and keeps drawing it after price went through", async () => {
  const { inWindow, shownZones, zoneLabel } = await import("../../web/chart.js");
  const zone = { kind: "SPV", bullish: true, low: 95, high: 98, end: null, fake: false };
  assert.match(zoneLabel({ ...zone, fake: true }), /^SPV - FAKE .*95.*98/);
  assert.match(zoneLabel(zone), /^SPV .*95/);
  assert.ok(!zoneLabel(zone).includes("FAKE"));
  const zones = [zone, { ...zone, end: "2026-12-30" }, { ...zone, end: "2026-12-30", fake: true }, { ...zone, bullish: false }];
  assert.deepEqual(shownZones(zones), [zones[0], zones[2]]);
  const past = { ...zone, end: "2026-12-22", was_fake: true };   // broke while marked, that fall is over
  assert.deepEqual(shownZones([past]), [past]);
  assert.match(zoneLabel(past), /^SPV - FAKE /);
  const from = (Date) => [{ Date }, { Date: "2026-12-31" }];
  assert.ok(inWindow(past, from("2026-12-22T00:00:00")) && inWindow(zone, from("2026-12-23")));
  assert.ok(!inWindow(past, from("2026-12-23")));
});
