/**
 * The toolbar popup: the summary of the YouTube video in the active tab (short glance and long Summary with the
 * prompt list), the setup/permission notices and the page diagnostics. It never calls the backend itself; every
 * request goes through the background as a named message.
 */
import { hasOrigins, requestOrigins } from "../background/permissions.js";
import { createSummaryPanelController } from "../content/ui/panel.js";
import { diagnosticsLines } from "../content/site.js";
import { activeTab, isExtensionContextAlive, openOptionsPage, sendMessage, sendTabMessage } from "../shared/api.js";
import { YOUTUBE_ORIGINS } from "../shared/messages.js";
import { createSummarySource } from "../shared/summarysource.js";

const DEFAULT_SETTINGS = { auto_scroll_speed: 45 };

function element(tag, className = null, text = null) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== null) {
    node.textContent = text;
  }
  return node;
}

function button(parent, label, onClick) {
  const node = element("button", "utubot-button", label);
  node.type = "button";
  node.addEventListener("click", onClick);
  parent.append(node);
  return node;
}

function brand() {
  const wrap = element("span", "utubot-brand");
  wrap.append(element("span", "utubot-mark"));
  wrap.append(element("span", null, "u·tubot"));
  return wrap;
}

export function renderPopup(target) {
  const view = element("div", "utubot-popup-view");
  target.replaceChildren(view);

  function header() {
    const headerNode = element("div", "utubot-header");
    headerNode.append(brand());
    view.append(headerNode);
  }

  function note(text, warn = false) {
    view.append(element("div", warn ? "utubot-popup-note utubot-warn" : "utubot-popup-note", text));
  }

  async function load() {
    view.replaceChildren();
    header();

    const youtubeAllowed = await hasOrigins(YOUTUBE_ORIGINS).catch(() => false);

    if (!youtubeAllowed) {
      note("u·tubot is not allowed to run on YouTube");
      button(view, "Allow on YouTube", () => {
        requestOrigins(YOUTUBE_ORIGINS).then((granted) => {
          if (granted) {
            load();
          } else {
            note("Permission was not given", true);
          }
        });
      });
    }

    const connection = await sendMessage({ type: "connection.read", payload: {} }).catch(() => null);

    if (!connection?.backendUrl) {
      note("Import setup");
      button(view, "Import setup", () => openOptionsPage());
      await showDiagnostics();
      return;
    }

    if (!connection.tokenSet) {
      note("Pair with code");
      button(view, "Open options", () => openOptionsPage());
      await showDiagnostics();
      return;
    }

    const tab = await activeTab().catch(() => null);
    if (!tab?.id) {
      note("No active tab");
      await showDiagnostics();
      return;
    }

    let info = null;
    try {
      info = await sendTabMessage(tab.id, { type: "video.info", payload: {} });
    } catch {
      info = null;
    }

    if (!info?.videoId) {
      note("Open a YouTube video to see its summary.");
      await showDiagnostics();
      return;
    }

    let settings = { ...DEFAULT_SETTINGS };
    try {
      settings = { ...DEFAULT_SETTINGS, ...(await sendMessage({ type: "settings.read", payload: {} })) };
    } catch {
      // defaults
    }

    const source = createSummarySource({
      getMeta: () => info.meta,
      isAlive: () => isExtensionContextAlive(),
    });

    try {
      await source.refreshSessionPrompt();
    } catch {
      // no session prompt yet
    }

    const panelContainer = element("div");
    view.append(panelContainer);
    const controller = createSummaryPanelController({
      container: panelContainer,
      video: { ...(info.meta ?? {}), videoId: info.videoId, title: info.meta?.title ?? "YouTube video" },
      source,
      settings,
      isAlive: () => isExtensionContextAlive(),
      popup: true,
    });
    controller.startGlance();

    await showDiagnostics();
  }

  async function showDiagnostics() {
    const report = await sendMessage({ type: "diagnostics.read", payload: {} }).catch(() => null);
    const details = element("details", "utubot-popup-details");
    details.append(element("summary", null, "Page info"));
    const pre = element("pre");
    pre.textContent = diagnosticsLines(report).join("\n");
    details.append(pre);

    const copy = element("button", "utubot-button", "Copy");
    copy.type = "button";
    copy.addEventListener("click", () => {
      try {
        navigator.clipboard?.writeText?.(pre.textContent ?? "")?.catch?.(() => {});
      } catch {
        // Clipboard unavailable; the text stays selectable.
      }
    });
    details.append(copy);
    view.append(details);
  }

  load().catch((error) => {
    note(`Failed: ${String(error?.message ?? error)}`, true);
  });
}

if (typeof document !== "undefined") {
  renderPopup(document.getElementById("utubot-popup") ?? document.body);
}
