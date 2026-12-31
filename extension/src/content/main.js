/**
 * The content script entry: marks the page and drives the u·tubot host through the site layer. On a watch page it
 * mounts the host into the site's panel anchor; on a video change it disposes the old view and shows the collapsed
 * bar for the new video; on a page that is not a watch page it unmounts. The mobile site mounts nothing in R1.
 * In the test variant, ?utubot-host=off keeps the host off the page (the screenshot tool's "before" scene), the
 * view hook draws a view state into the host's body, and the site hook publishes the site layer's answers in a DOM
 * attribute. All test-only hooks are behind `__UTUBOT_TEST__`, false in a release build.
 */
import { api, onMessage, sendMessage } from "../shared/api.js";
import { Phase } from "../shared/panelmodel.js";
import { mount, unmount, viewRoot, collapse, expand } from "./ui/host.js";
import { render } from "./ui/view.js";
import { createController } from "./controller.js";
import {
  siteKind,
  videoId,
  onVideoChange,
  videoMeta,
  panelAnchor,
  diagnostics,
  onOrphaned,
  onDisabled,
  onDiagnostics,
  isAlive,
  stop,
  clearFallback,
  readPageCaptions,
} from "./site.js";

export const ready = true;

let off = false;
let initialDone = false;
let syncGeneration = 0;
let publishSiteHook = null;
let publishLiveHook = null;

function drawPanel(viewState, handlers) {
  const root = viewRoot();

  if (!root) {
    return;
  }

  render(root, viewState ?? {}, handlers);

  if (!viewState) {
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = controller.hint();
    root.append(hint);
  }

  if (publishLiveHook) {
    publishLiveHook(root);
  }
}

const controller = createController({
  send: (message) => sendMessage(message),
  meta: () => videoMeta(),
  draw: drawPanel,
  expand,
  reload: () => window.location.reload(),
});

function mark() {
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.dataset.utubot = "1";
    return true;
  }

  return false;
}

function hostWanted() {
  if (!__UTUBOT_TEST__) {
    return true;
  }

  return new URLSearchParams(window.location.search).get("utubot-host") !== "off";
}

function turnOff() {
  if (off) {
    return;
  }

  off = true;
  syncGeneration++;
  controller.dispose();
  unmount();
  clearFallback();
}

/**
 * The extension context is gone — the extension was updated or reloaded while the page was open. The panel does not
 * come off: it stays where it is and says what the viewer must do, the updated line with its Reload button (the
 * view's `reloaded` problem). The controller is disposed, so nothing of the old video is drawn again.
 */
function showUpdated() {
  if (off) {
    return;
  }

  off = true;
  syncGeneration++;
  controller.dispose();
  expand();
  drawPanel({ long: { phase: Phase.PROBLEM, code: "reloaded" } }, controller.handlers);
}

function reportDiagnostics() {
  if (off) {
    return;
  }

  const report = diagnostics();

  if (publishSiteHook) {
    publishSiteHook();
  }

  if (off || !isAlive()) {
    return;
  }

  sendMessage({ type: "diagnostics.report", payload: { report } }).catch(() => {});
}

async function syncPage({ resetCollapsed = false } = {}) {
  if (off) {
    return;
  }

  const generation = ++syncGeneration;
  const kind = siteKind();
  const id = videoId(window.location);

  if (off || generation !== syncGeneration) {
    return;
  }

  const watchPage = kind === "www" && id !== null;

  if (!watchPage) {
    controller.dispose();
    unmount();
    clearFallback();
    reportDiagnostics();
    return;
  }

  controller.show(id);
  unmount();

  const anchor = await panelAnchor();

  if (off || generation !== syncGeneration || !isAlive()) {
    return;
  }

  if (!anchor) {
    reportDiagnostics();
    return;
  }

  if (!hostWanted()) {
    reportDiagnostics();
    return;
  }

  mount(anchor, {
    resolveAnchor: async () => {
      const next = await panelAnchor();

      if (!off && isAlive()) {
        reportDiagnostics();
      }

      return next;
    },
    onOrphaned: showUpdated,
    onSummarize: () => controller.summarize(),
  });

  controller.show(id);

  if (resetCollapsed) {
    collapse();
  }

  // The anchor can be missing while the cache is read (YouTube rebuilds the watch layout): an answer that arrived
  // while the host was not mounted opens the panel now, so the one-shot is never lost with an unmounted host.
  controller.expandIfAnswer();

  reportDiagnostics();
}

function handleNavigation() {
  if (off) {
    return;
  }

  initialDone = true;
  syncPage({ resetCollapsed: true });
}

function startInitial() {
  if (initialDone || off) {
    return;
  }

  initialDone = true;
  syncPage();
}

onOrphaned(showUpdated);
onDisabled(turnOff);
onDiagnostics(reportDiagnostics);

// The toolbar popup asks the page for what it draws. Only this extension's own pages may ask — the sender is the
// extension, never a script of the page — and the answer holds the video id, the video's facts and the diagnostics
// text: nothing of the server's. `page.refresh` is the popup saying that a block of it became ready: the page reads
// the session's cache once more for the blocks that are not ready, as it does when the tab becomes visible.
// `page.captions` is the popup asking for the watched page's own caption track to upload before its summary, only
// when the asked video id is still the page's video; the answer holds only the track text and language.
onMessage((message, sender) => {
  if (sender?.id !== api.runtime.id) {
    return null;
  }

  if (message?.type === "page.refresh") {
    controller.refresh();
    return null;
  }

  if (message?.type === "page.video") {
    return { videoId: videoId(window.location), meta: videoMeta(), diagnostics: diagnostics() };
  }

  if (message?.type === "page.captions") {
    const wanted = typeof message.payload?.video_id === "string" ? message.payload.video_id : null;

    if (!wanted || videoId(window.location) !== wanted) {
      return null;
    }

    return readPageCaptions(wanted);
  }

  return null;
});

if (typeof document !== "undefined") {
  if (!mark()) {
    document.addEventListener("DOMContentLoaded", mark);
  }

  onVideoChange(handleNavigation);

  // The tab became visible again: the blocks that are not ready read the session's cache once more, so a summary
  // made in another tab shows without a click.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      controller.refresh();
    }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startInitial, { once: true });
  } else {
    startInitial();
  }
}

if (__UTUBOT_TEST__) {
  function partText(card, selector) {
    const node = card?.querySelector(selector);

    return node ? node.textContent : null;
  }

  function describeBlock(root, name) {
    const card = root.querySelector(`.block-${name}`);

    if (!card) {
      return null;
    }

    const body = card.querySelector(".block-body");

    return {
      label: partText(card, ".block-label"),
      heading: partText(card, ".block-heading"),
      lead: partText(card, ".block-lead"),
      text: partText(card, ".block-text"),
      words: partText(card, ".block-words"),
      source: partText(card, ".block-source"),
      prompts: [...card.querySelectorAll(".prompt")].map((button) => ({
        label: button.childNodes[0]?.textContent ?? "",
        selected: button.classList.contains("selected"),
        kept: Boolean(button.querySelector(".kept")),
      })),
      scrolls: body ? body.scrollHeight > body.clientHeight + 1 : false,
      maxHeight: body ? getComputedStyle(body).maxHeight : null,
      selectable: body ? getComputedStyle(body).userSelect : null,
    };
  }

  /**
   * What the hook drew, as plain data: the two blocks, the state line, the action row and the buttons in Tab order.
   */
  function describeView(root) {
    const line = root.querySelector(".state-line");

    return {
      short: describeBlock(root, "short"),
      long: describeBlock(root, "long"),
      state: line ? { text: partText(line, ".state-text"), working: Boolean(line.querySelector(".dots")) } : null,
      actions: [...root.querySelectorAll(".actions .action")].map((button) => ({
        kind: button.className.split(" ").find((name) => name.startsWith("action-"))?.slice("action-".length) ?? "",
        label: button.textContent,
      })),
      copy: partText(root, ".action-copy"),
      hint: partText(root, ".hint"),
      buttons: [...root.querySelectorAll("button")].map((button) => ({
        tag: button.tagName,
        type: button.type,
        label: button.textContent,
        tabIndex: button.tabIndex,
      })),
    };
  }

  /**
   * The test-only hook, through the one thing the page and the content script share — the DOM: the test puts a view
   * state in `data-utubot-view` on the root element and the hook draws it and answers in `data-utubot-drawn`; what the
   * handlers spent goes to `data-utubot-calls`. A release build never runs this: `__UTUBOT_TEST__` is false there.
   */
  const VIEW_ATTR = "data-utubot-view";
  const DRAWN_ATTR = "data-utubot-drawn";
  const CALLS_ATTR = "data-utubot-calls";
  const SITE_ATTR = "data-utubot-site";
  const SITE_QUERY_ATTR = "data-utubot-site-query";
  const SITE_DONE_ATTR = "data-utubot-site-done";
  const calls = [];

  const publish = (name, value) => document.documentElement.setAttribute(name, JSON.stringify(value));

  function record(name, ...args) {
    calls.push(args.length ? [name, ...args] : name);
    publish(CALLS_ATTR, calls);
  }

  function draw() {
    const root = viewRoot();
    const asked = document.documentElement.getAttribute(VIEW_ATTR);

    if (!root) {
      publish(DRAWN_ATTR, { error: "the host is not mounted" });
      return;
    }

    render(root, asked ? JSON.parse(asked) : {}, {
      onRetry: () => record("retry"),
      onTranscribe: () => record("transcribe"),
      onOpenSettings: () => record("settings"),
      onReload: () => record("reload"),
      onCopy: (text) => record("copy", text),
      onPrompt: (key) => record("prompt", key),
    });
    publish(DRAWN_ATTR, describeView(root));
  }

  function describeSite() {
    const host = document.querySelector("utubot-host");
    const parent = host ? host.parentNode : null;
    const style = parent ? getComputedStyle(parent) : null;

    return {
      siteKind: siteKind(),
      videoId: videoId(window.location),
      videoMeta: videoMeta(),
      diagnostics: diagnostics(),
      host: Boolean(host),
      hostAnchor: parent && parent.id ? parent.id : null,
      hostParentPosition: style ? style.position : null,
      hostHeight: host ? host.getBoundingClientRect().height : null,
    };
  }

  function publishSite() {
    publish(SITE_ATTR, describeSite());
  }

  publishSiteHook = publishSite;
  const focusRoots = new WeakSet();

  publishLiveHook = (root) => {
    publish("data-utubot-live", describeView(root));

    const shadow = root.getRootNode();

    if (!focusRoots.has(shadow)) {
      focusRoots.add(shadow);
      shadow.addEventListener("focusin", () => {
        document.documentElement.setAttribute("data-utubot-focus", shadow.activeElement?.textContent ?? "");
      });
    }
  };

  const viewObserver = new MutationObserver(() => {
    if (!isAlive()) {
      viewObserver.disconnect();
      stop();
      showUpdated();
      return;
    }

    draw();
  });
  viewObserver.observe(document.documentElement, { attributes: true, attributeFilter: [VIEW_ATTR] });

  const siteObserver = new MutationObserver(() => {
    if (!isAlive()) {
      siteObserver.disconnect();
      stop();
      showUpdated();
      return;
    }

    publishSite();
    document.documentElement.setAttribute(SITE_DONE_ATTR, document.documentElement.getAttribute(SITE_QUERY_ATTR) ?? "");
  });
  siteObserver.observe(document.documentElement, { attributes: true, attributeFilter: [SITE_QUERY_ATTR] });

  // The test build's orphan switch: Firefox keeps an open page's content script connected across a reload of its
  // temporary add-on (and halts it outright on uninstall), so the gone-context state cannot be staged there for
  // real; the test sets this attribute to spend the same handler the orphan listeners spend.
  const ORPHAN_ATTR = "data-utubot-orphan";
  const orphanObserver = new MutationObserver(() => {
    if (document.documentElement.getAttribute(ORPHAN_ATTR) !== "1") {
      return;
    }

    orphanObserver.disconnect();
    showUpdated();
  });
  orphanObserver.observe(document.documentElement, { attributes: true, attributeFilter: [ORPHAN_ATTR] });
}
