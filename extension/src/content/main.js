/**
 * The content script entry: marks the page and mounts the u·tubot host. The anchor selectors are temporary —
 * checkpoint e08 replaces this list with the site layer. In the test variant, ?utubot-host=off keeps the host off
 * the page (the screenshot tool's "before" scene), and the view hook at the bottom of this file draws a view state
 * into the host's body — the hook the view tests and the screenshot scenes are fed through. Both are test-only:
 * `__UTUBOT_TEST__` is a build-time constant that is false in a release build.
 */
import { mount, viewRoot } from "./ui/host.js";
import { render } from "./ui/view.js";

export const ready = true;

const HOST_ANCHORS = ["#primary", "body"];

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

function mountHost() {
  if (!hostWanted()) {
    return;
  }

  for (const selector of HOST_ANCHORS) {
    const anchor = document.querySelector(selector);

    if (anchor) {
      mount(anchor);
      return;
    }
  }
}

if (!mark() && typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", mark);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountHost, { once: true });
  } else {
    mountHost();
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
  const CALLS_ATTR = "data-utubot-calls";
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

  new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: [VIEW_ATTR] });
}