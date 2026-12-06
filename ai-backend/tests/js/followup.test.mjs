// The follow-up mic on an answer page: a fresh tap on the open answer makes the spoken question its follow-up.
import { test } from "node:test";
import assert from "node:assert/strict";

import { FOLLOW_UP_MAX_MS, createFollowUp } from "../../src/utubot/web/ui/js/phone/followup.js";

function clockAt(start = 1000) {
  let t = start;
  return { now: () => t, advance: (ms) => (t += ms) };
}

test("a tap then a transcript on the same answer gives its parent_id", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.mark("r1");
  clock.advance(5_000);
  assert.equal(follow.take("r1"), "r1");
});

test("the mark is used once and cleared", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.mark("r1");
  assert.equal(follow.take("r1"), "r1");
  assert.equal(follow.take("r1"), null);
});

test("a tap older than a minute gives no parent", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.mark("r1");
  clock.advance(FOLLOW_UP_MAX_MS);
  assert.equal(follow.take("r1"), null);
});

test("a tap on one answer does not follow a transcript on another page", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.mark("r1");
  clock.advance(1_000);
  assert.equal(follow.take("r2"), null);
  follow.mark("r1");
  assert.equal(follow.take(null), null);
});

test("cancel and route change forget the tap", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.mark("r1");
  follow.clear();
  assert.equal(follow.take("r1"), null);
});

test("a recording that is transcribed renews the mark, so a long recording still follows its answer", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.mark("r1");
  clock.advance(50_000);
  follow.renew();
  clock.advance(50_000);
  assert.equal(follow.take("r1"), "r1");
});

test("renew does nothing without a mark", () => {
  const clock = clockAt();
  const follow = createFollowUp({ now: clock.now });
  follow.renew();
  assert.equal(follow.take("r1"), null);
});
