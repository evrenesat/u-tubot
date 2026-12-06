// The stall detector: a waiting or stalled audio element mid-answer is reported with its start and length.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { createStallDetector, STALL_MIN_MS } from "../../src/utubot/web/ui/js/phone/stalls.js";

function clockAt() {
  const clock = { t: 1000 };
  clock.now = () => clock.t;
  return clock;
}

test("a wait that ends in playing is reported once with its start and length", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  clock.t = 5000;
  det.event("waiting", { id: 7, currentTime: 12.5 });
  clock.t = 5000 + 3400;
  det.event("playing", { id: 7, currentTime: 12.5 });
  assert.equal(reports.length, 1);
  assert.deepEqual(reports[0], { id: 7, at_ms: 5000, stalled_ms: 3400, currentTime: 12.5 });
});

test("a stalled event after waiting does not open a second stall", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  det.event("waiting", { id: 1 });
  clock.t += 100;
  det.event("stalled", { id: 1 });
  clock.t += 2000;
  det.event("playing", { id: 1 });
  assert.equal(reports.length, 1);
  assert.equal(reports[0].stalled_ms, 2100);
});

test("a blip shorter than the minimum is not reported", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  det.event("waiting", { id: 1 });
  clock.t += STALL_MIN_MS - 1;
  det.event("playing", { id: 1 });
  assert.equal(reports.length, 0);
});

test("a pause, an end or an error closes an open stall; playing alone reports nothing", () => {
  const reports = [];
  const clock = clockAt();
  const det = createStallDetector((line) => reports.push(line), clock.now);
  det.event("playing", { id: 1 });
  det.event("waiting", { id: 1 });
  clock.t += 900;
  det.event("pause", { id: 1 });
  det.event("waiting", { id: 2 });
  clock.t += 900;
  det.event("ended", { id: 2 });
  det.event("waiting", { id: 3 });
  clock.t += 900;
  det.event("error", { id: 3 });
  assert.deepEqual(reports.map((r) => r.id), [1, 2, 3]);
});
