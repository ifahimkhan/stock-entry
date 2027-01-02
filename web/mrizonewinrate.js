// Win rate tab of the Near PV / SPV Zone lists: the replayed trades of stock_entry/mri_zone_backtest.py.
// One table per list (All / SPV zone / PV zone): the win rate of the trades the list would have shown,
// split by where the close was, the 200 EMA and the cap; the rules; and, on request, every counted trade.

import { el, formatPercent, isNumber } from "./format.js";
import { ALL_LISTED, BEFORE_PB, breakEven, comparisonRows, flagCountRows, flagRows, FLAGS, summaryRows, tradesOf, WEEKLY_FLAGS } from "./mrizonestats.js";
import { renderTable, sortRows } from "./table.js";

const SUMMARY_COLUMNS = [
  { key: "group", label: "Group", type: "text" },
  { key: "trades", label: "Trades", type: "int", title: "Finished trades: wins + losses + timeouts" },
  { key: "wins", label: "Wins", type: "int" },
  { key: "losses", label: "Losses", type: "int" },
  { key: "timeouts", label: "Timeouts", type: "int" },
  { key: "open", label: "Open", type: "int", title: "Bought and still running: not in the win rate" },
  { key: "unfilled", label: "Not bought", type: "int", title: "No daily low reached the zone's high within 20 sessions: no trade, not in the win rate" },
  { key: "waiting", label: "Waiting", type: "int", title: "The order at the zone's high still stands: not bought yet" },
  { key: "win_rate", label: "Win rate", type: "pctplain", title: "wins / (wins + losses)" },
  { key: "avg_return", label: "Avg return", type: "pct", title: "Average return of the finished trades, on the full planned money: a win with entry 1 only earns half" },
];
const FLAG_COLUMNS = [
  { key: "flag", label: "Flag", type: "text" },
  { key: "trades", label: "With flag: trades", type: "int", title: "Finished trades that had this flag on the day of the signal" },
  { key: "win_rate", label: "With flag: win rate", type: "pctplain", title: "wins / (wins + losses)" },
  { key: "avg_return", label: "With flag: avg return", type: "pct" },
  { key: "kept_trades", label: "Without: trades", type: "int", title: "Finished trades left when the ones with this flag are skipped" },
  { key: "kept_win_rate", label: "Without: win rate", type: "pctplain", title: "Win rate when the trades with this flag are skipped" },
  { key: "kept_avg_return", label: "Without: avg return", type: "pct" },
];
const FLAG_RULES = "Flags of the day of the signal. Market not down: the median stock's 5-session return was above -1.8%. Slow stock: average daily range (ATR 14) under 3.1% of the price. "
  + "No pullback: the stock's own 5-session return was above -2.2%. ";
const WEEKLY_FLAG_NOTE = `${FLAG_RULES}No Fresh zone flag here: a weekly zone takes weeks to confirm. The limits come from the daily trades. There are far fewer weekly trades, so these win rates are less certain. Returns are before costs.`;
const FLAG_NOTE = FLAG_RULES + "Fresh zone: the zone candle was 7 sessions old or less. The limits were picked on these same trades, "
  + "so expect less from new ones. Returns are before costs.";
const COMPARE_COLUMNS = [
  { key: "group", label: "Tab", type: "text" },
  { key: "zone", label: "Zone", type: "text" },
  { key: "from", label: "From", type: "dateyear", title: "First signal in the saved trades" },
  { key: "to", label: "To", type: "dateyear", title: "Last signal in the saved trades" },
  { key: "trades", label: "Trades", type: "int", title: "Finished trades the list would have shown (today's P/B filter)" },
  { key: "wins", label: "Wins", type: "int" },
  { key: "losses", label: "Losses", type: "int" },
  { key: "timeouts", label: "Timeouts", type: "int" },
  { key: "win_rate", label: "Win rate", type: "pctplain", title: "wins / (wins + losses)" },
  { key: "avg_return", label: "Avg return", type: "pct" },
  { key: "break_even", label: "Break-even", type: "pctplain", title: "Win rate at which the average win pays for the average loss of these trades" },
  { key: "all_trades", label: "All trades", type: "int", title: "Every finished trade, before the P/B filter" },
  { key: "all_win_rate", label: "All: win rate", type: "pctplain", title: "Win rate of every trade, before the P/B filter" },
  { key: "all_avg_return", label: "All: avg return", type: "pct", title: "Average return of every trade, before the P/B filter" },
];
const TRADE_COLUMNS = [
  { key: "flag_count", label: "AI Flag", type: "warnflag", title: "Warnings on the day of the signal: green = none, yellow = 1 or 2, red = 3 or more" },
  { key: "ticker", label: "Stock", type: "ticker" },
  { key: "cap", label: "Cap", type: "text" },
  { key: "signal_at", label: "In list", type: "dateyear", title: "The day the stock came near the zone" },
  { key: "zone_kind", label: "Zone", type: "text" },
  { key: "zone_at", label: "Zone candle", type: "dateyear" },
  { key: "position", label: "Close was", type: "text", title: "The close of that day against the zone: Inside it, or Above its high" },
  { key: "distance_pct", label: "Distance %", type: "num2", title: "Close above the zone's high, as % of the price (0 inside the zone)" },
  { key: "entry_at", label: "Bought", type: "dateyear", title: "Day entry 1 was bought" },
  { key: "entry_1", label: "Entry 1", type: "price", title: "Half the money at the zone's high (or at the open of a day that opened lower)" },
  { key: "entry_2", label: "Entry 2", type: "price", title: "The other half at the middle of the zone. Dash: price did not get there before the trade ended" },
  { key: "entry", label: "Avg price", type: "price", title: "Average price paid" },
  { key: "target", label: "Target", type: "price", title: "Average price + 3%: a win when a later daily high reaches it" },
  { key: "stop", label: "Stop", type: "price", title: "2% below the zone's low: a loss when a later daily low reaches it" },
  { key: "outcome", label: "Result", type: "outcome" },
  { key: "exit", label: "Exit", type: "price" },
  { key: "return_pct", label: "Return", type: "pct", title: "On the full planned money: with entry 1 only, the other half earned nothing" },
  { key: "sessions", label: "Sessions", type: "int", title: "Sessions held after entry 1" },
];
const WEEKLY_COLUMNS = [
  { key: "weekly_kind", label: "Weekly zone", type: "text", title: "Kind of the weekly zone the daily zone sat in that day" },
  { key: "weekly_high", label: "Weekly high", type: "price" },
  { key: "weekly_low", label: "Weekly low", type: "price" },
];
const LIST_NAME = { Any: "Near PV / SPV Zone", SPV: "Near SPV Zone", PV: "Near PV Zone" };
const IN_WEEKLY = " · Daily in Weekly";
const WEEKLY = " · Weekly";
const WEEKLY_TITLES = { signal_at: "Last trading day of the week the stock came near the weekly zone", entry_1: "Half the money at the weekly zone's high (or at the open of a day that opened lower)", entry_2: "The other half at the middle of the weekly zone. Dash: price did not get there before the trade ended",
  stop: "2% below the weekly zone's low: a loss when a later daily low reaches it" };
const panelState = { open: false, sort: { key: "signal_at", dir: "desc" } };

function headline(all, kind, results, trades, inWeekly, weekly) {
  const name = `${LIST_NAME[kind]}${inWeekly ? IN_WEEKLY : weekly ? WEEKLY : ""}`;
  if (!all || !isNumber(all.win_rate)) return `No finished ${name} trades yet.`;
  const target = `+${Math.round(results.target * 100)}% from the average price`;
  const stop = `${Math.round(results.stop * 100)}% below the zone's low`;
  const needed = breakEven(trades);
  const verdict = needed === null ? "" : ` ${needed.toFixed(1)}% is needed to break even at the average win and loss of these trades: `
    + `this is ${all.win_rate >= needed ? "above" : "below"} it.`;
  return `${name}: half bought at the zone's high, half at its middle: win rate ${all.win_rate.toFixed(1)}% (${target} before ${stop}): ${all.wins} wins, ${all.losses} losses, `
    + `${all.timeouts} timeouts, ${all.open} open, ${all.unfilled} not bought, ${all.waiting} waiting · avg return ${formatPercent(all.avg_return)} per trade.${verdict}`;
}

/** Fill `container` with the win rate of the list `kind` ("Any" = the All tab, "SPV", "PV").
 *  `capOf(ticker)` gives "Large" / "Mid" / "Small" / ""; `onOpen(ticker)` opens a stock;
 *  `shownOf(ticker)` is false for a stock the list hides (its P/B filter, by today's P/B).
 *  `inWeekly`: the Daily in Weekly tab, its own trades, not a part of the daily ones.
 *  `weekly`: `results` are the trades of the weekly zones (the Weekly tab). */
export function renderMriZoneWinRate(container, results, kind, onOpen, capOf, shownOf = () => true, inWeekly = false, weekly = false, both = null) {
  if (!results) {
    container.replaceChildren(el("p", { class: "dim", text: `Loading the ${weekly ? "weekly " : ""}PV / SPV zone win rate…` }));
    return;
  }
  const redraw = () => renderMriZoneWinRate(container, results, kind, onOpen, capOf, shownOf, inWeekly, weekly, both);
  // `both`: { daily, weekly } results, for the table of the three tabs side by side (a file not loaded yet is left out)
  let compare = null;
  if (both) {
    compare = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
    renderTable(compare, { rows: comparisonRows(both.daily, both.weekly, shownOf), columns: COMPARE_COLUMNS });
  }
  const tradeColumns = weekly ? TRADE_COLUMNS.map((column) => (WEEKLY_TITLES[column.key] ? { ...column, title: WEEKLY_TITLES[column.key] } : column))
    : inWeekly ? [...TRADE_COLUMNS, ...WEEKLY_COLUMNS] : TRADE_COLUMNS;
  const unfiltered = tradesOf(results, kind, capOf, inWeekly);
  const trades = unfiltered.filter((trade) => shownOf(trade.ticker));
  const summary = summaryRows(trades, unfiltered);
  const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  renderTable(table, { rows: summary, columns: SUMMARY_COLUMNS });

  const flags = weekly ? WEEKLY_FLAGS : FLAGS;
  const counts = flagCountRows(trades, flags);
  const tableOf = (rows, columns) => {
    const made = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
    renderTable(made, { rows, columns });
    return el("div", { class: "table-wrap" }, [made]);
  };
  const flagParts = counts.length ? [
    el("p", { class: "win-rate-head", text: "Win rate by warning flag" }), tableOf(flagRows(trades, flags), FLAG_COLUMNS),
    el("p", { class: "win-rate-head", text: "Win rate by number of flags" }), tableOf(counts, SUMMARY_COLUMNS),
    el("p", { class: "dim win-rate-rules", text: weekly ? WEEKLY_FLAG_NOTE : FLAG_NOTE }),
  ] : [];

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
      rows: sortRows(trades, panelState.sort), columns: tradeColumns, sort: panelState.sort,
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
    + " so they cover fewer trades. \"Only entry 1 bought\" is nearly all wins because a price that falls to the stop passes entry 2 on the way: it is known only after the trade, so it is no reason to skip entry 2."
    + (inWeekly ? " This tab: the trades of the Daily in Weekly list. Many of its signals start near the weekly zone only, above the daily one, so more of them are never bought." : "");
  container.replaceChildren(...[
    el("p", { class: "win-rate-head", text: headline(summary[0], kind, results, trades, inWeekly, weekly) }),
    el("div", { class: "table-wrap" }, [table]),
    el("p", { class: "dim win-rate-rules", text: results.rules + note }),
    ...flagParts,
    compare ? el("p", { class: "win-rate-head", text: "Daily, Weekly and Daily in Weekly: every saved trade" }) : null,
    compare ? el("div", { class: "table-wrap" }, [compare]) : null,
    compare ? el("p", { class: "dim win-rate-rules", text: "The same trade rules in every row; the weekly rows use the weekly zone for the entries and the stop, so their losses are larger: compare the win rate with the break-even column. The saved prices go back about 20 months." }) : null,
    toggle,
    tradeTable ? el("div", { class: "table-wrap win-rate-trades" }, [tradeTable]) : null,
  ].filter(Boolean));   // replaceChildren would print a null as the text "null"
}

/** The one-line win rate of a list, shown above its stocks; `onMore` opens the Win rate tab. Same arguments
 *  as renderMriZoneWinRate. */
export function renderMriZoneHeadline(container, results, kind, capOf, shownOf, inWeekly, weekly, onMore) {
  if (!results) {
    container.replaceChildren(el("p", { class: "dim win-rate-line", text: "Loading the win rate…" }));
    return;
  }
  const unfiltered = tradesOf(results, kind, capOf, inWeekly);
  const trades = unfiltered.filter((trade) => shownOf(trade.ticker));
  container.replaceChildren(el("p", { class: "win-rate-line" }, [
    el("span", { text: `${headline(summaryRows(trades, unfiltered)[0], kind, results, trades, inWeekly, weekly)} ` }),
    el("button", { type: "button", class: "link-button", text: "Details", onclick: onMore }),
  ]));
}
