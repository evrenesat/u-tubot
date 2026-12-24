import assert from "node:assert/strict";
import { test } from "node:test";

import { createController, WORKING_DELAY_MS } from "../../src/content/controller.js";
import { PANEL_PROMPT, Phase } from "../../src/shared/panelmodel.js";

const VIDEO = "aaaaaaaaaaa";
const OTHER = "bbbbbbbbbbb";
const META = { title: "The video", channel: "The channel", duration_s: 240 };
const WORKING = [Phase.LOADING, Phase.PENDING, Phase.TRANSCRIBING];

/**
 * The clock and the timer the test drives, as `panelmodel.test.js` has: `advance(ms)` runs every timer that came due.
 */
function fakeClock() {
  let now = 0;
  let nextId = 1;
  const pending = new Map();

  return {
    now: () => now,
    setTimer: (task, ms) => {
      const id = nextId++;
      pending.set(id, { at: now + ms, task });
      return id;
    },
    clearTimer: (id) => pending.delete(id),
    pending: () => pending.size,
    advance(ms) {
      const until = now + ms;

      for (;;) {
        const due = [...pending.entries()].filter(([, timer]) => timer.at <= until).sort((a, b) => a[1].at - b[1].at)[0];

        if (!due) {
          break;
        }

        const [id, timer] = due;
        pending.delete(id);
        now = timer.at;
        timer.task();
      }

      now = until;
    },
  };
}

/**
 * The document of the content script, as far as the controller cares: its `visibilityState` and the one listener it
 * puts on it. `fire()` is the tab becoming visible or hidden again.
 */
function fakeDocument() {
  const listeners = [];

  return {
    visibilityState: "visible",
    addEventListener(name, listener) {
      if (name === "visibilitychange") {
        listeners.push(listener);
      }
    },
    removeEventListener(name, listener) {
      const at = listeners.indexOf(listener);

      if (name === "visibilitychange" && at >= 0) {
        listeners.splice(at, 1);
      }
    },
    fire() {
      for (const listener of [...listeners]) {
        listener();
      }
    },
    listeners: () => listeners.length,
  };
}

/**
 * The background as the controller sees it: every message is recorded and answered from a queue per type, or from the
 * queue of one prompt (`when`). The two prompt-kept messages answer from a session object, as the router's storage
 * does. `hold(message)` keeps a message unanswered until `release(index, value)`.
 */
function fakeBackend(options = {}) {
  const sent = [];
  const queues = { summary: [], "summary.cached": [], "prompts.list": [], transcribe: [], transcript: [] };
  const keyed = new Map();
  const session = { prompt: options.keptPrompt ?? null };
  const held = [];
  const hold = options.hold ?? (() => false);

  function take(type, prompt) {
    const promptQueue = prompt == null ? null : keyed.get(`${type}|${prompt}`);

    if (promptQueue?.length) {
      return promptQueue.shift();
    }

    const queue = queues[type] ?? [];
    return queue.length ? queue.shift() : null;
  }

  function send(message) {
    sent.push(message);

    if (message.type === "prompt.kept.read") {
      return Promise.resolve({ prompt: session.prompt });
    }

    if (message.type === "prompt.kept.write") {
      const prompt = message.payload?.prompt;
      session.prompt = typeof prompt === "string" && prompt ? prompt : null;
      return Promise.resolve({ prompt: session.prompt });
    }

    if (hold(message)) {
      return new Promise((resolve, reject) => held.push({ message, resolve, reject }));
    }

    const value = take(message.type, message.payload?.prompt);

    return value instanceof Error ? Promise.reject(value) : Promise.resolve(value);
  }

  return {
    send,
    sent,
    queues,
    session,
    held,
    /** The answers of one type for one prompt, in the order they are asked for */
    when(type, prompt, ...values) {
      const key = `${type}|${prompt}`;

      if (!keyed.has(key)) {
        keyed.set(key, []);
      }

      keyed.get(key).push(...values);
    },
    of(type) {
      return sent.filter((message) => message.type === type);
    },
    types() {
      return sent.map((message) => message.type);
    },
    release(index, value) {
      const [entry] = held.splice(index, 1);
      entry.resolve(value);
    },
  };
}

function promptList() {
  return {
    defaultKey: "builtin/tldr",
    panelDefaultKey: "builtin/glance",
    sets: [
      {
        id: "builtin",
        prompts: [
          { key: "builtin/short", label: "Short" },
          { key: "builtin/tldr", label: "TL;DR" },
          { key: "builtin/glance", label: "Glance" },
        ],
      },
    ],
  };
}

function ready(text) {
  return { status: "ready", text, source: "youtube_captions" };
}

function timeout() {
  const error = new Error("The request timed out");
  error.code = "timeout";
  return error;
}

function harness(options = {}) {
  const backend = fakeBackend(options);
  const clock = fakeClock();
  const document = fakeDocument();
  const states = [];
  const controller = createController({
    send: backend.send,
    meta: () => META,
    timer: clock,
    document,
    onState: (state) => states.push(state),
  });

  return {
    backend,
    clock,
    document,
    controller,
    states,
    last: () => states[states.length - 1],
    working: (state) => WORKING.includes(state?.short?.phase) || WORKING.includes(state?.long?.phase),
  };
}

/** Lets every promise of the controller settle before the test looks at the states */
function settle() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

test("a watch page open asks the session prompt and the caches, and draws a ready one", async () => {
  const { backend, controller, states } = harness();
  backend.queues["summary.cached"].push(ready("the cached panel summary"));

  await controller.open(VIDEO);
  await settle();

  assert.deepEqual(backend.types(), ["prompt.kept.read", "summary.cached"]);
  assert.deepEqual(backend.of("summary.cached")[0].payload, { video_id: VIDEO, prompt: PANEL_PROMPT });
  assert.equal(states.length, 1);
  assert.equal(states[0].short.phase, Phase.READY);
  assert.equal(states[0].short.text, "the cached panel summary");
  assert.equal(states[0].long, null);
});

test("a watch page open makes no summary request and no prompt request", async () => {
  const { backend, controller } = harness();

  await controller.open(VIDEO);
  await settle();

  assert.equal(backend.of("summary").length, 0);
  assert.equal(backend.of("prompts.list").length, 0);
});

test("a cache that holds nothing ready draws nothing", async () => {
  const { backend, controller, states } = harness();
  backend.queues["summary.cached"].push({ status: "pending" });

  await controller.open(VIDEO);
  await settle();

  assert.equal(states.length, 0);
});

test("the prompt kept for the session is asked for as well", async () => {
  const { backend, controller, states } = harness({ keptPrompt: "builtin/short" });
  backend.queues["summary.cached"].push(ready("the panel one"), ready("the short one"));

  await controller.open(VIDEO);
  await settle();

  assert.deepEqual(
    backend.of("summary.cached").map((message) => message.payload.prompt),
    [PANEL_PROMPT, "builtin/short"],
  );
  assert.equal(states[0].short.text, "the panel one");
  assert.equal(states[0].long.text, "the short one");
  assert.equal(states[0].long.keptKey, "builtin/short");
});

test("Summarize asks both summaries at once, with the facts of the video", async () => {
  const { backend, controller } = harness();
  backend.queues["prompts.list"].push(promptList());
  backend.queues.summary.push(ready("the short one"), ready("the long one"));

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  assert.equal(backend.of("summary").length, 2);

  for (const message of backend.of("summary")) {
    assert.deepEqual(message.payload.meta, { title: "The video", channel: "The channel", durationSec: 240 });
    assert.equal(message.payload.video_id, VIDEO);
  }

  const prompts = backend.of("summary").map((message) => message.payload.prompt);
  assert.ok(prompts.includes(PANEL_PROMPT));
  assert.ok(prompts.includes("builtin/tldr"));
});

test("the prompt list is asked once per page load", async () => {
  const { backend, controller } = harness();
  backend.queues["prompts.list"].push(promptList());
  backend.queues.summary.push(ready("one"), ready("two"), ready("three"), ready("four"));

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();
  controller.summarize();
  await settle();

  assert.equal(backend.of("prompts.list").length, 1);
});

test("the long summary asks the prompt kept for the session", async () => {
  const { backend, controller } = harness({ keptPrompt: "builtin/short" });
  backend.queues["prompts.list"].push(promptList());
  backend.queues.summary.push(ready("the short one"));

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  const asked = backend.of("summary").map((message) => message.payload.prompt);
  assert.deepEqual(asked.sort(), [PANEL_PROMPT, "builtin/short"].sort());
});

test("a prompt click keeps it for the session and asks the long summary with it", async () => {
  const { backend, controller, last } = harness();
  backend.queues["prompts.list"].push(promptList());
  backend.when("summary", PANEL_PROMPT, ready("the first"));
  backend.when("summary", "builtin/tldr", ready("the long one"));
  backend.when("summary", "builtin/short", ready("the kept one"));

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  await controller.choosePrompt("builtin/short");
  await settle();

  assert.deepEqual(
    backend.of("prompt.kept.write").map((message) => message.payload.prompt),
    ["builtin/short"],
  );
  assert.equal(backend.session.prompt, "builtin/short");
  assert.equal(backend.of("summary").at(-1).payload.prompt, "builtin/short");
  assert.equal(last().long.phase, Phase.READY);
  assert.equal(last().long.text, "the kept one");
  assert.equal(last().long.selectedKey, "builtin/short");
  assert.equal(last().long.keptKey, "builtin/short");
});

test("an answer of a video the viewer has left is dropped", async () => {
  const { backend, controller, states } = harness({
    hold: (message) => message.type === "summary" && message.payload.video_id === VIDEO,
  });
  backend.queues["prompts.list"].push(promptList());

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  await controller.open(OTHER);
  await settle();
  const shown = states.length;

  backend.release(0, ready("the late one"));
  await settle();

  assert.equal(states.length, shown);
});

test("an answer of an older generation of the same video is dropped", async () => {
  const { backend, controller, states } = harness({
    hold: (message) => message.type === "summary" && message.payload.video_id === VIDEO,
  });
  backend.queues["prompts.list"].push(promptList());

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  await controller.open(VIDEO);
  await settle();
  const shown = states.length;

  backend.release(0, ready("the late one"));
  await settle();

  assert.equal(states.length, shown);
});

test("close drops the models and their late answers", async () => {
  const { backend, controller, states } = harness({
    hold: (message) => message.type === "summary",
  });
  backend.queues["prompts.list"].push(promptList());

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  controller.close();
  const shown = states.length;
  backend.release(0, ready("the late one"));
  await settle();
  controller.summarize();
  await settle();

  assert.equal(states.length, shown);
  assert.equal(backend.of("summary").length, 2);
});

test("the tab becoming visible again re-reads the caches", async () => {
  const { backend, controller, document, last } = harness();

  await controller.open(VIDEO);
  await settle();
  assert.equal(document.listeners(), 1);

  backend.queues["summary.cached"].push(ready("made in the popup"));
  document.fire();
  await settle();

  assert.equal(backend.of("summary.cached").length, 2);
  assert.equal(last().short.text, "made in the popup");

  document.visibilityState = "hidden";
  document.fire();
  await settle();

  assert.equal(backend.of("summary.cached").length, 2);
});

test("the working indicator is drawn only after 300 ms", async () => {
  const { backend, clock, controller, states } = harness({ hold: (message) => message.type === "summary" });
  backend.queues["prompts.list"].push(promptList());

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  clock.advance(WORKING_DELAY_MS - 1);
  assert.equal(states.length, 0);

  clock.advance(1);
  assert.equal(states.length, 1);
  assert.ok(WORKING.includes(states[0].short.phase));
});

test("an answer that comes within 300 ms never draws the working indicator", async () => {
  const { backend, clock, controller, states } = harness();
  backend.queues["prompts.list"].push(promptList());
  backend.queues.summary.push(ready("quick"));

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  assert.equal(states.length, 1);
  assert.equal(states[0].short.phase, Phase.READY);
  assert.equal(clock.pending(), 0);
});

test("Retry asks the model that offers it again", async () => {
  const { backend, controller, last } = harness();
  backend.queues["prompts.list"].push(promptList());
  backend.when("summary", PANEL_PROMPT, ready("the short one"));
  backend.when("summary", "builtin/tldr", timeout(), ready("after the retry"));

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  assert.equal(last().long.phase, Phase.PROBLEM);
  assert.equal(last().long.code, "timeout");

  controller.handlers.onRetry();
  await settle();

  assert.equal(backend.of("summary").at(-1).payload.retry, true);
  assert.equal(last().long.phase, Phase.READY);
  assert.equal(last().long.text, "after the retry");
});

test("Transcribe goes to the model that offers it", async () => {
  const { backend, controller, last } = harness();
  backend.queues["prompts.list"].push(promptList());
  backend.when("summary", PANEL_PROMPT, ready("the short one"));
  backend.when(
    "summary",
    "builtin/tldr",
    { status: "needs_transcript", transcriptStatus: "none", canTranscribe: true, estimateSec: 240 },
    ready("after the transcription"),
  );
  backend.queues.transcript.push({ status: "ok" });

  await controller.open(VIDEO);
  await settle();
  controller.summarize();
  await settle();

  assert.equal(last().long.phase, Phase.NEEDS_TRANSCRIPT);

  await controller.handlers.onTranscribe();
  await settle();

  assert.deepEqual(
    backend.of("transcribe").map((message) => message.payload.video_id),
    [VIDEO],
  );
  assert.equal(last().long.phase, Phase.READY);
  assert.equal(last().long.text, "after the transcription");
});

test("Open settings spends the options message", async () => {
  const { backend, controller } = harness();

  await controller.open(VIDEO);
  await settle();
  controller.handlers.onOpenSettings();
  await settle();

  assert.equal(backend.of("options.open").length, 1);
});

test("a controller that has no video does nothing", async () => {
  const { backend, controller, states } = harness();

  controller.summarize();
  await controller.choosePrompt("builtin/short");
  await controller.visible();
  await settle();

  assert.deepEqual(backend.sent, []);
  assert.equal(states.length, 0);
});