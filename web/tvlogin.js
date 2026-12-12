/** TradingView login (local app only): the button of the app bar and its dialog. */
import { TV_LOGIN_AVAILABLE, getTradingView, signInTradingView, signOutTradingView } from "./api.js";

const $ = (id) => document.getElementById(id);
const dom = {
  tvButton: $("tv-button"), tvDialog: $("tv-dialog"), tvForm: $("tv-form"), tvStatus: $("tv-status"),
  tvUsername: $("tv-username"), tvPassword: $("tv-password"), tvError: $("tv-error"), tvCancel: $("tv-cancel"),
  tvSubmit: $("tv-submit"), tvSignout: $("tv-signout"), tvCheck: $("tv-check"),
};
// Given by the page in setUpTradingView: its notice line and its wording of an error.
let showNotice = () => {};
let errorText = (error) => (error instanceof Error ? error.message : "Something went wrong.");

function tvStatusText(status) {
  if (!status.configured) return "Not signed in: 2-hour lists stay empty until you sign in and run a scan.";
  const who = status.username ? ` as ${status.username}` : "";
  const from = status.origin === "env" ? " (from TV_USERNAME / TV_PASSWORD)" : "";
  if (status.signed_in === false) return `TradingView did not accept the login${who}${from}. Sign in again.`;
  if (status.signed_in === null) return `Login set${who}${from}; it is checked on the next scan.`;
  return `Signed in${who}${from}.`;
}

function renderTvButton(status) {
  dom.tvCheck.hidden = !(status.configured && status.signed_in !== false);
  dom.tvButton.title = tvStatusText(status);
}

function showTvError(text) {
  dom.tvError.textContent = text || "";
  dom.tvError.hidden = !text;
}

async function openTvDialog() {
  showTvError("");
  dom.tvPassword.value = "";
  dom.tvDialog.hidden = false;
  document.body.classList.add("modal-open");
  dom.tvStatus.textContent = "Checking…";
  try {
    const status = await getTradingView();
    dom.tvStatus.textContent = tvStatusText(status);
    dom.tvSignout.hidden = !status.configured;
    if (status.username && !dom.tvUsername.value) dom.tvUsername.value = status.username;
  } catch (error) {
    dom.tvStatus.textContent = errorText(error);
  }
  (dom.tvUsername.value ? dom.tvPassword : dom.tvUsername).focus();
}

function closeTvDialog() {
  dom.tvPassword.value = "";  // never keep the password in the page longer than the request
  dom.tvDialog.hidden = true;
  document.body.classList.remove("modal-open");
  dom.tvButton.focus();
}

async function onTvSubmit(event) {
  event.preventDefault();
  const username = dom.tvUsername.value.trim();
  const password = dom.tvPassword.value;
  if (!username || !password) {
    showTvError("Type your TradingView username and password.");
    return;
  }
  showTvError("");
  dom.tvSubmit.disabled = true;
  dom.tvSubmit.textContent = "Signing in…";
  try {
    const status = await signInTradingView(username, password);
    renderTvButton(status);
    closeTvDialog();
    showNotice(`${tvStatusText(status)} Run a new scan to load 2-hour data from TradingView.`);
  } catch (error) {
    showTvError(errorText(error));
  } finally {
    dom.tvPassword.value = "";
    dom.tvSubmit.disabled = false;
    dom.tvSubmit.textContent = "Sign in";
  }
}

async function onTvSignOut() {
  try {
    const status = await signOutTradingView();
    renderTvButton(status);
    closeTvDialog();
    showNotice("Signed out of TradingView. New scans will have no 2-hour data until you sign in again.");
  } catch (error) {
    showTvError(errorText(error));
  }
}

/**
 * Wires the TradingView button and its dialog.
 * @param {{ showNotice: (text: string) => void, errorText: (error: unknown) => string }} page what the dialog needs of the page
 * @returns {{ isOpen: () => boolean, close: () => void }} for the page's Escape key
 */
export function setUpTradingView(page) {
  const control = { isOpen: () => !dom.tvDialog.hidden, close: closeTvDialog };
  if (!TV_LOGIN_AVAILABLE) return control;  // the live site takes its login from the Streamlit secrets
  showNotice = page.showNotice;
  errorText = page.errorText;
  dom.tvButton.hidden = false;
  dom.tvButton.addEventListener("click", openTvDialog);
  dom.tvForm.addEventListener("submit", onTvSubmit);
  dom.tvCancel.addEventListener("click", closeTvDialog);
  dom.tvSignout.addEventListener("click", onTvSignOut);
  dom.tvDialog.addEventListener("click", (event) => { if (event.target === dom.tvDialog) closeTvDialog(); });
  // A failure here is not shown: the button still opens the dialog, which shows the error.
  getTradingView().then(renderTvButton).catch(() => {});
  return control;
}
