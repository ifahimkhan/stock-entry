import assert from "node:assert/strict";
import { activeColumnFilters, filterLabels, filterRows } from "../../web/columnfilter.js";
import { CAP, CLOSE, PB, RSI, TICKER } from "../../web/columns.js";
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

const nestedStock = (over) => ({ ticker: "A.NS", zone_near: true, zone_ema200: 90,
  pv_near: true, pv_near_distance_pct: 0.5, pv_near_low: 100, pv_near_high: 104, pv_near_date: "2026-11-02", pv_near_noticed: "2026-12-01", pv_near_move: "Inside",
  pv_near_position: "Above", pv_near_sessions: 12, pv_near_fake: "Fake", pv_near_flag_count: 3, pv_near_flags: "Slow stock",
  wk_spv_near_low: 95, wk_spv_near_high: 110, wk_spv_near_date: "2026-04-02", wk_spv_near_distance_pct: 5, wk_spv_near_noticed: "2026-12-18",
  wk_pv_near_low: 99, wk_pv_near_high: 104, wk_pv_near_date: "2026-11-13", wk_pv_near_distance_pct: 5, wk_pv_near_noticed: "2026-12-24", ...over });
const [nested, nestedSpv, nestedPv] = views.slice(6);

test("Daily in Weekly needs 80% of the daily zone inside an active weekly zone, and shows that zone", async () => {
  const { nestedZone, overlapShare } = await import("../../web/nestedzones.js");
  assert.deepEqual([[100, 104], [94, 104], [90, 100], [111, 115], [96, 96], [94, 94]].map(([low, high]) => overlapShare(low, high, 95, 110)), [1, 0.9, 0.5, 0, 1, 0]);
  const around = (over) => nestedZone(nestedStock(over), ["PV"])?.around.kind;
  assert.equal(around({}), "PV");                                                   // both hold it: the narrower
  assert.equal(around({ pv_near_low: 97 }), "SPV");                                 // 71% in the PV zone, all of it in the SPV zone
  assert.equal(around({ pv_near_low: 94, pv_near_high: 99 }), "SPV");               // exactly 80%
  assert.equal(around({ pv_near_low: 93.9, pv_near_high: 99 }), undefined);         // just under
  assert.equal(around({ wk_spv_near_low: null, wk_pv_near_low: null }), undefined); // no weekly zone
  const [row] = nested.rowsOf([nestedStock({ pv_near_low: 97 }), nestedStock({ ticker: "OUT.NS", pv_near_low: 80 })]);
  assert.deepEqual([row.ticker, row.wkin_kind, row.wkin_low, row.wkin_high, row.wkin_date, row.wkin_distance, row.wkin_overlap], ["A.NS", "SPV", 95, 110, "2026-04-02", 5, 100]);
  assert.equal(nested.filter(nestedStock({})), true);
  assert.equal(nestedSpv.filter(nestedStock({})), false);
});

test("Daily in Weekly lists a stock near its weekly zone only, with its daily zone and the weekly notice day", () => {
  const far = { zone_near: false, pv_near: false, pv_near_distance_pct: 2.51, pv_near_noticed: "2027-01-01" };
  assert.equal(nested.filter(nestedStock(far)), false);                             // near neither zone
  const near = nestedStock({ ...far, wk_spv_near_distance_pct: 0.07 });
  for (const view of [nested, nestedPv]) {
    const [row] = view.rowsOf([near]);
    assert.deepEqual([row.wkin_kind, row.wkin_distance], ["SPV", 0.07]);            // the near one, though the far one is narrower
    assert.match(view.note(row), /2\.51% above the PV zone .*0\.07% above the weekly SPV zone/);
  }
  const [row] = nested.rowsOf([near]);
  assert.deepEqual(["kind", "low", "high", "distance_pct", "date", "sessions", "position", "move", "fake", "flag_count", "flags", "noticed"].map((key) => row[`zone_${key}`]),
    ["PV", 100, 104, 2.51, "2026-11-02", 12, "Above", "Inside", "Fake", 3, "Slow stock", "2026-12-18"]);
  assert.equal(nestedPv.rowsOf([near])[0].pv_near_noticed, "2026-12-18");
  assert.equal(near.pv_near_noticed, "2027-01-01");                                 // the scan row is not changed
  assert.equal(nested.toggle.match(row), true);
  assert.equal(nested.filter({ ...near, pb_ratio: 1.5, cap_category: "Mid" }), false);
});

test("Daily in Weekly, all zones: the nearest daily zone that sits in a weekly one", () => {
  const row = nestedStock({ zone_kind: "PV", pv_near_low: 120, pv_near_high: 125, pv_near_distance_pct: 0.2, spv_near: true, spv_near_low: 100, spv_near_high: 104, spv_near_distance_pct: 1.5 });
  assert.equal(nested.rowsOf([row])[0].zone_kind, "SPV");                           // the nearer PV zone is in no weekly zone
  const both = { ...row, pv_near_low: 100, pv_near_high: 104, pv_near_distance_pct: 1.5 };
  assert.deepEqual([nested.rowsOf([both])[0].zone_kind, nested.rowsOf([both])[0].zone_both], ["PV", true]);
});

test("every list shows the flags of its own zone", () => {
  const keys = (view) => view.columns.map((item) => item.key).filter((key) => key.includes("flag") && key !== "news_flag");
  assert.deepEqual(keys(all), ["zone_flag_count", "zone_flags"]);
  assert.deepEqual(keys(spv), ["spv_near_flag_count", "spv_near_flags"]);
  assert.deepEqual(keys(views[6]), ["zone_flag_count", "zone_flags"]);
  assert.deepEqual(keys(weekly), ["wk_zone_flag_count", "wk_zone_flags"]);
  assert.deepEqual(keys(weeklySpv), ["wk_spv_near_flag_count", "wk_spv_near_flags"]);
});

test("the flag is green without warnings, yellow for 1 or 2, red for more", async () => {
  const { flagTone } = await import("../../web/format.js");
  for (const view of views) assert.ok(!view.columns.some((item) => item.key.endsWith("position")));   // no "Price is" column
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

test("the columns come in the asked order, in every list", () => {
  const order = ["Stocks", "Notice On", "Move", "Zone", "Fake", "AI Flag", "News Flag", "P/B", "RSI", "CAP", "Close", "Distance", "Warning",
    "Zone Candle", "Zone Age", "Zone Low", "Zone High", "Final", "MFinal"];
  const lists = mriZoneViews({ TICKER, CLOSE, RSI, CAP, PB });
  const labels = (view) => view.columns.map((item) => item.label);
  assert.deepEqual(labels(lists[0]), order);
  assert.deepEqual(labels(lists[1]), order.filter((label) => label !== "Zone"));          // one kind only: no Zone column
  assert.deepEqual(labels(lists[3]), order.filter((label) => label !== "Fake"));       // Fake is for daily zones
  assert.deepEqual(labels(lists[6]), [...order, "Weekly zone", "Weekly candle", "Weekly high", "Weekly low", "Weekly distance", "Overlap %"]);
});

test("the Daily lists open with Small unticked in the CAP filter, the Weekly and Daily in Weekly lists with every cap", () => {
  const rows = ["Small", "Mid", "Large", null].map((cap_category) => ({ cap_category }));
  for (const view of mriZoneViews({ TICKER, CLOSE, RSI, CAP, PB })) {
    const shown = (chosen, capPicked = false) => filterRows(rows, view.columns, activeColumnFilters(chosen, view.defaultColumnFilters, capPicked)).map((row) => row.cap_category);
    const daily = view.zoneTf === "daily";
    assert.deepEqual(shown(undefined), daily ? ["Mid", "Large", null] : ["Small", "Mid", "Large", null]);
    assert.deepEqual(shown({}), ["Small", "Mid", "Large", null]);                  // ticked again, or the pill taken off
    assert.deepEqual(shown(undefined, true), ["Small", "Mid", "Large", null]);     // the Filters panel picks the cap itself
    assert.deepEqual(filterLabels(view.columns, view.defaultColumnFilters), daily ? [{ key: "cap_category", label: "CAP: without Small" }] : []);
  }
});
