import assert from "node:assert/strict";
import { test } from "node:test";
import { safeLink } from "../../web/newsstory.js";
import { byTone } from "../../web/stocknews.js";
import { newsFlags, newsView } from "../../web/zonenews.js";

const item = (over) => ({ ticker: "A.NS", title: "t", tone: "Neutral", topic: "Results", published_at: "2026-12-28T10:00", points: [], ...over });
const all = [item({}), item({ tone: "Positive", published_at: "2026-12-27T10:00" }), item({ topic: "Other" }),
  item({ ticker: "B.NS", tone: "Positive", published_at: "2026-12-29T10:00" }), item({ ticker: "HIDDEN.NS" })];
const rows = [{ ticker: "A.NS", name: "A Co" }, { ticker: "B.NS" }];

test("newsView groups the listed stocks' stories, newest stock first", () => {
  const view = newsView(all, rows);
  assert.deepEqual(view.groups.map((group) => [group.ticker, group.name, group.items.length]), [["B.NS", "", 1], ["A.NS", "A Co", 3]]);
  assert.equal(view.items.length, 4);
});

test("newsView filters by tone and topic; each count follows the other filter", () => {
  const view = newsView(all, rows, "Positive", "Results");
  assert.equal(view.items.length, 2);
  assert.deepEqual([...view.tones].sort(), [["Neutral", 1], ["Positive", 2]]);
  assert.deepEqual([...view.topics], [["Results", 2]]);
  assert.equal(newsView(all, rows, "Negative").groups.length, 0);
});

test("newsFlags: green, red or yellow by which tone has more stories", () => {
  const told = (ticker, ...tones) => tones.map((tone) => item({ ticker, tone }));
  const flags = newsFlags([...told("UP", "Positive", "Positive", "Negative"), ...told("DOWN", "Negative", "Neutral"),
    ...told("LEVEL", "Positive", "Negative"), ...told("QUIET", "Neutral")]);
  assert.deepEqual([...flags].map(([ticker, { flag }]) => [ticker, flag]), [["UP", "Positive"], ["DOWN", "Negative"], ["LEVEL", "Neutral"], ["QUIET", "Neutral"]]);
  assert.equal(flags.get("UP").counts, "2 positive, 1 negative, 0 neutral");
  assert.equal(newsFlags([]).size, 0);
});

test("safeLink keeps web addresses only", () => {
  assert.equal(safeLink("https://a.example/x"), "https://a.example/x");
  for (const bad of ["javascript:alert(1)", "", null, undefined]) assert.equal(safeLink(bad), null);
});

test("byTone filters one stock's stories, every story by default", () => {
  assert.equal(byTone(all).length, 5);
  assert.deepEqual(byTone(all, "Positive").map((story) => story.ticker), ["A.NS", "B.NS"]);
});
