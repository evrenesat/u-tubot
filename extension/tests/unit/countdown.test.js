import assert from "node:assert/strict";
import { test } from "node:test";

import { createCountdown } from "../../src/shared/countdown.js";

/**
 * A clock and a timer the test drives: `advance(ms)` moves the clock and runs every timer that came due, in order.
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

function recording() {
  const calls = [];
  return {
    calls,
    listener: {
      onTick: (remaining) => calls.push(["tick", remaining]),
      onDone: () => calls.push(["done"]),
    },
  };
}

test("a countdown of three seconds ticks twice and then ends", () => {
  const clock = fakeClock();
  const record = recording();
  const countdown = createCountdown(record.listener, clock);

  countdown.start(3);
  assert.deepEqual(record.calls, []);

  clock.advance(1000);
  assert.deepEqual(record.calls, [["tick", 2]]);

  clock.advance(1000);
  assert.deepEqual(record.calls, [["tick", 2], ["tick", 1]]);

  clock.advance(1000);
  assert.deepEqual(record.calls, [["tick", 2], ["tick", 1], ["done"]]);
  assert.equal(clock.pending(), 0);
  assert.equal(countdown.isRunning(), false);
});

test("one second counts down to done at once", () => {
  const clock = fakeClock();
  const record = recording();
  const countdown = createCountdown(record.listener, clock);

  countdown.start(1);
  clock.advance(1000);

  assert.deepEqual(record.calls, [["done"]]);
  assert.equal(countdown.isRunning(), false);
});

test("a countdown that is not started says nothing", () => {
  const clock = fakeClock();
  const record = recording();
  const countdown = createCountdown(record.listener, clock);

  assert.equal(clock.pending(), 0);
  assert.equal(countdown.isRunning(), false);
  countdown.cancel();
  assert.deepEqual(record.calls, []);
});

test("cancel stops the countdown and no tick comes after it", () => {
  const clock = fakeClock();
  const record = recording();
  const countdown = createCountdown(record.listener, clock);

  countdown.start(5);
  clock.advance(1000);
  countdown.cancel();
  clock.advance(10_000);

  assert.deepEqual(record.calls, [["tick", 4]]);
  assert.equal(clock.pending(), 0);
});

test("a countdown that is started again drops the one that was running", () => {
  const clock = fakeClock();
  const record = recording();
  const countdown = createCountdown(record.listener, clock);

  countdown.start(10);
  clock.advance(1000);
  countdown.start(2);
  assert.equal(clock.pending(), 1);

  clock.advance(1000);
  clock.advance(1000);

  assert.deepEqual(record.calls, [["tick", 9], ["tick", 1], ["done"]]);
});

test("a timer that fires late reports the seconds the clock says are left", () => {
  let now = 0;
  let task = null;
  const record = recording();
  const countdown = createCountdown(record.listener, {
    now: () => now,
    setTimer: (fn) => {
      task = fn;
      return 1;
    },
    clearTimer: () => {
      task = null;
    },
  });

  countdown.start(5);
  now = 3400;
  task();

  assert.deepEqual(record.calls, [["tick", 2]]);
  assert.equal(countdown.isRunning(), true);
});

test("a countdown of zero seconds ends at its first tick", () => {
  const clock = fakeClock();
  const record = recording();
  const countdown = createCountdown(record.listener, clock);

  countdown.start(0);
  clock.advance(1000);

  assert.deepEqual(record.calls, [["done"]]);
});

test("the real clock and timer are the defaults", () => {
  const record = recording();
  const countdown = createCountdown(record.listener);

  assert.equal(typeof countdown.start, "function");
  assert.equal(typeof countdown.cancel, "function");
  countdown.cancel();
});