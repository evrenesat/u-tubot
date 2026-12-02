// Frontend tests for the spoken answer in segments: the queue plays each sentence after the one before, fetches the next while one plays,
// waits for a slow one, and reports one start and one end to the shell.
import { test } from "node:test";
import assert from "node:assert/strict";

import { createSegmentPlayer, segmentUrl, segmentsUrl } from "../../src/utubot/web/ui/js/phone/segments.js";

function fakeAudio() {
  const plays = [];
  return {
    src: "",
    plays,
    paused: true,
    pauseCalls: 0,
    play() {
      plays.push(this.src);
      this.paused = false;
      return Promise.resolve();
    },
    pause() {
      this.pauseCalls += 1;
      this.paused = true;
    },
  };
}

function harness(overrides = {}) {
  const audio = fakeAudio();
  const events = [];
  const fetched = [];
  const player = createSegmentPlayer({
    audio,
    id: 7,
    onStart: () => events.push("start"),
    onEnd: () => events.push("end"),
    onFail: () => events.push("fail"),
    prefetch: (url) => fetched.push(url),
    ...overrides,
  });
  return { audio, events, fetched, player };
}

test("the segment urls are the route's: a list, then one sentence by index", () => {
  assert.equal(segmentsUrl(7), "/v1/me/research/7/speech/segments");
  assert.equal(segmentUrl(7, 2), "/v1/me/research/7/speech/segments/2");
});

test("the first segment plays as soon as it is ready, before the rest exist", () => {
  const { audio, events, player } = harness();
  player.load({ ready: [0], done: false });
  assert.deepEqual(audio.plays, [segmentUrl(7, 0)]);
  assert.deepEqual(events, ["start"]);
});

test("nothing plays while no segment is ready, and no end is reported before a start", () => {
  const { audio, events, player } = harness();
  player.load({ ready: [], done: false });
  assert.deepEqual(audio.plays, []);
  assert.deepEqual(events, []);
  player.load({ ready: [], done: true });
  assert.deepEqual(events, []);
});

test("the next segment is queued gapless and the next one is fetched while the current one plays", () => {
  const { audio, events, fetched, player } = harness();
  player.load({ ready: [0, 1], done: false });
  assert.deepEqual(fetched, [segmentUrl(7, 0), segmentUrl(7, 1)]);
  player.ended();
  assert.deepEqual(audio.plays, [segmentUrl(7, 0), segmentUrl(7, 1)]);
  assert.deepEqual(events, ["start"]);
});

test("a slow second segment holds the queue; it plays when it arrives, and the end comes after the last one", () => {
  const { audio, events, player } = harness();
  player.load({ ready: [0], done: false });
  player.ended();
  assert.equal(audio.plays.length, 1);
  player.load({ ready: [0], done: false });
  assert.equal(audio.plays.length, 1);
  assert.deepEqual(events, ["start"]);
  player.load({ ready: [0, 1], done: false });
  assert.deepEqual(audio.plays, [segmentUrl(7, 0), segmentUrl(7, 1)]);
  player.ended();
  assert.deepEqual(events, ["start"]);
  player.load({ ready: [0, 1], done: true });
  assert.deepEqual(events, ["start", "end"]);
});

test("segments are played in index order even when the list arrives out of order", () => {
  const { audio, player } = harness();
  player.load({ ready: [2, 0, 1], done: true });
  player.ended();
  player.ended();
  player.ended();
  assert.deepEqual(audio.plays, [segmentUrl(7, 0), segmentUrl(7, 1), segmentUrl(7, 2)]);
});

test("stop ends playback once and nothing plays after it", () => {
  const { audio, events, player } = harness();
  player.load({ ready: [0, 1], done: false });
  player.stop();
  assert.equal(audio.pauseCalls, 1);
  assert.deepEqual(events, ["start", "end"]);
  player.ended();
  player.load({ ready: [0, 1, 2], done: true });
  assert.equal(audio.plays.length, 1);
  assert.deepEqual(events, ["start", "end"]);
});

test("a first segment that cannot play goes to the fallback, not to a start", () => {
  const audio = fakeAudio();
  audio.play = () => Promise.reject(new Error("blocked"));
  const events = [];
  const player = createSegmentPlayer({ audio, id: 7, onStart: () => events.push("start"), onEnd: () => events.push("end"), onFail: () => events.push("fail") });
  player.load({ ready: [0], done: false });
  return new Promise((resolve) => setTimeout(resolve, 0)).then(() => {
    assert.deepEqual(events, ["start", "end"]);
    assert.ok(player.finished());
  });
});

test("a playback error after the start ends the playback once", () => {
  const { events, player } = harness();
  player.load({ ready: [0], done: false });
  player.fail();
  player.fail();
  assert.deepEqual(events, ["start", "end"]);
  assert.ok(player.finished());
});
