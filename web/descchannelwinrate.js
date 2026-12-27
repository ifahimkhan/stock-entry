// Win rate tab of the High Liquidity (1D) section: the replayed L.E trades of stock_entry/desc_channel_backtest.py.
// One table for the two tabs of the section: Entry now (every L.E day) and With PV / SPV zone (the L.E days that
// met such a zone, also by zone kind); the rules; and, on request, every counted trade.

import { ZONE_NEAR_PCT } from "./descchannel.js";
import { ALL_ENTRIES, BEFORE_PB, WITH_ZONE, channelSummaryRows, metZone } from "./descchannelstats.js";
import { el, formatPercent, isNumber } from "./format.js";
import { renderTable, sortRows } from "./table.js";

const SUMMARY_COLUMNS = [
  { key: "group", label: "Group", type: "text" },
  { key: "trades", label: "Trades", type: "int", title: "Finished trades: wins + losses + timeouts" },
  { key: "wins", label: "Wins", type: "int" },
  { key: "losses", label: "Losses", type: "int" },
  { key: "timeouts", label: "Timeouts", type: "int" },
  { key: "open", label: "Open", type: "int", title: "Still running: not in the win rate" },
  { key: "win_rate", label: "Win rate", type: "pctplain", title: "wins / (wins + losses)" },
  { key: "avg_return", label: "Avg return", type: "pct", title: "Average return of the finished trades" },
  { key: "break_even", label: "Break-even", type: "pctplain", title: "Win rate at which the average win pays for the average loss of these trades" },
];
const TRADE_COLUMNS = [
  { key: "ticker", label: "Stock", type: "ticker" },
  { key: "signal_at", label: "L.E on", type: "dateyear", title: "The day the Low reached the entry zone" },
  { key: "entry_label", label: "L.E", type: "text" },
  { key: "liq_value_cr", label: "Traded / day (₹ cr)", type: "num2", title: "Average of close × volume over the 20 sessions up to that day" },
  { key: "pv_kind", label: "Zone", type: "text", title: "The nearest active daily PV / SPV zone of that day" },
  { key: "pv_distance_pct", label: "To PV/SPV %", type: "num2", title: "Close of that day above the zone's high, as % of the price (0 inside the zone)" },
  { key: "entry", label: "Entry", type: "price", title: "Close of the L.E day" },
  { key: "target", label: "Target", type: "price", title: "Entry + 3%: a win when a later daily high reaches it" },
  { key: "stop", label: "Stop", type: "price", title: "2% below the channel's lower line of the L.E day: a loss when a later daily low reaches it" },
  { key: "outcome", label: "Result", type: "outcome" },
  { key: "exit", label: "Exit", type: "price" },
  { key: "return_pct", label: "Return", type: "pct" },
  { key: "sessions", label: "Sessions", type: "int", title: "Sessions held after the entry day" },
];

const line = (name, stats) => (stats && isNumber(stats.win_rate)
  ? `${name}: win rate ${stats.win_rate.toFixed(1)}% (${stats.wins} wins, ${stats.losses} losses, ${stats.timeouts} timeouts, ${stats.open} open) · `
    + `avg return ${formatPercent(stats.avg_return)} per trade${isNumber(stats.break_even) ? ` · ${stats.break_even.toFixed(1)}% needed to break even` : ""}.`
  : `${name}: no finished trades yet.`);

/**
 * The win rate tab of the section. The trades are loaded once, on first view.
 * @param {{ getResults: () => Promise<object>, onOpen: (ticker: string) => void, onChange: () => void }} deps
 */
export function createDescChannelWinRate({ getResults, onOpen, onChange }) {
  const load = { results: null, asked: false, error: null };
  const panel = { open: false, onlyZone: false, sort: { key: "signal_at", dir: "desc" } };

  /** A failed load is tried again the next time the tab is opened. */
  function retry() {
    if (load.error) { load.asked = false; load.error = null; }
  }

  /** Fill `container`; `shownOf(ticker)` is false for a stock the section hides (its small-cap P/B rule, by today's P/B). */
  function render(container, shownOf) {
    if (!load.asked) {
      load.asked = true;
      getResults().then((data) => { load.results = data; }).catch((error) => { load.error = error.message; }).finally(onChange);
    }
    if (load.error) {
      container.replaceChildren(el("p", { text: `Win rate not available: ${load.error}` }));
      return;
    }
    if (!load.results) {
      container.replaceChildren(el("p", { class: "dim", text: "Loading the High Liquidity win rate…" }));
      return;
    }
    const redraw = () => render(container, shownOf);
    const unfiltered = load.results.trades.map((trade) => ({ ...trade, entry_label: `L.E${trade.entry_no}` }));
    const trades = unfiltered.filter((trade) => shownOf(trade.ticker));
    const summary = channelSummaryRows(trades, unfiltered);
    const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
    renderTable(table, { rows: summary, columns: SUMMARY_COLUMNS });

    const listed = panel.onlyZone ? trades.filter(metZone) : trades;
    const toggle = el("button", {
      type: "button", text: panel.open ? "Hide trades" : `Show trades (${listed.length})`,
      onclick: () => {
        panel.open = !panel.open;
        redraw();
        if (panel.open) container.querySelector(".win-rate-trades")?.scrollIntoView({ block: "start", behavior: "smooth" });
      },
    });
    const box = el("input", { type: "checkbox" });
    box.checked = panel.onlyZone;
    box.addEventListener("change", () => { panel.onlyZone = box.checked; redraw(); });
    const only = el("label", { class: "list-toggle" }, [box, el("span", { text: "Only the trades with a PV / SPV zone" })]);
    let tradeTable = null;
    if (panel.open) {
      tradeTable = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
      const draw = () => renderTable(tradeTable, {
        rows: sortRows(listed, panel.sort), columns: TRADE_COLUMNS, sort: panel.sort,
        onSort: (key) => {
          panel.sort = { key, dir: panel.sort.key === key && panel.sort.dir === "desc" ? "asc" : "desc" };
          draw();
        },
        onSelect: (row) => onOpen(row.ticker),
      });
      draw();
    }
    const note = ` "${ALL_ENTRIES}" leaves out the small caps the section hides (P/B under 4, by today's P/B and cap, not those of the day);`
      + ` the "${BEFORE_PB}" rows count every trade. "${WITH_ZONE}": on the L.E day the close was inside an active bullish daily PV or SPV zone, or`
      + ` ${ZONE_NEAR_PCT}% or less above its high: the rule of the With PV / SPV zone tab on a L.E day.`;
    container.replaceChildren(...[
      el("p", { class: "win-rate-head", text: line("Entry now", summary[0]) }),
      el("p", { class: "win-rate-head", text: line("With PV / SPV zone", summary[1]) }),
      el("div", { class: "table-wrap" }, [table]),
      el("p", { class: "dim win-rate-rules", text: load.results.rules + note }),
      el("div", { class: "win-rate-rule" }, [toggle, only]),
      tradeTable ? el("div", { class: "table-wrap win-rate-trades" }, [tradeTable]) : null,
    ].filter(Boolean));
  }

  return { render, retry };
}
