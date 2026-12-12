/** App shell: the lists drawer, the phone search bar and the "More" menu.
 *  Layout only: app.js owns the data and fills the elements this file shows and hides. */

const WIDE_LAYOUT = "(min-width: 1100px)";  // from here the sidebar is always on screen
const PHONE_LAYOUT = "(max-width: 699px)";  // only here: the bottom bar, its menu and the folded search
const DRAWER = "drawer-open";
const MORE = "more-open";
const SEARCHING = "searching";
const COLLAPSED = "side-collapsed";  // wide screens: the sidebar is folded away and the list takes its room
const COLLAPSED_KEY = "stock-entry-sidebar-collapsed";

const $ = (id) => document.getElementById(id);
const dom = {
  menuButton: $("menu-button"), navLists: $("nav-lists"), navSearch: $("nav-search"), navMore: $("nav-more"),
  searchOpen: $("search-open"), searchClose: $("search-close"), searchForm: $("search-form"), searchInput: $("search-input"),
  scrim: $("shell-scrim"), tiles: $("tiles"), actions: $("topbar-actions"),
  appbarTitle: $("appbar-title"), listTitle: $("list-title"), listCount: $("list-count"),
};
const body = document.body;
const isOpen = (name) => body.classList.contains(name);
let opener = null;  // the button that opened the drawer or the menu: focus goes back to it on close

const isWide = () => window.matchMedia(WIDE_LAYOUT).matches;

/** The choice survives a reload. Storage can be blocked (private mode, an embedded frame): then it lasts for the visit. */
function readCollapsed() {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch (error) {
    return false;
  }
}

function saveCollapsed(collapsed) {
  try {
    window.localStorage.setItem(COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch (error) {
    // Not saved: the sidebar still folds for this visit.
  }
}

/** The menu button says what a click does: fold or show the sidebar on wide screens, open the drawer below. */
function syncMenuButton() {
  const shown = isWide() ? !isOpen(COLLAPSED) : isOpen(DRAWER);
  dom.menuButton.setAttribute("aria-expanded", String(shown));
  const label = !isWide() ? "Open the lists" : shown ? "Hide the lists" : "Show the lists";
  dom.menuButton.setAttribute("aria-label", label);
  dom.menuButton.title = isWide() ? label : "";
}

function setCollapsed(collapsed) {
  body.classList.toggle(COLLAPSED, collapsed);
  saveCollapsed(collapsed);
  syncMenuButton();
}

/** Shows or hides the drawer and the menu; the scrim is up while either is open. */
function setOverlays({ drawer = false, more = false } = {}) {
  body.classList.toggle(DRAWER, drawer);
  body.classList.toggle(MORE, more);
  dom.scrim.hidden = !(drawer || more);
  dom.navLists.setAttribute("aria-expanded", String(drawer));
  syncMenuButton();
  dom.navMore.setAttribute("aria-expanded", String(more));
}

/** Closes the drawer and the menu, and puts the focus back on the button that opened them. */
function closeOverlays() {
  setOverlays();
  if (opener) opener.focus({ preventScroll: true });
  opener = null;
}

function openDrawer(event) {
  opener = event.currentTarget;
  setOverlays({ drawer: true });
  const current = dom.tiles.querySelector('[aria-pressed="true"]') || dom.tiles.querySelector("button");
  if (current) current.focus({ preventScroll: true });
}

function setSearching(on) {
  body.classList.toggle(SEARCHING, on);
  if (on) dom.searchInput.focus();
}

/** The app bar of a phone shows the name and the count of the open list. */
function mirrorListTitle() {
  const update = () => {
    dom.appbarTitle.textContent = [dom.listTitle.textContent, dom.listCount.textContent].filter(Boolean).join(" ");
  };
  const observer = new MutationObserver(update);
  [dom.listTitle, dom.listCount].forEach((node) => observer.observe(node, { childList: true, characterData: true, subtree: true }));
  update();
}

function init() {
  const missing = Object.entries(dom).filter(([, node]) => !node).map(([name]) => name);
  if (missing.length) {
    console.error(`App shell: elements missing from the page: ${missing.join(", ")}`);
    return;
  }
  body.classList.toggle(COLLAPSED, readCollapsed());
  syncMenuButton();
  dom.menuButton.addEventListener("click", (event) => (isWide() ? setCollapsed(!isOpen(COLLAPSED)) : openDrawer(event)));
  dom.navLists.addEventListener("click", (event) => (isOpen(DRAWER) ? closeOverlays() : openDrawer(event)));
  dom.navMore.addEventListener("click", () => {
    if (isOpen(MORE)) { closeOverlays(); return; }
    opener = dom.navMore;
    setOverlays({ more: true });
    const first = dom.actions.querySelector("button:not([hidden])");
    if (first) first.focus({ preventScroll: true });
  });
  dom.scrim.addEventListener("click", closeOverlays);
  // Picking a list, or an action of the menu, closes what it was picked from.
  dom.tiles.addEventListener("click", (event) => { if (event.target.closest("button")) setOverlays(); });
  dom.actions.addEventListener("click", (event) => { if (event.target.closest("button")) setOverlays(); });

  dom.searchOpen.addEventListener("click", () => setSearching(true));
  dom.navSearch.addEventListener("click", () => { setOverlays(); setSearching(true); });
  dom.searchClose.addEventListener("click", () => setSearching(false));
  dom.searchForm.addEventListener("submit", () => setSearching(false));

  // Registered before app.js: Escape closes the drawer or the menu first, and only then the stock detail.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (isOpen(DRAWER) || isOpen(MORE)) closeOverlays();
    else if (isOpen(SEARCHING)) setSearching(false);
    else return;
    event.stopImmediatePropagation();  // one Escape closes one thing
  }, true);   // capture, like the listener of app.js, so this one (added first) still runs first
  // Resized or rotated into another layout: nothing of the old one stays open.
  const reset = () => { opener = null; setOverlays(); setSearching(false); };
  [WIDE_LAYOUT, PHONE_LAYOUT].forEach((query) => window.matchMedia(query).addEventListener("change", reset));
  mirrorListTitle();
}

init();
