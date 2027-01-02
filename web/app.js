// Page controller: loads the scan, renders tiles / tabs / table, opens the single-stock panel.

import {
  POLL_MS, getDescChannelResults, getEmaRibbonResults, getMriZoneResults, getMriZoneWeeklyResults, getRrg, getRrgStocks, getScan, getSectorBreadth, getScanStatus, getStock, getStockNews, getTickers, getZoneNews, getVolumeProfile, getZoneResults, refreshZoneNews,
  getHhHlResults, getHhHlStatus, getMlPredictions, startScan,
} from "./api.js";
import { renderCards } from "./cards.js";
import { ASCENDING_VIEW_ID, HIDDEN_DETAIL_TABS } from "./channelviews.js";
import { DESC_CHANNEL_VIEW_IDS } from "./descchannel.js";
import { createDescChannelWinRate } from "./descchannelwinrate.js";
import { smallCapPbOk } from "./channelviews.js";
import { RSI, ML_TOP, ML_MIN_RSI, ML_T_RELIABLE, pbShown, CAP_FILTERS, fixed, days, NO_FUNDAMENTALS, NO_SWINGS, NO_DAILY_SWINGS, OLD_SCAN } from "./columns.js";
import { renderDashboard } from "./dashboard.js";
import { renderDetail, renderDetailMessage } from "./detail.js";
import { createEmaRibbon } from "./emaribbonwinrate.js";
import { createRrgCard } from "./rrg.js";
import { createVolumeProfileCard } from "./volumeprofilecard.js";
import { downloadCsv, exportDate, toCsv } from "./export.js";
import { NO_FILTER, activeFilters, initFilterPanel, renderActiveFilters, renderFilterGroups } from "./filters.js";
import { DASH, el, formatDate, formatDateTime, isNumber } from "./format.js";
import { renderHhHl } from "./hhhl.js";
import { MARKET_HOURS_TEXT, isMarketHours } from "./market.js";
import { renderMlRecord } from "./mlrecord.js";
import { groupBySection } from "./sections.js";
import { PATTERN_FILTERS, DAILY, START_TIMEFRAME, TF_COLUMN, withLlHh } from "./swingviews.js";
import { renderTable, sortRows } from "./table.js";
import { setUpTradingView } from "./tvlogin.js";
import { initThemeToggle } from "./theme.js";
import { LEGACY_LINKS, LIST_VIEWS } from "./views.js";
import { renderWinRate } from "./winrate.js";
import { renderMriZoneHeadline, renderMriZoneWinRate } from "./mrizonewinrate.js";
import { pbOk as mriZonePbOk } from "./mrizones.js";
import { createZoneNews } from "./zonenews.js";
import { activeColumnFilters, filterLabels, filterRows } from "./columnfilter.js";
import { openColumnMenu } from "./columnfiltermenu.js";
import { sweepFields } from "./sweepviews.js";

// The ML list writes its hint from the latest predictions, which only this file loads.
const VIEWS = LIST_VIEWS.map((view) => (view.id === "ml" ? { ...view, hintOf: mlHint } : view));
const MAX_POLL_FAILURES = 5;
const SYMBOL_LIKE = /^[A-Za-z0-9][A-Za-z0-9&.\-]*$/;
const CHIP_SCROLL_MARGIN_PX = 16;
const WIDE_LAYOUT = "(min-width: 1100px)";  // list and detail side by side; below this the detail slides over the list
const TO_TOP_AFTER_PX = 600;
const LIVE_PRICE_WARNING = `NSE trades ${MARKET_HOURS_TEXT}. Today's candle is still forming, so the scan uses the live price at this moment as today's close, not the final closing price. Entry, Wait and Valid signals for today can change by 3:30 PM: run the scan again after the close for final results.`;
const LIVE_PRICE_NOTE = "Market open: today's prices are live, not the final close.";
const STAGE_TEXT = { fundamentals: "Loading market cap and debt", prices: "Scanning prices" };

const $ = (id) => document.getElementById(id);
const dom = {
  meta: $("scan-meta"), scanButton: $("scan-button"), progress: $("progress"), progressFill: $("progress-fill"),
  progressText: $("progress-text"), notice: $("notice"), tiles: $("tiles"), cards: $("stock-cards"),
  sortSelect: $("sort-select"), detailPane: $("detail-pane"), detailClose: $("detail-close"), detailBack: $("detail-back"), scrim: $("scrim"),
  toTop: $("to-top"), confirm: $("scan-confirm"), confirmText: $("confirm-text"), confirmRun: $("confirm-run"),
  confirmCancel: $("confirm-cancel"), marketWarning: $("market-warning"), marketWarningText: $("market-warning-text"),
  searchForm: $("search-form"), searchInput: $("search-input"), tickerList: $("ticker-list"),
  listTitle: $("list-title"), listCount: $("list-count"), listHint: $("list-hint"), listWarning: $("list-warning"), listAbout: $("list-about"), aboutButton: $("about-button"), listRules: $("list-rules"), listRulesItems: $("list-rules-items"), winRate: $("win-rate"), myStocks: $("my-stocks"),
  listTabs: $("list-tabs"), listPane: document.querySelector(".list-pane"), dashboard: $("dashboard"), appbar: document.querySelector(".appbar"), bottomNav: document.querySelector(".bottom-nav"),
  pickBar: $("pick-bar"),
  table: $("stock-table"), listEmpty: $("list-empty"), detail: $("detail"), capFilter: $("cap-filter"),
  patternFilter: $("pattern-filter"), listToggle: $("list-toggle"), listToggleBox: $("list-toggle-box"), listToggleText: $("list-toggle-text"), timeframeFilter: $("timeframe-filter"), kindFilter: $("kind-filter"),
  filterButton: $("filter-button"), filterCount: $("filter-count"), filterPanel: $("filter-panel"), filterReset: $("filter-reset"),
  filterDone: $("filter-done"), activeFilters: $("active-filters"), navFilter: $("nav-filter"),
};

// The page opens on Near PV / SPV Zone, its Daily tab.
const START_VIEW = VIEWS.find((view) => view.id === "mrizone") || VIEWS[0];
let state = {
  scan: undefined,  // undefined until the first load answers; null when there is no scan yet
  progress: { running: false }, tickers: [], viewId: START_VIEW.id,
  sort: START_VIEW.sort, query: "", selected: null, capFilter: NO_FILTER, patternFilter: NO_FILTER, toggles: {}, zoneTab: "stocks",
  columnFilters: {},   // {list id: {column key: filter}}, see columnfilter.js
  timeframe: START_TIMEFRAME,
  page: "lists",   // "lists": the open list; "dashboard": the scan at a glance
};
let pollTimer = null;
let detailCleanup = null;
let detailRequest = 0;
const rrgCard = createRrgCard(getRrg, getSectorBreadth, getRrgStocks);   // sector rotation graph of the dashboard: loaded the first time it shows
const profileCard = createVolumeProfileCard(getVolumeProfile);   // Nifty hourly chart with its volume profile: loaded likewise
const dashboardCards = el("div", { class: "dash-wide rrg-stack" }, [profileCard.node, rrgCard.node]);
let dashboardOpener = null;   // the dashboard button a stock was opened from: the focus returns to it

const setState = (changes) => {
  state = { ...state, ...changes };
  render();
};
const currentView = () => VIEWS.find((view) => view.id === state.viewId);
const DASHBOARD = "dashboard";
const ALL_STOCKS = "all";   // id of the list of every stock
const onDashboard = () => state.page === DASHBOARD;
/** Chips: every list, but swing lists only for the selected timeframe (one chip per signal). */
const chipViews = () => VIEWS.filter((view) => !view.tabOf && (!view.tf || view.tf === state.timeframe));
/** The lists of one section that are shown as tabs (e.g. Wait / Entry), or null when the list has none. */
const tabViews = (view) => (view.tabGroup ? VIEWS.filter((other) => other.tabGroup === view.tabGroup && other.tabSet === view.tabSet && !other.hidden) : null);
/** The same list for another zone kind (Near PV / SPV Zone: all zones, PV, SPV), on the timeframe in use. */
const kindView = (view, kind) => VIEWS.find((other) => other.tabGroup === view.tabGroup && other.zoneTf === view.zoneTf && other.zoneKind === kind) || view;
const selectKind = (kind) => { const next = kindView(currentView(), kind); setState({ viewId: next.id, sort: next.sort }); };
/** The same signal on another timeframe, e.g. TBC Zone Entry 2h -> TBC Zone Entry 1D. */
const sibling = (view, tf) => VIEWS.find((other) => other.group === view.group && other.tf === tf) || view;
/** Current stage per ticker, { daily: {...}, twoHour: {...} } (data/hh_hl_entries.json); loaded once with the page. */
let hhhlStatus = null;
const HHHL_RANK = { "Entry 2 fired": 6, HH2: 5, "Entry 1 fired": 4, HL1: 3, HH1: 2 };
/** Today's ML scores (data/ml_predictions.json, made on the owner's machine); loaded once with the page. */
let mlData = null;
let mlError = null;
const PERCENT = 100;
const stageFields = (row) => {
  if (!hhhlStatus) return {};
  const stage = hhhlStatus.twoHour[row.ticker] || null;      // 2-hour fields have no prefix, daily ones "d1_"
  const daily = hhhlStatus.daily[row.ticker] || null;
  // noticed: the bar on which the stock first showed that stage (absent in a file written before this was recorded)
  return { hhhl_status: stage, hhhl_rank: HHHL_RANK[stage] || 0, hhhl_noticed: hhhlStatus.twoHourSince[row.ticker] || null,
    [`${DAILY}hhhl_status`]: daily, [`${DAILY}hhhl_rank`]: HHHL_RANK[daily] || 0,
    [`${DAILY}hhhl_noticed`]: hhhlStatus.dailySince[row.ticker] || null };
};
let staged = { scan: null, status: null, ml: null, news: null, rows: [] };
/** Scan rows, each with its HH/HL stage (hhhl_status, hhhl_rank) ML score (ml_score in %, ml_rank, ml_predicted_at, ml_data_date) and News Flag (news_flag, news_counts) once loaded. */
const rows = () => {
  if (!state.scan) return [];
  const news = zoneNews.flags();
  if (!hhhlStatus && !mlData && !news) return state.scan.rows;
  if (staged.scan !== state.scan || staged.status !== hhhlStatus || staged.ml !== mlData || staged.news !== news) {
    const scores = new Map((mlData ? mlData.predictions : []).map((item) => [item.ticker, item]));
    staged = { scan: state.scan, status: hhhlStatus, ml: mlData, news, rows: state.scan.rows.map((row) => {
      const scored = scores.get(row.ticker);
      const told = news ? news.get(row.ticker) : null;
      return { ...row, ...stageFields(row),
        ml_score: scored ? scored.score * PERCENT : null, ml_rank: scored ? scored.rank : null,
        ml_predicted_at: scored ? mlData.generated_at ?? null : null, ml_data_date: scored ? mlData.data_date ?? null : null,
        news_flag: told ? told.flag : null, news_counts: told ? told.counts : null };
    }) };
  }
  return staged.rows;
};
const one = (value) => (isNumber(value) ? value.toFixed(1) : DASH);
const two = (value) => (isNumber(value) ? value.toFixed(2) : DASH);
/** Hint of the ML Prediction list: what the score is, how old it is, and how such scores did in the past. */
function mlHint() {
  if (mlError) return `ML predictions not available: ${mlError}`;
  if (!mlData) return "Loading the ML predictions…";
  const { horizon, track, data_date: scoredOn } = mlData;
  const stale = state.scan && state.scan.data_date !== scoredOn
    ? ` These scores are from ${formatDate(scoredOn)}, not from the scan's day (${formatDate(state.scan.data_date)}): run python -m stock_entry.ml.predict_job again.`
    : "";
  const noEdge = track && Math.abs(track.rank_ic_t ?? 0) < ML_T_RELIABLE
    ? "So far the scores did not rank stocks better than chance: read this list as an experiment, not as a signal. " : "";
  const past = track
    ? ` Track record (${formatDate(track.from, true)} to ${formatDate(track.to, true)}, ${track.dates} test days, model trained only on earlier days): `
      + `the top ${Math.round(mlData.top_share * PERCENT)}% scores rose ${one(track.top_precision_pct)}% of the time against ${one(track.base_rate_pct)}% for all stocks, `
      + `average return after cost ${two(track.top_net_ret_pct)}% (${two(track.top_excess_ret_pct)}% against the average stock of the same day). `
      + `Rank correlation of score and return ${isNumber(track.rank_ic) ? track.rank_ic.toFixed(3) : DASH} (0 = no link, 1 = perfect). ${noEdge}`
    : " No track record saved yet. ";
  return `The ${ML_TOP} stocks with RSI above ${ML_MIN_RSI} that a ${String(mlData.model).toLowerCase()} scores highest for closing above the latest close ${horizon} sessions from now (predicted on ${formatDateTime(mlData.generated_at)} from daily bars up to ${formatDate(scoredOn)}). `
    + `It is trained on this machine on every stock's past ${horizon}-session outcomes; "Up probability" is its score, not a price target.${stale}${past}Past results do not predict future performance. Not investment advice.`;
}
/** Rows of a list before the market-cap filter. */
const viewRows = (view) => (view.rowsOf ? view.rowsOf(rows(), state.scan.data_date)
  : rows().filter((row) => view.filter(row, state.scan.data_date))).filter(pbShown);
const capMatches = (row, capId) => capId === NO_FILTER || row.cap_category === capId;
/** Rows of a list for the selected market-cap group (chip counts ignore the pattern filter). */
const capRows = (view) => viewRows(view).filter((row) => capMatches(row, state.capFilter));
/** Rows of a list for the selected market-cap group and, on Before Entry, the selected pattern. */
const rowsFor = (view) => viewRows(view).filter((row) => capMatches(row, state.capFilter)
  && (!view.patternMatch || view.patternMatch(row, state.patternFilter)) && toggleMatches(view, row) && emaRibbon.matches(view, row));
/** A list's own checkbox (view.toggle: {id, label, title, match}): ticked, only the rows it matches stay. */
function toggleMatches(view, row) {
  return !(view.toggle && state.toggles[view.toggle.id]) || view.toggle.match(row);
}
const errorText = (error) => (error instanceof Error ? error.message : "Something went wrong.");

function showNotice(text) {
  dom.notice.textContent = text || "";
  dom.notice.hidden = !text;
}

function matchesQuery(row, query) {
  const needle = query.trim().toLowerCase();
  return !needle || row.ticker.toLowerCase().includes(needle) || (row.name || "").toLowerCase().includes(needle);
}

function renderMeta() {
  const { scan, progress } = state;
  dom.scanButton.disabled = progress.running;
  dom.scanButton.textContent = progress.running ? "Scanning…" : scan ? "Run scan again" : "Run scan";
  dom.progress.hidden = !progress.running;
  if (progress.running) {
    const share = progress.total ? Math.round((progress.done / progress.total) * 100) : 0;
    dom.progressFill.style.width = `${share}%`;
    const stage = STAGE_TEXT[progress.stage] || "Scanning";
    const status = progress.total ? `${stage}: ${progress.done} of ${progress.total} stocks` : "Starting…";
    dom.progressText.textContent = isMarketHours() ? `${status} · ${LIVE_PRICE_NOTE}` : status;
  }
  dom.meta.textContent = scan === undefined ? "Loading the latest scan…" : scan
    ? `Prices up to ${formatDate(scan.data_date, true)} · scanned ${formatDateTime(scan.scanned_at)}`
    : "No scan yet. The daily scan fills this page.";
}

/** The sidebar: the lists under their section headings, each with its stock count. */
function renderTiles() {
  const { scan } = state;
  const failed = scan ? scan.failed.length : 0;
  const chip = (view) => {
    const selected = !onDashboard() && (state.viewId === view.id || currentView().tabOf === view.id);   // a tab of this section is open
    const title = view.id === "all" && failed ? `${view.hint} ${failed} returned no data.` : view.hint;
    return el("button", {
      type: "button", class: "chip", "aria-pressed": String(selected), title,
      onclick: () => selectView(view.id),
    }, [
      view.mark ? el("span", { class: `mark ${view.mark}`, "aria-hidden": "true" }) : null,
      el("span", { text: view.chip }),
      el("span", { class: "chip-count", text: `(${scan ? capRows(view).length : DASH})` }),
    ]);
  };
  const home = el("button", {
    type: "button", class: "chip chip-home", "aria-pressed": String(onDashboard()), title: "The scan at a glance: figures and charts.",
    onclick: () => setState({ page: DASHBOARD }),
  }, [el("span", { text: "Dashboard" })]);
  dom.tiles.replaceChildren(home, ...groupBySection(chipViews()).flatMap((section) => [
    el("h2", { class: "nav-section", text: section.name }), ...section.views.map(chip),
  ]));
  // Keep the selected list visible by scrolling the sidebar only (scrollIntoView could also move the page).
  const active = dom.tiles.querySelector('[aria-pressed="true"]');
  if (!active) return;
  const box = dom.tiles.getBoundingClientRect();
  const item = active.getBoundingClientRect();
  if (item.top < box.top || item.bottom > box.bottom) dom.tiles.scrollTop += item.top - box.top - CHIP_SCROLL_MARGIN_PX;
}

/** Sort picker for the card layout, where there are no column headers to click. */
function renderSortSelect(view) {
  const options = view.columns.flatMap((column) => [
    el("option", { value: `${column.key}:desc`, text: `${column.label} ↓` }),
    el("option", { value: `${column.key}:asc`, text: `${column.label} ↑` }),
  ]);
  dom.sortSelect.replaceChildren(...options);
  dom.sortSelect.value = `${state.sort.key}:${state.sort.dir}`;
}

/** The Filters panel of the current list, the pills of the filters in use and their number on the button. */
function renderFilters(view) {
  renderFilterGroups(dom, {
    view, state, rows: state.scan ? viewRows(view) : [], capMatches,
    timeframeCount: (timeframe) => capRows(sibling(view, timeframe)).length,
    kindCount: (kind) => capRows(kindView(view, kind)).filter((row) => toggleMatches(kindView(view, kind), row)).length,
    onChange: setState, onTimeframe: selectTimeframe, onKind: selectKind,
  });
  const byColumn = filterLabels(view.columns, columnFiltersOf(view)).map(({ key, label }) => ({ key: COLUMN_FILTER + key, label }));
  renderActiveFilters(dom, [...activeFilters(view, state), ...byColumn], clearFilter);
  dom.filterButton.hidden = !state.scan;
  dom.navFilter.disabled = !state.scan;
}

/** Filters of the column headers (lists with `columnFilters`), kept per list while the page is open. */
const COLUMN_FILTER = "column:";
const columnFiltersOf = (view, capPicked = state.capFilter !== NO_FILTER) => (view.columnFilters
  ? activeColumnFilters(state.columnFilters[view.id], view.defaultColumnFilters, capPicked) : {});
function setColumnFilter(view, key, filter) {
  const { [key]: old, ...others } = columnFiltersOf(view, false);
  setState({ columnFilters: { ...state.columnFilters, [view.id]: filter ? { ...others, [key]: filter } : others } });
}

/** Takes one filter off (the ✕ of its pill). */
function clearFilter(key) {
  if (key.startsWith(COLUMN_FILTER)) setColumnFilter(currentView(), key.slice(COLUMN_FILTER.length), null);
  else if (key === "timeframe") selectTimeframe(START_TIMEFRAME);
  else if (key === "cap") setState({ capFilter: NO_FILTER });
  else if (key === "pattern") setState({ patternFilter: NO_FILTER });
  else if (key === "kind") selectKind(currentView().kinds[0].id);
  else setState({ toggles: { ...state.toggles, [currentView().toggle.id]: false } });
}

/** Reset: the filters of this list back to what the page opens with (the checkbox of another list is not touched). */
function resetFilters() {
  const view = currentView();
  const next = view.tf ? sibling(view, START_TIMEFRAME) : view.zoneKind ? kindView(view, view.kinds[0].id) : view;
  const timeframe = view.tf ? { timeframe: START_TIMEFRAME, viewId: next.id, sort: next.id === view.id ? state.sort : next.sort }
    : next.id !== view.id ? { viewId: next.id, sort: next.sort } : {};
  const toggles = view.toggle ? { ...state.toggles, [view.toggle.id]: false } : state.toggles;
  setState({ capFilter: NO_FILTER, patternFilter: NO_FILTER, toggles, columnFilters: { ...state.columnFilters, [view.id]: undefined }, ...timeframe });
}

const SOURCE_NAMES = {
  tradingview: "TradingView", "tradingview-nologin": "TradingView (no login)", "tbc-csv": "TBC_all_stocks_bars.csv",
};

/** " 2-hour prices: TradingView 826." for the scan rows that carry a source. */
function sourceNote(scanRows) {
  const counts = scanRows.reduce((acc, row) => (row.swing_source
    ? { ...acc, [row.swing_source]: (acc[row.swing_source] || 0) + 1 } : acc), {});
  const parts = Object.entries(counts).map(([source, count]) => `${SOURCE_NAMES[source] || source} ${count}`);
  return parts.length ? ` 2-hour prices: ${parts.join(", ")}.` : "";
}

/** EMA Ribbon Crossover: its Win rate tab and its "My stocks" box (the names filter the list and the win rate). */
const channelWinRate = createDescChannelWinRate({ getResults: getDescChannelResults, onOpen: (ticker) => openStock(ticker), onChange: () => render() });
const emaRibbon = createEmaRibbon({ getResults: getEmaRibbonResults, onOpen: (ticker) => openStock(ticker), onChange: () => render() });

/** News tab of the Near PV / SPV Zone lists. */
const zoneNews = createZoneNews({ getNews: getZoneNews, refreshNews: refreshZoneNews, onOpen: (ticker) => openStock(ticker), onChange: () => render() });

/** Win rate of the replayed Zone Entry trades above the TBC Zone Entry lists; loaded once, on first view. */
let zoneResults = null;
let zoneResultsAsked = false;
let zoneResultsError = null;
const ZONE_TABS = [{ id: "stocks", label: "Stocks" }, { id: "winrate", label: "Win rate" }];
const HHHL_TABS = [{ id: "stocks", label: "Stocks" }, { id: "winrate", label: "Results" }];
const ML_TABS = [{ id: "stocks", label: "Stocks" }, { id: "winrate", label: "Accuracy" }];
/** Lists with a second tab beside the stocks: TBC Zone Entry (win rate), TBC Zone Entry Sequence (results)
 *  and ML Prediction (how the earlier lists did). */
const tabsOf = (view) => (view.group === "before" ? ZONE_TABS : view.group === "hhhl" ? HHHL_TABS
  : view.id === "ml" ? ML_TABS : null);
let hhhlResults = null;
let hhhlResultsAsked = false;
let hhhlResultsError = null;

/** A list's own checkbox, in sight beside its tabs (view.toggle.outside) and not in the Filters panel. */
function tabToggle(view) {
  const { id, label, title } = view.toggle;
  const box = el("input", { type: "checkbox", id: "tab-toggle-box" });
  box.checked = Boolean(state.toggles[id]);
  box.addEventListener("change", () => setState({ toggles: { ...state.toggles, [id]: box.checked } }));
  return el("label", { class: "list-toggle tab-toggle", title }, [box, el("span", { text: label })]);
}

/** Stocks / Win rate tabs of the TBC Zone Entry list: the win rate gets its own tab so the list keeps its height. */
function renderListTabs(view) {
  const lists = tabViews(view);
  if (lists) {   // tabs that are lists of their own, e.g. Wait / Entry
    dom.listTabs.hidden = false;
    dom.listPane.classList.add("zone-list");
    // Lists with a win rate (Near PV / SPV Zone) get one more tab: the win rate of the list last shown.
    const hasWinRate = Boolean(view.winRate || view.ribbonWinRate || view.channelWinRate);
    const winRate = hasWinRate && state.zoneTab === "winrate";
    const news = Boolean(view.winRate) && state.zoneTab === "news";
    dom.listPane.classList.toggle("show-win-rate", winRate || news);
    dom.listTabs.replaceChildren(...lists.map((list) => el("button", {
      type: "button", "aria-pressed": String(list.id === view.id && !winRate && !news),
      text: `${list.tabLabel} (${state.scan ? rowsFor(list).length : DASH})`,
      onclick: () => setState({ page: "lists", viewId: list.id, sort: list.sort, zoneTab: "stocks" }),
    })), ...(hasWinRate ? [el("button", {
      type: "button", "aria-pressed": String(winRate), text: view.ribbonWinRate || view.channelWinRate ? "Win rate" : `Win rate (${view.winRateLabel || view.tabLabel})`,
      onclick: () => {
        Object.values(mriZoneLoads).filter((load) => load.error).forEach((load) => { load.asked = false; load.error = null; });   // a failed load is tried again
        emaRibbon.retry();
        channelWinRate.retry();
        setState({ zoneTab: "winrate" });
      },
    })] : []), ...(view.winRate ? [el("button", {
      type: "button", "aria-pressed": String(news), text: "News", title: "Latest news of the stocks of these lists",
      onclick: () => { zoneNews.retry(); setState({ zoneTab: "news" }); },
    })] : []), ...(view.toggle && view.toggle.outside ? [tabToggle(view)] : []));
    return;
  }
  const tabs = tabsOf(view);
  const zone = Boolean(tabs);
  dom.listTabs.hidden = !zone;
  dom.listPane.classList.toggle("zone-list", zone);
  dom.listPane.classList.toggle("show-win-rate", zone && state.zoneTab === "winrate");
  if (!zone) return;
  dom.listTabs.replaceChildren(...tabs.map((tab) => el("button", {
    type: "button", "aria-pressed": String(state.zoneTab === tab.id), text: tab.label,
    onclick: () => setState({ zoneTab: tab.id }),
  })));
}

/** Results tab of the TBC Zone Entry Sequence list; the study is loaded once, on first view. */
function renderHhHlResults() {
  if (!hhhlResultsAsked) {
    hhhlResultsAsked = true;
    getHhHlResults()
      .then((data) => { hhhlResults = data; })
      .catch((error) => { hhhlResultsError = error.message; })
      .finally(() => renderZoneWinRate(currentView()));
  }
  if (hhhlResultsError) {
    dom.winRate.textContent = `TBC Zone Entry Sequence results not available: ${hhhlResultsError}`;
    return;
  }
  renderHhHl(dom.winRate, hhhlResults, (ticker) => openStock(ticker), { "2h": "2h", "1d": "Daily" }[currentView().tf]);
}

/** Win rate tab of the Near PV / SPV Zone lists; the trades are loaded once, on first view. */
const mriZoneLoads = {      // the trades of the daily zones and of the weekly ones: two files
  daily: { get: getMriZoneResults, results: null, asked: false, error: null },
  weekly: { get: getMriZoneWeeklyResults, results: null, asked: false, error: null },
};
function renderMriZoneResults(view) {
  const load = mriZoneLoads[view.winRateWeekly ? "weekly" : "daily"];
  // the Win rate tab compares the three tabs, so it needs both files; the one-line win rate only its own
  const wanted = state.zoneTab === "winrate" ? Object.values(mriZoneLoads) : [load];
  wanted.filter((item) => !item.asked).forEach((item) => {
    item.asked = true;
    item.get()
      .then((data) => { item.results = data; })
      .catch((error) => { item.error = error.message; })
      .finally(() => renderZoneWinRate(currentView()));
  });
  if (load.error) {
    dom.winRate.textContent = `Win rate not available: ${load.error}`;
    return;
  }
  const caps = new Map(rows().map((row) => [row.ticker, row.cap_category || ""]));
  const hidden = new Set(rows().filter((row) => !mriZonePbOk(row) || !pbShown(row)).map((row) => row.ticker));   // the P/B filters of the list
  const capOf = (ticker) => caps.get(ticker) || "";
  const shownOf = (ticker) => !hidden.has(ticker);
  if (state.zoneTab !== "winrate") {   // above the stocks of the tab: its win rate in one line
    renderMriZoneHeadline(dom.winRate, load.results, view.winRate, capOf, shownOf, Boolean(view.winRateInWeekly), Boolean(view.winRateWeekly),
      () => setState({ zoneTab: "winrate" }));
    return;
  }
  renderMriZoneWinRate(dom.winRate, load.results, view.winRate, (ticker) => openStock(ticker),
    capOf, shownOf, Boolean(view.winRateInWeekly), Boolean(view.winRateWeekly),
    { daily: mriZoneLoads.daily.results, weekly: mriZoneLoads.weekly.results });
}

function renderZoneWinRate(view) {
  const show = Boolean(tabsOf(view) || view.winRate || view.ribbonWinRate || view.channelWinRate) && state.zoneTab === "winrate";
  const news = Boolean(view.winRate) && state.zoneTab === "news";
  const line = Boolean(view.winRate) && !show && !news && Boolean(state.scan) && !onDashboard();   // Near PV / SPV Zone: one line above the stocks
  dom.winRate.hidden = !(show || line || news);
  dom.winRate.classList.toggle("win-rate-compact", line);
  if (news) {   // the stocks of every tab (1D and weekly) that pass the filters and the search
    const near = new Map((tabViews(view) || []).filter((list) => list.winRate).flatMap((list) => (state.scan ? rowsFor(list) : [])).map((row) => [row.ticker, row]));
    zoneNews.render(dom.winRate, [...near.values()].filter((row) => matchesQuery(row, state.query)), state.scan ? state.scan.scanned_at : null);
    return;
  }
  if (!show && !line) return;
  if (view.channelWinRate) {
    const hidden = new Set(rows().filter((row) => !smallCapPbOk(row)).map((row) => row.ticker));   // the small-cap rule of the section
    channelWinRate.render(dom.winRate, (ticker) => !hidden.has(ticker));
    return;
  }
  if (view.ribbonWinRate) {
    emaRibbon.renderWinRate(dom.winRate, rows(), state.scan ? state.scan.scanned_at : null);
    return;
  }
  if (view.winRate) {
    renderMriZoneResults(view);
    return;
  }
  if (view.group === "hhhl") {
    renderHhHlResults();
    return;
  }
  if (view.id === "ml") {
    renderMlRecord(dom.winRate, mlData, mlError, (ticker) => openStock(ticker));
    return;
  }
  if (!zoneResultsAsked) {
    zoneResultsAsked = true;
    getZoneResults()
      .then((data) => { zoneResults = data; })
      .catch((error) => { zoneResultsError = error.message; })
      .finally(() => renderZoneWinRate(currentView()));
  }
  if (zoneResultsError) {
    dom.winRate.textContent = `Win rate not available: ${zoneResultsError}`;
    return;
  }
  const caps = new Map(rows().map((row) => [row.ticker, row.cap_category || ""]));
  const hidden = new Set(rows().filter((row) => !pbShown(row)).map((row) => row.ticker));   // the P/B filter of every list
  renderWinRate(dom.winRate, zoneResults, view.tf, (ticker) => openStock(ticker), (ticker) => caps.get(ticker) || "",
    (ticker) => !hidden.has(ticker));
}

/** Stocks ticked in each list (view id -> pick keys); kept while the page is open. */
const picked = new Map();
const pickedIn = (view) => picked.get(view.id) || new Set();
const canPick = (view) => Boolean(view);   // every list can be ticked and exported
/** CSV file of a list: the date for TBC Zone Entry (as before), the date and the list id for the others. */
const exportName = (view) => (view.group === "before" ? `${exportDate()}.csv` : `${exportDate()}-${view.id}.csv`);
/** One ticked row: the ticker, plus the timeframe in the "All" list where a stock can be listed twice. */
const pickKey = (row) => (row.tf_label ? `${row.ticker}|${row.tf_label}` : row.ticker);

function setPicked(view, tickers) {
  picked.set(view.id, new Set(tickers));
  renderList();
}

function pickColumn(view) {
  return {
    key: "_pick", label: "✓", type: "pick", title: "Tick stocks to export them to CSV",
    isPicked: (row) => pickedIn(view).has(pickKey(row)),
    onToggle: (row, on) => {
      const next = new Set(pickedIn(view));
      if (on) next.add(pickKey(row)); else next.delete(pickKey(row));
      setPicked(view, next);
    },
  };
}

/** CSV fields of a list: its columns as shown (stock split into ticker and name), plus cap and timeframe. */
function exportFields(view) {
  const plain = (column) => (row) => {
    const value = row[column.key];
    if (column.type === "pattern") return value || `${row[column.llKey || "before_entry_ll"] ?? "?"} LL (other)`;
    if (column.type === "screens") return row.screens || "";
    if (column.type === "status") return row.status ?? row.entry_status ?? "";
    return value;
  };
  const fixed = [
    { label: "Ticker", value: (row) => row.ticker },
    { label: "Name", value: (row) => row.name || "" },
    { label: "Cap", value: (row) => row.cap_category || "" },
    // swing lists only: the other lists read daily bars and have no timeframe switch
    ...(view.tf ? [{ label: "Timeframe", value: (row) => row.tf_label || (view.tf === "1d" ? "1D" : "2h") }] : []),
  ];
  const taken = new Set(fixed.map((field) => field.label));   // e.g. a list that already shows a Cap column
  return [...fixed, ...view.columns
    .filter((column) => column.type !== "ticker" && column !== TF_COLUMN && !taken.has(column.label))
    .map((column) => ({ label: column.label, value: plain(column) }))];
}

function renderPickBar(view, visible) {
  dom.pickBar.hidden = !canPick(view);
  if (!canPick(view)) return;
  const inList = new Set(visible.map(pickKey));
  const chosen = visible.filter((row) => pickedIn(view).has(pickKey(row)));
  const exportRows = () => {
    const text = toCsv(chosen, exportFields(view));
    downloadCsv(exportName(view), text);
  };
  dom.pickBar.replaceChildren(
    el("button", { type: "button", text: `Select all (${visible.length})`, disabled: !visible.length,
      onclick: () => setPicked(view, [...pickedIn(view), ...inList]) }),
    el("button", { type: "button", text: "Clear", disabled: !chosen.length,
      onclick: () => setPicked(view, [...pickedIn(view)].filter((key) => !inList.has(key))) }),
    el("button", { type: "button", class: "primary", text: `Export CSV (${chosen.length})`, disabled: !chosen.length,
      title: `Save the ticked stocks as ${exportName(view)}`, onclick: exportRows }),
    el("span", { class: "pick-count dim", text: chosen.length ? `${chosen.length} selected` : "Tick stocks to export them" }),
  );
}

function renderList() {
  const view = currentView();
  if (view.winRate && state.scan) zoneNews.ensure(state.scan.scanned_at);   // Near PV / SPV Zone: the News Flag column
  renderFilters(view);
  const inView = state.scan ? rowsFor(view) : [];
  const searched = inView.filter((row) => matchesQuery(row, state.query));
  const columnFilters = columnFiltersOf(view);
  const filtering = Object.keys(columnFilters).length > 0;
  const visible = sortRows(filterRows(searched, view.columns, columnFilters), state.sort);
  dom.listTitle.textContent = view.label;
  // "About" holds what the list shows; a problem with the scan is a warning that is always on screen.
  const about = view.hintOf ? view.hintOf() : view.hint;
  const needsKey = view.needsKey || "screen_count";
  let warning = "";
  if (state.scan && rows().length && rows()[0][needsKey] === undefined) warning = OLD_SCAN;
  else if (view.usesFundamentals && state.scan && !rows().some((row) => row.fundamentals_known)) warning = NO_FUNDAMENTALS;
  else if (needsKey.endsWith("swing_bars") && rows().length && !rows().some((row) => row[needsKey] > 0)) {
    warning = view.prefix === DAILY ? NO_DAILY_SWINGS : NO_SWINGS;
  }
  dom.listHint.textContent = view.tf && view.tf !== "1d" && state.scan ? about + sourceNote(rows()) : about;
  dom.listWarning.textContent = warning.trim();
  dom.listWarning.hidden = !warning;
  dom.listRules.hidden = !view.rules;   // the Strategy Rules of a list that has rules
  dom.listRulesItems.replaceChildren(...(view.rules || []).map((rule) => el("li", { text: rule })));
  renderListTabs(view);
  emaRibbon.renderBar(dom.myStocks, view, rows(), state.scan ? state.scan.data_date : null);
  renderZoneWinRate(view);
  const shown = state.query.trim() || filtering ? `${visible.length} of ${inView.length}` : String(inView.length);
  dom.listCount.textContent = state.scan ? `· ${shown} stock${inView.length === 1 ? "" : "s"}` : "";
  renderSortSelect(view);
  const pick = canPick(view) ? pickColumn(view) : null;
  renderPickBar(view, visible);
  renderCards(dom.cards, { rows: visible, selected: state.selected, note: view.note, onSelect: (row) => openStock(row.ticker), pick });
  renderTable(dom.table, {
    rows: visible, columns: pick ? [pick, ...view.columns] : view.columns, sort: state.sort, selected: state.selected,
    onSort: (key) => setState({ sort: { key, dir: state.sort.key === key && state.sort.dir === "desc" ? "asc" : "desc" } }),
    onSelect: (row) => openStock(row.ticker),
    filter: view.columnFilters ? {
      isUsed: (key) => Boolean(columnFilters[key]),
      open: (button, column) => openColumnMenu(button, column, {
        rows: filterRows(searched, view.columns, columnFilters, column.key), filter: columnFilters[column.key],
        onApply: (filter) => setColumnFilter(view, column.key, filter), onSort: (dir) => setState({ sort: { key: column.key, dir } }),
      }),
    } : null,
  });
  let empty = "";
  if (!state.scan) empty = "Nothing to show yet. Run a scan first, or search for a single stock above.";
  else if (!inView.length) {
    const group = state.capFilter === NO_FILTER ? "" : ` (${state.capFilter} cap)`;
    empty = `No stocks in "${view.label}"${group} for ${formatDate(state.scan.data_date, true)}.${emaRibbon.filtering(view) ? ' "My stocks only" is ticked: none of your stocks is on this list.' : ""}`;
  }
  else if (!visible.length && filtering && searched.length) empty = "No stock passes the column filters. Change or remove one above.";
  else if (!visible.length) empty = `No match for "${state.query.trim()}" in this list. Press Enter to open it directly.`;
  dom.listEmpty.textContent = empty;
  dom.listEmpty.hidden = !empty;
  dom.table.hidden = Boolean(empty) && !(filtering && searched.length);   // the headers stay, to change their filters
  dom.cards.hidden = Boolean(empty);
}

/** The dashboard takes the place of the list; the stock detail opens beside or over it as it does for a list. */
function renderPage() {
  const shown = onDashboard();
  dom.listPane.hidden = shown;
  dom.dashboard.hidden = !shown;
  if (!shown) return;
  dom.listTitle.textContent = "Dashboard";   // the app bar of a phone shows this name
  dom.listCount.textContent = "";
  dom.navFilter.disabled = true;             // the filters belong to a list
  const scope = state.capFilter === NO_FILTER ? "" : `${state.capFilter} cap only`;
  renderDashboard(dom.dashboard, {
    loading: state.scan === undefined, scanId: state.scan ? state.scan.scanned_at : "",
    rows: state.scan ? capRows(VIEWS.find((view) => view.id === ALL_STOCKS)) : null,   // the stocks of the "All" list
    lists: state.scan ? chipViews().filter((view) => view.id !== ALL_STOCKS).map((view) => ({ id: view.id, name: view.chip, count: capRows(view).length })) : [],
    dataDate: state.scan ? state.scan.data_date : null, scope, extra: dashboardCards,
    onOpenList: selectView, onOpenStock: openStock,
  });
  profileCard.show();
  rrgCard.show();
}

function render() {
  renderMeta();
  renderTiles();
  renderList();
  renderPage();
}

/** Phones: the stock detail covers the screen. Tablets: it is a panel on the right, over the list. */
function setSheetOpen(open) {
  const isSheet = !window.matchMedia(WIDE_LAYOUT).matches;
  const covers = open && isSheet;
  const wasOpen = document.body.classList.contains("sheet-open");
  document.body.classList.toggle("sheet-open", covers);
  dom.scrim.hidden = !covers;
  // What the detail covers is out of reach of the keyboard and of screen readers while it is open.
  [dom.listPane, dom.dashboard, dom.appbar, dom.bottomNav].forEach((node) => { node.inert = covers; });
  if (covers) dom.detailPane.scrollTop = 0;
  if (covers && wasOpen) dom.detailBack.focus({ preventScroll: true });   // no slide-in to wait for (see init)
}

/** Wide screens: the list uses the full width until a stock is opened, then splits with the detail. */
function setDetailShown(shown) {
  document.body.classList.toggle("has-detail", shown);
}

function closeSheet() {
  setSheetOpen(false);
  setDetailShown(false);  // in every layout, so widening the window later does not bring back a stale detail
  if (window.matchMedia(WIDE_LAYOUT).matches) {
    detailRequest += 1;  // a detail still loading must not reopen the pane
    if (detailCleanup) detailCleanup();
    detailCleanup = null;
    history.replaceState(null, "", location.pathname + location.search);
    setState({ selected: null });
  }
  // Back to where the stock was opened from: its card on phones, its table row from tablets up (one of the two is hidden).
  const origin = [dom.cards.querySelector('[aria-pressed="true"]'), dom.table.querySelector('tr[aria-selected="true"]')]
    .find((node) => node && node.offsetParent !== null);
  const back = dashboardOpener && dashboardOpener.isConnected ? dashboardOpener : origin;   // opened from the dashboard: its button
  dashboardOpener = null;
  if (back) back.focus({ preventScroll: true });
}

function watchScroll() {
  const update = () => { dom.toTop.hidden = window.scrollY < TO_TOP_AFTER_PX; };
  window.addEventListener("scroll", update, { passive: true });
  dom.toTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  update();
}

function selectView(viewId) {
  // a list opened from the side bar or the dashboard shows its stocks, not the win-rate tab of the list before
  setState({ page: "lists", viewId, sort: VIEWS.find((view) => view.id === viewId).sort, zoneTab: "stocks" });
}

/** Switch swing lists between 2-hour and daily bars; stays on the same signal. */
function selectTimeframe(timeframe) {
  const view = currentView();
  const next = view.tf ? sibling(view, timeframe) : view;
  setState({ timeframe, viewId: next.id, sort: next.id === view.id ? state.sort : next.sort });
}

async function openStock(symbol, opener = null) {
  dashboardOpener = opener;   // given by the dashboard: the button the focus returns to on close
  const request = ++detailRequest;
  if (detailCleanup) detailCleanup();
  detailCleanup = null;
  setState({ selected: symbol });
  renderDetailMessage(dom.detail, `Loading ${symbol}…`);
  setDetailShown(true);
  setSheetOpen(true);
  try {
    const detail = await getStock(symbol);
    if (request !== detailRequest) return;  // a newer click won
    // opened from the 2-hour Ascending list: the daily swings are left out
    // the liquidity sweep fields live in the scan row, not in the detail the server builds from the bars
    const scanRow = rows().find((row) => row.ticker === detail.summary.ticker);
    detailCleanup = renderDetail(dom.detail, { ...detail, summary: { ...sweepFields(scanRow), ...detail.summary } }, { hiddenTabs: HIDDEN_DETAIL_TABS[state.viewId] || [], twoHourChannel: state.viewId === ASCENDING_VIEW_ID, descChannel: DESC_CHANNEL_VIEW_IDS.includes(state.viewId), getNews: getStockNews });
    setState({ selected: detail.summary.ticker });
    history.replaceState(null, "", `#${encodeURIComponent(detail.summary.ticker)}`);  // bookmarkable
  } catch (error) {
    if (request === detailRequest) renderDetailMessage(dom.detail, errorText(error));
  }
}

/** Resolve typed text to one symbol: exact symbol, else the only name match, else the text itself. */
function resolveQuery(text) {
  const query = text.trim();
  const upper = query.toUpperCase();
  const known = [...state.tickers, ...rows()];
  const exact = known.find((item) => item.ticker === upper || item.ticker.split(".")[0] === upper);
  if (exact) return exact.ticker;
  const matches = [...new Set(known.filter((item) => matchesQuery(item, query)).map((item) => item.ticker))];
  if (matches.length === 1) return matches[0];
  if (SYMBOL_LIKE.test(query)) return upper;
  return null;
}

function onSearchSubmit(event) {
  event.preventDefault();
  const text = dom.searchInput.value;
  if (!text.trim()) return;
  const symbol = resolveQuery(text);
  if (symbol) {
    showNotice("");
    openStock(symbol);
  } else {
    showNotice(`"${text.trim()}" matches several stocks or is not a symbol. Pick one from the list or type its symbol, e.g. TCS.`);
  }
}

async function refreshScan() {
  const data = await getScan();
  setState({ scan: withLlHh(data.scan), progress: data.progress });
  return data.progress;
}

function stopPolling() {
  clearInterval(pollTimer);
  pollTimer = null;
}

function startPolling() {
  if (pollTimer) return;
  let failures = 0;
  pollTimer = setInterval(async () => {
    try {
      const { progress } = await getScanStatus();
      failures = 0;
      if (progress.running) {
        setState({ progress });
        return;
      }
      stopPolling();
      await refreshScan();
      showNotice(progress.error ? `Scan failed: ${progress.error}` : "");
    } catch (error) {
      failures += 1;
      if (failures < MAX_POLL_FAILURES) return;  // a single dropped request must not end the progress view
      stopPolling();
      setState({ progress: { running: false } });
      showNotice(errorText(error));
    }
  }, POLL_MS);
}

/** Ask before scanning; during NSE hours also warn that today's close is a live price. */
function openScanConfirm() {
  const total = state.tickers.length || rows().length;
  dom.confirmText.textContent = `This downloads fresh daily prices for ${total ? `all ${total} stocks` : "every stock"} from Yahoo Finance and takes a few minutes. Everyone using the app will see the new results.`;
  const live = isMarketHours();
  dom.marketWarning.hidden = !live;
  dom.marketWarningText.textContent = live ? LIVE_PRICE_WARNING : "";
  dom.confirmRun.textContent = live ? "Scan with live prices" : "Run scan";
  dom.confirm.hidden = false;
  document.body.classList.add("modal-open");
  dom.confirmCancel.focus();
}

function closeScanConfirm() {
  dom.confirm.hidden = true;
  document.body.classList.remove("modal-open");
  dom.scanButton.focus();
}

async function onScanClick() {
  closeScanConfirm();
  showNotice("");
  try {
    const { progress } = await startScan();
    setState({ progress });
    startPolling();
  } catch (error) {
    showNotice(errorText(error));
    await resumeIfScanning();
  }
}

/** If the server is already scanning (e.g. "already running" reply), show its progress again. */
async function resumeIfScanning() {
  try {
    const { progress } = await getScanStatus();
    if (!progress.running) return;
    setState({ progress });
    startPolling();
  } catch (error) {
    // Server unreachable: the notice from the failed click already says so.
  }
}

async function loadTickers() {
  try {
    const tickers = await getTickers();
    state = { ...state, tickers };
    dom.tickerList.replaceChildren(...tickers.map((item) => el("option", { value: item.ticker, label: item.name })));
  } catch (error) {
    showNotice(errorText(error));  // search by exact symbol still works without the list
  }
}

async function init() {
  const tradingView = setUpTradingView({ showNotice, errorText });
  dom.scanButton.addEventListener("click", openScanConfirm);
  dom.confirmRun.addEventListener("click", onScanClick);
  dom.confirmCancel.addEventListener("click", closeScanConfirm);
  dom.confirm.addEventListener("click", (event) => { if (event.target === dom.confirm) closeScanConfirm(); });
  dom.searchForm.addEventListener("submit", onSearchSubmit);
  dom.searchInput.addEventListener("input", () => setState({ query: dom.searchInput.value }));
  dom.sortSelect.addEventListener("change", () => {
    const [key, dir] = dom.sortSelect.value.split(":");
    setState({ sort: { key, dir } });
  });
  const filterPanel = initFilterPanel({ panel: dom.filterPanel, buttons: [dom.filterButton, dom.navFilter], done: dom.filterDone });
  dom.filterReset.addEventListener("click", resetFilters);
  dom.detailClose.addEventListener("click", closeSheet);
  dom.detailBack.addEventListener("click", closeSheet);
  // Once the detail has slid in, the way back is the first thing a keyboard reaches (it cannot take the focus while it slides).
  dom.detailPane.addEventListener("transitionend", (event) => {
    const slidIn = event.target === dom.detailPane && event.propertyName === "transform" && document.body.classList.contains("sheet-open");
    if (slidIn && !dom.detailPane.contains(document.activeElement)) dom.detailBack.focus({ preventScroll: true });
  });
  dom.scrim.addEventListener("click", closeSheet);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    // The full-screen chart and an open info box close themselves: this Escape is theirs, not the detail's.
    if (document.body.classList.contains("chart-full-open") || document.querySelector(".info-tip")) return;
    if (tradingView.isOpen()) tradingView.close();
    else if (!dom.confirm.hidden) closeScanConfirm();
    else if (filterPanel.close()) return;
    else if (document.body.classList.contains("sheet-open") || document.body.classList.contains("has-detail")) closeSheet();
  }, true);   // capture: before the chart and the info box take the same key
  window.matchMedia(WIDE_LAYOUT).addEventListener("change", (event) => {
    if (event.matches) setSheetOpen(false);  // rotated / resized to the side-by-side layout
  });
  watchScroll();
  dom.aboutButton.addEventListener("click", () => {
    dom.listAbout.hidden = !dom.listAbout.hidden;
    dom.aboutButton.setAttribute("aria-expanded", String(!dom.listAbout.hidden));
  });
  // Bookmarkable lists, e.g. /?list=screen&cap=Large opens TBC 5-Day Breakout for large caps.
  const params = new URLSearchParams(location.search);
  const legacy = LEGACY_LINKS[params.get("list")] || {};
  const listId = legacy.list || params.get("list");
  const linkedView = VIEWS.find((view) => view.id === listId);
  const linkedCap = CAP_FILTERS.find((cap) => cap.id === params.get("cap"));
  const linkedPattern = PATTERN_FILTERS.find((option) => option.id === (legacy.pattern || params.get("pattern")));
  if (params.get("list") === DASHBOARD) state = { ...state, page: DASHBOARD };   // /?list=dashboard
  if (linkedView) state = { ...state, viewId: linkedView.id, sort: linkedView.sort, timeframe: linkedView.tf || state.timeframe };
  if (linkedPattern) state = { ...state, patternFilter: linkedPattern.id };
  if (linkedCap) state = { ...state, capFilter: linkedCap.id };
  render();
  // HH/HL stages for the "TBC Zone Entry Sequence" list; the page works without them (the list is then empty)
  getHhHlStatus().then((data) => { hhhlStatus = {
    daily: data.status || {}, twoHour: data.status_2h || {}, dailySince: data.status_since || {}, twoHourSince: data.status_2h_since || {},
  }; render(); })
    .catch(() => { hhhlStatus = null; });
  // ML scores for the "ML Prediction" list; the page works without them (the list is then empty)
  getMlPredictions().then((data) => { mlData = data; render(); })
    .catch((error) => { mlError = error.message; render(); });
  try {
    const progress = await refreshScan();
    if (progress.running) startPolling();
  } catch (error) {
    state = { ...state, scan: null };  // stop showing "Loading…" on later renders
    dom.meta.textContent = "Could not load the scan.";
    showNotice(errorText(error));
  }
  await loadTickers();
  let linked = "";
  try {
    linked = decodeURIComponent(location.hash.slice(1));
  } catch (error) {
    linked = "";  // malformed #fragment: just open the page without a stock
  }
  if (SYMBOL_LIKE.test(linked)) openStock(linked.toUpperCase());  // page opened from a bookmark like /#TCS.NS
}

initThemeToggle(document.getElementById("theme-button"));
init();
