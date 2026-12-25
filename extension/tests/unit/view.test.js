import assert from "node:assert/strict";
import { test } from "node:test";

import { actionsFor, LEAD_MARK, render, splitLead } from "../../src/content/ui/view.js";

/**
 * A DOM small enough to read: elements with a class, text, children, attributes and listeners. The view builds its
 * DOM with `document.createElement` and `textContent` only, so this is all it needs.
 */
class FakeElement {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.childNodes = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.className = "";
    this.ownText = "";
    this.type = "";
    this.parentNode = null;
  }

  get firstChild() {
    return this.childNodes[0] ?? null;
  }

  append(...nodes) {
    for (const node of nodes) {
      node.parentNode = this;
      this.childNodes.push(node);
    }
  }

  removeChild(node) {
    this.childNodes = this.childNodes.filter((child) => child !== node);
    node.parentNode = null;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  addEventListener(type, listener) {
    const list = this.listeners.get(type) ?? [];

    list.push(listener);
    this.listeners.set(type, list);
  }

  set textContent(value) {
    this.ownText = String(value);
    this.childNodes = [];
  }

  get textContent() {
    return this.ownText + this.childNodes.map((child) => child.textContent ?? "").join("");
  }

  click({ trusted = true } = {}) {
    for (const listener of this.listeners.get("click") ?? []) {
      listener({ type: "click", isTrusted: trusted });
    }
  }
}

function tree() {
  const root = new FakeElement("div");

  globalThis.document = { createElement: (tag) => new FakeElement(tag) };

  return root;
}

function every(root, className) {
  const found = [];

  const walk = (node) => {
    for (const child of node.childNodes) {
      if (child.className?.split(" ").includes(className)) {
        found.push(child);
      }
      walk(child);
    }
  };

  walk(root);

  return found;
}

function one(root, className) {
  return every(root, className)[0] ?? null;
}

function textOf(root, className) {
  return one(root, className)?.textContent ?? null;
}

const PROMPTS = [
  { key: "summary", label: "Summary" },
  { key: "brief", label: "Brief" },
];

const READY_LONG = {
  phase: "ready",
  text: "Both blocks are ready.",
  source: "backend",
  promptLabel: "Summary",
  prompts: PROMPTS,
  selectedKey: "summary",
  keptKey: "summary",
};

test("splitLead takes a first line that starts with the mark and leaves the rest", () => {
  assert.deepEqual(splitLead(`${LEAD_MARK}the answer\nthe rest`), { lead: LEAD_MARK + "the answer", rest: "the rest" });
  assert.deepEqual(splitLead(`  ${LEAD_MARK}the answer`), { lead: LEAD_MARK + "the answer", rest: "" });
  assert.deepEqual(splitLead("plain text"), { lead: null, rest: "plain text" });
  assert.deepEqual(splitLead(null), { lead: null, rest: "" });
});

test("ready draws both blocks, the source line and the Copy button, and no state line", () => {
  const root = tree();

  render(root, { short: { phase: "ready", promptLabel: "Panel", text: "the short one" }, long: READY_LONG }, {});

  assert.equal(one(root, "block-short").textContent.includes("the short one"), true);
  assert.equal(textOf(root, "block-label"), "Panel");
  assert.equal(textOf(root, "block-heading"), "Summary");
  assert.equal(textOf(one(root, "block-long"), "block-text"), "Both blocks are ready.");
  assert.equal(textOf(root, "block-source"), "Summary · Source: backend");
  assert.equal(one(root, "state-line"), null);
  assert.equal(textOf(root, "action-copy"), "Copy");
});

test("the source line falls back to the source alone when the state has no prompt label", () => {
  const root = tree();

  render(root, { long: { ...READY_LONG, promptLabel: null, source: null } }, {});

  assert.equal(textOf(root, "block-source"), "Source: -");
});

test("a first line that starts with the mark is drawn on its own, stronger", () => {
  const root = tree();

  render(root, { short: { phase: "ready", promptLabel: "Panel", text: `${LEAD_MARK}the answer\nthe rest` } }, {});

  assert.equal(textOf(root, "block-lead"), LEAD_MARK + "the answer");
  assert.equal(textOf(root, "block-text"), "the rest");
});

test("the prompt row marks the selected one and the one kept for the session", () => {
  const root = tree();

  render(root, { long: { ...READY_LONG, selectedKey: "brief", keptKey: "summary" } }, {});

  const prompts = every(root, "prompt");

  assert.equal(prompts.length, 2);
  assert.deepEqual(
    prompts.map((button) => button.textContent),
    ["Summarykept", "Brief"],
  );
  assert.equal(prompts[0].getAttribute("aria-label"), "Summary kept", "the marker reads apart from the name");
  assert.equal(prompts[1].getAttribute("aria-label"), null);
  assert.equal(prompts[1].className.includes("selected"), true);
  assert.equal(prompts[1].getAttribute("aria-current"), "true");
  assert.equal(prompts[0].getAttribute("aria-current"), null);
  assert.equal(textOf(root, "kept"), "kept");
});

test("every state the model publishes is drawn, with its own words", () => {
  const root = tree();
  const cases = [
    [{ phase: "needs_transcript", canTranscribe: true, estimateMinutes: 4, message: "the server said so" }, "the server said so", null],
    [{ phase: "needs_transcript", canTranscribe: true }, "This video has no captions. Its audio can be transcribed in the background.", null],
    [{ phase: "delayed", error: "slow down", retryInSec: 42 }, "slow down\nRetrying in 42 s", null],
    [{ phase: "delayed", retryInSec: 42 }, "YouTube is slowing us down, trying again shortly\nRetrying in 42 s", null],
    [{ phase: "failed", error: "HTTP 503", canRetry: true }, "Failed: HTTP 503", null],
    [{ phase: "failed", reason: "the video is private", canRetry: false }, "the video is private", null],
    [{ phase: "problem", code: "not_configured" }, "Import your server's setup first", null],
    [{ phase: "problem", code: "not_paired" }, "Pair with your server first", null],
    [{ phase: "problem", code: "not_paired", message: "Pair with the server first" }, "Pair with the server first", null],
    [{ phase: "problem", code: "refused" }, "Your server refused this browser. Pair again.", null],
    [{ phase: "problem", code: "no_permission" }, "Allow access to your server in the settings", null],
    [{ phase: "problem", code: "unreachable" }, "can't connect to the server", null],
    [{ phase: "problem", code: "timeout" }, "the server did not answer in time", null],
    [{ phase: "problem", code: "rate_limited", retryInSec: 30 }, "The server is limiting requests. Retrying in 30 s", null],
    [{ phase: "problem", code: "rate_limited", retryInSec: 0 }, "The server is limiting requests.", null],
    [{ phase: "problem", code: "http", status: 503 }, "the server answered HTTP 503", null],
    [{ phase: "problem", code: "bad_request" }, "the request was refused", null],
  ];

  for (const [state, words] of cases) {
    render(root, { long: { ...state, prompts: PROMPTS } }, {});

    assert.equal(textOf(root, "block-words"), words, JSON.stringify(state));
    assert.equal(one(root, "state-line"), null, JSON.stringify(state));
  }
});

test("the three working phases are the state line's, with the three-dot indicator", () => {
  const root = tree();
  const cases = [
    [{ phase: "loading" }, "Summarizing…"],
    [{ phase: "pending" }, "The backend is still working on it"],
    [{ phase: "transcribing", progressPercent: 40, estimateMinutes: 4 }, "Transcribing… 40% (~4 min)"],
  ];

  for (const [state, words] of cases) {
    render(root, { long: { ...state, prompts: PROMPTS } }, {});

    assert.equal(textOf(root, "state-text"), words, JSON.stringify(state));
    assert.equal(every(root, "dot").length, 3, JSON.stringify(state));
    assert.equal(one(root, "block-words"), null, JSON.stringify(state));
  }
});

test("the short block keeps its own text while the long one works", () => {
  const root = tree();

  render(
    root,
    {
      short: { phase: "ready", promptLabel: "Panel", text: "the short one is ready" },
      long: { phase: "loading", prompts: PROMPTS },
    },
    {},
  );

  const shortCard = one(root, "block-short");
  const longCard = one(root, "block-long");

  assert.equal(shortCard.textContent.includes("the short one is ready"), true);
  assert.equal(every(shortCard, "block-text").length, 1);
  assert.equal(every(longCard, "block-text").length, 0, "a working block says nothing of its own");
  assert.equal(every(longCard, "block-words").length, 0);
  assert.equal(every(longCard, "prompt").length, 2);
  assert.equal(textOf(root, "state-text"), "Summarizing…");
});

test("a working short block is seen when the long one is not working", () => {
  const root = tree();

  render(root, { short: { phase: "loading", promptLabel: "Panel" }, long: { phase: "idle" } }, {});

  assert.equal(textOf(root, "state-text"), "Summarizing…");
  assert.equal(every(root, "dot").length, 3);
});

test("a pending short block keeps its state line and its Retry when the long one is ready", () => {
  const root = tree();

  render(root, { short: { phase: "pending" }, long: { phase: "ready", text: "the long one is ready", source: "backend" } }, {});

  assert.equal(textOf(root, "state-text"), "The backend is still working on it");
  assert.equal(every(root, "dot").length, 3);
  assert.equal(one(root, "action-retry").textContent, "Retry");
});

test("a block that offers an action speaks for the action row while no block works", () => {
  const root = tree();

  render(root, { short: { phase: "failed", error: "HTTP 503", canRetry: true }, long: { phase: "ready", text: "the long one" } }, {});

  assert.equal(one(root, "state-line"), null);
  assert.equal(one(root, "action-retry").textContent, "Retry");
});

test("the actions follow the state: the transcription wins, a reason offers nothing, a rate limit waits", () => {
  assert.deepEqual(
    actionsFor({ phase: "needs_transcript", canTranscribe: true, estimateMinutes: 4 }).map((action) => action.kind),
    ["transcribe"],
  );
  assert.equal(actionsFor({ phase: "needs_transcript", canTranscribe: true, estimateMinutes: 4 })[0].label, "Transcribe in background (~4 min)");
  assert.equal(actionsFor({ phase: "needs_transcript", canTranscribe: true })[0].label, "Transcribe in background");
  assert.deepEqual(actionsFor({ phase: "failed", reason: "the video is private", canRetry: false }), []);
  assert.deepEqual(actionsFor({ phase: "failed", error: "HTTP 503", canRetry: true }).map((action) => action.kind), ["retry"]);
  assert.deepEqual(actionsFor({ phase: "pending" }).map((action) => action.kind), ["retry"]);
  assert.deepEqual(actionsFor({ phase: "delayed", retryInSec: 42 }).map((action) => action.kind), ["retry"]);
  assert.deepEqual(actionsFor({ phase: "problem", code: "rate_limited", retryInSec: 30 }), []);
  assert.deepEqual(actionsFor({ phase: "problem", code: "rate_limited", retryInSec: 0 }).map((action) => action.kind), ["retry"]);
  assert.deepEqual(actionsFor({ phase: "problem", code: "not_paired" }).map((action) => action.kind), ["settings"]);
  assert.deepEqual(actionsFor({ phase: "problem", code: "refused" }).map((action) => action.kind), ["settings"]);
  assert.deepEqual(actionsFor({ phase: "problem", code: "no_permission" }).map((action) => action.kind), ["settings"]);
  assert.deepEqual(actionsFor({ phase: "problem", code: "unreachable" }).map((action) => action.kind), ["retry"]);
  assert.deepEqual(actionsFor({ phase: "problem", code: "reloaded" }).map((action) => action.kind), ["reload"]);
  assert.deepEqual(actionsFor({ phase: "ready", text: "x" }), []);
});

test("a real event spends the handler and an untrusted one does not", () => {
  const root = tree();
  const calls = [];
  const handlers = {
    onRetry: () => calls.push("retry"),
    onTranscribe: () => calls.push("transcribe"),
    onOpenSettings: () => calls.push("settings"),
    onReload: () => calls.push("reload"),
    onPrompt: (key) => calls.push(`prompt:${key}`),
    onCopy: (text) => calls.push(`copy:${text}`),
  };

  render(root, { long: { phase: "pending", prompts: PROMPTS, selectedKey: "summary", keptKey: "brief" } }, handlers);
  one(root, "action-retry").click({ trusted: false });
  every(root, "prompt")[1].click({ trusted: false });
  assert.deepEqual(calls, []);

  every(root, "prompt")[1].click();
  one(root, "action-retry").click();
  assert.deepEqual(calls, ["prompt:brief", "retry"]);
});

test("Copy hands the long summary as plain text, to the handler and to the clipboard", () => {
  const root = tree();
  const copied = [];
  const text = "the long\nsummary";
  const navigatorOf = globalThis.navigator;

  render(root, { long: { ...READY_LONG, text } }, { onCopy: (value) => copied.push(value) });
  one(root, "action-copy").click();
  assert.deepEqual(copied, [text]);

  const plain = tree();

  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { clipboard: { writeText: (value) => copied.push(`clipboard:${value}`) } } });
  render(plain, { long: { ...READY_LONG, text } }, {});
  one(plain, "action-copy").click();
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: navigatorOf });
  assert.deepEqual(copied, [text, `clipboard:${text}`]);
});

test("the clipboard fallback catches a write the browser refuses", () => {
  const root = tree();
  const navigatorOf = globalThis.navigator;
  const caught = [];

  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { clipboard: { writeText: () => ({ catch: (handler) => caught.push(typeof handler) }) } },
  });
  render(root, { long: { ...READY_LONG } }, {});
  one(root, "action-copy").click();
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: navigatorOf });

  assert.deepEqual(caught, ["function"], "the rejection stays inside the content script");
});

test("every button is a real button a Tab can reach", () => {
  const root = tree();

  render(root, { long: { phase: "needs_transcript", canTranscribe: true, prompts: PROMPTS, selectedKey: "summary" } }, {});

  const buttons = every(root, "prompt").concat(every(root, "action"));

  assert.ok(buttons.length > 0);

  for (const button of buttons) {
    assert.equal(button.tagName, "BUTTON");
    assert.equal(button.type, "button");
    assert.equal(button.getAttribute("tabindex"), null);
  }
});

test("render replaces what the root held", () => {
  const root = tree();
  const hint = new FakeElement("p");

  hint.className = "hint";
  hint.textContent = "Summaries will appear here.";
  root.append(hint);

  render(root, { long: READY_LONG }, {});

  assert.equal(one(root, "hint"), null);
  assert.equal(root.childNodes.length > 0, true);
});

test("an empty view state draws nothing", () => {
  const root = tree();

  render(root, {}, {});

  assert.deepEqual(root.childNodes, []);
});
test("a video problem is told in plain words, with Retry when a later try can help", () => {
  const root = tree();
  const unavailable = { phase: "failed", error: "This video is unavailable.", reason: "unavailable", canRetry: true };
  render(root, { short: unavailable, long: null }, {});

  assert.notEqual(one(root, "block-words").textContent, "unavailable");
  assert.match(one(root, "block-words").textContent, /Press Retry/);
  assert.equal(one(root, "action-retry").textContent, "Retry");
  assert.deepEqual(actionsFor({ phase: "failed", reason: "private", canRetry: false }), []);
  assert.deepEqual(actionsFor(unavailable).map((action) => action.kind), ["retry"]);
});

test("a short block that is still loading draws nothing, the one state line speaks for it", () => {
  const root = tree();

  render(root, { short: { phase: "loading", promptLabel: "Glance" }, long: { phase: "ready", text: "the long one", prompts: [] } }, {});

  assert.equal(one(root, "block-short"), null);
  assert.equal(every(root, "state-line").length, 1);
  assert.equal(one(root, "block-heading").textContent, "Summary");
});
