// The real phone page (main.js) in a plain browser tab (no `UtubotNative.startVoice`) with a stubbed DOM and backend:
// the page builds its own read-aloud selector, a click sets the level the next question sends, and with the phone app
// around nothing is built (the app's Settings stays the only selector).
import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";

const requests = [];
const listeners = {};
const replies = new Map();
const audios = [];
let accepted = 0;

const never = () => new Promise(() => {});
const done = (id, question, spoken) => ({ id, question, mode: "quick", status: "done", steps: [], answer: { spoken, blocks: [] }, seconds: 1, speech: "ready", speech_reason: null, about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });

function route(url, method) {
  const path = url.split("?")[0];
  if (path === "/v1/auth/session") return { user: { id: "u" }, admin: false, class: "normal", csrf: "t", via: "cookie", has_password: false };
  if (path === "/v1/me") return { features: {} };
  if (path === "/v1/me/screen") return never();
  if (path === "/v1/me/screen/tvs") return { tvs: [] };
  if (path === "/v1/me/research/sessions") return { items: [], next: null };
  if (path === "/v1/me/research" && method === "POST") {
    accepted += 1;
    return { id: String(accepted), mode: "quick", status: "working", held: false };
  }
  const m = /^\/v1\/me\/research\/([^/]+)$/.exec(path);
  if (m && method === "GET") return replies.get(decodeURIComponent(m[1])) || never();
  throw new Error("unexpected " + method + " " + path);
}

globalThis.fetch = async (url, init = {}) => {
  const method = init.method || "GET";
  const body = init.body ? JSON.parse(init.body) : undefined;
  requests.push({ url: String(url).split("?")[0], method, body });
  const data = await route(String(url), method);
  return { ok: true, status: 200, json: async () => data };
};

const nodes = {};
const element = (id) => (nodes[id] = nodes[id] || new Node("div"));
const stage = () => element("stage");
const askbar = () => element("askbar");
globalThis.document = {
  ...globalThis.document,
  getElementById: (id) => (["strip", "stage", "askbar", "grace", "phone"].includes(id) ? element(id) : null),
  querySelector: (selector) => allIn(stage()).filter((n) => matches(n, selector))[0] || null,
  querySelectorAll: (selector) => allIn(stage()).filter((n) => matches(n, selector)),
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
    this.ended = false;
    this.currentTime = 0;
    this.duration = 0;
    this.src = "";
    this.volume = 1;
    this.listeners = {};
    audios.push(this);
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
Node.prototype.replaceChildren = function (...kids) {
  this._text = null;
  this.children = [];
  for (const kid of kids) this.appendChild(kid);
};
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

const flush = () => new Promise((resolve) => setTimeout(resolve, 30));
const posts = () => requests.filter((r) => r.method === "POST" && r.url === "/v1/me/research");
const hearGroup = () => allIn(askbar()).find((n) => n.attributes["aria-label"] === "Read answers aloud") || null;
const choices = () => (hearGroup() ? allIn(hearGroup()).filter((n) => n.tagName === "BUTTON") : []);
const chosen = () => choices().filter((n) => n.className.split(" ").includes("on")).map((n) => n.textContent);
const helpLine = () => allIn(askbar()).find((n) => n.tagName === "P") || null;
const toasts = () => allIn(globalThis.document.body).filter((n) => n._class && n._class.has("toast"));
const pick = (label) => {
  const button = choices().find((n) => n.textContent === label);
  assert.ok(button, `the ${label} choice is there`);
  button.dispatch("click");
};
function typeAsk(text) {
  const field = allIn(askbar()).find((n) => n.tagName === "TEXTAREA");
  field.value = text;
  allIn(askbar()).find((n) => n.attributes["aria-label"] === "Send").dispatch("click");
}

await import("../../src/utubot/web/ui/js/phone/main.js");
await flush();
const phone = globalThis.window.utubotPhone;
phone.setSendAfter(0);

test("a browser tab shows the four choices with the current one marked", () => {
  const group = hearGroup();
  assert.ok(group, "the read-aloud selector is built in a browser tab");
  assert.equal(group.tagName, "DIV");
  assert.deepEqual(group.className.split(" ").sort(), ["toggle", "wide"]);
  assert.equal(group.attributes.role, "group");
  assert.deepEqual(choices().map((n) => n.textContent), ["Off", "Short", "Medium", "Full"]);
  assert.deepEqual(chosen(), ["Medium"], "the level the page started with is the one marked");
});

test("the help line follows the chosen level", () => {
  assert.equal(helpLine().textContent, "The answer and the key facts.");
  pick("Full");
  assert.equal(helpLine().textContent, "Reads the whole answer.");
  pick("Off");
  assert.equal(helpLine().textContent, "Nothing is read aloud.");
  pick("Short");
  assert.equal(helpLine().textContent, "The direct answer.");
  pick("Medium");
  assert.equal(helpLine().textContent, "The answer and the key facts.");
});

test("a click on Full sets the level, marks it, and the next question posts spoken_detail full", async () => {
  pick("Full");
  assert.deepEqual(chosen(), ["Full"]);
  assert.deepEqual(chosen().filter((label) => label !== "Full"), [], "no other level is marked");
  requests.length = 0;
  typeAsk("Who is the keeper?");
  await flush();
  assert.equal(posts().length, 1, "the question is asked once");
  assert.equal(posts()[0].body.spoken_detail, "full");
});

test("a click on Off stops the audio that is playing and the next question posts off", async () => {
  pick("Full");
  const id = String(accepted + 1);
  replies.set(id, done(id, "Who sings?", "Tom Hanks is herding sheep in the valley."));
  requests.length = 0;
  typeAsk("Who sings?");
  await flush();
  await flush();
  const audio = audios[0];
  assert.equal(audio.paused, false, "the answer is playing with the level not off");
  pick("Off");
  await flush();
  assert.equal(audio.paused, true, "Off stops what is playing");
  assert.deepEqual(chosen(), ["Off"]);
  requests.length = 0;
  typeAsk("And what next?");
  await flush();
  assert.equal(posts().at(-1).body.spoken_detail, "off");
});

test("a click on Short while a question is waiting changes only the next question", async () => {
  pick("Full");
  requests.length = 0;
  typeAsk("Who is the keeper?");
  await flush();
  assert.equal(posts().length, 1, "the first question is out and waiting for its answer");
  assert.equal(posts()[0].body.spoken_detail, "full", "the waiting question keeps the level it was asked at");
  pick("Short");
  await flush();
  assert.deepEqual(toasts(), [], "the page says nothing wrong");
  assert.equal(posts().length, 1, "the waiting question is not sent again");
  typeAsk("And the keeper?");
  await flush();
  assert.equal(posts().length, 2, "only the next question is asked");
  assert.equal(posts()[1].body.spoken_detail, "short");
  assert.equal(posts()[0].body.spoken_detail, "full");
});

test("a refusing storage keeps the choice for this page and shows no error", async () => {
  const good = globalThis.localStorage;
  globalThis.localStorage = { getItem: () => null, setItem() { throw new Error("blocked"); } };
  try {
    pick("Full");
    assert.deepEqual(chosen(), ["Full"], "the choice is kept for this page");
    requests.length = 0;
    typeAsk("Who is the keeper?");
    await flush();
    assert.equal(posts().at(-1).body.spoken_detail, "full");
    assert.deepEqual(toasts(), [], "a storage that refuses shows no error");
  } finally {
    globalThis.localStorage = good;
  }
});

test("with the phone app around (UtubotNative.startVoice) no selector is built", async () => {
  globalThis.window.UtubotNative = { startVoice() {}, cancelVoice() {}, voiceState: () => "idle" };
  await import("../../src/utubot/web/ui/js/phone/main.js?with-app=1");
  await flush();
  assert.equal(hearGroup(), null, "the app's Settings stays the only selector");
  assert.ok(allIn(askbar()).some((n) => n.attributes["aria-label"] === "Default answer mode"), "the Quick / Accurate toggle is still there");
});
