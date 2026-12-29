// The real phone page (main.js) with a stubbed DOM, backend and audio element: a spoken answer whose sentences the server
// keeps as files of their own starts after its first sentence, the shell hears one start and one end per answer, and a
// server with no segments route gets the joined file as before.
import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";
import { playback } from "../../src/utubot/web/ui/js/phone/bridge.js";

const requests = [];
const listeners = {};
const replies = new Map();
const audios = [];
const said = [];
const transitions = [];
let accepted = 0;
let segments = null;
let rejectPlay = false;

const never = () => new Promise(() => {});
const answer = (id, question, spoken, speech) => ({ id, question, mode: "quick", status: "done", steps: [], answer: { spoken, blocks: [] }, seconds: 1, speech, speech_reason: null, about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });

function route(url, method, body) {
  const path = url.split("?")[0];
  if (path === "/v1/auth/session") return { status: 200, body: { user: { id: "u" }, admin: false, class: "normal", csrf: "t", via: "cookie", has_password: false } };
  if (path === "/v1/me") return { status: 200, body: { features: {} } };
  if (path === "/v1/me/screen") return never();
  if (path === "/v1/me/screen/tvs") return { status: 200, body: { tvs: [] } };
  if (path === "/v1/me/research/sessions") return { status: 200, body: { items: [], next: null } };
  if (path === "/v1/me/research" && method === "POST") {
    accepted += 1;
    return { status: 202, body: { id: String(accepted), mode: "quick", status: "working", held: false } };
  }
  const listed = /^\/v1\/me\/research\/([^/]+)\/speech\/segments$/.exec(path);
  if (listed && method === "GET") return segments === "404" ? { status: 404, body: { error: "no such route" } } : { status: 200, body: segments };
  if (/^\/v1\/me\/research\/([^/]+)\/speech\/segments\/\d+$/.test(path)) return { status: 200, body: null };
  const one = /^\/v1\/me\/research\/([^/]+)$/.exec(path);
  if (one && method === "GET") {
    const found = replies.get(decodeURIComponent(one[1]));
    return found ? { status: 200, body: found } : never();
  }
  throw new Error("unexpected " + method + " " + path);
}

globalThis.fetch = async (url, init = {}) => {
  const method = init.method || "GET";
  const body = init.body ? JSON.parse(init.body) : undefined;
  const path = String(url).split("?")[0];
  requests.push({ url: path, method, body });
  const got = await route(path, method, body);
  return { ok: got.status < 400, status: got.status, json: async () => got.body };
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
    this.ended = false;
    this.currentTime = 0;
    this.duration = 0;
    this.volume = 1;
    this.src = "";
    this.listeners = {};
    audios.push(this);
  }
  addEventListener(type, fn) {
    (this.listeners[type] = this.listeners[type] || []).push(fn);
  }
  dispatch(type) {
    if (type === "ended") this.ended = true;
    if (type === "play" || type === "playing") this.ended = false;
    for (const fn of this.listeners[type] || []) fn({ type });
  }
  pause() {
    this.paused = true;
  }
  play() {
    this.paused = false;
    return rejectPlay ? Promise.reject(new Error("not playable")) : Promise.resolve();
  }
};
globalThis.window.location = globalThis.location;
globalThis.window.scrollTo = () => {};
globalThis.window.addEventListener = (type, fn) => {
  listeners[type] = fn;
};
globalThis.window.UtubotNative = { speak: (text) => said.push(String(text)) };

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

const flush = () => new Promise((resolve) => setTimeout(resolve, 30));
const asked = (path) => requests.filter((r) => r.url === path).length;
// The answer element is the first Audio the page makes; the watch-along has one of its own.
const player = () => audios[0];
const of = (id) => "/v1/me/research/" + id + "/speech/segments/";

async function next(id, speech, spoken = "The keeper lights the lamp every evening.") {
  replies.set(id, answer(id, "Who lights the lamp?", spoken, speech));
  const before = accepted;
  phone.ask("Who lights the lamp?", "auto");
  // The answer of the test before is stopped by the question: that end is not part of this answer.
  transitions.length = 0;
  said.length = 0;
  await flush();
  assert.equal(accepted, before + 1, "the question is asked once");
  return id;
}

await import("../../src/utubot/web/ui/js/phone/main.js");
await flush();
const phone = globalThis.window.utubotPhone;
phone.setSendAfter(0);
playback.listen((on) => transitions.push(on));

test("a spoken answer starts after its first sentence, and the shell hears one start and one end", async () => {
  rejectPlay = false;
  segments = { count: 3, ready: [0, 1, 2], done: true, state: "ready" };
  const id = await next("1", "pending");
  assert.equal(player().src, of(id) + "0", "the first sentence is asked for at once");
  assert.deepEqual(transitions, [true], "the shell hears the answer start");
  player().dispatch("ended");
  assert.equal(player().src, of(id) + "1", "the second sentence follows the first");
  player().dispatch("ended");
  assert.equal(player().src, of(id) + "2");
  assert.deepEqual(transitions, [true], "the microphone does not reopen between the sentences");
  player().dispatch("ended");
  assert.deepEqual(transitions, [true, false], "and one end after the last");
  assert.equal(asked(of(id).slice(0, -1)), 1, "the segments route is asked once");
  assert.equal(asked("/v1/me/research/" + id + "/speech"), 0, "the joined file is not asked for");
});

test("the sentence after the playing one is fetched while it plays", async () => {
  rejectPlay = false;
  segments = { count: 2, ready: [0], done: false, state: "pending" };
  const id = await next("2", "pending");
  assert.equal(player().src, of(id) + "0");
  assert.equal(asked(of(id) + "0"), 1, "the sentence being played is in the cache already");
  player().dispatch("ended");
  assert.equal(player().src, of(id) + "0", "the second is not there yet");
  segments = { count: 2, ready: [0, 1], done: true, state: "ready" };
  await new Promise((resolve) => setTimeout(resolve, 1_100));
  assert.equal(player().src, of(id) + "1", "the page polls the route and plays the sentence when it comes");
  player().dispatch("ended");
  assert.deepEqual(transitions, [true, false], "the answer ends after the last sentence");
});

test("a server with no segments route plays the joined file, as before", async () => {
  rejectPlay = false;
  segments = "404";
  const id = await next("3", "ready");
  assert.equal(player().src, "/v1/me/research/" + id + "/speech");
  assert.deepEqual(transitions, [true]);
  assert.equal(asked("/v1/me/research/" + id + "/speech/segments"), 1, "the route is asked once and then left alone");
});

test("a first sentence that cannot play leaves the answer to the phone's own voice", async () => {
  rejectPlay = true;
  segments = { count: 2, ready: [0, 1], done: false, state: "pending" };
  await next("4", "pending", "The lamp is lit by the keeper at dusk.");
  assert.deepEqual(said, ["The lamp is lit by the keeper at dusk."], "the phone reads the whole answer");
  assert.deepEqual(transitions, [true, false], "the answer it started is ended once");
  rejectPlay = false;
});

test("a sentence that fails after the first was heard ends the answer, and no second voice starts", async () => {
  rejectPlay = false;
  segments = { count: 2, ready: [0, 1], done: false, state: "pending" };
  await next("5", "pending");
  player().dispatch("ended");
  assert.equal(player().src.slice(-1), "1");
  player().dispatch("error");
  assert.deepEqual(transitions, [true, false], "the answer ends quietly");
  assert.deepEqual(said, [], "the phone's voice does not read over what the listener heard");
});