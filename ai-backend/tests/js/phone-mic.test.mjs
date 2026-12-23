// The phone page releases the shell's microphone while a text field has focus, and gives it back 1 s after focus leaves.
import { test } from "node:test";
import assert from "node:assert/strict";

import { MIC_RESUME_MS, micPause, micResume, trackTextFocus } from "../../src/utubot/web/ui/js/phone/bridge.js";

function target() {
  const listeners = {};
  return {
    addEventListener: (type, fn) => (listeners[type] = fn),
    removeEventListener: (type) => delete listeners[type],
    fire: (type, el) => listeners[type] && listeners[type]({ target: el }),
    has: (type) => Boolean(listeners[type]),
  };
}

function clock() {
  let next = 1;
  const pending = new Map();
  return {
    timer: (fn, ms) => {
      const id = next++;
      pending.set(id, { fn, ms });
      return id;
    },
    cancel: (id) => pending.delete(id),
    run: () => {
      for (const [id, job] of [...pending]) {
        pending.delete(id);
        job.fn();
      }
    },
    count: () => pending.size,
    delays: () => [...pending.values()].map((job) => job.ms),
  };
}

const input = { tagName: "INPUT", type: "text" };
const search = { tagName: "INPUT", type: "search" };
const area = { tagName: "TEXTAREA", type: "" };
const button = { tagName: "BUTTON", type: "submit" };
const checkbox = { tagName: "INPUT", type: "checkbox" };

test("the resume delay is one second", () => {
  assert.equal(MIC_RESUME_MS, 1000);
});

test("the native calls are feature-detected and no-ops without the shell", () => {
  assert.doesNotThrow(() => {
    micPause();
    micResume();
  });
  const calls = [];
  globalThis.window = { UtubotNative: { micPause: () => calls.push("pause"), micResume: () => calls.push("resume") } };
  micPause();
  micResume();
  globalThis.window = { UtubotNative: { micPause: "not a function" } };
  micPause();
  micResume();
  delete globalThis.window;
  assert.deepEqual(calls, ["pause", "resume"]);
});

test("focusing a text field pauses at once and blurring it resumes one second later", () => {
  const events = [];
  const t = target();
  const c = clock();
  trackTextFocus(t, { pause: () => events.push("pause"), resume: () => events.push("resume"), timer: c.timer, cancel: c.cancel });
  t.fire("focusin", input);
  assert.deepEqual(events, ["pause"]);
  t.fire("focusout", input);
  assert.deepEqual(events, ["pause"]);
  assert.deepEqual(c.delays(), [MIC_RESUME_MS]);
  c.run();
  assert.deepEqual(events, ["pause", "resume"]);
});

test("a textarea and the text-like inputs count, buttons and checkboxes do not", () => {
  const events = [];
  const t = target();
  const c = clock();
  trackTextFocus(t, { pause: () => events.push("pause"), resume: () => events.push("resume"), timer: c.timer, cancel: c.cancel });
  for (const el of [area, search]) {
    t.fire("focusin", el);
    t.fire("focusout", el);
    c.run();
  }
  t.fire("focusin", button);
  t.fire("focusout", button);
  t.fire("focusin", checkbox);
  t.fire("focusout", checkbox);
  c.run();
  assert.deepEqual(events, ["pause", "resume", "pause", "resume"]);
});

test("moving from one text field to another keeps the microphone released", () => {
  const events = [];
  const t = target();
  const c = clock();
  trackTextFocus(t, { pause: () => events.push("pause"), resume: () => events.push("resume"), timer: c.timer, cancel: c.cancel });
  t.fire("focusin", input);
  t.fire("focusout", input);
  t.fire("focusin", area);
  assert.equal(c.count(), 0, "the pending resume is cancelled");
  t.fire("focusout", area);
  c.run();
  assert.deepEqual(events, ["pause", "pause", "resume"]);
});

test("the stop function removes the listeners and drops a pending resume", () => {
  const events = [];
  const t = target();
  const c = clock();
  const stop = trackTextFocus(t, { pause: () => events.push("pause"), resume: () => events.push("resume"), timer: c.timer, cancel: c.cancel });
  t.fire("focusin", input);
  t.fire("focusout", input);
  stop();
  assert.equal(t.has("focusin"), false);
  assert.equal(t.has("focusout"), false);
  assert.equal(c.count(), 0);
  c.run();
  assert.deepEqual(events, ["pause"]);
});
