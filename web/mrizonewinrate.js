// Win rate tab of the Near PV / SPV Zone lists: the replayed trades of stock_entry/mri_zone_backtest.py.
// One table per list (All / SPV zone / PV zone): the win rate of the trades the list would have shown,
// split by where the close was, the 200 EMA and the cap; the rules; and, on request, every counted trade.

import { el, formatPercent, isNumber } from "./format.js";
import { ALL_LISTED, BEFORE_PB, breakEven, summaryRows, tradesOf } from "./mrizonestats.js";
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
];
const TRADE_COLUMNS = [
  { key: "ticker", label: "Stock", type: "ticker" },
  { key: "cap", label: "Cap", type: "text" },
  { key: "signal_at", label: "In list", type: "dateyear", title: "The day the stock came near the zone" },
  { key: "zone_kind", label: "Zone", type: "text" },
  { key: "zone_at", label: "Zone candle", type: "dateyear" },
  { key: "position", label: "Close was", type: "text", title: "The close of that day against the zone: Inside it, or Above its high" },
  { key: "distance_pct", label: "Distance %", type: "num2", title: "Close above the zone's high, as % of the price (0 inside the zone)" },
  { key: "entry", label: "Entry", type: "price", title: "Close of the day the stock came into the list" },
  { key: "target", label: "Target", type: "price", title: "Entry + 3%: a win when a later daily high reaches it" },
  { key: "stop", label: "Stop", type: "price", title: "2% below the zone's low: a loss when a later daily low reaches it" },
  { key: "outcome", label: "Result", type: "outcome" },
  { key: "exit", label: "Exit", type: "price" },
  { key: "return_pct", label: "Return", type: "pct" },
  { key: "sessions", label: "Sessions", type: "int", title: "Sessions held after the entry day" },
];
const LIST_NAME = { Any: "Near PV / SPV Zone", SPV: "Near SPV Zone", PV: "Near PV Zone" };
const panelState = { open: false, sort: { key: "signal_at", dir: "desc" } };

function headline(all, kind, results, trades) {
  if (!all || !isNumber(all.win_rate)) return `No finished ${LIST_NAME[kind]} trades yet.`;
  const target = `+${Math.round(results.target * 100)}% from the close`;
  const stop = `${Math.round(results.stop * 100)}% below the zone's low`;
  const needed = breakEven(trades);
  const verdict = needed === null ? "" : ` ${needed.toFixed(1)}% is needed to break even at the average win and loss of these trades: `
    + `this is ${all.win_rate >= needed ? "above" : "below"} it.`;
  return `${LIST_NAME[kind]}: win rate ${all.win_rate.toFixed(1)}% (${target} before ${stop}): ${all.wins} wins, ${all.losses} losses, `
    + `${all.timeouts} timeouts, ${all.open} open · avg return ${formatPercent(all.avg_return)} per trade.${verdict}`;
}

/** Fill `container` with the win rate of the list `kind` ("Any" = the All tab, "SPV", "PV").
 *  `capOf(ticker)` gives "Large" / "Mid" / "Small" / ""; `onOpen(ticker)` opens a stock;
 *  `shownOf(ticker)` is false for a stock the list hides (its P/B filter, by today's P/B). */
export function renderMriZoneWinRate(container, results, kind, onOpen, capOf, shownOf = () => true) {
  if (!results) {
    container.replaceChildren(el("p", { class: "dim", text: "Loading the PV / SPV zone win rate…" }));
    return;
  }
  const redraw = () => renderMriZoneWinRate(container, results, kind, onOpen, capOf, shownOf);
  const unfiltered = tradesOf(results, kind, capOf);
  const trades = unfiltered.filter((trade) => shownOf(trade.ticker));
  const summary = summaryRows(trades, unfiltered);
  const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  renderTable(table, { rows: summary, columns: SUMMARY_COLUMNS });

  const toggle = el("button", {
    type: "button", text: panelState.open ? "Hide trades" : `Show trades (${trades.length})`,
    onclick: () => {
      panelState.open = !panelState.open;
      redraw();
      // bring the trades into view: the section scrolls on wide screens, the page on phones
      if (panelState.open) container.querySelector(".win-rate-trades")?.scrollIntoView({ block: "start", behavior: "smooth" });
    },
  });
  let tradeTable = null;
  if (panelState.open) {
    tradeTable = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
    const draw = () => renderTable(tradeTable, {
      rows: sortRows(trades, panelState.sort), columns: TRADE_COLUMNS, sort: panelState.sort,
      onSort: (key) => {
        panelState.sort = { key, dir: panelState.sort.key === key && panelState.sort.dir === "desc" ? "asc" : "desc" };
        draw();
      },
      onSelect: (row) => onOpen(row.ticker),
    });
    draw();
  }
  const note = ` "${ALL_LISTED}" leaves out the stocks the list hides with its P/B filter (by today's P/B and cap, not those of the day);`
    + ` "${BEFORE_PB}" counts every trade. The cap is today's. The "Zone above 200 EMA" rows need 200 days of prices before the day,`
    + " so they cover fewer trades.";
  container.replaceChildren(...[
    el("p", { class: "win-rate-head", text: headline(summary[0], kind, results, trades) }),
    el("div", { class: "table-wrap" }, [table]),
    el("p", { class: "dim win-rate-rules", text: results.rules + note }),
    toggle,
    tradeTable ? el("div", { class: "table-wrap win-rate-trades" }, [tradeTable]) : null,
  ].filter(Boolean));   // replaceChildren would print a null as the text "null"
}
