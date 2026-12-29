// The queue of the sentences of a spoken answer (segments.js): they play in order as the server makes them, the one after
// the playing is asked for while it lasts, and the shell hears one start and one end per answer, never one per sentence.
import { test } from "node:test";
import assert from "node:assert/strict";

import { createSegmentPlayer, segmentUrl, segmentsUrl } from "../../src/utubot/web/ui/js/phone/segments.js";

const element = () => ({
  src: "",
  paused: true,
  reject: false,
  play() {
    if (this.reject) return Promise.reject(new Error("not playable"));
    this.paused = false;
    return Promise.resolve();
  },
  pause() {
    this.paused = true;
  },
});

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const sentence = (audio) => audio.src.slice(segmentsUrl("7").length + 1);

function queue(audio) {
  const calls = { start: 0, end: 0, fail: 0, urls: [] };
  const run = createSegmentPlayer({
    audio,
    id: "7",
    onStart: () => {
      calls.start += 1;
    },
    onEnd: () => {
      calls.end += 1;
    },
    onFail: () => {
      calls.fail += 1;
    },
    prefetch: (url) => {
      calls.urls.push(url);
    },
  });
  return { run, calls };
}

test("the sentences play in order, and the answer has one start and one end", () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.load({ count: 3, ready: [0, 1, 2], done: true, state: "ready" });
  assert.equal(sentence(audio), "0", "the first sentence plays at once");
  assert.equal(calls.start, 1);
  run.ended();
  assert.equal(sentence(audio), "1");
  run.ended();
  assert.equal(sentence(audio), "2");
  assert.equal(calls.start, 1, "the shell is told once, at the first sentence");
  run.ended();
  assert.equal(calls.end, 1, "and once, after the last");
  assert.ok(run.finished());
  run.ended();
  run.stop();
  assert.equal(calls.end, 1, "no second end");
});

test("a sentence that is not there yet waits, and plays when it comes", () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.load({ count: 3, ready: [0], done: false, state: "pending" });
  assert.equal(sentence(audio), "0");
  run.ended();
  assert.equal(sentence(audio), "0", "nothing to play: the element keeps the sentence it just finished");
  run.load({ count: 3, ready: [0, 1], done: false, state: "pending" });
  assert.equal(sentence(audio), "1");
  run.ended();
  run.load({ count: 3, ready: [0, 1, 2], done: true, state: "ready" });
  assert.equal(sentence(audio), "2");
  run.ended();
  assert.equal(calls.start, 1);
  assert.equal(calls.end, 1);
});

test("a voice that is over with no sentence to play ends the queue and says nothing", () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.load({ count: 1, ready: [], done: true, state: "ready" });
  assert.ok(run.finished());
  assert.equal(calls.start, 0);
  assert.equal(calls.end, 0, "the listener heard nothing, so the caller reads the answer itself");
  assert.equal(calls.fail, 0);
});

test("stop ends the answer once, whatever came after it", () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.load({ count: 3, ready: [0, 1], done: false, state: "pending" });
  run.stop();
  assert.ok(run.finished());
  assert.equal(calls.end, 1);
  run.stop();
  run.ended();
  run.load({ count: 3, ready: [0, 1, 2], done: true, state: "ready" });
  assert.equal(calls.end, 1, "a stopped answer is not played on");
  assert.equal(sentence(audio), "0");
});

test("a first sentence that cannot play leaves the whole answer to the phone's voice", async () => {
  const audio = element();
  audio.reject = true;
  const { run, calls } = queue(audio);
  run.load({ count: 3, ready: [0], done: false, state: "pending" });
  await tick();
  assert.equal(calls.fail, 1);
  assert.equal(calls.end, 0, "onFail fires instead of onEnd");
  assert.ok(run.finished());
  run.load({ count: 3, ready: [0, 1], done: false, state: "pending" });
  assert.equal(calls.fail, 1, "and only once");
});

test("a sentence that fails after the first was heard ends the answer quietly", async () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.load({ count: 3, ready: [0, 1], done: false, state: "pending" });
  await tick();
  assert.equal(calls.start, 1);
  run.ended();
  audio.reject = true;
  await tick();
  assert.equal(calls.end, 1, "the listener heard part of it: the answer ends");
  assert.equal(calls.fail, 0, "and the phone's voice does not start on top of it");
  assert.ok(audio.paused);
  assert.ok(run.finished());
});

test("the element's own error ends the answer once it has been heard", async () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.fail();
  assert.equal(calls.fail, 1, "a failure before the first sentence is the caller's to fall back from");
  assert.equal(calls.end, 0);

  const other = element();
  const second = queue(other);
  second.run.load({ count: 2, ready: [0, 1], done: false, state: "pending" });
  await tick();
  second.run.fail();
  assert.equal(second.calls.end, 1);
  assert.equal(second.calls.fail, 0);
});

test("the sentence after the playing one is asked for once, and never one that is not ready", () => {
  const audio = element();
  const { run, calls } = queue(audio);
  run.load({ count: 3, ready: [0], done: false, state: "pending" });
  assert.deepEqual(calls.urls, [segmentUrl("7", 0)]);
  run.ended();
  run.load({ count: 3, ready: [0, 1], done: false, state: "pending" });
  assert.deepEqual(calls.urls, [segmentUrl("7", 0), segmentUrl("7", 1)], "the second is asked for while the first plays");
  run.ended();
  run.load({ count: 3, ready: [0, 1, 2], done: true, state: "ready" });
  run.ended();
  run.load({ count: 3, ready: [0, 1, 2], done: true, state: "ready" });
  assert.deepEqual(calls.urls, [segmentUrl("7", 0), segmentUrl("7", 1), segmentUrl("7", 2)], "each sentence once");
});

test("the two addresses of the segments route", () => {
  assert.equal(segmentsUrl("7"), "/v1/me/research/7/speech/segments");
  assert.equal(segmentUrl("7", 2), "/v1/me/research/7/speech/segments/2");
  assert.equal(segmentsUrl("a b"), "/v1/me/research/a%20b/speech/segments");
});