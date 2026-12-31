import assert from "node:assert/strict";
import { test } from "node:test";

import { createController, WORKING_DELAY_MS } from "../../src/content/controller.js";
import { TRANSCRIPT_POLL_VIEW_MS } from "../../src/shared/panelmodel.js";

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
function harness(table = {}, stored = { key: null }, options = {}) {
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
    expand: options.expand ?? (() => {}),
    openSettings: () => {
      opened += 1;
    },
    reload: () => {},
    timer: options.timer,
    captions: options.captions,
  });

  return { controller, sent, drawn, last: () => drawn.at(-1).state, opened: () => opened };
}

function failure(code, fields = {}) {
  return Object.assign(new Error(code), { code, status: null, retry_after_s: null, ...fields });
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

/** A clock and a timer the test drives, as `panelmodel.test.js` has */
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

test("a video page asks nothing of the server: the kept key and the cache are read, the idle hint drawn", async () => {
  const h = harness();
  h.controller.show(A);
  await settle();

  assert.deepEqual(h.sent.map((message) => message.type), ["prompt.kept.read", "summary.cached", "summary.cached"]);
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

test("a video change starts from nothing and asks nothing of the server until Summarize", async () => {
  const h = harness();
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  const asked = () => h.sent.filter((message) => message.type === "summary" || message.type === "prompts.list").length;
  const before = asked();

  h.controller.show(B);
  await settle();

  assert.equal(asked(), before, "only the cache is read for the new video");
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

test("the kept prompt is read when the page opens and written only by a prompt click", async () => {
  const h = harness();
  h.controller.show(A);
  await settle();

  assert.deepEqual(h.sent.map((message) => message.type), ["prompt.kept.read", "summary.cached", "summary.cached"]);

  h.controller.summarize();
  await settle();
  h.drawn.at(-1).handlers.onPrompt("brief");
  await settle();

  assert.equal(h.sent.filter((message) => message.type === "prompt.kept.write").length, 1);
});

test("show reads the kept key alone and the two models read the cache only", async () => {
  const h = harness({
    "summary.cached": (payload) => (payload.prompt === "panel" ? ready(`short of ${payload.video_id}`) : null),
  }, { key: "brief" });
  h.controller.show(A);
  await settle();

  const cached = h.sent.filter((message) => message.type === "summary.cached");
  assert.deepEqual(cached.map((message) => message.payload.prompt).sort(), ["brief", "panel"]);
  assert.equal(h.sent.some((message) => message.type === "prompts.list" || message.type === "summary"), false);

  const state = h.last();
  assert.equal(state.short.phase, "ready");
  assert.equal(state.short.text, `short of ${A}`);
  assert.equal(state.long.phase, "idle");
});

test("a cached summary shows when the page opens, the panel expands once, the prompt list is not asked", async () => {
  let expanded = 0;
  const h = harness({ "summary.cached": () => ready("held") }, { key: null }, { expand: () => { expanded += 1; } });
  h.controller.show(A);
  await settle();

  assert.equal(expanded, 1, "the panel opens once, for the first cached answer");
  assert.deepEqual(h.sent.map((message) => message.type), ["prompt.kept.read", "summary.cached", "summary.cached"]);

  const state = h.last();
  assert.equal(state.short.text, "held");
  assert.equal(state.long.text, "held");
  assert.deepEqual(state.long.prompts, [], "the prompt row appears on the first Summarize");
});

test("with nothing cached the idle hint stays and the panel stays closed", async () => {
  let expanded = 0;
  const h = harness({}, { key: null }, { expand: () => { expanded += 1; } });
  h.controller.show(A);
  await settle();

  assert.equal(expanded, 0);
  assert.equal(h.last(), null);
});

test("an answer that arrives while the panel host is not mounted opens the panel when it is mounted", async () => {
  let mounted = false;
  let expanded = 0;
  const h = harness({ "summary.cached": () => ready("held") }, { key: null }, {
    expand: () => {
      if (!mounted) {
        return false;
      }

      expanded += 1;
      return true;
    },
  });
  h.controller.show(A);
  await settle();

  assert.equal(expanded, 0, "the host is not mounted: the one-shot is not spent");

  mounted = true;
  h.controller.expandIfAnswer();
  assert.equal(expanded, 1, "the answer that showed while the host was down opens the panel after the mount");

  h.controller.expandIfAnswer();
  assert.equal(expanded, 1, "the panel opens once");
});

test("the re-check after the mount opens nothing when nothing is cached", async () => {
  let expanded = 0;
  const h = harness({}, { key: null }, { expand: () => { expanded += 1; return true; } });
  h.controller.show(A);
  await settle();
  h.controller.expandIfAnswer();

  assert.equal(expanded, 0);
  assert.equal(h.last(), null);
});

test("a later Summarize asks only the blocks that are not ready", async () => {
  const h = harness({ "summary.cached": (payload) => (payload.prompt === "panel" ? ready("held short") : null) });
  h.controller.show(A);
  await settle();

  h.controller.summarize();
  await settle();

  const asked = h.sent.filter((message) => message.type === "summary");
  assert.equal(asked.length, 1, "only the long block is asked");
  assert.equal(asked[0].payload.prompt, "summary");

  const state = h.last();
  assert.equal(state.short.text, "held short", "the cached short summary stays");
  assert.equal(state.long.text, `text of ${A} for summary`);
});

test("the working indicator shows only after WORKING_DELAY_MS", async () => {
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  const clock = fakeClock();
  const h = harness({ summary: () => held }, { key: null }, { timer: clock });
  h.controller.show(A);
  await settle();

  h.controller.summarize();
  await settle();

  assert.equal(h.last(), null, "the fresh loading state is not drawn");
  assert.equal(clock.pending(), 1, "the indicator waits for the injected timer");

  clock.advance(WORKING_DELAY_MS);
  assert.equal(h.last().long.phase, "loading");

  release(ready("slow", "panel"));
  await settle();
  assert.equal(h.last().short.phase, "ready");
});

test("a fast answer never flashes the working indicator", async () => {
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  const clock = fakeClock();
  const h = harness({ summary: () => held }, { key: null }, { timer: clock });
  h.controller.show(A);
  await settle();

  h.controller.summarize();
  await settle();
  assert.equal(h.last(), null);

  release(ready("fast", "panel"));
  await settle();

  assert.equal(h.last().short.phase, "ready");
  assert.equal(clock.pending(), 0, "the armed timer is dropped by the fast answer");

  clock.advance(WORKING_DELAY_MS * 2);
  assert.equal(h.drawn.filter((entry) => entry.state && [entry.state.short?.phase, entry.state.long?.phase].includes("loading")).length, 0);
});

test("a tab that becomes visible again re-reads the cache for the blocks that are not ready", async () => {
  let cached = false;
  const h = harness({ "summary.cached": () => (cached ? ready("made in another tab") : null) });
  h.controller.show(A);
  await settle();
  assert.equal(h.last(), null, "nothing is cached at the open");

  cached = true;
  h.controller.refresh();
  await settle();

  const state = h.last();
  assert.equal(state.short.text, "made in another tab");
  assert.equal(state.long.text, "made in another tab");
});

test("a visibility refresh never disturbs a block that is running", async () => {
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  const h = harness({ summary: () => held });
  h.controller.show(A);
  await settle();

  h.controller.summarize();
  await settle();
  const cachedBefore = h.sent.filter((message) => message.type === "summary.cached").length;

  h.controller.refresh();
  await settle();

  assert.equal(h.sent.filter((message) => message.type === "summary.cached").length, cachedBefore, "the running block is not re-read");

  release(ready("done", "panel"));
  await settle();
  assert.equal(h.last().short.phase, "ready");
});

test("with a transcription running for a video, navigating to another makes no transcript request for the first", async () => {
  const clock = fakeClock();
  const h = harness(
    {
      summary: () => ({ status: "needs_transcript", transcriptStatus: "none", canTranscribe: true, message: "No captions." }),
      transcribe: () => ({ status: "queued", transcriptStatus: "transcribing", progressPercent: 0 }),
      transcript: () => ({ status: "transcribing", transcriptStatus: "transcribing", progressPercent: 25 }),
    },
    { key: null },
    { timer: clock },
  );
  h.controller.show(A);
  h.controller.summarize();
  await settle();
  assert.equal(h.last().long.phase, "needs_transcript");

  h.drawn.at(-1).handlers.onTranscribe();
  await settle();
  assert.equal(h.last().long.phase, "transcribing");

  h.controller.show(B);
  await settle();
  const before = h.sent.filter((message) => message.type === "transcript").length;

  clock.advance(TRANSCRIPT_POLL_VIEW_MS * 3);
  await settle();

  assert.equal(h.sent.filter((message) => message.type === "transcript").length, before, "the video left is not asked for again");
});

const TURKISH_TRACKS = {
  tracks: [{ lang: "tr", kind: "manual", name: "Turkish", format: "json3", body: "{\"events\":[]}", original: true }],
};

test("Summarize uploads the page's caption track before asking either summary", async () => {
  const order = [];
  const h = harness(
    {
      "captions.client": () => {
        order.push("captions");
        return { stored: true, reason: "stored", lang: "tr", kind: "manual", tracks: 1 };
      },
      summary: (payload) => {
        order.push("summary");
        return ready(`text of ${payload.video_id} for ${payload.prompt}`, payload.prompt);
      },
    },
    { key: null },
    { captions: async () => TURKISH_TRACKS },
  );
  h.controller.show(A);
  await settle();
  h.controller.summarize();
  await settle();

  assert.equal(order[0], "captions", "the upload goes before the first summary request");
  assert.equal(order.filter((item) => item === "captions").length, 1);
  assert.equal(order.filter((item) => item === "summary").length, 2);

  const upload = h.sent.find((message) => message.type === "captions.client");
  assert.deepEqual(upload.payload, {
    video_id: A,
    tracks: TURKISH_TRACKS.tracks,
    meta: { title: "A film", channel: "A channel", durationSec: 125, isLive: false },
  });
});

test("a page with no caption track sends no upload and asks the summaries as before", async () => {
  const h = harness({}, { key: null }, { captions: async () => null });
  h.controller.show(A);
  await settle();
  h.controller.summarize();
  await settle();

  assert.equal(h.sent.filter((message) => message.type === "captions.client").length, 0);
  assert.equal(h.sent.filter((message) => message.type === "summary").length, 2);
  assert.equal(h.last().long.phase, "ready");
});

test("a refused caption upload does not stop the summaries", async () => {
  const h = harness(
    { "captions.client": () => failure("timeout") },
    { key: null },
    { captions: async () => TURKISH_TRACKS },
  );
  h.controller.show(A);
  await settle();
  h.controller.summarize();
  await settle();

  assert.equal(h.sent.filter((message) => message.type === "captions.client").length, 1);
  assert.equal(h.sent.filter((message) => message.type === "summary").length, 2);
  assert.equal(h.last().long.phase, "ready");
});

test("a second Summarize during the caption read waits for the upload before asking summaries", async () => {
  const order = [];
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  const h = harness(
    {
      "captions.client": () => {
        order.push("captions");
        return { stored: true, reason: "stored", lang: "tr", kind: "manual", tracks: 1 };
      },
      summary: (payload) => {
        order.push("summary");
        return ready(`text of ${payload.video_id} for ${payload.prompt}`, payload.prompt);
      },
    },
    { key: null },
    {
      captions: async () => {
        await gate;
        return TURKISH_TRACKS;
      },
    },
  );
  h.controller.show(A);
  await settle();

  const first = h.controller.summarize();
  await settle();
  assert.equal(h.sent.filter((message) => message.type === "summary").length, 0, "no summary while the caption read is pending");

  const second = h.controller.summarize();
  await settle();
  assert.equal(h.sent.filter((message) => message.type === "summary").length, 0, "the second click also waits");

  release();
  await Promise.all([first, second]);
  await settle();

  assert.equal(order[0], "captions", "the upload goes before any summary request");
  assert.equal(order.filter((item) => item === "captions").length, 1);
  assert.equal(order.filter((item) => item === "summary").length, 2);
  assert.equal(h.sent.filter((message) => message.type === "summary").length, 2);
});

test("a later Summarize of the same video does not upload the captions again", async () => {
  let reads = 0;
  const h = harness(
    {},
    { key: null },
    {
      captions: async () => {
        reads += 1;
        return TURKISH_TRACKS;
      },
    },
  );
  h.controller.show(A);
  await settle();
  h.controller.summarize();
  await settle();
  h.controller.summarize();
  await settle();

  assert.equal(reads, 1);
  assert.equal(h.sent.filter((message) => message.type === "captions.client").length, 1);
});
