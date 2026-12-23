import assert from "node:assert/strict";
import { test } from "node:test";

import { createCountdown } from "../../src/shared/countdown.js";
import {
  Action,
  createPanelModel,
  DEFAULT_RETRY_MS,
  MAX_RETRY_MS,
  MIN_RETRY_MS,
  Mode,
  PANEL_PROMPT,
  Phase,
  retrySeconds,
  TRANSCRIPT_POLL_PANEL_MS,
  TRANSCRIPT_POLL_VIEW_MS,
} from "../../src/shared/panelmodel.js";
import {
  delayedWithCountdown,
  failureLine,
  noCaptionsLong,
  noCaptionsShort,
  retryIn,
  transcribeAction,
  transcribing as transcribingText,
} from "../../src/shared/statetext.js";

const VIDEO = { videoId: "abcdefghijk", title: "Title", channel: "Channel", durationSec: 240 };

const PROMPTS = {
  defaultKey: "builtin/tldr",
  panelDefaultKey: "builtin/glance",
  sets: [
    {
      id: "builtin",
      prompts: [
        { key: "builtin/glance", label: "Glance", isDefault: false, isPanelDefault: true },
        { key: "builtin/tldr", label: "TL;DR", isDefault: true, isPanelDefault: false },
        { key: "builtin/takeaways", label: "Key takeaways", isDefault: false, isPanelDefault: false },
      ],
    },
  ],
};

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}

function fakeScheduler() {
  let now = 0;
  let nextId = 1;
  const tasks = new Map();

  return {
    schedule(fn, ms) {
      const id = nextId++;
      tasks.set(id, { at: now + ms, fn });
      return id;
    },
    cancel(id) {
      tasks.delete(id);
    },
    advance(ms) {
      const target = now + ms;
      while (true) {
        let earliest = null;
        for (const [id, task] of tasks) {
          if (task.at <= target && (!earliest || task.at < earliest.task.at)) {
            earliest = { id, task };
          }
        }
        if (!earliest) {
          break;
        }
        tasks.delete(earliest.id);
        now = earliest.task.at;
        earliest.task.fn();
      }
      now = target;
    },
  };
}

function fakeSource() {
  const source = {
    sessionPrompt: null,
    prompts: PROMPTS,
    summaryCalls: [],
    summaryDeferred: deferred(),
    transcriptDeferred: deferred(),
    transcribeDeferred: deferred(),
    forgetCalls: [],
    setPromptCalls: [],
    getSessionPrompt() {
      return source.sessionPrompt;
    },
    setSessionPrompt(key) {
      source.sessionPrompt = key;
      source.setPromptCalls.push(key);
    },
    promptsObserve() {
      return Promise.resolve(source.prompts);
    },
    summaryObserve(video, promptKey) {
      source.summaryCalls.push({ video, promptKey });
      return source.summaryDeferred.promise;
    },
    transcribeObserve(video) {
      return source.transcribeDeferred.promise;
    },
    transcriptObserve() {
      return source.transcriptDeferred.promise;
    },
    forgetFailuresObserve(videoId) {
      source.forgetCalls.push(videoId);
      return Promise.resolve(true);
    },
    getCachedPrompts() {
      return null;
    },
    getCachedSummary() {
      return null;
    },
  };
  return source;
}

function flush() {
  return new Promise((resolve) => setImmediate(resolve));
}

function ready(text, extra = {}) {
  return { status: "ready", text, source: "youtube_captions", transcriptStatus: "ok", ...extra };
}

function delayed(retryAfterSec = 4, error = "YouTube is slowing us down") {
  return { status: "pending", transcriptStatus: "delayed", error, retryAfterSec };
}

function failed(extra = {}) {
  return { status: "failed", error: "the model failed", transcriptStatus: null, ...extra };
}

function transcribingAnswer(progressPercent, estimateSec = 240) {
  return { status: "pending", transcriptStatus: "transcribing", progressPercent, estimateSec };
}

function needsTranscript(extra = {}) {
  return { status: "needs_transcript", transcriptStatus: "none", message: "No captions. Transcribe?", canTranscribe: true, estimateSec: 240, ...extra };
}

test("the panel asks prompt=panel and labels the answer with the panel default", async () => {
  const scheduler = fakeScheduler();
  const source = fakeSource();
  const states = [];
  const model = createPanelModel(source, Mode.PANEL, { onState: (state) => states.push(state) }, scheduler);

  model.show(VIDEO);
  await flush();
  assert.equal(source.summaryCalls[0].promptKey, PANEL_PROMPT);
  assert.equal(model.getState().phase, Phase.LOADING);

  source.summaryDeferred.resolve(ready("Short glance"));
  await flush();
  assert.equal(model.getState().phase, Phase.READY);
  assert.equal(model.getState().text, "Short glance");
  assert.equal(model.getState().promptLabel, "Glance");
  assert.equal(model.getState().action(), Action.NONE);
});

test("a rejected panel prompt falls back to the first prompt of the list", async () => {
  const source = fakeSource();
  const model = createPanelModel(source, Mode.PANEL, { onState: () => {} }, fakeScheduler());

  model.show(VIDEO);
  await flush();
  const error = new Error("HTTP 404: refused");
  error.code = 404;
  source.summaryDeferred.reject(error);
  source.summaryDeferred = deferred();
  await flush();

  assert.equal(source.summaryCalls.length, 2);
  assert.equal(source.summaryCalls[1].promptKey, "builtin/glance");

  source.summaryDeferred.resolve(ready("Fallback glance"));
  await flush();
  assert.equal(model.getState().phase, Phase.READY);
  assert.equal(model.getState().promptLabel, "Glance");
});

test("a video without captions shows the backend message and offers transcription", async () => {
  const scheduler = fakeScheduler();
  const source = fakeSource();
  const model = createPanelModel(source, Mode.PANEL, { onState: () => {} }, scheduler);

  model.show(VIDEO);
  await flush();
  source.summaryDeferred.resolve(needsTranscript());
  await flush();

  const state = model.getState();
  assert.equal(state.phase, Phase.NEEDS_TRANSCRIPT);
  assert.equal(state.action(), Action.TRANSCRIBE);
  assert.equal(noCaptionsShort(state), "No captions. Transcribe?");
  assert.equal(transcribeAction(state), "Transcribe in background (~4 min)");

  model.transcribe();
  source.transcribeDeferred.resolve({ status: "transcribing", progressPercent: 0, estimateSec: 240 });
  await flush();
  assert.equal(model.getState().phase, Phase.TRANSCRIBING);
  assert.equal(model.getState().progressPercent, 0);

  source.transcriptDeferred.resolve({ status: "transcribing", progressPercent: 50, estimateSec: 240 });
  scheduler.advance(TRANSCRIPT_POLL_PANEL_MS);
  await flush();
  assert.equal(model.getState().progressPercent, 50);
  assert.equal(transcribingText(model.getState()), "Transcribing… 50% (~4 min)");
});

test("a finished transcription asks for the summary again", async () => {
  const scheduler = fakeScheduler();
  const source = fakeSource();
  const model = createPanelModel(source, Mode.VIEW, { onState: () => {} }, scheduler);

  model.show(VIDEO);
  await flush();
  source.summaryDeferred.resolve(transcribingAnswer(25));
  await flush();
  assert.equal(model.getState().phase, Phase.TRANSCRIBING);

  source.transcriptDeferred.resolve({ status: "ok" });
  source.summaryDeferred = deferred();
  scheduler.advance(TRANSCRIPT_POLL_VIEW_MS);
  await flush();
  assert.equal(source.summaryCalls.length, 2);

  source.summaryDeferred.resolve(ready("Long text"));
  await flush();
  assert.equal(model.getState().phase, Phase.READY);
  assert.equal(model.getState().text, "Long text");
});

test("a delayed answer counts down and asks again after retry_after_s", async () => {
  const scheduler = fakeScheduler();
  const source = fakeSource();
  const model = createPanelModel(source, Mode.VIEW, { onState: () => {} }, scheduler);

  model.show(VIDEO);
  await flush();
  source.summaryDeferred.resolve(delayed(4));
  await flush();
  assert.equal(model.getState().phase, Phase.DELAYED);
  assert.equal(model.getState().retryInSec, 4);
  assert.equal(delayedWithCountdown(model.getState()), "YouTube is slowing us down\nRetrying in 4 s");

  source.summaryDeferred = deferred();
  scheduler.advance(3000);
  await flush();
  assert.equal(model.getState().retryInSec, 1);
  assert.equal(retryIn(model.getState()), "Retrying in 1 s");
  assert.equal(source.summaryCalls.length, 1);

  scheduler.advance(1000);
  await flush();
  assert.equal(source.summaryCalls.length, 2);

  source.summaryDeferred.resolve(ready("After delay"));
  await flush();
  assert.equal(model.getState().phase, Phase.READY);
});

test("a failed answer offers Retry unless the video itself has a reason", async () => {
  const source = fakeSource();
  const model = createPanelModel(source, Mode.PANEL, { onState: () => {} }, fakeScheduler());

  model.show(VIDEO);
  await flush();
  source.summaryDeferred.resolve(failed());
  await flush();
  assert.equal(model.getState().phase, Phase.FAILED);
  assert.equal(model.getState().action(), Action.RETRY);
  assert.equal(failureLine(model.getState()), "Failed: the model failed");

  source.summaryDeferred = deferred();
  model.retry();
  await flush();
  assert.deepEqual(source.forgetCalls, [VIDEO.videoId]);
  assert.equal(source.summaryCalls.length, 2);

  source.summaryDeferred.resolve(failed({ reason: "private" }));
  await flush();
  assert.equal(model.getState().action(), Action.NONE);
  assert.equal(model.getState().reason, "private");
  assert.equal(failureLine(model.getState()), "Failed: the model failed (private)");
});

test("the Summary view starts with the session prompt, and pinning one keeps it", async () => {
  const source = fakeSource();
  const model = createPanelModel(source, Mode.VIEW, { onState: () => {} }, fakeScheduler());

  model.show(VIDEO);
  await flush();
  assert.equal(source.summaryCalls[0].promptKey, "builtin/tldr");

  source.summaryDeferred = deferred();
  model.pin("builtin/takeaways");
  await flush();
  assert.deepEqual(source.setPromptCalls, ["builtin/takeaways"]);
  assert.equal(source.summaryCalls[1].promptKey, "builtin/takeaways");
  assert.equal(model.getSelectedKey(), "builtin/takeaways");
  source.summaryDeferred.resolve(ready("Takeaways"));
  await flush();
  assert.equal(model.getState().promptLabel, "Key takeaways");
});

test("a late answer for the previous video is ignored", async () => {
  const source = fakeSource();
  const states = [];
  const model = createPanelModel(source, Mode.PANEL, { onState: (state) => states.push(state) }, fakeScheduler());
  const other = { videoId: "bbbbbbbbbbb" };

  model.show(VIDEO);
  await flush();
  const oldAnswer = source.summaryDeferred;
  source.summaryDeferred = deferred();
  model.show(other);
  await flush();
  const countBefore = states.length;
  oldAnswer.resolve(ready("Old video text"));
  await flush();

  assert.equal(model.getState().video.videoId, other.videoId);
  assert.equal(model.getState().phase, Phase.LOADING);
  assert.equal(states.length, countBefore);

  source.summaryDeferred.resolve(ready("New video text"));
  await flush();
  assert.equal(model.getState().text, "New video text");
});

test("a pending answer that is not a transcript state shows the pending state", async () => {
  const source = fakeSource();
  const model = createPanelModel(source, Mode.PANEL, { onState: () => {} }, fakeScheduler());
  model.show(VIDEO);
  await flush();
  source.summaryDeferred.resolve({ status: "pending", transcriptStatus: null, source: "youtube_captions" });
  await flush();
  assert.equal(model.getState().phase, Phase.PENDING);
  assert.equal(model.getState().canRetry(), true);
});

test("the retry wait is bounded from one second to ten minutes", () => {
  assert.equal(retrySeconds(-1), DEFAULT_RETRY_MS / 1000);
  assert.equal(retrySeconds(0), MIN_RETRY_MS / 1000);
  assert.equal(retrySeconds(9999), MAX_RETRY_MS / 1000);
  assert.equal(retrySeconds(120), 120);
});

test("the state words follow the TV's fallbacks and formats", () => {
  assert.equal(noCaptionsShort({ message: "", canTranscribe: true }), "No captions — open Summary to transcribe");
  assert.equal(noCaptionsLong({ message: "", canTranscribe: false }), "No captions are available for this video");
  assert.equal(retryIn({ retryInSec: 125 }), "Retrying in 2:05");
  assert.equal(transcribingText({ progressPercent: -1, estimateMinutes: 0 }), "Transcribing…");
  assert.equal(transcribingText({ progressPercent: 40, estimateMinutes: 0 }), "Transcribing… 40%");
});

test("the countdown ticks every second and calls done at zero", () => {
  const scheduler = fakeScheduler();
  const ticks = [];
  let done = 0;
  const countdown = createCountdown({
    schedule: scheduler.schedule,
    cancel: scheduler.cancel,
    onTick: (remaining) => ticks.push(remaining),
    onDone: () => { done += 1; },
  });

  countdown.start(3);
  scheduler.advance(1000);
  scheduler.advance(1000);
  scheduler.advance(1000);
  assert.deepEqual(ticks, [2, 1]);
  assert.equal(done, 1);

  countdown.start(5);
  countdown.cancel();
  scheduler.advance(10000);
  assert.equal(done, 1);
});
