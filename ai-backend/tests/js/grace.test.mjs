import { test } from "node:test";
import assert from "node:assert/strict";

import { SEND_AFTER_DEFAULT_S, createGrace, isCancelWord, isFinished, sendAfterOf } from "../../src/utubot/web/ui/js/phone/logic.js";

function fakeClock() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  return {
    now: () => now,
    timer: (fn, ms) => {
      const id = nextId++;
      timers.set(id, { fn, due: now + ms });
      return id;
    },
    clear: (id) => timers.delete(id),
    advance(ms) {
      now += ms;
      for (const [id, t] of [...timers]) {
        if (t.due <= now) {
          timers.delete(id);
          t.fn();
        }
      }
    },
    pending: () => timers.size,
  };
}

test("the send-after setting: default 3 s, whole seconds, 0 means at once, a bad value is the default", () => {
  assert.equal(SEND_AFTER_DEFAULT_S, 3);
  assert.equal(sendAfterOf(undefined), 3);
  assert.equal(sendAfterOf(""), 3);
  assert.equal(sendAfterOf("abc"), 3);
  assert.equal(sendAfterOf(0), 0);
  assert.equal(sendAfterOf(2.6), 3);
  assert.equal(sendAfterOf(-4), 0);
  assert.equal(sendAfterOf(99), 10);
});

test("a question is sent only after the grace period, with a countdown", () => {
  const c = fakeClock();
  const sent = [];
  const grace = createGrace({ send: (item) => sent.push(item), now: c.now, timer: c.timer, clear: c.clear });
  assert.equal(grace.begin({ text: "who is this" }, 3), true);
  assert.equal(grace.current().text, "who is this");
  assert.equal(grace.left(), 3);
  c.advance(1000);
  assert.equal(grace.left(), 2);
  assert.deepEqual(sent, []);
  c.advance(2000);
  assert.deepEqual(sent, [{ text: "who is this" }]);
  assert.equal(grace.current(), null);
  assert.equal(grace.left(), 0);
});

test("Cancel before the send sends nothing", () => {
  const c = fakeClock();
  const sent = [];
  const grace = createGrace({ send: (item) => sent.push(item), now: c.now, timer: c.timer, clear: c.clear });
  grace.begin({ text: "where is this" }, 3);
  c.advance(1500);
  assert.deepEqual(grace.cancel(), { text: "where is this" });
  c.advance(10000);
  assert.deepEqual(sent, []);
  assert.equal(c.pending(), 0);
  assert.equal(grace.cancel(), null);
});

test("a new question replaces the held one: only the newest is sent", () => {
  const c = fakeClock();
  const sent = [];
  const grace = createGrace({ send: (item) => sent.push(item.text), now: c.now, timer: c.timer, clear: c.clear });
  grace.begin({ text: "first" }, 3);
  c.advance(1000);
  grace.begin({ text: "second" }, 3);
  assert.equal(c.pending(), 1);
  c.advance(2999);
  assert.deepEqual(sent, []);
  c.advance(1);
  assert.deepEqual(sent, ["second"]);
});

test("Send after 0 sends at once: no hold is started", () => {
  const c = fakeClock();
  const sent = [];
  const grace = createGrace({ send: (item) => sent.push(item), now: c.now, timer: c.timer, clear: c.clear });
  assert.equal(grace.begin({ text: "now" }, 0), false);
  assert.equal(grace.current(), null);
  assert.equal(c.pending(), 0);
  assert.deepEqual(sent, []);
});

test("a spoken cancel or stop is recognised; a question is not", () => {
  for (const word of ["cancel", "Cancel.", " STOP ", "stop!"]) assert.equal(isCancelWord(word), true, word);
  for (const q of ["stop the film and tell me who is this", "cancel my subscription", "", "stopwatch"]) assert.equal(isCancelWord(q), false, q);
});

test("a cancelled research is finished too", () => {
  assert.equal(isFinished("cancelled"), true);
  assert.equal(isFinished("done"), true);
  assert.equal(isFinished("working"), false);
});

test("the timer clears the hold before it calls send, so a throwing send leaves nothing held", () => {
  const c = fakeClock();
  const grace = createGrace({ send: () => { throw new Error("boom"); }, now: c.now, timer: c.timer, clear: c.clear });
  assert.equal(grace.begin({ text: "held" }, 3), true);
  assert.throws(() => c.advance(3000), /boom/);
  assert.equal(grace.current(), null);
  assert.equal(grace.left(), 0);
  assert.equal(c.pending(), 0);
});

test("left() rounds up and never goes below zero", () => {
  const c = fakeClock();
  const grace = createGrace({ send: () => {}, now: c.now, timer: c.timer, clear: c.clear });
  grace.begin({ text: "held" }, 3);
  assert.equal(grace.left(), 3);
  c.advance(500);
  assert.equal(grace.left(), 3);
  c.advance(1000);
  assert.equal(grace.left(), 2);
  c.advance(1499);
  assert.equal(grace.left(), 1);
  c.advance(1);
  assert.equal(grace.current(), null);
  assert.equal(grace.left(), 0);
});

test("isCancelWord ignores a longer sentence that contains the word", () => {
  for (const q of ["please cancel and then ask again", "stop watching and tell me who is this", "cancel it now", "when to stop"]) {
    assert.equal(isCancelWord(q), false, q);
  }
});
