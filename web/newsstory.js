// One news story as the page shows it: a title that opens to its points and the link to the full story.
// Used by the News tab of the Near PV / SPV Zone lists (zonenews.js) and of a stock (stocknews.js).

import { el, formatDateTime } from "./format.js";

export const TONES = ["Positive", "Negative", "Neutral"];
export const ALL = "All";
export const NEWS_NOTE = "Sources: NSE company filings and Bing News, up to 30 days. The points are the short description the source publishes; open the link for the full story. "
  + "Positive / Negative / Neutral and the topic are sorted by the words used, so some will be wrong. Not investment advice.";

const storyKey = (item) => `${item.ticker}|${item.published_at}|${item.title}`;

/** Only web addresses become links. */
export const safeLink = (link) => (typeof link === "string" && /^https?:\/\//i.test(link) ? link : null);

/** `opened`: a Set of the stories left open, kept by the caller so they stay open when drawn again. */
export function storyNode(item, opened) {
  const key = storyKey(item);
  const link = safeLink(item.link);
  const node = el("details", { class: "news-story" }, [
    el("summary", {}, [
      el("span", { class: `news-tone news-${item.tone.toLowerCase()}`, text: item.tone }),
      el("span", { class: "news-title", text: item.title }),
      el("span", { class: "news-meta dim", text: `${item.source} · ${formatDateTime(item.published_at)} · ${item.topic}` }),
    ]),
    item.points.length ? el("ul", { class: "news-points" }, item.points.map((point) => el("li", { text: point })))
      : el("p", { class: "dim", text: "The source gives no description." }),
    link ? el("a", { class: "news-link", href: link, target: "_blank", rel: "noopener noreferrer", text: item.kind === "NSE filing" ? "Open the filing" : "Read the full story" }) : null,
  ]);
  node.open = opened.has(key);
  node.addEventListener("toggle", () => { if (node.open) opened.add(key); else opened.delete(key); });
  return node;
}
