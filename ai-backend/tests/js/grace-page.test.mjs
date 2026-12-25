import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";
import { CANCEL_FAILED_NOTICE, NOTHING_TO_CANCEL_NOTICE, REPLACE_NOTICE } from "../../src/utubot/web/ui/js/phone/logic.js";
import { playback } from "../../src/utubot/web/ui/js/phone/bridge.js";

const requests = [];
const listeners = {};
const replies = new Map();
let accepted = 0;
let clock = 0;
const timers = new Map();
let timerId = 1;

Date.now = () => 1_000_000 + clock;

globalThis.setTimeout = (fn, ms = 0) => {
  const id = timerId++;
  timers.set(id, { fn, due: clock + ms, every: null });
  return id;
};
globalThis.clearTimeout = (id) => timers.delete(id);
globalThis.setInterval = (fn, ms = 0) => {
  const id = timerId++;
  timers.set(id, { fn, due: clock + ms, every: ms });
  return id;
};
globalThis.clearInterval = (id) => timers.delete(id);

function advance(ms) {
  const end = clock + ms;
  for (;;) {
    let next = null;
    for (const [id, t] of timers) if (t.due <= end && (next === null || t.due < timers.get(next).due)) next = id;
    if (next === null) break;
    const t = timers.get(next);
    clock = t.due;
    if (t.every === null) timers.delete(next);
    else t.due += t.every;
    t.fn();
  }
  clock = end;
}

const never = () => new Promise(() => {});
// A research the test never names stays pending, like the screen poll: an answer that keeps answering "working" would
// spin the page's watch loop for ever and hold the test process open.
const answerFor = (id) => replies.get(id) || never();

function route(url, method) {
  const path = url.split("?")[0];
  if (path === "/v1/auth/session") return { user: { id: "u" }, admin: false, class: "normal", csrf: "t", via: "cookie", has_password: false };
  if (path === "/v1/me") return { features: {} };
  if (path === "/v1/me/screen") return never();
  if (path === "/v1/me/research/sessions") return { items: [], next: null };
  if (path === "/v1/me/research/sessions/5")
    return {
      id: "5",
      title: "A talk",
      count: 1,
      tasks: [{ id: "9", parent_id: null, question: "who", mode: "quick", status: "cancelled", error: "the research was cancelled", created_at: Math.round(Date.now() / 1000) - 300, spoken: null, document_title: null, children: [] }],
    };
  if (path === "/v1/me/research" && method === "POST") {
    accepted += 1;
    return { id: String(accepted), mode: "quick", status: "working", held: false };
  }
  const cancel = /^\/v1\/me\/research\/([^/]+)\/cancel$/.exec(path);
  if (cancel && method === "POST") return { id: decodeURIComponent(cancel[1]), status: "cancelled" };
  const m = /^\/v1\/me\/research\/([^/]+)$/.exec(path);
  if (m && method === "GET") return answerFor(decodeURIComponent(m[1]));
  throw new Error("unexpected " + method + " " + path);
}

let postGate = null;
let cancelFails = false;
globalThis.fetch = async (url, init = {}) => {
  const method = init.method || "GET";
  const body = init.body ? JSON.parse(init.body) : undefined;
  const path = String(url).split("?")[0];
  requests.push({ url: path, method, body });
  if (method === "POST" && path === "/v1/me/research" && postGate) await postGate;
  if (method === "POST" && path.endsWith("/cancel") && cancelFails) {
    return { ok: false, status: 500, json: async () => ({ error: "no" }) };
  }
  const data = await route(String(url), method, body);
  return { ok: true, status: 200, json: async () => data };
};

const nodes = {};
const element = (id) => (nodes[id] = nodes[id] || new Node("div"));
globalThis.document = {
  ...globalThis.document,
  getElementById: (id) => (["strip", "stage", "askbar", "grace", "phone"].includes(id) ? element(id) : null),
  querySelector: () => null,
  querySelectorAll: () => [],
  documentElement: new Node("html"),
  body: new Node("body"),
  hidden: false,
  addEventListener: () => {},
};
globalThis.location = { hash: "", pathname: "/phone/", search: "", origin: "http://localhost" };
globalThis.history = { replaceState() {}, back() {} };
globalThis.Audio = class {
  constructor() {
    this.paused = true;
    this.src = "";
    this.listeners = {};
  }
  addEventListener(type, fn) {
    this.listeners[type] = fn;
  }
  pause() {
    this.paused = true;
  }
  play() {
    this.paused = false;
    return Promise.resolve();
  }
};
globalThis.window.location = globalThis.location;
globalThis.window.scrollTo = () => {};
globalThis.window.addEventListener = (type, fn) => {
  listeners[type] = fn;
};

Object.defineProperty(Node.prototype, "classList", {
  configurable: true,
  get() {
    const set = (this._class = this._class || new Set());
    return {
      add: (name) => set.add(name),
      remove: (name) => set.delete(name),
      contains: (name) => set.has(name),
      toggle: (name, on) => {
        const force = on === undefined ? !set.has(name) : !!on;
        if (force) set.add(name);
        else set.delete(name);
        return force;
      },
    };
  },
});
Node.prototype.getAttribute = function (name) {
  return name in this.attributes ? this.attributes[name] : null;
};
Node.prototype.removeAttribute = function (name) {
  delete this.attributes[name];
};
function allIn(node, out = []) {
  out.push(node);
  for (const kid of node.children || []) allIn(kid, out);
  return out;
}
function matches(node, selector) {
  const m = /^([a-z]*)(?:\.([\w-]+))?$/i.exec(selector);
  if (!m) return false;
  if (m[1] && node.tagName !== m[1].toUpperCase()) return false;
  return !m[2] || (node._class && node._class.has(m[2]));
}
Node.prototype.querySelectorAll = function (selector) {
  return allIn(this).slice(1).filter((n) => matches(n, selector));
};
Node.prototype.querySelector = function (selector) {
  return this.querySelectorAll(selector)[0] || null;
};

const settle = async () => {
  for (let i = 0; i < 8; i++) await new Promise((resolve) => queueMicrotask(resolve));
};
const posts = () => requests.filter((r) => r.method === "POST" && r.url === "/v1/me/research");
const cancels = () => requests.filter((r) => r.method === "POST" && r.url.endsWith("/cancel"));
const stage = () => element("stage");
const askbar = () => element("askbar");
const graceSlot = () => element("grace");
const buttons = (root, label) => allIn(root).filter((n) => n.tagName === "BUTTON" && n.textContent === label);
const texts = (root) => allIn(root).filter((n) => n.tagName === "SPAN" || n.tagName === "P").map((n) => n.textContent);

globalThis.window.UtubotNative = { startVoice() {}, cancelVoice() {}, voiceState: () => "idle" };
await import("../../src/utubot/web/ui/js/phone/main.js");
await settle();
const phone = globalThis.window.utubotPhone;

test("a spoken question waits Send after, then posts once; Cancel during the wait posts nothing", async () => {
  phone.setSendAfter(3);
  requests.length = 0;
  phone.ask("who is this actor", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  assert.equal(posts().length, 0, "nothing is sent while it waits");
  advance(1000);
  await settle();
  assert.ok(texts(graceSlot()).includes("Sending in 2 s"), "the countdown is shown and updated");
  phone.cancel();
  await settle();
  advance(5000);
  await settle();
  assert.equal(posts().length, 0, "Cancel sends nothing");
  assert.equal(cancels().length, 0, "no running answer to cancel");
});

test("a spoken question with Send after 3 s is posted once after three seconds", async () => {
  phone.setSendAfter(3);
  requests.length = 0;
  phone.ask("where was it filmed", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  advance(2999);
  await settle();
  assert.equal(posts().length, 0);
  advance(1);
  await settle();
  assert.equal(posts().length, 1, "posted at the end of the grace");
  assert.equal(posts()[0].body.question, "where was it filmed");
});

test("a spoken follow-up waits the grace period and carries its parent id", async () => {
  phone.setSendAfter(0);
  phone.ask("first question", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  requests.length = 0;
  phone.setSendAfter(2);
  replies.set("1", { id: "1", question: "first question", mode: "quick", status: "done", steps: [], answer: { spoken: "An answer.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  location.hash = "#/r/1";
  listeners.hashchange();
  await settle();
  const follow = allIn(stage()).find((n) => n.tagName === "SECTION" && n.className === "followup");
  assert.ok(follow, "the follow-up box is drawn");
  const followMic = allIn(follow).find((n) => n.tagName === "BUTTON" && n.className === "mic idle");
  assert.ok(followMic, "the follow-up has a mic");
  followMic.dispatch("click");
  await settle();
  requests.length = 0;
  phone.ask("and who directed it", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  assert.equal(posts().length, 0, "a spoken follow-up waits");
  advance(2000);
  await settle();
  assert.equal(posts().length, 1);
  assert.equal(posts()[0].body.parent_id, "1", "the follow-up keeps its parent");
});

test("a typed follow-up waits the grace period too and keeps its parent id", async () => {
  phone.setSendAfter(2);
  replies.set("1", { id: "1", question: "first question", mode: "quick", status: "done", steps: [], answer: { spoken: "An answer.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  location.hash = "#/r/1";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  const follow = allIn(stage()).find((n) => n.tagName === "SECTION" && n.className === "followup");
  assert.ok(follow, "the follow-up box is drawn on the answer");
  const field = allIn(follow).find((n) => n.tagName === "TEXTAREA");
  field.value = "and where was it shot";
  const send = allIn(follow).find((n) => n.tagName === "BUTTON" && n.attributes["aria-label"] === "Send follow-up");
  send.dispatch("click");
  await settle();
  assert.equal(posts().length, 0, "a typed follow-up waits");
  advance(2000);
  await settle();
  assert.equal(posts().length, 1);
  assert.equal(posts()[0].body.parent_id, "1");
});

test("one Cancel stops a held question and the running answer together and shows Cancelled", async () => {
  phone.setSendAfter(0);
  location.hash = "";
  listeners.hashchange();
  await settle();
  phone.setSendAfter(3);
  requests.length = 0;
  phone.ask("running question", "auto", { onset_ago_ms: 100, source: "typed" });
  await settle();
  advance(3000);
  await settle();
  assert.equal(posts().length, 1, "the first question is running");
  phone.ask("held question", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  assert.equal(posts().length, 1, "the second question waits");
  requests.length = 0;
  phone.cancel();
  await settle();
  advance(10000);
  await settle();
  assert.equal(posts().length, 0, "the held question is never sent");
  assert.equal(cancels().length, 1, "the running answer is cancelled on the server");
});

test("a cancelled answer shows exactly one Cancelled indicator and no Working", async () => {
  replies.set("77", { id: "77", question: "who was it", mode: "quick", status: "cancelled", steps: [], answer: null, error: "the research was cancelled", seconds: 0, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  location.hash = "#/r/77";
  listeners.hashchange();
  await settle();
  const shown = texts(stage());
  assert.equal(shown.filter((t) => t === "Cancelled").length, 1, "one Cancelled indicator, not two");
  assert.ok(!shown.includes("Working"), "a cancelled answer shows no Working");
});

test("a cancelled task in a session thread reads Cancelled", async () => {
  location.hash = "#/s/5";
  listeners.hashchange();
  await settle();
  const shown = texts(stage());
  assert.ok(shown.includes("Cancelled"), "the node reads Cancelled");
  assert.ok(!shown.includes("Working"), "a cancelled node shows no Working");
});

for (const [name, hash] of [["document", "#/r/1"], ["watch along", "#/w"]]) {
  test(`a held question in the ${name} view draws its bar outside the ask bar, with a working Cancel`, async () => {
    phone.setSendAfter(0);
    location.hash = "";
    listeners.hashchange();
    await settle();
    replies.set("1", { id: "1", question: "first question", mode: "quick", status: "done", steps: [], answer: { spoken: "An answer.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
    location.hash = hash;
    listeners.hashchange();
    await settle();
    phone.setSendAfter(3);
    requests.length = 0;
    phone.ask("and who directed it", "auto", { onset_ago_ms: 100, source: "voice" });
    await settle();
    assert.equal(posts().length, 0, "the question waits");
    const bar = graceSlot().querySelector(".grace-bar");
    assert.ok(bar, `the ${name} view draws the grace bar`);
    assert.ok(!allIn(askbar()).includes(bar), "the bar is not inside the ask bar");
    assert.ok(buttons(bar, "Cancel").length === 1, "the bar has its Cancel");
    phone.cancel();
    await settle();
    advance(5000);
    await settle();
    assert.equal(posts().length, 0, "Cancel sends nothing");
  });
}

const toastText = () => globalThis.document.body.children.map((n) => n.textContent).join(" ");

test("Cancel while the question is on its way cancels it as soon as its id comes back", async () => {
  phone.setSendAfter(0);
  location.hash = "";
  listeners.hashchange();
  await settle();
  let release = null;
  postGate = new Promise((resolve) => {
    release = resolve;
  });
  requests.length = 0;
  phone.ask("running question", "auto", { onset_ago_ms: 100, source: "typed" });
  await settle();
  assert.equal(posts().length, 1, "the question is on its way");
  phone.cancel();
  await settle();
  assert.equal(cancels().length, 0, "there is no id to cancel yet");
  postGate = null;
  release();
  await settle();
  assert.equal(cancels().length, 1, "the answer is cancelled when the server names it");
});

test("a cancel the server refuses does not claim Cancelled", async () => {
  phone.setSendAfter(0);
  location.hash = "";
  listeners.hashchange();
  await settle();
  cancelFails = true;
  requests.length = 0;
  phone.ask("running question", "auto", { onset_ago_ms: 100, source: "typed" });
  await settle();
  assert.equal(posts().length, 1);
  phone.cancel();
  await settle();
  assert.equal(cancels().length, 1);
  assert.ok(!toastText().includes("Cancelled"), "no Cancelled lie: " + toastText());
  assert.ok(toastText().includes(CANCEL_FAILED_NOTICE), "it says the cancel failed");
  cancelFails = false;
});

test("a second question inside the grace replaces the first and says so", async () => {
  phone.setSendAfter(3);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  phone.ask("first question", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  phone.ask("second question", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  assert.ok(toastText().includes(REPLACE_NOTICE), "the swap is announced");
  advance(3000);
  await settle();
  assert.equal(posts().length, 1, "only the second question is sent");
  assert.equal(posts()[0].body.question, "second question");
  phone.cancel();
  await settle();
});

test("the held question is the one live region and the countdown stays out of it", async () => {
  phone.setSendAfter(3);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  phone.ask("who directed it", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  const bar = graceSlot().querySelector(".grace-bar");
  assert.ok(bar, "the bar is drawn");
  assert.notEqual(bar.attributes.role, "status", "the bar itself is not a live region");
  const live = allIn(bar).filter((n) => n.attributes.role === "status");
  assert.equal(live.length, 1, "the bar holds one live region");
  assert.equal(live[0], bar.querySelector(".grace-text"), "the live region is the heard question");
  assert.match(live[0].textContent, /^Heard: /, "it announces the held question");
  const hidden = allIn(bar).filter((n) => n.attributes["aria-hidden"] === "true");
  assert.equal(hidden.length, 1, "the countdown is hidden from screen readers");
  assert.match(hidden[0].textContent, /^Sending in \d+ s$/, "the hidden span is the countdown");
  phone.cancel();
  await settle();
});

test("the held question's heard text is set once, not on every countdown tick", async () => {
  phone.setSendAfter(3);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  phone.ask("who directed it", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  const bar = graceSlot().querySelector(".grace-bar");
  assert.ok(bar, "the bar is drawn");
  const live = bar.querySelector(".grace-text");
  assert.ok(live, "the heard span is there");
  // Count the assignments the page makes to the live region's text while the countdown ticks.
  let sets = 0;
  let val = live.textContent;
  Object.defineProperty(live, "textContent", {
    configurable: true,
    get() {
      return val;
    },
    set(v) {
      sets += 1;
      val = String(v);
    },
  });
  advance(1600);
  await settle();
  assert.equal(sets, 0, "the unchanged heard text is not re-assigned while the countdown ticks");
  phone.cancel();
  await settle();
});

test("a spoken cancel during the wait sends nothing and is not asked as a question", async () => {
  phone.setSendAfter(3);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  phone.ask("who directed it", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  assert.equal(posts().length, 0, "the question waits");
  phone.ask("cancel", "auto", { source: "voice", onset_ago_ms: 100 });
  await settle();
  advance(5000);
  await settle();
  assert.equal(posts().length, 0, "neither the held question nor the cancel word is sent");
  phone.setSendAfter(3);
  requests.length = 0;
  phone.ask("who directed it", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  phone.ask("Stop.", "auto", { source: "voice", onset_ago_ms: 100 });
  await settle();
  advance(5000);
  await settle();
  assert.equal(posts().length, 0, "\"Stop.\" also cancels and sends nothing");
});

test("a spoken stop cancels the running answer once and posts no question", async () => {
  phone.setSendAfter(0);
  location.hash = "";
  listeners.hashchange();
  await settle();
  phone.setSendAfter(3);
  requests.length = 0;
  phone.ask("running question", "auto", { onset_ago_ms: 100, source: "typed" });
  await settle();
  advance(3000);
  await settle();
  assert.equal(posts().length, 1, "the first question is running");
  phone.ask("stop", "auto", { source: "voice", onset_ago_ms: 100 });
  await settle();
  advance(10000);
  await settle();
  assert.equal(cancels().length, 1, "the running answer is cancelled on the server");
  assert.equal(posts().length, 1, "no question is posted for the cancel word");
});

test("a spoken stop with nothing to cancel says Nothing to cancel", async () => {
  phone.setSendAfter(0);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  playback.clear();
  phone.ask("stop", "auto", { source: "voice", onset_ago_ms: 100 });
  await settle();
  assert.ok(toastText().includes(NOTHING_TO_CANCEL_NOTICE), "it says there is nothing to cancel: " + toastText());
  assert.equal(posts().length, 0, "no question is posted");
});

test("a spoken stop while the answer's audio plays stops the audio", async () => {
  phone.setSendAfter(0);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  playback.start("answer");
  assert.ok(playback.active(), "the audio is playing before the cancel word");
  phone.ask("stop", "auto", { source: "voice", onset_ago_ms: 100 });
  await settle();
  assert.ok(!playback.active(), "the spoken stop stops the audio");
});

test("a typed \"cancel\" and a spoken \"stop the music\" are ordinary questions", async () => {
  phone.setSendAfter(3);
  location.hash = "";
  listeners.hashchange();
  await settle();
  requests.length = 0;
  const field = allIn(askbar()).find((n) => n.tagName === "TEXTAREA");
  field.value = "cancel";
  field.dispatch("keydown", { key: "Enter", shiftKey: false, preventDefault: () => {} });
  await settle();
  assert.equal(posts().length, 0, "the typed cancel waits like any question");
  advance(3000);
  await settle();
  assert.equal(posts().length, 1, "the typed cancel is posted after the wait");
  assert.equal(posts()[0].body.question, "cancel");
  requests.length = 0;
  phone.ask("stop the music", "auto", { onset_ago_ms: 100, source: "voice" });
  await settle();
  assert.equal(posts().length, 0, "the longer sentence waits");
  advance(3000);
  await settle();
  assert.equal(posts().length, 1, "the longer sentence is posted after the wait");
  assert.equal(posts()[0].body.question, "stop the music");
});
