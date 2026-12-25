import assert from "node:assert/strict";
import { test } from "node:test";

import {
  createPanelModel,
  MAX_POLLS,
  MAX_RETRY_MS,
  MIN_RETRY_MS,
  DEFAULT_RETRY_MS,
  PANEL_PROMPT,
  Phase,
  Slot,
  TRANSCRIPT_POLL_VIEW_MS,
} from "../../src/shared/panelmodel.js";

const VIDEO = "aaaaaaaaaaa";

/**
 * A clock and a timer the test drives, as `countdown.test.js` has: `advance(ms)` runs every timer that came due.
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
 * The five calls of the source, answering from a queue per call: an `Error` in the queue rejects, anything else
 * resolves. Every call is recorded with its arguments.
 */
function fakeSource() {
  const source = {
    calls: { summary: [], cached: [], prompts: [], transcribe: [], transcript: [] },
    next: { summary: [], cached: [], prompts: [], transcribe: [], transcript: [] },
  };

  function take(name, ...args) {
    source.calls[name].push(args);
    const value = source.next[name].length > 0 ? source.next[name].shift() : null;

    return value instanceof Error ? Promise.reject(value) : Promise.resolve(value);
  }

  source.summary = (videoId, prompt, options) => take("summary", videoId, prompt, options);
  source.summaryCached = (videoId, prompt) => take("cached", videoId, prompt);
  source.prompts = () => take("prompts");
  source.transcribe = (videoId) => take("transcribe", videoId);
  source.transcript = (videoId) => take("transcript", videoId);

  return source;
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

function pending() {
  return { status: "pending" };
}

function delayed(retryAfterSec) {
  return { status: "pending", transcriptStatus: "delayed", error: "YouTube is slowing us down", retryAfterSec };
}

function transcribing(progressPercent, estimateSec = 240) {
  return { status: "pending", transcriptStatus: "transcribing", progressPercent, estimateSec };
}

function running(progressPercent, estimateSec = -1) {
  return { status: "transcribing", progressPercent, estimateSec };
}

function httpError(status, message) {
  const error = new Error(message);
  error.code = "http";
  error.status = status;
  return error;
}

function rateLimited(retryAfterSec) {
  const error = new Error("HTTP 429: slow down");
  error.code = "rate_limited";
  error.status = 429;
  error.retry_after_s = retryAfterSec;
  return error;
}

function harness(options = {}) {
  const clock = fakeClock();
  const source = fakeSource();
  const states = [];
  const model = createPanelModel({
    source,
    slot: options.slot ?? Slot.GLANCE,
    videoId: "videoId" in options ? options.videoId : VIDEO,
    prompt: options.prompt ?? null,
    timer: clock,
    onState: (state) => states.push(state),
  });

  return { clock, source, states, model, last: () => states[states.length - 1] };
}

/** Lets every promise of the model settle before the test looks at the states */
function settle() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

test("the glance asks the panel prompt and draws the ready summary", async () => {
  const { source, model, last } = harness();
  source.next.summary.push(ready("→ Yes.\nBecause."));

  await model.start();
  await settle();

  assert.deepEqual(source.calls.summary[0], [VIDEO, PANEL_PROMPT, { retry: false }]);
  assert.deepEqual(source.calls.cached, [[VIDEO, PANEL_PROMPT]]);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "→ Yes.\nBecause.");
  assert.equal(last().source, "youtube_captions");
});

test("the glance shows the loading state while the request is up", async () => {
  const { source, states, model } = harness();
  source.next.summary.push(ready("text"));

  const running = model.start();
  assert.equal(states[0].phase, Phase.LOADING);

  await running;
  await settle();
  assert.equal(states[states.length - 1].phase, Phase.READY);
});

test("the glance falls back to the first prompt when the backend refuses the panel prompt", async () => {
  const { source, model, last } = harness();
  source.next.prompts.push(promptList());
  source.next.summary.push(httpError(404, "HTTP 404: no such prompt"), ready("the short one"));

  await model.start();
  await settle();

  assert.deepEqual(source.calls.summary.map((call) => call[1]), [PANEL_PROMPT, "builtin/short"]);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "the short one");
});

test("the glance falls back on a 400 too", async () => {
  const { source, model, last } = harness();
  source.next.prompts.push(promptList());
  source.next.summary.push(httpError(400, "HTTP 400: refused"), ready("text"));

  await model.start();
  await settle();

  assert.deepEqual(source.calls.summary.map((call) => call[1]), [PANEL_PROMPT, "builtin/short"]);
  assert.equal(last().phase, Phase.READY);
});

test("the glance does not fall back on another status", async () => {
  const { source, states, model, last } = harness();
  source.next.summary.push(httpError(500, "HTTP 500: boom"));

  await model.start();
  await settle();

  assert.equal(source.calls.summary.length, 1);
  assert.equal(source.calls.prompts.length, 0);
  assert.equal(last().phase, Phase.PROBLEM);
  assert.equal(last().code, "http");
  assert.equal(last().status, 500);
  assert.equal(states.length, 2);
});

test("the long slot asks the prompt kept for the session", async () => {
  const { source, model, last } = harness({ slot: Slot.LONG, prompt: "builtin/short" });
  source.next.summary.push(ready("the short one"));

  await model.start();
  await settle();

  assert.deepEqual(source.calls.summary[0], [VIDEO, "builtin/short", { retry: false }]);
  assert.equal(source.calls.prompts.length, 0);
  assert.equal(last().phase, Phase.READY);
});

test("the long slot asks the backend's default when no prompt was kept", async () => {
  const { source, model, last } = harness({ slot: Slot.LONG });
  source.next.prompts.push(promptList());
  source.next.summary.push(ready("the tldr"));

  await model.start();
  await settle();

  assert.deepEqual(source.calls.summary[0], [VIDEO, "builtin/tldr", { retry: false }]);
  assert.equal(last().phase, Phase.READY);
});

test("a ready summary the session holds is drawn without a request", async () => {
  const { source, model, last } = harness();
  source.next.cached.push(ready("held"));

  await model.start();
  await settle();

  assert.equal(source.calls.summary.length, 0);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "held");
});

test("a cached answer that is not ready is not kept", async () => {
  const { source, model, last } = harness();
  source.next.cached.push(pending());
  source.next.summary.push(ready("asked again"));

  await model.start();
  await settle();

  assert.equal(source.calls.summary.length, 1);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "asked again");
});

test("a cache-only start draws the held summary and sends no request", async () => {
  const { source, model, last } = harness();
  source.next.cached.push(ready("held"));

  await model.start({ cacheOnly: true });
  await settle();

  assert.equal(source.calls.summary.length, 0);
  assert.equal(source.calls.prompts.length, 0);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "held");
});

test("a cache-only start with nothing held stays idle and sends nothing", async () => {
  const { source, states, model } = harness();

  await model.start({ cacheOnly: true });
  await settle();

  assert.deepEqual(source.calls.cached, [[VIDEO, PANEL_PROMPT]]);
  assert.equal(source.calls.summary.length, 0);
  assert.equal(source.calls.prompts.length, 0);
  assert.equal(model.getState().phase, Phase.IDLE);
  assert.deepEqual(states, [], "no state is published when nothing is held");
});

test("a cache-only long start without a kept prompt reads the cache without a prompt and the list", async () => {
  const { source, model } = harness({ slot: Slot.LONG });
  source.next.cached.push(null);

  await model.start({ cacheOnly: true });
  await settle();

  assert.deepEqual(source.calls.cached, [[VIDEO, null]]);
  assert.equal(source.calls.prompts.length, 0);
  assert.equal(source.calls.summary.length, 0);
});

test("a cache-only long start reads the kept prompt", async () => {
  const { source, model, last } = harness({ slot: Slot.LONG, prompt: "builtin/short" });
  source.next.cached.push(ready("kept"));

  await model.start({ cacheOnly: true });
  await settle();

  assert.deepEqual(source.calls.cached, [[VIDEO, "builtin/short"]]);
  assert.equal(source.calls.summary.length, 0);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "kept");
});

test("a pending answer is asked again at most six long polls, then pending with Retry", async () => {
  const { source, model, last } = harness();
  for (let poll = 0; poll < MAX_POLLS; poll += 1) {
    source.next.summary.push(pending());
  }

  await model.start();
  await settle();

  assert.equal(source.calls.summary.length, MAX_POLLS);
  assert.equal(last().phase, Phase.PENDING);
});

test("the user's Retry asks again with retry true", async () => {
  const { source, model, last } = harness();

  for (let poll = 0; poll < MAX_POLLS; poll += 1) {
    source.next.summary.push(pending());
  }

  source.next.summary.push(ready("after the retry"));
  await model.start();
  await settle();
  assert.equal(last().phase, Phase.PENDING);

  await model.retry();
  await settle();

  assert.deepEqual(source.calls.summary[MAX_POLLS], [VIDEO, PANEL_PROMPT, { retry: true }]);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "after the retry");
});

test("a failed answer with a reason offers nothing to try", async () => {
  const { source, model, last } = harness();
  source.next.summary.push({ status: "failed", error: "This video is private", reason: "private" });

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.FAILED);
  assert.equal(last().error, "This video is private");
  assert.equal(last().reason, "private");
  assert.equal(last().canRetry, false);
});

test("a failed answer of the model can be retried and transcribed", async () => {
  const { source, model, last } = harness();
  source.next.summary.push({ status: "failed", error: "transcription failed", canTranscribe: true, estimateSec: 300 });

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.FAILED);
  assert.equal(last().canRetry, true);
  assert.equal(last().canTranscribe, true);
  assert.equal(last().estimateMinutes, 5);
});

test("a video without captions offers the transcription with its estimate", async () => {
  const { source, model, last } = harness();
  source.next.summary.push({
    status: "needs_transcript",
    transcriptStatus: "none",
    message: "No captions. Transcribe the audio in the background?",
    canTranscribe: true,
    estimateSec: 241,
  });

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.NEEDS_TRANSCRIPT);
  assert.equal(last().message, "No captions. Transcribe the audio in the background?");
  assert.equal(last().canTranscribe, true);
  assert.equal(last().estimateMinutes, 5);
});

test("a delayed answer counts down and asks again once at zero", async () => {
  const { clock, source, model, last } = harness();
  source.next.summary.push(delayed(3), ready("→ Yes."));

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.DELAYED);
  assert.equal(last().error, "YouTube is slowing us down");
  assert.equal(last().retryInSec, 3);
  assert.equal(source.calls.summary.length, 1);

  clock.advance(1000);
  assert.equal(last().retryInSec, 2);
  assert.equal(source.calls.summary.length, 1);

  clock.advance(2000);
  await settle();

  assert.equal(source.calls.summary.length, 2);
  assert.equal(last().phase, Phase.READY);
  assert.equal(clock.pending(), 0);
});

test("the wait of a delayed answer stays within bounds", async () => {
  const { clock, source, model, last } = harness();
  source.next.summary.push(delayed(0), delayed(100000), delayed(-1));

  await model.start();
  await settle();
  assert.equal(last().retryInSec, MIN_RETRY_MS / 1000);

  clock.advance(MIN_RETRY_MS);
  await settle();
  assert.equal(last().retryInSec, MAX_RETRY_MS / 1000);

  clock.advance(MAX_RETRY_MS);
  await settle();
  assert.equal(last().retryInSec, DEFAULT_RETRY_MS / 1000);
  assert.equal(source.calls.summary.length, 3);
});

test("a delayed model that was disposed is not asked again", async () => {
  const { clock, source, states, model } = harness();
  source.next.summary.push(delayed(30));

  await model.start();
  await settle();
  const shown = states.length;

  model.dispose();
  clock.advance(60000);
  await settle();

  assert.equal(source.calls.summary.length, 1);
  assert.equal(clock.pending(), 0);
  assert.equal(states.length, shown);
});

test("a running transcription is followed every four seconds", async () => {
  const { clock, source, model, last } = harness();
  source.next.summary.push(transcribing(35), ready("the summary"));
  source.next.transcript.push(running(60, 120), { status: "ok" });

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.TRANSCRIBING);
  assert.equal(last().progressPercent, 35);
  assert.equal(last().estimateMinutes, 4);

  clock.advance(TRANSCRIPT_POLL_VIEW_MS - 1);
  assert.equal(source.calls.transcript.length, 0);

  clock.advance(1);
  await settle();

  assert.equal(source.calls.transcript.length, 1);
  assert.equal(last().progressPercent, 60);
  assert.equal(last().estimateMinutes, 2);

  clock.advance(TRANSCRIPT_POLL_VIEW_MS);
  await settle();

  assert.equal(source.calls.summary.length, 2);
  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "the summary");
  assert.equal(clock.pending(), 0);
});

test("a failed transcription ends with its error", async () => {
  const { clock, source, model, last } = harness();
  source.next.summary.push(transcribing(10));
  source.next.transcript.push({ status: "failed", error: "transcription failed" });

  await model.start();
  await settle();
  clock.advance(TRANSCRIPT_POLL_VIEW_MS);
  await settle();

  assert.equal(last().phase, Phase.FAILED);
  assert.equal(last().error, "transcription failed");
  assert.equal(last().canRetry, true);
  assert.equal(clock.pending(), 0);
});

test("a transcript the backend forgot goes back to the summary", async () => {
  const { clock, source, model, last } = harness();
  source.next.summary.push(transcribing(10), ready("the summary"));
  source.next.transcript.push({ status: "unknown" });

  await model.start();
  await settle();
  clock.advance(TRANSCRIPT_POLL_VIEW_MS);
  await settle();

  assert.equal(source.calls.summary.length, 2);
  assert.equal(last().phase, Phase.READY);
});

test("the transcribe action starts the job and follows its progress", async () => {
  const { clock, source, model, last } = harness({ slot: Slot.LONG, prompt: "builtin/tldr" });
  source.next.summary.push({ status: "needs_transcript", transcriptStatus: "none", canTranscribe: true, estimateSec: 240 });
  source.next.transcribe.push(running(0));
  source.next.transcript.push(running(25), { status: "ok" });
  source.next.summary.push(ready("The long summary"));

  await model.start();
  await settle();
  assert.equal(last().phase, Phase.NEEDS_TRANSCRIPT);

  await model.transcribe();
  await settle();

  assert.deepEqual(source.calls.transcribe, [[VIDEO]]);
  assert.equal(last().phase, Phase.TRANSCRIBING);
  assert.equal(last().progressPercent, 0);

  clock.advance(TRANSCRIPT_POLL_VIEW_MS);
  await settle();
  assert.equal(last().progressPercent, 25);

  clock.advance(TRANSCRIPT_POLL_VIEW_MS);
  await settle();

  assert.equal(last().phase, Phase.READY);
  assert.equal(last().text, "The long summary");
  assert.equal(clock.pending(), 0);
});

test("rate limited counts down, asks once more, then waits for the viewer", async () => {
  const { clock, source, model, last } = harness();
  source.next.summary.push(rateLimited(30), rateLimited(30), ready("after the retry"));

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.PROBLEM);
  assert.equal(last().code, "rate_limited");
  assert.equal(last().status, 429);
  assert.equal(last().retryInSec, 30);

  clock.advance(30000);
  await settle();

  assert.equal(source.calls.summary.length, 2);
  assert.equal(last().phase, Phase.PROBLEM);
  assert.equal(last().retryInSec, 0);
  assert.equal(clock.pending(), 0);

  await model.retry();
  await settle();

  assert.equal(source.calls.summary.length, 3);
  assert.equal(last().phase, Phase.READY);
});

test("a problem of the backend keeps its code and status", async () => {
  const { source, model, last } = harness();
  const error = new Error("The request timed out");
  error.code = "timeout";
  source.next.summary.push(error);

  await model.start();
  await settle();

  assert.equal(last().phase, Phase.PROBLEM);
  assert.equal(last().code, "timeout");
  assert.equal(last().status, null);
  assert.equal(last().retryInSec, 0);
});

test("dispose drops the request in flight and no late answer is drawn", async () => {
  const { clock, source, states, model } = harness();
  let answer = null;
  source.summary = () => new Promise((resolve) => {
    answer = resolve;
  });

  const running = model.start();
  await settle();
  const shown = states.length;

  model.dispose();
  answer(ready("late"));
  await running;
  await settle();
  clock.advance(60000);

  assert.equal(states.length, shown);
  assert.equal(model.getState().phase, Phase.IDLE);
});

test("a late answer of a request the viewer left is ignored", async () => {
  const { source, model, last } = harness();
  const held = [];
  source.summary = (videoId, prompt, options) => {
    source.calls.summary.push([videoId, prompt, options]);

    return new Promise((resolve) => {
      held.push(resolve);
    });
  };

  const first = model.start();
  await settle();
  const second = model.start();
  await settle();

  held[0](ready("the first summary"));
  await first;
  await settle();

  held[1](ready("the second summary"));
  await second;
  await settle();

  assert.equal(source.calls.summary.length, 2);
  assert.equal(last().text, "the second summary");
});

test("a model without a video does nothing", async () => {
  const { source, states, model } = harness({ videoId: null });

  await model.start();
  await model.retry();
  await model.transcribe();
  await settle();

  assert.deepEqual(source.calls, { summary: [], cached: [], prompts: [], transcribe: [], transcript: [] });
  assert.equal(states.length, 0);
});
test("an unavailable or refused video can be retried, a private one cannot", async () => {
  for (const [reason, canRetry] of [["unavailable", true], ["forbidden", true], ["private", false], ["too_long", false]]) {
    const { source, model, last } = harness();
    source.next.summary.push({ status: "failed", error: "x", reason });

    await model.start();
    await settle();

    assert.equal(last().canRetry, canRetry, reason);
  }
});

test("the release timings are the TV's: six long polls, a four-second transcript poll, a ten-second default wait", () => {
  assert.equal(MAX_POLLS, 6);
  assert.equal(TRANSCRIPT_POLL_VIEW_MS, 4000);
  assert.equal(DEFAULT_RETRY_MS, 10000);
});
