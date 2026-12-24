// The real phone page (main.js) with a stubbed DOM and backend: an own-voice echo draws "Ask anyway" on the answer, the
// Conversation and the document views, the click sends the question as a voice turn with force, and a Listen tap records
// the spoken text so its echo is caught.
import { test } from "node:test";
import assert from "node:assert/strict";

import { Node } from "./dom-stub.mjs";

const requests = [];
const listeners = {};
const replies = new Map();
let accepted = 0;
let heldNext = null;

const never = () => new Promise(() => {});
const answerFor = (id) => replies.get(id) || { id, question: "Who is the keeper?", mode: "quick", status: "done", steps: [], answer: { spoken: "The film is about a lighthouse keeper.", blocks: [] }, seconds: 1, speech: "ready", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null };

function route(url, method, body) {
  const path = url.split("?")[0];
  if (path === "/v1/auth/session") return { user: { id: "u" }, admin: false, class: "normal", csrf: "t", via: "cookie", has_password: false };
  if (path === "/v1/me") return { features: {} };
  if (path === "/v1/me/screen") return never();
  if (path === "/v1/me/research/sessions") return { items: [], next: null };
  if (path === "/v1/me/research/sessions/77") return { id: "77", title: "Lighthouse talk", count: 0, tasks: [] };
  if (path === "/v1/me/research" && method === "POST") {
    if (heldNext) {
      const reason = heldNext;
      heldNext = null;
      return { held: true, text: body.question, reason };
    }
    accepted += 1;
    return { id: String(accepted), mode: "quick", status: "working", held: false };
  }
  const m = /^\/v1\/me\/research\/([^/]+)$/.exec(path);
  if (m && method === "GET") return answerFor(decodeURIComponent(m[1]));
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

const flush = () => new Promise((resolve) => setTimeout(resolve, 30));
const stage = () => element("stage");
const tags = (node, tag) => allIn(node).filter((n) => n.tagName === tag);
const buttons = (label) => allIn(stage()).filter((n) => n.tagName === "BUTTON" && n.textContent === label);
const heldTexts = () => allIn(stage()).filter((n) => n.tagName === "P" && n.className === "held-text").map((n) => n.textContent.slice(1, -1));

await import("../../src/utubot/web/ui/js/phone/main.js");
await flush();
const phone = globalThis.window.utubotPhone;
phone.setSendAfter(0);

function hashTo(hash) {
  globalThis.location.hash = hash;
  listeners.hashchange();
}

test("an own-voice echo on the answer view: Ask anyway sends the text as a voice turn with force, once", async () => {
  phone.ask("Who is the keeper?", "auto", { onset_ago_ms: 100, source: "voice" });
  await flush();
  requests.length = 0;

  phone.ask("the film is about a lighthouse", "auto");
  await flush();
  assert.equal(requests.filter((r) => r.method === "POST").length, 0, "the echo is not sent");
  assert.deepEqual(heldTexts(), ["the film is about a lighthouse"]);
  assert.equal(buttons("Ask anyway").length, 1, "the answer view has the card");

  buttons("Ask anyway")[0].dispatch("click");
  await flush();
  const posts = requests.filter((r) => r.method === "POST");
  assert.equal(posts.length, 1, "one request for the click");
  assert.equal(posts[0].body.question, "the film is about a lighthouse");
  assert.equal(posts[0].body.source, "voice");
  assert.equal(posts[0].body.force, true);
  assert.deepEqual(heldTexts(), [], "the card is dismissed, the text is not ignored a second time");
});

test("the Conversation view draws the held card too, so an ignored echo there has Ask anyway", async () => {
  hashTo("#/s/77");
  await flush();
  phone.ask("the film is about a lighthouse", "auto");
  await flush();
  assert.deepEqual(heldTexts(), ["the film is about a lighthouse"]);
  assert.equal(buttons("Ask anyway").length, 1, "the thread view has the card");
});

test("playing the answer with Listen records the spoken text, so its echo is caught", async () => {
  phone.setSpokenDetail("off");
  const id = String(accepted + 1);
  replies.set(id, { id, question: "Who sings?", mode: "quick", status: "done", steps: [], answer: { spoken: "Tom Hanks is herding sheep in the valley.", blocks: [] }, seconds: 1, speech: "ready", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  phone.ask("Who sings?", "auto");
  await flush();
  await flush();
  hashTo("#/r/" + id);
  await flush();
  await flush();
  await flush();
  const play = allIn(stage()).find((n) => n.tagName === "BUTTON" && n.className === "play-btn");
  assert.ok(play, "the Listen button is drawn");
  play.dispatch("click");
  await flush();
  phone.ask("tom hanks is herding sheep", "auto");
  await flush();
  assert.ok(heldTexts().includes("tom hanks is herding sheep"), "the echo of the Listen replay is ignored");
  assert.equal(requests.filter((r) => r.method === "POST" && r.body.question === "tom hanks is herding sheep").length, 0);
});

test("the follow-up box on a finished answer: heading, field, aria-label, placeholder and mic are pinned", async () => {
  const id = String(accepted + 1);
  replies.set(id, { id, question: "Who is the keeper?", mode: "quick", status: "done", steps: [], answer: { spoken: "The keeper is a lighthouse man.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  hashTo("#/r/" + id);
  await flush();
  await flush();
  const box = allIn(stage()).find((n) => n.tagName === "SECTION" && n.className === "followup");
  assert.ok(box, "the follow-up section is drawn under the answer");
  assert.equal(tags(box, "H2").map((n) => n.textContent).join("|"), "Ask a follow-up");
  const field = tags(box, "TEXTAREA")[0];
  assert.equal(field.attributes.placeholder, "Ask about this");
  assert.equal(field.attributes["aria-label"], "Ask a follow-up");
  assert.equal(tags(box, "BUTTON").filter((n) => n.attributes["aria-label"] === "Send follow-up").length, 1);
});

test("a follow-up keeps the question and the spoken line it answers at the top of the thread", async () => {
  const id = String(accepted + 1);
  replies.set(id, { id, question: "Who is the keeper?", mode: "quick", status: "done", steps: [], answer: { spoken: "The keeper is a lighthouse man.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  hashTo("#/r/" + id);
  await flush();
  await flush();
  const box = allIn(stage()).find((n) => n.tagName === "SECTION" && n.className === "followup");
  tags(box, "TEXTAREA")[0].value = "And what is his age?";
  tags(box, "BUTTON").find((n) => n.attributes["aria-label"] === "Send follow-up").dispatch("click");
  listeners.hashchange();
  await flush();
  const follow = String(accepted);
  replies.set(follow, { id: follow, question: "And what is his age?", mode: "quick", status: "done", steps: [], answer: { spoken: "He is sixty.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: id });
  hashTo("#/r/" + follow);
  await flush();
  await flush();
  const thread = allIn(stage()).find((n) => n.tagName === "BUTTON" && n.className === "thread-so-far");
  assert.ok(thread, "the thread line is drawn above the follow-up's answer");
  assert.equal(tags(thread, "STRONG")[0].textContent, "Who is the keeper?");
  assert.ok(allIn(thread).some((n) => n.textContent === "The keeper is a lighthouse man."), "the spoken line of the previous answer is shown");
});

test("a reloaded follow-up rebuilds the thread line from its parent answer", async () => {
  const parent = String(accepted + 1);
  const follow = String(accepted + 2);
  replies.set(parent, { id: parent, question: "Who is the keeper?", mode: "quick", status: "done", steps: [], answer: { spoken: "The keeper is a lighthouse man.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  replies.set(follow, { id: follow, question: "And what is his age?", mode: "quick", status: "done", steps: [], answer: { spoken: "He is sixty.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: parent });
  hashTo("#/r/" + follow);
  await flush();
  await flush();
  const thread = allIn(stage()).find((n) => n.tagName === "BUTTON" && n.className === "thread-so-far");
  assert.ok(thread, "the thread line is drawn after a reload of the follow-up");
  assert.equal(tags(thread, "STRONG")[0].textContent, "Who is the keeper?");
  assert.ok(allIn(thread).some((n) => n.textContent === "The keeper is a lighthouse man."), "the spoken line of the parent is shown");
});

test("a follow-up the server holds keeps its parent when Ask anyway is tapped", async () => {
  const id = String(accepted + 1);
  replies.set(id, { id, question: "Who is the keeper?", mode: "quick", status: "done", steps: [], answer: { spoken: "The keeper is a lighthouse man.", blocks: [] }, seconds: 1, speech: "none", about: null, created_at: new Date().toISOString(), session_id: null, parent_id: null });
  hashTo("#/r/" + id);
  await flush();
  await flush();
  const box = allIn(stage()).find((n) => n.tagName === "SECTION" && n.className === "followup");
  assert.ok(box, "the follow-up box of the open answer is drawn");
  requests.length = 0;
  heldNext = "short";
  tags(box, "TEXTAREA")[0].value = "and why is that";
  tags(box, "BUTTON").find((n) => n.attributes["aria-label"] === "Send follow-up").dispatch("click");
  await flush();
  assert.ok(heldTexts().includes("and why is that"), "the held follow-up draws the card");
  const card = allIn(stage()).find((n) => n.className === "held-card rise" && allIn(n).some((p) => p.className === "held-text" && p.textContent.slice(1, -1) === "and why is that"));
  const askBtn = tags(card, "BUTTON").find((n) => n.textContent === "Ask anyway");
  assert.ok(askBtn, "the held card has Ask anyway");
  askBtn.dispatch("click");
  await flush();
  const posts = requests.filter((r) => r.method === "POST");
  assert.equal(posts.length, 2, "the held send and the Ask anyway send");
  assert.equal(posts[1].body.question, "and why is that");
  assert.equal(posts[1].body.force, true);
  assert.equal(posts[1].body.parent_id, id, "the held follow-up keeps the answer it was asked on");
});

test("a spoken question carries the language the recogniser heard, a typed one none, and Ask anyway keeps it", async () => {
  hashTo("");
  await flush();
  requests.length = 0;
  phone.ask("Bu köprü neden önemli?", "auto", { language: "tr", onset_ago_ms: 100, source: "voice" });
  await flush();
  const asked = requests.filter((r) => r.method === "POST");
  assert.equal(asked.length, 1, "the spoken question is sent");
  assert.equal(asked[0].body.question_language, "tr");
  assert.equal(asked[0].body.source, "voice");

  requests.length = 0;
  phone.ask("Who is the keeper?", "auto");
  await flush();
  const typed = requests.filter((r) => r.method === "POST");
  assert.equal(typed.length, 1);
  assert.equal(typed[0].body.question_language, undefined, "a typed question carries no language");

  requests.length = 0;
  heldNext = "short";
  phone.ask("neden önemli", "auto", { language: "tr", source: "voice" });
  await flush();
  assert.ok(heldTexts().includes("neden önemli"), "the held question draws the card");
  const card = allIn(stage()).find((n) => n.className === "held-card rise" && allIn(n).some((p) => p.className === "held-text" && p.textContent.slice(1, -1) === "neden önemli"));
  const askBtn = tags(card, "BUTTON").find((n) => n.textContent === "Ask anyway");
  assert.ok(askBtn, "the held card has Ask anyway");
  askBtn.dispatch("click");
  await flush();
  const posts = requests.filter((r) => r.method === "POST");
  assert.equal(posts.length, 2, "the held send and the Ask anyway send");
  assert.equal(posts[1].body.force, true);
  assert.equal(posts[1].body.question_language, "tr", "Ask anyway keeps the language it was heard in");
});
