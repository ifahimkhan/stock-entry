// News of one stock (stock_entry/stock_news.py): the latest stories under its Overview, all of them in its News tab.

import { el, formatDateTime } from "./format.js";
import { ALL, NEWS_NOTE, storyNode, TONES } from "./newsstory.js";

const OVERVIEW_STORIES = 3;
const START_AFTER_MS = 500;   // a stock left again sooner asks for no news, so it does not hold up the next one

export const byTone = (items, tone = ALL) => items.filter((item) => tone === ALL || item.tone === tone);

/** Loads the news and fills both places. `load`: () => Promise of {items, fetched_at, failed, feeds}; `onAll`: opens the News tab. */
export function createStockNews(load, onAll) {
  const overview = el("section", { class: "stock-news" });
  const tab = el("div", { class: "stock-news" });
  const opened = { overview: new Set(), tab: new Set() };
  let news = null;
  let error = null;
  let tone = ALL;

  const heading = () => el("h3", { class: "section-title", text: "Latest news" });
  const problem = () => el("p", {}, [
    el("span", { class: "dim", text: `News not available: ${error} ` }),
    el("button", { type: "button", class: "link-button", text: "Try again", onclick: start }),
  ]);
  const status = () => {
    const missed = news.failed ? ` ${news.failed} of ${news.feeds} sources did not answer.` : "";
    return `${news.items.length} ${news.items.length === 1 ? "story" : "stories"}, fetched ${formatDateTime(news.fetched_at)}.${missed}`;
  };
  const none = () => (news.failed ? el("p", {}, [
    el("span", { class: "dim", text: `No news found, but ${news.failed} of ${news.feeds} sources did not answer. ` }),
    el("button", { type: "button", class: "link-button", text: "Try again", onclick: start }),
  ]) : el("p", { class: "dim", text: "No news of this stock found in the last 30 days." }));

  function draw() {
    if (!news) {
      const waiting = () => (error ? problem() : el("p", { class: "dim", text: "Loading the news…" }));
      overview.replaceChildren(heading(), waiting());
      tab.replaceChildren(waiting());
      return;
    }
    const { items } = news;
    overview.replaceChildren(heading(), ...(items.length ? items.slice(0, OVERVIEW_STORIES).map((item) => storyNode(item, opened.overview)) : [none()]),
      ...(items.length > OVERVIEW_STORIES ? [el("button", { type: "button", class: "link-button news-more", text: `All news (${items.length})`, onclick: onAll })] : []));
    const shown = byTone(items, tone);
    tab.replaceChildren(
      el("div", { class: "news-controls" }, [
        el("div", { class: "segmented", role: "group", "aria-label": "Tone" }, [ALL, ...TONES].map((name) => el("button", {
          type: "button", "aria-pressed": String(tone === name), text: `${name} (${byTone(items, name).length})`,
          onclick: () => { tone = name; draw(); },
        }))),
      ]),
      el("p", { class: "dim news-status", text: status() }),
      ...(items.length ? shown.map((item) => storyNode(item, opened.tab)) : [none()]),
      ...(items.length && !shown.length ? [el("p", { class: "empty", text: `No ${tone.toLowerCase()} stories.` })] : []),
      el("p", { class: "dim", text: NEWS_NOTE }),
    );
  }

  function start() {
    error = null;
    news = null;
    draw();
    load().then((data) => { news = data; }).catch((failure) => { error = failure.message; }).finally(draw);
  }

  draw();
  setTimeout(() => { if (overview.isConnected) start(); }, START_AFTER_MS);
  return { overview, tab };
}
