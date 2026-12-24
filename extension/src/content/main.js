/**
 * The content script entry: marks the page and drives the u·tubot host through the site layer. On a watch page it
 * mounts the host into the site's panel anchor and opens the summary controller for the video; on a video change it
 * disposes the old view and shows the collapsed bar for the new video; on a page that is not a watch page it unmounts.
 * The mobile site mounts nothing in R1.
 * In the test variant, ?utubot-host=off keeps the host off the page (the screenshot tool's "before" scene), the
 * view hook draws a view state into the host's body, the panel hook answers with what the controller drew, and the
 * site hook publishes the site layer's answers in a DOM attribute. All test-only hooks are behind
 * `__UTUBOT_TEST__`, false in a release build.
 */
import { sendMessage } from "../shared/api.js";
import { mount, unmount, viewRoot, collapse } from "./ui/host.js";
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
} from "./site.js";

export const ready = true;

let off = false;
let initialDone = false;
let syncGeneration = 0;
let publishSiteHook = null;
let publishPanelHook = null;

/**
 * The panel of the page: the two summary models of `controller.js`, drawn into the host's body as they publish. The
 * Reload button of a view state is the page's own reload; everything else is spent by the controller.
 */
const controller = createController({
  meta: videoMeta,
  onState: drawPanel,
});

function drawPanel(state) {
  const root = viewRoot();

  if (root) {
    render(root, state, { ...controller.handlers, onReload: () => window.location.reload() });
  }

  if (publishPanelHook) {
    publishPanelHook(state);
  }
}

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
  unmount();
  controller.dispose();
  clearFallback();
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
    unmount();
    controller.close();
    clearFallback();
    reportDiagnostics();
    return;
  }

  const root = viewRoot();

  if (root) {
    render(root, {}, {});
  }

  unmount();
  controller.close();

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
    onOrphaned: turnOff,
    onSummarize: () => controller.summarize(),
  });

  if (resetCollapsed) {
    collapse();
  }

  controller.open(id);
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

onOrphaned(turnOff);
onDisabled(turnOff);
onDiagnostics(reportDiagnostics);

if (typeof document !== "undefined") {
  if (!mark()) {
    document.addEventListener("DOMContentLoaded", mark);
  }

  onVideoChange(handleNavigation);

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
  const PANEL_ATTR = "data-utubot-panel";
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

  /**
   * What the controller drew, as plain data: the answer of every state it published, so a test reads the panel of a
   * real click without spending a handler of its own.
   */
  function publishPanel() {
    const root = viewRoot();
    publish(PANEL_ATTR, root ? describeView(root) : null);
  }

  publishPanelHook = publishPanel;

  const viewObserver = new MutationObserver(() => {
    if (!isAlive()) {
      viewObserver.disconnect();
      stop();
      turnOff();
      return;
    }

    draw();
  });
  viewObserver.observe(document.documentElement, { attributes: true, attributeFilter: [VIEW_ATTR] });

  const siteObserver = new MutationObserver(() => {
    if (!isAlive()) {
      siteObserver.disconnect();
      stop();
      turnOff();
      return;
    }

    publishSite();
    document.documentElement.setAttribute(SITE_DONE_ATTR, document.documentElement.getAttribute(SITE_QUERY_ATTR) ?? "");
  });
  siteObserver.observe(document.documentElement, { attributes: true, attributeFilter: [SITE_QUERY_ATTR] });
}
