// EMA Ribbon Crossover: the Win rate tab (trades of stock_entry/ema_ribbon_backtest.py) and the "My stocks"
// box of the list. The summary, the comparison with the average stock, the per-stock table, the rules and,
// on request, every trade. A weak result is shown as plainly as a good one.

import { entryStatus, ribbonUnlistedReason } from "./emaribbon.js";
import { FOUR, comparisonRows, headline, ideaRows, ribbonSummary, stockRows, tradesOf } from "./emaribbonstats.js";
import { el } from "./format.js";
import { activeTickers, createMyStocks, renderMyStocksBar } from "./mystocks.js";
import { renderTable, sortRows } from "./table.js";

const SUMMARY_COLUMNS = [
  { key: "group", label: "Group", type: "text" },
  { key: "trades", label: "Closed", type: "int", title: "Closed trades: wins + losses" },
  { key: "wins", label: "Wins", type: "int", title: "Return above 0 after costs" },
  { key: "losses", label: "Losses", type: "int" },
  { key: "open", label: "Open", type: "int", title: "Still running: not in the win rate" },
  { key: "result", label: "Win rate", type: "text", title: "wins / closed trades. With fewer than 10 closed trades: the count, not a percentage" },
  { key: "avg_return", label: "Avg return", type: "pct", title: "Average return of the closed trades, after costs" },
  { key: "median_return", label: "Median", type: "pct", title: "The middle closed trade, after costs: half did worse" },
  { key: "avg_win", label: "Avg win", type: "pct" },
  { key: "avg_loss", label: "Avg loss", type: "pct" },
];
const IDEA_COLUMNS = [
  { key: "group", label: "Idea", type: "text" }, ...SUMMARY_COLUMNS.slice(1),
  { key: "versus", label: "20 sessions vs all stocks", type: "pct", title: "20 sessions after the signal minus all stocks on the same dates, before costs. The exit rows have the same buys, so the same number" },
];
const IDEAS_NOTE = "Tested once, as written, on the same 500 days of prices as everything else here; not tuned. Trying many ideas on one stretch of history and keeping the best one finds luck as easily as skill, so a row that looks good is a reason to watch it on new signals, not proof. The entry rows count the trades whose signal day met the condition; the exit rows sell the same buys by another rule. The market idea is now part of the buy rule, so it has no row.";
const COMPARISON_COLUMNS = [
  { key: "group", label: "Trades counted", type: "text" },
  { key: "trades", label: "Trades", type: "int", title: "Trades with 20 sessions of prices after the buy" },
  { key: "signal", label: "20 sessions after a signal", type: "pct", title: "Average return from the buy open to the open 20 sessions later, before costs" },
  { key: "market", label: "All stocks, same dates", type: "pct", title: "Average of all stocks that pass the filters over the same two days, before costs" },
  { key: "difference", label: "Difference", type: "pct", title: "Signal minus all stocks: above 0 = the signal did better than the average stock" },
];
const STOCK_COLUMNS = [
  { key: "ticker", label: "Stock", type: "ticker" },
  { key: "pb_ratio", label: "P/B", type: "num2", title: "Today's price-to-book" },
  { key: "trades", label: "Closed", type: "int" },
  { key: "wins", label: "Wins", type: "int" },
  { key: "result", label: "Win rate", type: "text", title: "With fewer than 10 closed trades: the count, not a percentage" },
  { key: "avg_return", label: "Avg return", type: "pct", title: "Average return of the closed trades, after costs" },
  { key: "open", label: "Open", type: "int" },
];
const TRADE_COLUMNS = [
  { key: "ticker", label: "Stock", type: "ticker" },
  { key: "signal_at", label: "Signal day", type: "dateyear" },
  { key: "full_order", label: "4 in order", type: "yesno", title: "Were all four EMAs in order on the signal day: 10 above 20 above 50 above 200?" },
  { key: "entry_at", label: "Bought", type: "dateyear", title: "Open of the first session after the signal day that opened on or above the 10 EMA and at most 2% above it, with the market above its 50 EMA at the close before" },
  { key: "entry", label: "Buy", type: "price" },
  { key: "exit_at", label: "Sold", type: "dateyear", title: "Open of the session after the first close with the 10 EMA under the 20 EMA" },
  { key: "exit", label: "Sell", type: "price" },
  { key: "outcome", label: "Result", type: "outcome" },
  { key: "return_pct", label: "Return", type: "pct", title: "After costs" },
  { key: "sessions", label: "Sessions", type: "int", title: "Sessions from the buy to the sell" },
  { key: "fwd20_pct", label: "20 sessions", type: "pct", title: "Buy open to the open 20 sessions later, before costs" },
  { key: "market20_pct", label: "All stocks", type: "pct", title: "Average stock with a P/B above 2 over the same two days" },
];
const HINDSIGHT = "Only today's P/B is known, not the P/B on each past signal day. This makes the P/B above 2 results look better than they really were, because stocks that rose now have a higher P/B.";

const tableOf = (rows, columns, extra = {}) => {
  const table = el("table", { class: "compact" }, [el("thead"), el("tbody")]);
  renderTable(table, { rows, columns, ...extra });
  return table;
};

/**
 * The list's controller: loads the trades once, keeps the "My stocks" names, draws the box and the panel.
 * @param {{ getResults: () => Promise<object>, onOpen: (ticker: string) => void, onChange: () => void }} options
 *   `onChange` redraws the page (the list is filtered by the names too)
 */
export function createEmaRibbon({ getResults, onOpen, onChange }) {
  const store = createMyStocks();
  const panel = { results: null, scanId: null, asked: false, error: null, open: false, sort: { key: "signal_at", dir: "desc" } };
  function draw(container, scanRows) {
    const { results } = panel;
    const mine = activeTickers(store);
    const redraw = () => draw(container, scanRows);
    const pbOf = new Map(scanRows.map((row) => [row.ticker, row.pb_ratio]));
    const trades = results.trades.filter((trade) => !mine || mine.has(trade.ticker));
    const summary = ribbonSummary(trades, mine ? "My stocks · " : "", results.few_trades);
    const listed = tradesOf(trades, FOUR).filter((trade) => trade.pb_ok === true);
    const head = summary[0];
    const ordered = summary;
    const stocks = stockRows(listed, results.few_trades).map((row) => ({ ...row, pb_ratio: pbOf.get(row.ticker) ?? null }));
    const toggle = el("button", {
      type: "button", text: panel.open ? "Hide trades" : `Show every trade (${listed.length})`,
      onclick: () => {
        panel.open = !panel.open;
        redraw();
        if (panel.open) container.querySelector(".win-rate-trades")?.scrollIntoView({ block: "start", behavior: "smooth" });
      },
    });
    let tradeTable = null;
    if (panel.open) {
      tradeTable = tableOf(sortRows(listed, panel.sort), TRADE_COLUMNS, {
        sort: panel.sort, onSelect: (row) => onOpen(row.ticker),
        onSort: (key) => {
          panel.sort = { key, dir: panel.sort.key === key && panel.sort.dir === "desc" ? "asc" : "desc" };
          redraw();
        },
      });
    }
    container.replaceChildren(...[
      el("p", { class: "win-rate-head", text: headline(head) }),
      el("p", { class: "win-rate-caveat", text: HINDSIGHT }),
      el("div", { class: "table-wrap" }, [tableOf(ordered, SUMMARY_COLUMNS)]),
      el("h3", { class: "win-rate-title", text: "Is it better than the average stock?" }),
      el("div", { class: "table-wrap" }, [tableOf(comparisonRows(ordered), COMPARISON_COLUMNS)]),
      el("h3", { class: "win-rate-title", text: "Ideas tested on top of the rule (P/B above 2)" }),
      el("div", { class: "table-wrap" }, [tableOf(ideaRows(listed, results.few_trades), IDEA_COLUMNS)]),
      el("p", { class: "dim win-rate-rules", text: IDEAS_NOTE }),
      el("p", { class: "dim win-rate-rules", text: `${results.rules} A list to research, not a buy signal.` }),
      toggle,
      tradeTable ? el("div", { class: "table-wrap win-rate-trades" }, [tradeTable]) : null,
      el("h3", { class: "win-rate-title", text: `Per stock (${stocks.length}, P/B above 2, by name)` }),
      el("p", { class: "dim win-rate-rules", text: `A stock with fewer than ${results.few_trades} closed trades shows its count, not a percentage: a few trades say nothing about a stock. The stored prices cover about 500 days, so most stocks have about 4 trades. The table is in name order and cannot be sorted by win rate.` }),
      el("div", { class: "table-wrap" }, [tableOf(stocks, STOCK_COLUMNS, { onSelect: (row) => onOpen(row.ticker) })]),
    ].filter(Boolean));   // replaceChildren would print a null as the text "null"
  }

  return {
    /** False for a row "My stocks only" hides in a list with the box. */
    matches(view, row) {
      const mine = view.myStocks ? activeTickers(store) : null;
      return !mine || mine.has(row.ticker);
    },
    /** True when "My stocks only" is hiding rows of this list. */
    filtering: (view) => Boolean(view.myStocks && activeTickers(store)),
    /** A failed load is tried again the next time the tab opens. */
    retry() {
      if (panel.error) { panel.asked = false; panel.error = null; }
    },
    /** The "My stocks" box above the list; hidden for a list without it. */
    renderBar(node, view, scanRows, dataDate) {
      node.hidden = !view.myStocks;
      if (!view.myStocks) return;
      // rows: null until the scan is loaded, so that no name is called missing before the data is there
      renderMyStocksBar(node, { store, rows: dataDate ? scanRows : null, reasonOf: (row) => ribbonUnlistedReason(row, dataDate), onChange });
      let market = node.querySelector("#ribbon-market");
      if (!market) {
        market = el("p", { class: "my-stocks-status ribbon-market", id: "ribbon-market", role: "status" });
        node.insertBefore(market, node.firstChild);
      }
      const text = dataDate ? entryStatus(scanRows, dataDate) : "";
      if (market.textContent !== text) market.textContent = text;
    },
    /** `scanId`: changes with every scan; the trades (and their P/B marks) are then loaded again. */
    renderWinRate(container, scanRows, scanId) {
      if (panel.results && panel.scanId !== scanId) Object.assign(panel, { results: null, asked: false });
      if (!panel.asked) {
        panel.scanId = scanId;
        panel.asked = true;
        getResults()
          .then((data) => { panel.results = data; })
          .catch((error) => { panel.error = error.message; })
          .finally(onChange);
      }
      if (panel.error) {
        container.textContent = `Win rate not available: ${panel.error}`;
        return;
      }
      if (!panel.results) {
        container.replaceChildren(el("p", { class: "dim", text: "Loading the EMA ribbon win rate…" }));
        return;
      }
      draw(container, scanRows);
    },
  };
}
