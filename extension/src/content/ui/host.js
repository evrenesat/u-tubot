/**
 * The u·tubot host: one element with a closed shadow root, mounted as the first child of the anchor it is given.
 * The page cannot reach inside it. When the page removes the host, a MutationObserver puts it back, at most once
 * per 250 ms. The collapsed or expanded choice is kept in the page's sessionStorage under one key that holds only
 * a boolean. The DOM is built with textContent only.
 */
import styles from "./styles.css";

const HOST_TAG = "utubot-host";
const STATE_KEY = "utubot.host.collapsed";
const RESTORE_MS = 250;

let host = null;
let anchor = null;
let bodyElement = null;
let chevron = null;
let anchorObserver = null;
let darkObserver = null;
let restoreTimer = null;

function element(name, className, text) {
  const node = document.createElement(name);

  if (className) {
    node.className = className;
  }

  if (text !== undefined) {
    node.textContent = text;
  }

  return node;
}

function readCollapsed() {
  return sessionStorage.getItem(STATE_KEY) !== "false";
}

function writeCollapsed(collapsed) {
  sessionStorage.setItem(STATE_KEY, collapsed ? "true" : "false");
}

function applyCollapsed(collapsed) {
  bodyElement.toggleAttribute("hidden", collapsed);
  chevron.setAttribute("aria-expanded", collapsed ? "false" : "true");
  chevron.textContent = collapsed ? "▸" : "▾";
}

function syncDark() {
  if (host) {
    host.toggleAttribute("dark", document.documentElement.hasAttribute("dark"));
  }
}

function applyStyles(shadow) {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(styles);

  try {
    if (Array.isArray(shadow.adoptedStyleSheets)) {
      shadow.adoptedStyleSheets = [sheet];
      return;
    }
  } catch (error) {
    // Firefox keeps adoptedStyleSheets out of content scripts (Xray wrapper); the style element covers that.
  }

  const style = document.createElement("style");
  style.textContent = styles;
  shadow.append(style);
}

function build() {
  host = document.createElement(HOST_TAG);
  const shadow = host.attachShadow({ mode: "closed" });
  applyStyles(shadow);

  const bar = element("div", "bar");
  const symbol = element("span", "symbol");
  symbol.append(element("span", "symbol-play"));
  const name = element("span", "name", "u·tubot");
  const summarize = element("button", "summarize", "Summarize");
  summarize.type = "button";

  chevron = element("button", "chevron");
  chevron.type = "button";
  chevron.setAttribute("aria-label", "Toggle summary");
  chevron.addEventListener("click", () => {
    const collapsed = !readCollapsed();
    writeCollapsed(collapsed);
    applyCollapsed(collapsed);
  });

  bar.append(symbol, name, summarize, chevron);

  bodyElement = element("div", "body");
  bodyElement.append(element("p", "hint", "Summaries will appear here."));

  shadow.append(bar, bodyElement);
}

function restore() {
  restoreTimer = null;

  if (!host || !anchor || host.parentNode === anchor) {
    return;
  }

  anchor.prepend(host);
}

function scheduleRestore() {
  if (restoreTimer !== null) {
    return;
  }

  restoreTimer = setTimeout(restore, RESTORE_MS);
}

function onAnchorChanged() {
  if (host && anchor && host.parentNode !== anchor) {
    scheduleRestore();
  }
}

export function mount(anchorElement) {
  if (host) {
    unmount();
  }

  anchor = anchorElement;
  build();

  const collapsed = readCollapsed();
  writeCollapsed(collapsed);
  applyCollapsed(collapsed);
  syncDark();

  anchor.prepend(host);

  anchorObserver = new MutationObserver(onAnchorChanged);
  anchorObserver.observe(anchor, { childList: true });
  darkObserver = new MutationObserver(syncDark);
  darkObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["dark"] });

  return host;
}

/**
 * The element the panel body is drawn into (`view.js`): the host's body inside the shadow root, or null while the
 * host is not mounted. The page still cannot reach it — the shadow root is closed.
 */
export function viewRoot() {
  return bodyElement;
}

export function unmount() {
  if (anchorObserver) {
    anchorObserver.disconnect();
    anchorObserver = null;
  }

  if (darkObserver) {
    darkObserver.disconnect();
    darkObserver = null;
  }

  if (restoreTimer !== null) {
    clearTimeout(restoreTimer);
    restoreTimer = null;
  }

  if (host) {
    host.remove();
  }

  host = null;
  anchor = null;
  bodyElement = null;
  chevron = null;
}