import assert from "node:assert/strict";
import { test } from "node:test";
import { descChannelViews } from "../../web/descchannel.js";

const column = (key) => ({ key, label: key, type: "text" });
const views = descChannelViews({ TICKER: column("ticker"), CLOSE: column("close"), RSI: column("rsi"), CAP: column("cap_category"), PB: column("pb_ratio") });
const view = (id) => views.find((item) => item.id === id);
const row = (over) => ({ ticker: "A.NS", dch: true, liq_high: true, dch_entry: "L.E1", dch_entry_date: "2026-12-04", ...over });

test("High liquidity lists only channels that have a L.E date", () => {
  assert.equal(view("dch").filter(row({})), true);
  assert.equal(view("dch").filter(row({ dch_entry: null, dch_entry_date: null })), false);
  assert.equal(view("dch").filter(row({ liq_high: false })), false);
});

test("Any liquidity still lists channels waiting for their first L.E", () => {
  assert.equal(view("dchall").filter(row({ dch_entry: null, dch_entry_date: null, liq_high: false })), true);
});

test("every tab is sorted by the L.E date, newest first", () => {
  for (const item of views.filter((other) => other.id !== "dchzone")) assert.deepEqual(item.sort, { key: "dch_entry_date", dir: "desc" });
});

test("the chart channel runs from swing high A, parallel, with the share of the entry zone", async () => {
  const { descChartChannel, descChannelEntries } = await import("../../web/descchannel.js");
  const summary = { dch: true, dch_a_date: "2026-08-03", dch_a_price: 130, dch_upper: 110, dch_lower: 90, dch_zone_top: 92,
    dch_entry: "L.E2", dch_entry_date: "2026-11-20", dch_entry_marks: [["2026-10-05", "L.E1"], ["2026-11-20", "L.E2"]] };
  const drawn = descChartChannel(summary);
  assert.equal(drawn.channel_since, "2026-08-03");
  assert.equal(drawn.channel_start_lower, 110);                      // A (130) less the width (20)
  assert.deepEqual([drawn.channel_lower, drawn.channel_upper], [90, 110]);
  assert.ok(Math.abs(drawn.channel_zone_share - 0.1) < 1e-9);
  assert.equal(descChartChannel({ ...summary, dch: false }), null);
  assert.equal(descChartChannel({ ...summary, dch_a_price: null }), null);
  assert.deepEqual([...descChannelEntries(summary)], [["2026-10-05", "L.E1"], ["2026-11-20", "L.E2"]]);
  assert.deepEqual([...descChannelEntries({ ...summary, dch_entry_marks: undefined })], [["2026-11-20", "L.E2"]]);   // an older scan
  assert.equal(descChannelEntries({ dch_entry: null, dch_entry_date: null }).size, 0);
});

test("the section is named High Liquidity and its entry tab Entry now", () => {
  assert.ok(views.every((item) => item.chip === "High Liquidity (1D)"));
  assert.equal(view("dchentry").tabLabel, "Entry now");
  assert.equal(view("dch").columns.find((item) => item.key === "dch_entry").label, "Last L.E");
});

test("a small cap is listed in the section only with a P/B of 4 or more", () => {
  for (const id of ["dch", "dchentry", "dchall"]) {
    const base = row({ dch_status: "In entry zone", cap_category: "Small" });
    assert.equal(view(id).filter({ ...base, pb_ratio: 4 }), true);
    assert.equal(view(id).filter({ ...base, pb_ratio: 3.9 }), false);
    assert.equal(view(id).filter({ ...base, pb_ratio: null }), false);
    assert.equal(view(id).filter({ ...base, cap_category: "Mid", pb_ratio: 2.5 }), true);
  }
});

test("Entry now lists a stock in the entry zone whatever it trades in a day", () => {
  const entryNow = descChannelViews({ TICKER: {}, CLOSE: {}, RSI: {}, CAP: {}, PB: {} }).find((item) => item.id === "dchentry");
  const inZone = { ticker: "A.NS", dch: true, dch_status: "In entry zone", dch_entry: "L.E1", dch_entry_date: "2026-12-18", dch_entry_age: 1 };
  assert.equal(entryNow.filter({ ...inZone, liq_high: false, liq_value_cr: 18.15 }), true);
  assert.equal(entryNow.filter({ ...inZone, liq_high: true }), true);
  assert.equal(entryNow.filter({ ...inZone, liq_high: false, dch_status: "In channel", dch_entry_age: 9 }), false);   // old L.E, out of the zone
  assert.equal(entryNow.filter({ ...inZone, cap_category: "Small", pb_ratio: 2 }), false);                            // the small cap rule stays
});

test("With PV / SPV zone lists a stock whose candle is within 3.5% of both the entry zone and a PV or SPV zone", async () => {
  const { zoneAtEntry, ZONE_NEAR_PCT } = await import("../../web/descchannel.js");
  const stock = (over) => row({ close: 100, dch_status: "In channel", dch_lower: 97, dch_zone_top: 99.2, dch_zone_distance_pct: 0.8,
    pv_near_low: 97.5, pv_near_high: 99.5, pv_near_distance_pct: 0.5, ...over });
  assert.equal(ZONE_NEAR_PCT, 3.5);
  assert.deepEqual(zoneAtEntry(stock({})), { kind: "PV", low: 97.5, high: 99.5, distance: 0.5, gap: 0 });
  assert.equal(zoneAtEntry(stock({ dch_zone_distance_pct: 3.5 })).kind, "PV");                    // exactly 3.5%: in
  assert.equal(zoneAtEntry(stock({ dch_zone_distance_pct: 3.51 })), null);                       // too far above the entry zone
  assert.equal(zoneAtEntry(stock({ pv_near_distance_pct: 3.51 })), null);                        // too far above the PV zone
  assert.equal(zoneAtEntry(stock({ pv_near_low: null, pv_near_high: null, pv_near_distance_pct: null })), null);   // no PV / SPV zone
  assert.equal(zoneAtEntry(stock({ dch_status: "In entry zone", dch_zone_distance_pct: 4.4 })).kind, "PV");   // the Low reached the entry zone
  const both = stock({ spv_near_low: 98, spv_near_high: 99.8, spv_near_distance_pct: 0.2 });
  assert.equal(zoneAtEntry(both).kind, "SPV");                                                   // the nearer zone
  const tab = view("dchzone");
  assert.equal(tab.tabLabel, "With PV / SPV zone");
  assert.equal(tab.filter(both), true);
  assert.equal(tab.filter({ ...both, dch_status: "Breakdown" }), false);
  assert.equal(tab.filter({ ...both, cap_category: "Small", pb_ratio: 2 }), false);              // the small-cap rule of the section
  const listed = tab.rowsOf([both, stock({ ticker: "FAR.NS", dch_zone_distance_pct: 6 }), { ...both, ticker: "DOWN.NS", dch_status: "Breakdown" }]);
  assert.deepEqual(listed.map((item) => [item.ticker, item.dchz_kind, item.dchz_distance_pct, item.dchz_low, item.dchz_high]), [["A.NS", "SPV", 0.2, 98, 99.8]]);
  assert.ok(["dchz_kind", "dchz_gap_pct", "dchz_distance_pct"].every((key) => tab.columns.some((item) => item.key === key)));
  assert.deepEqual(tab.sort, { key: "dch_zone_distance_pct", dir: "asc" });
});

test("the tabs in sight are Entry now and With PV / SPV zone; the other two lists have no tab", () => {
  assert.deepEqual(views.filter((item) => !item.tabOf).map((item) => item.id), ["dchentry"]);          // the list the chip opens
  assert.deepEqual(views.filter((item) => !item.hidden).map((item) => item.tabLabel), ["Entry now", "With PV / SPV zone"]);
  assert.deepEqual(views.filter((item) => item.hidden).map((item) => item.id), ["dch", "dchall"]);
  for (const item of views) assert.equal(item.channelWinRate, true);                                    // the Win rate tab
});

test("the win rate table has only the two tabs: Entry now and With PV / SPV zone", async () => {
  const { channelSummaryRows, metZone, ALL_ENTRIES, WITH_ZONE, BEFORE_PB } = await import("../../web/descchannelstats.js");
  const trade = (ticker, outcome, ret, over) => ({ ticker, outcome, return_pct: ret, entry_no: 1, liq_value_cr: 60, pv_distance_pct: null, pv_kind: null, ...over });
  const all = [trade("A.NS", "win", 3, { pv_distance_pct: 0, pv_kind: "SPV" }), trade("B.NS", "loss", -4, { pv_distance_pct: 3.5, pv_kind: "PV", entry_no: 2 }),
    trade("C.NS", "win", 3, { pv_distance_pct: 3.6, pv_kind: "PV", liq_value_cr: 5 }), trade("D.NS", "open", null, {}),
    trade("HID.NS", "loss", -4, { pv_distance_pct: 1, pv_kind: "SPV" })];
  assert.deepEqual(all.map(metZone), [true, true, false, false, true]);
  const rows = channelSummaryRows(all.filter((item) => item.ticker !== "HID.NS"), all);
  assert.deepEqual(rows.map((item) => item.group), [ALL_ENTRIES, WITH_ZONE, "With PV / SPV zone: SPV zone", "With PV / SPV zone: PV zone",
    `${BEFORE_PB}: Entry now`, `${BEFORE_PB}: With PV / SPV zone`]);                                    // no liquidity rows
  const [entry, zone, spv, pv, entryAll, zoneAll] = rows;
  assert.deepEqual([entry.trades, entry.wins, entry.open, entry.win_rate], [3, 2, 1, 66.7]);
  assert.deepEqual([zone.trades, zone.win_rate, zone.avg_return, zone.break_even], [2, 50, -0.5, 57.1]);   // 4 / (3 + 4)
  assert.deepEqual([spv.trades, spv.win_rate, pv.trades, pv.win_rate], [1, 100, 1, 0]);
  assert.deepEqual([entryAll.trades, zoneAll.trades], [4, 3]);
});
