// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { emaRibbonViews, entryStatus, ribbonListed, ribbonUnlistedReason } from "../../web/emaribbon.js";
import { BEFORE_GROUP, LISTED_GROUP, comparisonRows, headline, ribbonSummary, stockRows, summaryRows, tradeSummary } from "../../web/emaribbonstats.js";
import { activeTickers, checkNames, createMyStocks, parseNames, statusText } from "../../web/mystocks.js";
import { SECTIONS } from "../../web/sections.js";
import { LIST_VIEWS } from "../../web/views.js";

const column = (key) => ({ key, label: key, type: "text" });
const views = emaRibbonViews({ TICKER: column("ticker"), CLOSE: column("close"), CAP: column("cap"), PB: column("pb_ratio") });
const [entry] = views;
const DAY = "2026-12-24";
const row = (over) => ({ ticker: "A.NS", date: DAY, er_buy: true, er_full: true, er_near: true, er4_signal_date: "2026-12-20",
  er_market_up: true, er_bought: null, er_pb_ok: true, ...over });

test("one list, Entry (its tab group adds Win rate), in a sidebar section", () => {
  assert.equal(views.length, 1);
  assert.deepEqual([entry.id, entry.tabLabel, entry.tabOf, entry.ribbonWinRate, entry.needsKey], ["emaribbon", "Entry", undefined, true, "er_buy"]);
  assert.deepEqual(entry.sort, { key: "er4_signal_date", dir: "desc" });   // newest first
  assert.ok(SECTIONS.some((section) => section.chips.includes(entry.chip)));
  assert.deepEqual(LIST_VIEWS.filter((view) => view.tabGroup === "emaribbon").map((view) => view.id), ["emaribbon"]);
  assert.ok(entry.hint.endsWith("A list to research, not a buy signal. Not investment advice."));
});

test("the columns of the Entry list, in order", () => {
  assert.deepEqual(entry.columns.map((item) => item.key), ["ticker", "er4_signal_date", "er4_sessions", "close", "er_ema10",
    "er_gap10_pct", "er_ema20", "er_ema50", "er_ema200", "pb_ratio", "liq_value_cr", "cap"]);
});

test("only a stock with the buy signal is listed, with the P/B mark, on the scan's day", () => {
  assert.equal(entry.filter(row({}), DAY), true);
  assert.equal(entry.filter(row({ er_buy: false }), DAY), false);        // four lines in order, but waiting or bought
  assert.equal(entry.filter(row({ er_buy: undefined }), DAY), false);    // a scan from before the buy signal
  assert.equal(entry.filter(row({ er_pb_ok: false }), DAY), false);      // P/B of 2 or below, negative or missing
  assert.equal(entry.filter(row({ date: "2026-11-27" }), DAY), false);   // stale: its bars stop earlier
  assert.equal(ribbonListed(row({}), DAY), true);
});

test("the line above the list says why it is empty: the market, and who waits for what", () => {
  const rows = [row({ er_buy: false, er_market_up: false }), row({ er_buy: false, er_market_up: false, er_near: false }),
    row({ er_buy: false, er_market_up: false, er_bought: "2026-12-10" }), row({ er_buy: false, er_market_up: false, er_full: false }),
    row({ er_buy: false, er_market_up: false, er_pb_ok: false })];
  const text = entryStatus(rows, DAY);
  assert.match(text, /Market: down .*buys nothing/);
  assert.match(text, /3 stocks have all four lines in order: 1 already bought, 1 with the close in the buy zone, 1 waiting/);
  assert.match(entryStatus([row({})], DAY), /Market: up/);
  assert.equal(entryStatus([{ ticker: "A.NS", date: DAY }], DAY), "");   // a scan from before the buy signal
});

const trade = (over) => ({ ticker: "A.NS", outcome: "win", return_pct: 9.36, pb_ok: true, fwd20_pct: 4, market20_pct: 1, market20_all_pct: 0.5, ...over });
const OPEN = { outcome: "open", return_pct: null };

test("the summary counts closed trades; open ones stay out of the win rate", () => {
  const trades = [trade({}), trade({ outcome: "loss", return_pct: -5, fwd20_pct: -2 }), trade({ outcome: "loss", return_pct: -1 }),
    trade({ ...OPEN, fwd20_pct: 10 }), trade({ ...OPEN, fwd20_pct: null, market20_pct: null })];
  const stats = tradeSummary("All", trades);
  assert.deepEqual([stats.trades, stats.wins, stats.losses, stats.open, stats.win_rate], [3, 1, 2, 2, 33.3]);
  assert.deepEqual([stats.avg_return, stats.median_return, stats.avg_win, stats.avg_loss], [1.12, -1, 9.36, -3]);
  assert.deepEqual([stats.fwd20_trades, stats.fwd20, stats.market20], [4, 4, 1]);
  assert.deepEqual([stats.fwd20_closed_trades, stats.fwd20_closed, stats.market20_closed], [3, 2, 1]);
  const none = tradeSummary("None", []);
  assert.deepEqual([none.trades, none.win_rate, none.avg_return, none.median_return, none.fwd20], [0, null, null, null, null]);
});

test("the two summary rows: P/B above 2, and every trade before that filter with its own market average", () => {
  const trades = [trade({}), trade({ ticker: "B.NS", pb_ok: false, outcome: "loss", return_pct: -4, fwd20_pct: 0 })];
  const [listed, before] = summaryRows(trades);
  assert.deepEqual([listed.group, listed.trades, listed.win_rate, listed.market20], [LISTED_GROUP, 1, 100, 1]);
  assert.deepEqual([before.group, before.trades, before.win_rate, before.fwd20, before.market20], [BEFORE_GROUP, 2, 50, 2, 0.5]);
  assert.equal(summaryRows(trades, "My stocks · ")[0].group, `My stocks · ${LISTED_GROUP}`);
  const compared = comparisonRows([listed, before]);
  assert.equal(compared.length, 4);
  assert.deepEqual([compared[0].signal, compared[0].market, compared[0].difference], [4, 1, 3]);
  assert.equal(comparisonRows([tradeSummary("None", [])])[0].difference, null);
});

test("fewer than 10 closed trades shows the count and a label, never a percentage", () => {
  const few = [0, 1, 2, 3].map((at) => trade({ outcome: at < 3 ? "win" : "loss", return_pct: at < 3 ? 2 : -2 }));
  const many = Array.from({ length: 10 }, (_, at) => trade({ ticker: "B.NS", outcome: at < 4 ? "win" : "loss", return_pct: at < 4 ? 3 : -1 }));
  const rows = stockRows([...many, ...few, trade({ ticker: "C.NS", ...OPEN })], 10);
  assert.deepEqual(rows.map((item) => item.ticker), ["A.NS", "B.NS", "C.NS"]);     // by name
  assert.deepEqual([rows[0].result, rows[0].win_rate, rows[0].few], ["3 of 4 won · too few trades", null, true]);
  assert.deepEqual([rows[1].result, rows[1].win_rate, rows[1].few, rows[1].avg_return], ["40.0%", 40, false, 0.6]);
  assert.deepEqual([rows[2].result, rows[2].trades, rows[2].open], ["No closed trade · too few trades", 0, 1]);
});

test("my stocks: names with or without .NS, any case, any separator", () => {
  const parsed = parseNames(" cupid, TCS.NS\nm&m;cupid.ns  bad!name ");
  assert.deepEqual(parsed.tickers, ["CUPID.NS", "TCS.NS", "M&M.NS"]);
  assert.deepEqual(parsed.invalid, ["BAD!NAME"]);
  assert.deepEqual(parseNames(""), { tickers: [], invalid: [] });
});

test("my stocks: a name that is not in the data is reported", () => {
  const rows = [{ ticker: "CUPID.NS", er_pb_ok: true }, { ticker: "LOW.NS", er_pb_ok: false }];
  const parsed = parseNames("CUPID, LOW, NOPE, bad!name");
  const check = checkNames(parsed, rows.map((item) => ({ ...item, date: DAY })), (item) => ribbonUnlistedReason(item, DAY));
  assert.deepEqual(check, { missing: ["BAD!NAME", "NOPE.NS"], unlisted: [{ ticker: "LOW.NS", reason: "P/B of 2 or below, or no P/B" }] });
  assert.match(ribbonUnlistedReason({ ticker: "OLD.NS", date: DAY }, DAY), /older than this list/);        // a scan without the fields
  assert.match(ribbonUnlistedReason({ ticker: "S.NS", date: "2026-11-27", er_pb_ok: true }, DAY), /prices stop/);
  assert.equal(ribbonUnlistedReason({ ticker: "OK.NS", date: DAY, er_pb_ok: true }, DAY), null);
  const text = statusText(parsed, check, true, true);
  assert.match(text, /Not in the data: BAD!NAME, NOPE\.NS\./);
  assert.match(text, /not listed here: LOW\.NS \(P\/B of 2 or below, or no P\/B\)/);
  assert.match(text, /Kept in this browser only\./);
  assert.match(statusText(parseNames(""), { missing: [], unlisted: [] }, true, false), /Type at least one name.*this visit only/);
});

const memory = () => {
  const data = new Map();
  return { getItem: (key) => (data.has(key) ? data.get(key) : null), setItem: (key, value) => data.set(key, value), data };
};

test("my stocks are kept in the browser's storage and read back", () => {
  const storage = memory();
  const first = createMyStocks(storage);
  assert.deepEqual(first.get(), { text: "", only: false });
  assert.equal(activeTickers(first), null);
  first.set({ text: "cupid" });
  assert.equal(activeTickers(first), null);                    // typed, but "My stocks only" is not ticked
  first.set({ only: true });
  assert.deepEqual([...activeTickers(first)], ["CUPID.NS"]);
  assert.equal(first.saved(), true);
  assert.deepEqual(createMyStocks(storage).get(), { text: "cupid", only: true });
  first.set({ text: "" });
  assert.equal(activeTickers(first), null);                    // ticked, but no name: nothing is hidden
});

test("my stocks still work for the visit when storage is blocked or damaged", () => {
  const blocked = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("denied"); } };
  for (const storage of [blocked, null]) {
    const store = createMyStocks(storage);
    store.set({ text: "TCS", only: true });
    assert.deepEqual([...activeTickers(store)], ["TCS.NS"]);
    assert.equal(store.saved(), false);
  }
  const damaged = memory();
  damaged.setItem("stock-entry:my-stocks", "{not json");
  const recovered = createMyStocks(damaged);
  assert.deepEqual([recovered.get(), recovered.saved()], [{ text: "", only: false }, true]);   // damaged, not blocked
});

test("a summary of fewer than 10 closed trades (one stock of My stocks) shows the count, never a percentage", () => {
  const nine = Array.from({ length: 9 }, (_, at) => trade({ outcome: at < 6 ? "win" : "loss", return_pct: at < 6 ? 2 : -2 }));
  const [few] = summaryRows(nine, "My stocks · ", 10);
  assert.deepEqual([few.few, few.win_rate, few.result], [true, null, "6 of 9 won · too few trades"]);
  const [enough] = summaryRows([...nine, trade({})], "", 10);
  assert.deepEqual([enough.few, enough.win_rate, enough.result], [false, 70, "70.0%"]);
});

test("the headline of a too-small set gives the count and no verdict", () => {
  const four = [0, 1, 2, 3].map((at) => trade({ outcome: at < 3 ? "win" : "loss", return_pct: at < 3 ? 2 : -2 }));
  const text = headline(summaryRows(four, "My stocks · ", 10)[0]);
  assert.match(text, /3 of 4 won · too few trades/);
  assert.doesNotMatch(text, /%|better/);
  const many = Array.from({ length: 12 }, (_, at) => trade({ outcome: at < 3 ? "win" : "loss", return_pct: at < 3 ? 2 : -2 }));
  assert.match(headline(summaryRows(many, "", 10)[0]), /3 of 12 closed trades won \(25\.0%\).*not better than the average stock|better than the average stock/);
  assert.match(headline(summaryRows([], "", 10)[0]), /no closed trades yet/);
});

test("the summary counts the four-line rule's trades only", () => {
  const trades = [trade({}), trade({ rule: "three" }), trade({ rule: "four", outcome: "loss", return_pct: -1 }), trade({ rule: "four", pb_ok: false })];
  const rows = ribbonSummary(trades, "", 0);
  assert.deepEqual(rows.map((item) => item.group), [LISTED_GROUP, BEFORE_GROUP]);
  assert.deepEqual(rows.map((item) => [item.trades, item.wins]), [[1, 0], [2, 1]]);
});

test("ideas: each entry idea counts its own trades, each exit idea sells the same buys by its own result", async () => {
  const { ideaRows } = await import("../../web/emaribbonstats.js");
  const yes = { weekly: true, slope: true, market: true, volume: true };
  const trades = [
    trade({ ...yes, stop50_return_pct: -2, trail20_return_pct: 4 }),
    trade({ ...yes, volume: false, outcome: "loss", return_pct: -6, stop50_return_pct: -3, trail20_return_pct: null }),
    trade({ weekly: false, slope: null, market: true, volume: true, ...OPEN, stop50_return_pct: null, trail20_return_pct: 1 }),
  ];
  const rows = ideaRows(trades, 0);
  assert.equal(rows.length, 7);                                           // the market idea is part of the buy rule now
  assert.deepEqual(rows.map((item) => [item.trades, item.wins, item.open]),
    [[2, 1, 1], [2, 1, 0], [2, 1, 0], [1, 1, 1], [1, 1, 0], [2, 0, 1], [2, 2, 1]]);
  assert.equal(rows[0].versus, 3);                                        // 4% against 1% for all stocks
  assert.match(ideaRows(trades, 10)[1].result, /too few trades/);
});
