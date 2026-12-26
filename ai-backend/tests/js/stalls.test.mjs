// The stall detector: an audio element that waits for data mid-answer is reported once with its start and length,
// so a `speech_stall` log line says whether the spoken answer really underran.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { STALL_EVENTS, STALL_MIN_MS, createStallDetector, reportStall } from "../../src/utubot/web/ui/js/phone/stalls.js";

function clockAt(start = 1000) {
  const clock = { t: start, now: () => clock.t, advance: (ms) => (clock.t += ms) };
  return clock;
}

test("the events that open and close a stall are the ones the audio element emits", () => {
  assert.deepEqual(STALL_EVENTS, ["waiting", "stalled"]);
  assert.equal(STALL_MIN_MS, 200);
});

test("a wait that ends in playing is reported once with its start, length and position", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  clock.t = 5000;
  det.event("waiting", { id: 7, currentTime: 12.5 });
  clock.t = 8400;
  det.event("playing", { id: 7, currentTime: 12.5 });
  assert.equal(reports.length, 1);
  assert.deepEqual(reports[0], { id: 7, at_ms: 5000, stalled_ms: 3400, currentTime: 12.5 });
});

test("a stalled event after waiting does not open a second stall", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  clock.t = 5000;
  det.event("waiting", { id: 7, currentTime: 12.5 });
  clock.t = 5100;
  det.event("stalled", { id: 7, currentTime: 12.6 });
  clock.t = 8400;
  det.event("playing", { id: 7, currentTime: 12.6 });
  assert.equal(reports.length, 1);
  assert.equal(reports[0].at_ms, 5000, "the first wait is the start of the stall");
  assert.equal(reports[0].stalled_ms, 3400);
});

test("a blip shorter than the minimum is not reported", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  det.event("waiting", { id: 7 });
  clock.advance(STALL_MIN_MS - 100);
  det.event("playing", { id: 7 });
  assert.equal(reports.length, 0);
});

test("an ended audio with no stall open reports nothing", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  det.event("playing", { id: 7 });
  det.event("ended", { id: 7 });
  assert.equal(reports.length, 0);
});

test("an error closes an open stall", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  clock.t = 5000;
  det.event("waiting", { id: 7, currentTime: 3 });
  clock.t = 6400;
  det.event("error", { id: 7, currentTime: 3 });
  assert.deepEqual(reports, [{ id: 7, at_ms: 5000, stalled_ms: 1400, currentTime: 3 }]);
  det.event("waiting", { id: 7 });
  clock.t += 900;
  det.event("emptied", { id: null });
  assert.equal(reports.length, 2, "a new answer starts its own stall again");
});

test("the report is one console line the phone's WebView writes to logcat", () => {
  const lines = [];
  const real = console.info;
  console.info = (text) => lines.push(text);
  try {
    reportStall({ id: 7, at_ms: 5000, stalled_ms: 3400, currentTime: 12.5 });
  } finally {
    console.info = real;
  }
  assert.equal(lines.length, 1);
  assert.ok(lines[0].startsWith("speech_stall "), "the line is greppable in logcat");
  assert.deepEqual(JSON.parse(lines[0].slice("speech_stall ".length)), { id: 7, at_ms: 5000, stalled_ms: 3400, currentTime: 12.5 });
});