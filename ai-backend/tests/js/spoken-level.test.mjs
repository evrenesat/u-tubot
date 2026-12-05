// The spoken-answer level of the real phone page (main.js): the shell's setting goes with every question, a cue in
// the question ("in detail") sets the level for that question only, and the page reads an answer only when its own
// level is not off.
import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";

const requests = [];
let accepted = 0;
const spokenTexts = [];
// the web setting of the stored policy; the server resolves `auto` to it, and a cue in the question overrides it
let webSetting = "medium";
const resolved = new Map();

const never = () => new Promise(() => {});
// the level the server resolves for a question, as `research.submit` does (`spoken_level` in the reply and the view)
function levelFor(sent, question) {
  if (/\b(briefly|in short|quickly)\b/i.test(question) && !/\bin detail\b/i.test(question)) return "short";
  if (/\b(in detail|tell me everything|read it all)\b/i.test(question)) return "full";
  return sent === "auto" ? webSetting : sent;
}
const answerFor = (id, question) => ({
  id,
  question,
  mode: "quick",
  status: "done",
  steps: [],
  answer: { spoken: "The harbour bridge opened in 1932.", blocks: [] },
  seconds: 1,
  // no server audio yet: the page falls back to its own voice, which is what these tests watch
  speech: "none",
  spoken_level: resolved.get(id),
  about: null,
  created_at: new Date().toISOString(),
  session_id: null,
  parent_id: null,
});

function route(url, method) {
  const path = url.split("?")[0];
  if (path === "/v1/auth/session") return { user: { id: "u" }, admin: false, class: "normal", csrf: "t", via: "cookie", has_password: false };
  if (path === "/v1/me") return { features: {} };
  if (path === "/v1/me/screen") return never();
  if (path === "/v1/me/research/sessions") return { items: [], next: null };
  if (path === "/v1/me/research" && method === "POST") {
    accepted += 1;
    const body = requests[requests.length - 1].body;
    resolved.set(String(accepted), levelFor(body.spoken_detail, body.question));
    return { id: String(accepted), mode: "quick", status: "working", held: false, spoken_level: resolved.get(String(accepted)) };
  }
  const m = /^\/v1\/me\/research\/([^/]+)$/.exec(path);
  if (m && method === "GET") return answerFor(decodeURIComponent(m[1]), "question " + accepted);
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
globalThis.document = {
  ...globalThis.document,
  getElementById: (id) => (["strip", "stage", "askbar", "phone"].includes(id) ? element(id) : null),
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
globalThis.window.addEventListener = () => {};
globalThis.window.UtubotNative = { speak: (text) => spokenTexts.push(text) };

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
Node.prototype.querySelectorAll = function (selector) {
  const m = /^([a-z]*)(?:\.([\w-]+))?$/i.exec(selector);
  if (!m) return [];
  return allIn(this).slice(1).filter((n) => (!m[1] || n.tagName === m[1].toUpperCase()) && (!m[2] || (n._class && n._class.has(m[2]))));
};
Node.prototype.querySelector = function (selector) {
  return this.querySelectorAll(selector)[0] || null;
};

const flush = () => new Promise((resolve) => setTimeout(resolve, 40));
const posts = () => requests.filter((r) => r.method === "POST");

await import("../../src/utubot/web/ui/js/phone/main.js");
await flush();
const phone = globalThis.window.utubotPhone;

async function askOnce(level, question) {
  if (level !== null) phone.setSpokenDetail(level);
  requests.length = 0;
  spokenTexts.length = 0;
  phone.ask(question, "auto", { source: "voice" });
  await flush();
  await flush();
}

test("the level the shell names goes with every question", async () => {
  await askOnce("medium", "who built the harbour bridge");
  assert.equal(posts().length, 1);
  assert.equal(posts()[0].body.spoken_detail, "medium");
  assert.deepEqual(spokenTexts, ["The harbour bridge opened in 1932."], "the answer is read");
});

test("off sends off and reads nothing", async () => {
  await askOnce("off", "who painted the harbour bridge");
  assert.equal(posts()[0].body.spoken_detail, "off");
  assert.deepEqual(spokenTexts, [], "nothing is read aloud");
});

test("a cue in the question sets the level for that question only", async () => {
  await askOnce("off", "who designed the harbour bridge, in detail");
  assert.equal(posts()[0].body.spoken_detail, "off", "the setting still goes with the question");
  assert.deepEqual(spokenTexts, ["The harbour bridge opened in 1932."], "the cue reads it anyway");

  await askOnce("short", "tell me everything about the harbour bridge");
  assert.equal(posts()[0].body.spoken_detail, "short");
  assert.deepEqual(spokenTexts, ["The harbour bridge opened in 1932."], "and the other way round it is read");
});

test("an unknown level from the shell, or none chosen on the phone, is auto: the web setting applies", async () => {
  await askOnce("loud", "when did the harbour bridge open");
  assert.equal(posts()[0].body.spoken_detail, "auto");
  assert.equal(spokenTexts.length, 1);
});

test("web Off with no level chosen on the phone: the page reads nothing, server or phone voice", async () => {
  webSetting = "off";
  await askOnce(null, "who built the harbour bridge");
  assert.equal(posts()[0].body.spoken_detail, "auto", "the phone chose none");
  assert.deepEqual(spokenTexts, [], "the server's Off is authoritative");
  webSetting = "medium";
});

test("a typed question under web Off reads nothing", async () => {
  webSetting = "off";
  await askOnce(null, "who built the harbour bridge");
  assert.equal(posts()[0].body.spoken_detail, "auto");
  assert.deepEqual(spokenTexts, []);
  webSetting = "medium";
});

test("phone Off reads nothing even when the web setting is Medium", async () => {
  webSetting = "medium";
  await askOnce("off", "who built the harbour bridge");
  assert.deepEqual(spokenTexts, []);
});

test("phone Medium overrides web Off", async () => {
  webSetting = "off";
  await askOnce("medium", "who built the harbour bridge");
  assert.equal(posts()[0].body.spoken_detail, "medium");
  assert.deepEqual(spokenTexts, ["The harbour bridge opened in 1932."]);
  webSetting = "medium";
});
