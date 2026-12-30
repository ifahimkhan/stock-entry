// News tab of the Near PV / SPV Zone lists (stock_entry/zone_news.py): the stories of the listed stocks, one
// block per stock, split by tone and by topic. A title opens to its points and the link to the full story.

import { DASH, el, formatDateTime } from "./format.js";
import { ALL, NEWS_NOTE, storyNode, TONES } from "./newsstory.js";

const FIRST_STORIES = 5;   // per stock, until "Show all" is pressed
const count = (items, key) => items.reduce((acc, item) => acc.set(item[key], (acc.get(item[key]) || 0) + 1), new Map());

/** The tab's stories: {items, tones, topics, groups}. tones counts the picked topic, topics the picked tone;
 *  groups holds one entry per stock, the stock with the newest story first. */
export function newsView(all, rows, tone = ALL, topic = ALL) {
  const names = new Map(rows.map((row) => [row.ticker, row.name || ""]));
  const listed = all.filter((item) => names.has(item.ticker));
  const inTone = (item) => tone === ALL || item.tone === tone;
  const inTopic = (item) => topic === ALL || item.topic === topic;
  const items = listed.filter((item) => inTone(item) && inTopic(item))
    .sort((a, b) => b.published_at.localeCompare(a.published_at));
  const tickers = [...new Set(items.map((item) => item.ticker))];
  return {
    items, tones: count(listed.filter(inTopic), "tone"), topics: count(listed.filter(inTone), "topic"),
    groups: tickers.map((ticker) => ({ ticker, name: names.get(ticker), items: items.filter((item) => item.ticker === ticker) })),
  };
}

/** News Flag per stock: {ticker: {flag, counts}}. Positive when more of its stories are positive than negative,
 *  Negative when fewer are, Neutral when they are level or every story is neutral. */
export function newsFlags(items) {
  const byStock = items.reduce((acc, item) => acc.set(item.ticker, [...(acc.get(item.ticker) || []), item]), new Map());
  return new Map([...byStock].map(([ticker, stories]) => {
    const tones = count(stories, "tone");
    const [good, bad, level] = TONES.map((name) => tones.get(name) || 0);
    return [ticker, { flag: good > bad ? "Positive" : bad > good ? "Negative" : "Neutral", counts: `${good} positive, ${bad} negative, ${level} neutral` }];
  }));
}

export function createZoneNews({ getNews, refreshNews, onOpen, onChange }) {
  let news = null;
  let flags = null;             // newsFlags of `news`
  let error = null;
  let busy = false;
  let scanId = null;
  let tone = ALL;
  let topic = ALL;
  let drawn = null;             // what is on the page: {key, node}
  const opened = new Set();     // stories left open: they stay open when the page is drawn again
  const expanded = new Set();   // stocks whose every story is shown

  const load = (ask) => {
    busy = true;
    ask().then((data) => { news = data; flags = newsFlags(data.items); error = null; })
      .catch((failure) => { error = failure.message; })
      .finally(() => { busy = false; onChange(); });
  };
  const pick = (change) => () => { change(); onChange(); };

  function stock({ ticker, name, items }) {
    const shown = expanded.has(ticker) ? items : items.slice(0, FIRST_STORIES);
    return el("section", { class: "news-stock" }, [
      el("h3", {}, [
        el("button", { type: "button", class: "link-button", text: ticker.replace(/\.NS$/, ""), title: "Open the stock", onclick: () => onOpen(ticker) }),
        el("span", { class: "dim", text: ` ${name} · ${items.length} ${items.length === 1 ? "story" : "stories"}` }),
      ]),
      ...shown.map((item) => storyNode(item, opened)),
      items.length > shown.length ? el("button", { type: "button", class: "link-button news-more", text: `Show all ${items.length}`,
        onclick: pick(() => expanded.add(ticker)) }) : null,
    ]);
  }

  function controls(view) {
    const total = (counts) => [...counts.values()].reduce((sum, value) => sum + value, 0);
    const topics = [...new Set([...view.topics.keys(), ...(topic === ALL ? [] : [topic])])].sort();
    const select = el("select", { "aria-label": "Topic" }, [
      el("option", { value: ALL, text: `All topics (${total(view.topics)})` }),
      ...topics.map((name) => el("option", { value: name, text: `${name} (${view.topics.get(name) || 0})` })),
    ]);
    select.value = topic;
    select.addEventListener("change", pick(() => { topic = select.value; }));
    return el("div", { class: "news-controls" }, [
      el("div", { class: "segmented", role: "group", "aria-label": "Tone" }, [ALL, ...TONES].map((name) => el("button", {
        type: "button", "aria-pressed": String(tone === name), text: `${name} (${name === ALL ? total(view.tones) : view.tones.get(name) || 0})`,
        onclick: pick(() => { tone = name; }),
      }))),
      select,
      el("button", { type: "button", text: busy ? "Fetching…" : "Fetch latest news", disabled: busy, onclick: () => { load(refreshNews); onChange(); } }),
    ]);
  }

  /** Loads the news on first use and again after a new scan. */
  function ensure(scan) {
    if (!busy && ((!news && !error) || scanId !== scan)) {
      scanId = scan;
      load(getNews);
    }
  }

  /** Draws the news of `rows` (the listed stocks); loaded on first view and again after a new scan. */
  function render(node, rows, scan) {
    ensure(scan);
    if (!news) {
      node.textContent = error ? `News not available: ${error}` : "Loading the news…";
      return;
    }
    const view = newsView(news.items, rows, tone, topic);
    // Drawn again only when something changed: the page redraws often during a scan, which would close the topic menu.
    const key = JSON.stringify([tone, topic, busy, error, news.fetched_at, rows.map((row) => row.ticker), [...expanded]]);
    if (drawn && drawn.key === key && drawn.node.parentNode === node) return;
    const withNews = new Set(news.items.map((item) => item.ticker));
    const without = rows.filter((row) => !withNews.has(row.ticker)).map((row) => row.ticker.replace(/\.NS$/, ""));
    const bar = controls(view);
    drawn = { key, node: bar };
    node.replaceChildren(...[
      bar,
      error ? el("p", { class: "list-warning", role: "alert", text: error }) : null,
      el("p", { class: "dim news-status", text: `Fetched ${news.fetched_at ? formatDateTime(news.fetched_at) : DASH}. ${view.items.length} stories of ${view.groups.length} stocks.`
        + (news.failed ? ` ${news.failed} of ${news.feeds} feeds did not answer.` : "") }),
      ...view.groups.map(stock),
      view.groups.length ? null : el("p", { class: "empty", text: "No news for these filters." }),
      without.length ? el("p", { class: "dim", text: `No news found: ${without.join(", ")}.` }) : null,
      el("p", { class: "dim", text: NEWS_NOTE }),
    ].filter(Boolean));
  }

  /** A failed load is tried again when the tab is opened. */
  const retry = () => { if (!news) error = null; };

  return { render, retry, ensure, flags: () => flags };
}
