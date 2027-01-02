/** Dashboard card: Nifty hourly chart with Volume Profile. chart.js draws the candles, volumeprofile.js the profile. */
import { renderChart } from "./chart.js";
import { el, formatBarTime, formatDate, formatPrice } from "./format.js";
import { pocReading } from "./volumeprofile.js";

const TITLE = "Nifty hourly chart with Volume Profile";
const RANGES = [{ value: "1M", text: "1 month" }, { value: "2M", text: "2 months" }, { value: "3M", text: "3 months" }, { value: "6M", text: "6 months" }];
const HEIGHT = 440;

const legendItem = (profile) => el("span", { class: "legend-item" }, [
  el("span", { class: `swatch vp-swatch${profile.part === "before" ? " is-before" : ""}`, "aria-hidden": "true" }),
  el("span", { text: `Volume ${formatDate(profile.from)} to ${formatDate(profile.to)}, POC ${formatPrice(profile.poc).replace(/\.00$/, "")}` }),
]);

/**
 * @param {(range: string, split: string) => Promise<object>} load asks the server for the bars and profiles
 * @returns {{ node: HTMLElement, show: () => void }} the card, and what to call when the dashboard shows: the data is
 *          asked for once, the first time
 */
export function createVolumeProfileCard(load) {
  let asked = false;
  let request = 0;     // of the latest load: an answer to an earlier one is dropped
  let data = null;     // what is drawn
  let drawnWidth = 0;

  const range = el("select", { onchange: () => { split.value = ""; fetchData(); } }, RANGES.map(({ value, text }) => el("option", { value, text })));
  range.value = "2M";
  const split = el("input", { type: "date", class: "vp-date", onchange: () => fetchData() });
  const clear = el("button", { type: "button", hidden: true, text: "One profile", onclick: () => { split.value = ""; fetchData(); split.focus(); } });
  const status = el("p", { class: "dash-empty", role: "status", hidden: true });
  const retry = el("button", { type: "button", hidden: true, text: "Try again", onclick: () => fetchData() });
  const chart = el("div", { class: "chart vp-chart" });
  const legend = el("p", { class: "legend" });
  const reading = el("p", { class: "vp-reading" });
  const note = el("p", { class: "dash-card-note", text: "Nifty near-month future, 1-hour bars. The index itself has no traded volume." });
  const node = el("section", { class: "dash-card", "aria-label": TITLE }, [
    el("h3", { class: "dash-card-title", text: TITLE }), note,
    el("div", { class: "rrg-controls" }, [
      el("label", { class: "rrg-timeframe" }, [el("span", { text: "Range" }), range]),
      el("label", { class: "rrg-timeframe", title: "Two profiles: the sessions before this date, and from it on" }, [el("span", { text: "Split at" }), split]),
      clear,
    ]),
    status, retry, chart, legend, reading,
    el("p", { class: "rrg-method", text: "POC (point of control) is the price with the most traded volume in the range shown; price often comes back to it, "
      + "and it can act as support or resistance. It moves with the range. Each hour's volume is spread evenly over its high-low range. "
      + "The future trades at a premium or discount to the index, so compare the POC with the future's price. A reading aid, not a recommendation." }),
  ]);

  const draw = () => {
    drawnWidth = data ? chart.clientWidth : 0;
    if (!drawnWidth) return;   // hidden, or nothing yet: the observer below draws it once it has a width
    renderChart(chart, data.bars, "candles", HEIGHT, { profiles: data.profiles, kind: "Hourly candlestick chart of the Nifty future with its volume profile", dataNote: "The price with the most volume is in the text below." });
  };
  new ResizeObserver(() => { if (chart.clientWidth !== drawnWidth) draw(); }).observe(chart);

  const say = (text, failed = false, canRetry = failed) => {
    status.textContent = text;
    status.hidden = !text;
    status.classList.toggle("vp-error", failed);
    retry.hidden = !canRetry;
  };

  /** A failure keeps the chart drawn before: its legend and note still name the dates it covers. */
  async function fetchData() {
    request += 1;
    const mine = request;
    clear.hidden = !split.value;
    if (!split.checkValidity()) {   // typed, outside the dates the picker offers
      say(`Pick a split date from ${formatDate(split.min, true)} to ${formatDate(split.max, true)}.`, true, false);
      return;
    }
    say("Loading the Nifty futures prices…");
    try {
      const answer = await load(range.value, split.value);
      if (mine !== request) return;
      data = answer;
      const days = [data.profiles[0].from, data.profiles[data.profiles.length - 1].to];
      split.min = data.bars.map((bar) => bar.Date.slice(0, 10)).find((day) => day > days[0]) || days[1];   // one session at least on each side
      split.max = days[1];
      note.textContent = `${data.name}, 1-hour bars, ${formatDate(days[0], true)} to ${formatDate(days[1], true)}. Latest bar: ${formatBarTime(data.as_of)}. `
        + "The index itself has no traded volume.";
      legend.replaceChildren(...data.profiles.map(legendItem),
        el("span", { class: "legend-item" }, [el("span", { class: "vp-line-key", "aria-hidden": "true" }), el("span", { text: "POC: the price with the most volume" })]));
      reading.textContent = pocReading(data);
      say("");
      draw();
    } catch (error) {
      if (mine === request) say(error instanceof Error ? error.message : "The chart could not be loaded.", true);
    }
  }

  return {
    node,
    show: () => {
      if (asked) return;
      asked = true;
      fetchData();
    },
  };
}
