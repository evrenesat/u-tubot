// The real phone page (main.js) opened with `?spoken=off` and a stubbed DOM and backend: a finished answer shows the
// manual player, its button reads "Listen to the answer", a tap reads the answer in the phone's own voice once with no audio
// from the server, and an answer with no spoken line says nothing on a tap.
import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";

const requests = [];
const listeners = {};
const said = [];
const audios = [];
const replies = new Map();
let accepted = 0;

const never = () => new Promise(() => {});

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
  const data = await route(String(url), method, body);
  return { ok: true, status: 200, json: async () => data };
};

const nodes = {};
const element = (id) => (nodes[id] = nodes[id] || new Node("div"));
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
globalThis.location = { hash: "", pathname: "/phone/", search: "?spoken=off", origin: "http://localhost" };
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
const stage = () => element("stage");
const players = () => allIn(stage()).filter((n) => n._class && n._class.has("player"));
const answer = (id, question, spoken) => ({ id, question, mode: "quick", status: "done", steps: [], answer: { spoken, blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
const open = async (id) => {
  globalThis.location.hash = "#/r/" + id;
  listeners.hashchange();
  await flush();
  await flush();
};

await import("../../src/utubot/web/ui/js/phone/main.js");
await flush();
const phone = globalThis.window.utubotPhone;
phone.setSendAfter(0);

test("a finished answer with the level off shows the manual player, and a tap reads it in the phone's own voice once", async () => {
  const line = "Tom Hanks is herding sheep in the valley.";
  replies.set("1", answer("1", "Who sings?", line));
  phone.ask("Who sings?", "auto");
  await flush();
  await flush();
  await open("1");
  const asked = requests.filter((r) => r.method === "POST" && r.url === "/v1/me/research");
  assert.equal(asked.length, 1, "the question is asked once");
  assert.equal(asked[0].body.spoken_detail, "off", "the level of the address goes with the question");

  assert.equal(players().length, 1, "the answer shows one player with the level off");
  const player = players()[0];
  const button = player.querySelector("button");
  assert.equal(button.disabled, false, "the button is usable without a voice from the server");
  assert.equal(player.querySelector(".player-text").textContent, "Listen to the answer");

  button.dispatch("click");
  await flush();
  assert.deepEqual(said, [line], "one tap reads the answer once in the phone's own voice");
  assert.ok(audios.length > 0 && audios.every((a) => a.src === ""), "no audio source is made from the server");
  assert.equal(requests.filter((r) => r.url.endsWith("/speech")).length, 0, "the server is not asked for a voice");

  button.dispatch("click");
  await flush();
  assert.equal(said.length, 2, "another tap reads it again: one read per tap");
});

test("an answer with no spoken line: the tap of the manual player says nothing and shows nothing wrong", async () => {
  said.length = 0;
  replies.set("2", answer("2", "What is this?", ""));
  phone.ask("What is this?", "auto");
  await flush();
  await flush();
  await open("2");
  assert.equal(players().length, 1, "the player is drawn for an answer with no spoken line");
  players()[0].querySelector("button").dispatch("click");
  await flush();
  assert.deepEqual(said, [], "the phone has nothing to read");
  assert.ok(players()[0].querySelector(".player-text").textContent, "the player still says what it is for");
});