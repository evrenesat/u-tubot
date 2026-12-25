/**
 * The u·tubot host: one element with a closed shadow root, mounted as the first child of the anchor it is given.
 * The page cannot reach inside it. When the page removes the host, a MutationObserver puts it back, at most once
 * per 250 ms, resolving the anchor again through the site layer's resolver. The collapsed or expanded choice is
 * kept in the page's sessionStorage under one key that holds only a boolean. The DOM is built with textContent only.
 * Every timer and observer checks that the extension context is alive first. When the context is gone the host is
 * orphaned: its watchers come down, the host stays where it is, and the onOrphaned listener draws what the viewer
 * must do (the "u·tubot was updated" line with its Reload button); `unmount()` is the caller's own decision to take
 * the panel off the page.
 */
import styles from "./styles.css";
import { api } from "../../shared/api.js";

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
let anchorResolver = null;
let orphanListener = null;
let summarizeListener = null;
let orphaned = false;

function alive() {
  try {
    return Boolean(api?.runtime?.id);
  } catch (error) {
    return false;
  }
}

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
  summarize.addEventListener("click", (event) => {
    if (event?.isTrusted === false) {
      return;
    }

    if (!alive()) {
      handleOrphan();
      return;
    }

    expand();

    if (summarizeListener) {
      summarizeListener();
    }
  });

  chevron = element("button", "chevron");
  chevron.type = "button";
  chevron.setAttribute("aria-label", "Toggle summary");
  chevron.addEventListener("click", () => {
    if (!alive()) {
      handleOrphan();
      return;
    }

    const collapsed = !readCollapsed();
    writeCollapsed(collapsed);
    applyCollapsed(collapsed);
  });

  bar.append(symbol, name, summarize, chevron);

  bodyElement = element("div", "body");
  bodyElement.append(element("p", "hint", "Summaries will appear here."));

  shadow.append(bar, bodyElement);
}

function handleOrphan() {
  if (orphaned) {
    return;
  }

  orphaned = true;

  const listener = orphanListener;
  stopWatchers();

  if (listener) {
    try {
      listener();
    } catch (error) {
      // The caller's listener failure stays inside the content script.
    }
  }
}

function stopWatchers() {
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
}

function attach(target) {
  if (!host || !target) {
    return;
  }

  if (target !== anchor) {
    if (anchorObserver) {
      anchorObserver.disconnect();
      anchorObserver = null;
    }

    anchor = target;
    anchorObserver = new MutationObserver(onAnchorChanged);
    anchorObserver.observe(anchor, { childList: true });
  }

  if (host.parentNode !== anchor) {
    anchor.prepend(host);
  }
}

function restore() {
  restoreTimer = null;

  if (!alive()) {
    handleOrphan();
    return;
  }

  if (!host || !anchor || host.parentNode === anchor) {
    return;
  }

  let resolved = anchor;

  try {
    resolved = anchorResolver ? anchorResolver() : anchor;
  } catch (error) {
    // The site layer logs and turns the panel off itself; the host stays unmounted here.
    return;
  }

  Promise.resolve(resolved).then(
    (target) => {
      if (!alive()) {
        handleOrphan();
        return;
      }

      attach(target);
    },
    () => {
      if (!alive()) {
        handleOrphan();
      }
    },
  );
}

function scheduleRestore() {
  if (restoreTimer !== null) {
    return;
  }

  restoreTimer = setTimeout(() => {
    if (!alive()) {
      handleOrphan();
      return;
    }

    restore();
  }, RESTORE_MS);
}

function onAnchorChanged() {
  if (!alive()) {
    handleOrphan();
    return;
  }

  if (host && anchor && host.parentNode !== anchor) {
    scheduleRestore();
  }
}

function onDarkChanged() {
  if (!alive()) {
    handleOrphan();
    return;
  }

  syncDark();
}

export function mount(anchorElement, options = {}) {
  if (host) {
    unmount();
  }

  anchor = anchorElement;
  anchorResolver = options.resolveAnchor ?? null;
  orphanListener = options.onOrphaned ?? null;
  summarizeListener = options.onSummarize ?? null;
  orphaned = false;
  build();

  const collapsed = readCollapsed();
  writeCollapsed(collapsed);
  applyCollapsed(collapsed);
  syncDark();

  anchor.prepend(host);

  anchorObserver = new MutationObserver(onAnchorChanged);
  anchorObserver.observe(anchor, { childList: true });
  darkObserver = new MutationObserver(onDarkChanged);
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

/**
 * Open the panel body (the Summarize button does it, so the answer is in view). Reports whether it applied: while
 * the host is not mounted there is nothing to open, and the caller must keep its one-shot for the next mount.
 */
export function expand() {
  if (!host) {
    return false;
  }

  writeCollapsed(false);
  applyCollapsed(false);
  return true;
}

/** Show the collapsed bar again (a new video starts with its bar closed). */
export function collapse() {
  if (!host) {
    return;
  }

  writeCollapsed(true);
  applyCollapsed(true);
}

export function unmount() {
  stopWatchers();

  if (host) {
    host.remove();
  }

  host = null;
  anchor = null;
  bodyElement = null;
  chevron = null;
  anchorResolver = null;
  orphanListener = null;
  summarizeListener = null;
  orphaned = false;
}
