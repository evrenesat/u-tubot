import assert from "node:assert/strict";
import { test } from "node:test";

import { createController } from "../../src/content/controller.js";

const A = "aaaaaaaaaaa";
const B = "bbbbbbbbbbb";
const PROMPTS = { defaultKey: "summary", panelDefaultKey: "panel", sets: [{ prompts: [{ key: "summary", label: "Summary" }, { key: "brief", label: "Brief" }] }] };
const FACTS = { video_id: A, title: "A film", channel: "A channel", duration_s: 125, is_live: false };

function ready(text, prompt) {
  return { status: "ready", text, source: "backend", prompt, transcriptStatus: null, canTranscribe: false };
}

/**
 * A `send` that answers by message type from a table of functions; every message is recorded. An answer is a value,
 * an Error (rejects with its fields) or a promise.
 */
function harness(table = {}, stored = { key: null }) {
  const sent = [];
  const drawn = [];
  const answers = {
    "prompts.list": () => PROMPTS,
    "summary.cached": () => null,
    summary: (payload) => ready(`text of ${payload.video_id} for ${payload.prompt}`, payload.prompt),
    "options.open": () => ({ ok: true }),
    "prompt.kept.read": () => ({ key: stored.key }),
    "prompt.kept.write": (payload) => {
      stored.key = payload.key;
      return { ok: true };
    },
    ...table,
  };
  let opened = 0;
  const controller = createController({
    send: async (message) => {
      sent.push(message);
      const value = await answers[message.type](message.payload);

      if (value instanceof Error) {
        throw value;
      }

      return value;
    },
    meta: () => FACTS,
    draw: (state, handlers) => drawn.push({ state, handlers }),
    openSettings: () => {
      opened += 1;
    },
    reload: () => {},
  });

  return { controller, sent, drawn, last: () => drawn.at(-1).state, opened: () => opened };
}

function failure(code, fields = {}) {
  return Object.assign(new Error(code), { code, status: null, retry_after_s: null, ...fields });
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

test("a video page makes no request and draws the idle hint", async () => {
  const h = harness();
  h.controller.show(A);
  await settle();

  assert.deepEqual(h.sent, []);
  assert.equal(h.last(), null);
});

test("Summarize asks the short and the long summary with the facts of the page", async () => {
  const h = harness();
  h.controller.show(A);
  h.controller.summarize();
  await settle();

  const summaries = h.sent.filter((message) => message.type === "summary");
  assert.deepEqual(summaries.map((message) => message.payload.prompt).sort(), ["panel", "summary"]);

  for (const message of summaries) {
    assert.equal(message.payload.video_id, A);
    assert.deepEqual(message.payload.meta, { title: "A film", channel: "A channel", durationSec: 125, isLive: false });
  }

  assert.equal(h.sent.filter((message) => message.type === "prompts.list").length, 1, "the prompt list is asked once");
  const state = h.last();
  assert.equal(state.short.phase, "ready");
  assert.equal(state.short.text, `text of ${A} for panel`);
  assert.equal(state.long.phase, "ready");
  assert.equal(state.long.text, `text of ${A} for summary`);
  assert.deepEqual(state.long.prompts, [{ key: "summary", label: "Summary" }, { key: "brief", label: "Brief" }]);
  assert.equal(state.long.selectedKey, "summary");
});

test("a second Summarize click while the answers are in does not ask again", async () => {
  const h = harness();
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  const before = h.sent.length;
  h.controller.summarize();
  await settle();

  assert.equal(h.sent.length, before);
});

test("an answer for the video the viewer already left is never drawn", async () => {
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  const h = harness({
    summary: (payload) => (payload.video_id === A && payload.prompt === "panel" ? held : ready(`text of ${payload.video_id}`, payload.prompt)),
  });
  h.controller.show(A);
  h.controller.summarize();
  await settle();

  h.controller.show(B);
  h.controller.summarize();
  await settle();
  release(ready("TEXT OF A", "panel"));
  await settle();

  const everything = JSON.stringify(h.drawn.map((entry) => entry.state));
  assert.equal(everything.includes("TEXT OF A"), false);
  assert.equal(h.last().short.text, `text of ${B}`);
  assert.equal(h.controller.getVideoId(), B);
});

test("a video change starts from nothing and asks nothing until Summarize", async () => {
  const h = harness();
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  const before = h.sent.length;

  h.controller.show(B);
  await settle();

  assert.equal(h.sent.length, before);
  assert.equal(h.last(), null);
  assert.equal(h.controller.getViewState(), null);
});

test("the same video drawn again keeps its answers", async () => {
  const h = harness();
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  const before = h.sent.length;

  h.controller.show(A);

  assert.equal(h.sent.length, before);
  assert.equal(h.last().long.phase, "ready");
});

test("no server set up: one line (the long block speaks), Open settings reaches the settings page", async () => {
  const h = harness({
    "prompts.list": () => failure("not_configured"),
    summary: () => failure("not_configured"),
  });
  h.controller.show(A);
  h.controller.summarize();
  await settle();

  const state = h.last();
  assert.equal(state.short, undefined, "the same problem is not said twice");
  assert.equal(state.long.phase, "problem");
  assert.equal(state.long.code, "not_configured");

  h.drawn.at(-1).handlers.onOpenSettings();
  await settle();

  assert.equal(h.sent.at(-1).type, "options.open");
  assert.equal(h.opened(), 1);
});

test("Summarize after the problem was fixed asks again", async () => {
  let configured = false;
  const h = harness({
    summary: (payload) => (configured ? ready("fine", payload.prompt) : failure("not_configured")),
  });
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  assert.equal(h.last().long.phase, "problem");

  configured = true;
  h.controller.summarize();
  await settle();

  assert.equal(h.last().long.phase, "ready");
  assert.equal(h.last().short.phase, "ready");
});

test("no captions: the server's message is shown as written and Transcribe is offered", async () => {
  const h = harness({
    summary: () => ({ status: "needs_transcript", message: "This video has no captions yet.", canTranscribe: true, estimateSec: 120, transcriptStatus: "none" }),
  });
  h.controller.show(A);
  h.controller.summarize();
  await settle();

  const state = h.last();
  assert.equal(state.long.phase, "needs_transcript");
  assert.equal(state.long.message, "This video has no captions yet.");
  assert.equal(state.long.canTranscribe, true);
});

test("a prompt click asks the long summary once and the prompt is kept for the next video", async () => {
  const h = harness();
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  const before = h.sent.filter((message) => message.type === "summary").length;

  h.drawn.at(-1).handlers.onPrompt("brief");
  await settle();

  const asked = h.sent.filter((message) => message.type === "summary");
  assert.equal(asked.length, before + 1);
  assert.equal(asked.at(-1).payload.prompt, "brief");
  assert.equal(h.last().long.selectedKey, "brief");
  assert.equal(h.last().long.keptKey, "brief");
  assert.equal(h.last().short.text, `text of ${A} for panel`, "the short summary is not asked again");

  h.controller.show(B);
  h.controller.summarize();
  await settle();

  const second = h.sent.filter((message) => message.type === "summary" && message.payload.video_id === B);
  assert.deepEqual(second.map((message) => message.payload.prompt).sort(), ["brief", "panel"]);
});

test("Retry asks again, with retry set, the blocks that failed and only those", async () => {
  let failing = true;
  const h = harness({
    summary: (payload) => (payload.prompt === "panel" ? ready("short", "panel") : failing ? failure("unreachable") : ready("long", payload.prompt)),
  });
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  assert.equal(h.last().long.phase, "problem");

  failing = false;
  const before = h.sent.filter((message) => message.type === "summary").length;
  h.drawn.at(-1).handlers.onRetry();
  await settle();

  const asked = h.sent.filter((message) => message.type === "summary").slice(before);
  assert.equal(asked.length, 1);
  assert.equal(asked[0].payload.retry, true);
  assert.equal(h.last().long.phase, "ready");
});

test("dispose drops what is under way and draws nothing more", async () => {
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  const h = harness({ summary: () => held });
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  const drawnBefore = h.drawn.length;

  h.controller.dispose();
  release(ready("late", "panel"));
  await settle();

  assert.equal(h.drawn.length, drawnBefore);
  assert.equal(h.controller.getVideoId(), null);
});

test("the prompt the viewer chose is kept for the next page load", async () => {
  const stored = { key: null };
  const first = harness({}, stored);
  first.controller.show(A);
  first.controller.summarize();
  await settle();
  first.last().long.prompts.length;
  first.controller.handlers.onPrompt("brief");
  await settle();

  assert.equal(stored.key, "brief");

  const second = harness({}, stored);
  second.controller.show(A);
  second.controller.summarize();
  await settle();

  const long = second.sent.filter((message) => message.type === "summary" && message.payload.prompt !== "panel");
  assert.deepEqual(long.map((message) => message.payload.prompt), ["brief"]);
  assert.equal(second.last().long.selectedKey, "brief");
});

test("a kept prompt this server does not list is dropped and the default stands", async () => {
  const h = harness({}, { key: "gone" });
  h.controller.show(A);
  h.controller.summarize();
  await settle();

  const long = h.sent.filter((message) => message.type === "summary" && message.payload.prompt !== "panel");
  assert.deepEqual(long.map((message) => message.payload.prompt), ["summary"]);
});

test("nothing is read or written about the kept prompt before Summarize", async () => {
  const h = harness();
  h.controller.show(A);
  await settle();

  assert.deepEqual(h.sent, []);
});
