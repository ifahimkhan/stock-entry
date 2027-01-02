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

test("Daily in Weekly has trades of its own", () => {
  const results = { trades: [{ kind: "Any", ticker: "A.NS", in_weekly: true }, { kind: "DW Any", ticker: "B.NS" }, { kind: "DW PV", ticker: "C.NS" }, { kind: "PV", ticker: "D.NS" }] };
  const tickers = (kind, inWeekly) => tradesOf(results, kind, () => "Mid", inWeekly).map((trade) => trade.ticker);
  assert.deepEqual([tickers("Any", true), tickers("PV", true), tickers("SPV", true), tickers("Any", false)], [["B.NS"], ["C.NS"], [], ["A.NS"]]);
});

test("the three tabs side by side: listed trades and every trade, per zone kind", async () => {
  const { comparisonRows } = await import("../../web/mrizonestats.js");
  const trade = (kind, ticker, outcome, ret, day) => ({ kind, ticker, outcome, return_pct: ret, signal_at: day });
  const daily = { trades: [trade("Any", "A.NS", "win", 3, "2026-01-05"), trade("DW Any", "A.NS", "win", 3, "2026-01-05"), trade("Any", "B.NS", "loss", -5, "2026-02-02"),
    trade("Any", "HID.NS", "win", 3, "2025-12-01"), trade("DW Any", "HID.NS", "win", 3, "2025-12-01"), trade("SPV", "A.NS", "win", 3, "2026-01-05")] };
  const weekly = { trades: [trade("Any", "A.NS", "loss", -7, "2026-03-06"), trade("PV", "A.NS", "loss", -7, "2026-03-06")] };
  const rows = comparisonRows(daily, weekly, (ticker) => ticker !== "HID.NS");
  assert.deepEqual(rows.map((row) => `${row.group}/${row.zone}`), ["Daily/All zones", "Daily/SPV zone", "Daily/PV zone", "Weekly/All zones",
    "Weekly/SPV zone", "Weekly/PV zone", "Daily in Weekly/All zones", "Daily in Weekly/SPV zone", "Daily in Weekly/PV zone"]);
  const [day, , , week, , , nested] = rows;
  assert.deepEqual([day.trades, day.win_rate, day.avg_return, day.all_trades, day.all_win_rate, day.from, day.to], [2, 50, -1, 3, 66.7, "2025-12-01", "2026-02-02"]);
  assert.deepEqual([week.trades, week.win_rate, week.all_trades], [1, 0, 1]);
  assert.deepEqual([nested.trades, nested.win_rate, nested.all_trades, nested.all_win_rate], [1, 100, 2, 100]);
  assert.equal(rows[2].trades, 0);                                          // no daily PV trades: an empty row, not an error
  assert.deepEqual(comparisonRows(daily, null, () => true).map((row) => row.group).filter((name) => name === "Weekly"), []);   // not loaded yet
});

test("each flag has the win rate of the trades with it and of the ones left without it", async () => {
  const { flagCountRows, flagRows } = await import("../../web/mrizonestats.js");
  const one = (outcome, flag_market, flag_count) => ({ outcome, return_pct: outcome === "win" ? 3 : -5, flag_market, flag_count });
  const trades = [one("loss", true, 2), one("win", true, 1), one("win", false, 0), one("win", null, null)];
  const market = flagRows(trades)[0];
  assert.deepEqual([market.flag, market.trades, market.win_rate, market.avg_return], ["Market not down", 2, 50, -1]);
  assert.deepEqual([market.kept_trades, market.kept_win_rate, market.kept_avg_return], [1, 100, 3]);   // not known: in neither
  const counts = flagCountRows(trades);
  assert.deepEqual(counts.map((item) => item.trades), [1, 1, 1, 0, 0, 2]);
  assert.deepEqual(flagCountRows([one("win", null, null)]), []);                                       // a file without flags
});

test("the weekly trades have three flags: no Fresh zone", async () => {
  const { flagCountRows, flagRows, WEEKLY_FLAGS } = await import("../../web/mrizonestats.js");
  const trades = [{ outcome: "win", return_pct: 3, flag_market: false, flag_slow: true, flag_no_dip: false, flag_fresh: null, flag_count: 1 }];
  assert.deepEqual(flagRows(trades, WEEKLY_FLAGS).map((item) => item.flag), ["Market not down", "Slow stock", "No pullback"]);
  assert.deepEqual(flagCountRows(trades, WEEKLY_FLAGS).map((item) => item.trades), [0, 1, 0, 0, 1]);
});

test("trades are split by the entries bought, and signals never bought are counted apart", () => {
  const bought = (entry_1, entry_2, outcome, return_pct) => trade({ entry_1, entry_2, outcome, return_pct });
  const rows = summaryRows([bought(104, null, "win", 1.5), bought(104, 102, "loss", -4.85), bought(null, null, "unfilled", null), bought(null, null, "waiting", null)], []);
  const all = row(rows, ALL_LISTED);
  assert.deepEqual([all.trades, all.win_rate, all.avg_return, all.unfilled, all.waiting, all.open], [2, 50, -1.67, 1, 1, 0]);
  assert.deepEqual([row(rows, "Only entry 1 bought").wins, row(rows, "Entry 1 and 2 bought").losses], [1, 1]);
});
