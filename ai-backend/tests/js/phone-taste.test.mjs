// The real phone page (main.js) with a stubbed DOM and backend: the start screen links to `#/t`, the taste view opens
// with a Back button and the titles editor only, and every failure of the page stays visible on the screen.
import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";

const requests = [];
const listeners = {};
const never = () => new Promise(() => {});

const profiled = () => ({
  enabled: true,
  profile: { genres: [{ name: "Drama" }], languages: [], series_in_progress: [], finished_recent: [], abandoned: [], liked: [], disliked: [] },
  brief: "Likes drama.",
  source_counts: { titles: 4 },
  exclude: { title: ["tt1"], channel: [] },
});

let tasteView = profiled();
let getStatus = 200;
let putStatus = 200;
let putError = "";

function apply(body) {
  if (body && typeof body.enabled === "boolean") tasteView = { ...tasteView, enabled: body.enabled };
  if (body && body.exclude) tasteView = { ...tasteView, exclude: { ...tasteView.exclude, ...body.exclude } };
  if (body && body.clear) tasteView = { ...tasteView, profile: null, brief: "" };
  return tasteView;
}

function route(url, method, body) {
  const path = url.split("?")[0];
  if (path === "/v1/auth/session") return { user: { id: "u" }, admin: false, class: "normal", csrf: "t", via: "cookie", has_password: false };
  if (path === "/v1/me") return { features: {} };
  if (path === "/v1/me/screen") return never();
  if (path === "/v1/me/screen/tvs") return { tvs: [] };
  if (path === "/v1/me/research/sessions") return { items: [], next: null };
  if (path === "/v1/me/taste") return method === "PUT" ? apply(body) : tasteView;
  throw new Error("unexpected " + method + " " + path);
}

globalThis.fetch = async (url, init = {}) => {
  const method = init.method || "GET";
  const body = init.body ? JSON.parse(init.body) : undefined;
  requests.push({ url: String(url).split("?")[0], method, body });
  const status = method === "PUT" ? putStatus : getStatus;
  const data = status >= 400 ? { error: putError || "The server is not available" } : route(String(url), method, body);
  return { ok: status < 400, status, json: async () => data };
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
globalThis.location = { hash: "", pathname: "/phone/", search: "", origin: "http://localhost" };
globalThis.history = {
  replaceState(_state, _title, url) {
    const hash = String(url).split("#")[1];
    globalThis.location.hash = hash ? "#" + hash : "";
  },
  back() {},
};
globalThis.Audio = class {
  constructor() {
    this.paused = true;
    this.ended = false;
    this.currentTime = 0;
    this.duration = 0;
    this.src = "";
    this.volume = 1;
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
globalThis.window.dispatchEvent = (event) => {
  const fn = listeners[event && event.type];
  if (fn) fn(event);
  return true;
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
const stage = () => element("stage");
const classed = (name) => allIn(stage()).filter((n) => n._class && n._class.has(name));
const tagged = (name) => allIn(stage()).filter((n) => n.tagName === name.toUpperCase());
const words = () => allIn(stage()).map((n) => n.textContent).join("|");
const button = (label) => tagged("BUTTON").find((n) => n.textContent === label);
const reset = () => {
  tasteView = profiled();
  getStatus = 200;
  putStatus = 200;
  putError = "";
  requests.length = 0;
};
const go = async (hash) => {
  globalThis.location.hash = hash;
  listeners.hashchange();
  await flush();
  await flush();
};
const openTaste = () => go("#/t");

await import("../../src/utubot/web/ui/js/phone/main.js");
await flush();

test("the start screen links to the taste view, and the link opens it with a way back", async () => {
  reset();
  await go("");
  const link = button("What the server knows about your taste");
  assert.ok(link, "the start screen shows the link");
  link.dispatch("click");
  await flush();
  assert.equal(globalThis.location.hash, "#/t", "the link points at the taste route");
  await go("#/t");
  assert.equal(classed("taste-view").length, 1, "the stage shows the taste view");
  assert.ok(button("Back"), "the view has a Back button");
  assert.equal(requests.filter((r) => r.url === "/v1/me/taste").length, 1, "the page is read once");
});

test("the taste view shows the profile, the switch and the titles editor, and no channel editor", async () => {
  reset();
  await openTaste();
  assert.ok(words().includes("Built from your watching"), "the heading follows the stored profile");
  assert.ok(words().includes("Drama"), "the profile lists what the server holds");
  assert.ok(words().includes("Likes drama."), "the brief is shown");
  const fields = tagged("TEXTAREA");
  assert.equal(fields.length, 1, "one editor only");
  assert.equal(fields[0].getAttribute("aria-label"), "Titles", "the editor is for titles");
  assert.equal(fields[0].textContent, "tt1", "the stored titles are in the field");
  assert.ok(!/channel/i.test(words()), "no channel wording anywhere on the page");
  assert.equal(tagged("INPUT")[0].checked, true, "the switch follows the stored state");
});

test("the switch sends the new state and the page says so", async () => {
  reset();
  await openTaste();
  const input = tagged("INPUT")[0];
  input.checked = false;
  input.dispatch("change");
  await flush();
  const puts = requests.filter((r) => r.method === "PUT");
  assert.deepEqual(puts[puts.length - 1].body, { enabled: false }, "the switch sends the enabled state");
  assert.ok(words().includes("Taste is off"), "the page says what happened");
  assert.ok(words().includes("Your taste is not used until you turn it back on."), "the summary follows the switch");
});

test("a save the server refuses keeps the typed ids and shows the message", async () => {
  reset();
  await openTaste();
  putStatus = 400;
  putError = "exclude.title is a list of up to 1 entries.";
  const field = tagged("TEXTAREA")[0];
  field.value = "tt2, tt3";
  button("Save titles").dispatch("click");
  await flush();
  assert.ok(words().includes("exclude.title is a list of up to 1 entries."), "the refusal is on the screen");
  assert.equal(tagged("TEXTAREA")[0].value, "tt2, tt3", "what was typed stays in the field");
});

test("a page the server will not load shows the message and keeps the Back button", async () => {
  reset();
  getStatus = 500;
  await openTaste();
  assert.ok(words().includes("The server is not available"), "the failure is on the screen");
  assert.ok(button("Back"), "the Back button is still there");
});

test("Back returns to the start screen", async () => {
  reset();
  await openTaste();
  button("Back").dispatch("click");
  await flush();
  assert.equal(globalThis.location.hash, "", "the route is home again");
  assert.ok(button("What the server knows about your taste"), "the start screen is back");
  assert.equal(classed("taste-view").length, 0, "the taste view is gone");
});

test("a signed-out session on the taste route shows the sign-in state, not an empty page", async () => {
  reset();
  getStatus = 401;
  await openTaste();
  assert.ok(words().includes("Signed out"), "the page falls back to the sign-in state");
  assert.equal(classed("taste-view").length, 0, "the taste view is not left on the screen");
});