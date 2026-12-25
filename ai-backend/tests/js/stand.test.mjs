// The stand view's logic: the live position and its minute line, the open answer and its hold, the next line, the drift.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  STAND_ANSWER_HOLD_MS,
  STAND_ANSWER_MAX_CHARS,
  STAND_BLOCK_MAX,
  STAND_DRIFT_MIN_PX,
  STAND_DRIFT_MS,
  STAND_NEXT_MAX_CHARS,
  STAND_QUESTION_MAX_CHARS,
  STAND_TICK_MS,
  answerView,
  clockText,
  driftStep,
  livePosition,
  minuteLine,
  nextUpLine,
  nowPlaying,
  voiceLine,
} from "../../src/utubot/web/ui/js/phone/standlogic.js";

function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function playing(extra = {}) {
  return { age_s: 0, state: { screen: "player", title: "A video", position_s: 60, sampled_ago_ms: 0, speed: 1, duration_s: 600, ...extra } };
}

const AT = 1_000;
const NEXT_LINE = "Next: ";

test("the stand's own numbers", () => {
  assert.equal(STAND_DRIFT_MS, 10_000);
  assert.equal(STAND_TICK_MS, 1_000);
  assert.equal(STAND_DRIFT_MIN_PX, 24);
  assert.equal(STAND_ANSWER_HOLD_MS, 120_000);
  assert.equal(STAND_ANSWER_MAX_CHARS, 600);
  assert.equal(STAND_QUESTION_MAX_CHARS, 120);
  assert.equal(STAND_NEXT_MAX_CHARS, 80);
  assert.equal(STAND_BLOCK_MAX, 0.7);
});

test("the minute goes up while playing, twice as fast at speed 2, and holds while paused", () => {
  const tv = playing();
  assert.equal(minuteLine(tv.state, livePosition(tv, AT, AT)), "1 min of 10");
  assert.equal(minuteLine(tv.state, livePosition(tv, AT, AT + 60_000)), "2 min of 10");
  const fast = playing({ speed: 2 });
  assert.equal(minuteLine(fast.state, livePosition(fast, AT, AT + 30_000)), "2 min of 10");
  const paused = playing({ paused: true });
  assert.equal(livePosition(paused, AT, AT + 300_000), 60);
  assert.equal(minuteLine(paused.state, livePosition(paused, AT, AT + 300_000)), "Paused · 1 min of 10");
});

test("the seconds since the sample and the age of the report count, and the position never goes below 0", () => {
  const tv = { age_s: 5, state: { screen: "player", position_s: 0, sampled_ago_ms: 30_000, speed: 1, duration_s: 600 } };
  assert.equal(livePosition(tv, AT, AT), 35);
  assert.equal(livePosition(tv, AT, AT + 10_000), 45);
  const late = playing({ position_s: 0 });
  assert.equal(livePosition(late, 5_000, 0), 0);
  assert.equal(livePosition({ age_s: 0, state: { screen: "player" } }, AT, AT), null);
  assert.equal(livePosition(null, AT, AT), null);
});

test("the position stops at the duration", () => {
  const tv = playing({ position_s: 590 });
  assert.equal(livePosition(tv, AT, AT + 60_000), 600);
  assert.equal(minuteLine(tv.state, livePosition(tv, AT, AT + 60_000)), "10 min of 10");
  const unknown = playing({ duration_s: null, position_s: 590 });
  assert.equal(livePosition(unknown, AT, AT + 60_000), 650);
});

test("the minute line without a duration and without a position", () => {
  assert.equal(minuteLine({ duration_s: 112 * 60 }, 47 * 60 + 30), "47 min of 112");
  assert.equal(minuteLine({}, 47 * 60), "47 min");
  assert.equal(minuteLine({ paused: true, duration_s: 112 * 60 }, 47 * 60), "Paused · 47 min of 112");
  assert.equal(minuteLine({ duration_s: 600 }, null), "");
});

test("now playing is only a video or a film, with the strip's title and the minute line", () => {
  const tv = playing();
  assert.deepEqual(nowPlaying(tv, AT, AT + 60_000), { title: "A video", line: "2 min of 10" });
  assert.equal(nowPlaying({ age_s: 0, state: { screen: "browse", title: "Films" } }, AT, AT), null);
  assert.equal(nowPlaying(null, AT, AT), null);
});

test("the clock is HH:MM in the phone's own time", () => {
  assert.equal(clockText(new Date(2026, 0, 1, 9, 5)), "09:05");
  assert.equal(clockText(new Date(2026, 0, 1, 0, 0)), "00:00");
  assert.equal(clockText(new Date(2026, 11, 31, 23, 59)), "23:59");
});

test("the next line names an episode by number, a video by its cut title, and nothing when there is none", () => {
  assert.equal(nextUpLine({ next: { season: 2, episode: 5, title: "The one where everyone dies" } }), "Next: S2 E5");
  assert.equal(nextUpLine({ next: { title: "A quiet evening" } }), "Next: A quiet evening");
  const words = Array.from({ length: 20 }, (_, i) => "word" + i).join(" ");
  const line = nextUpLine({ next: { title: words } });
  const shown = line.slice(NEXT_LINE.length, -1);
  assert.ok(line.startsWith(NEXT_LINE) && line.endsWith("…"));
  assert.ok(shown.length <= STAND_NEXT_MAX_CHARS);
  assert.ok(words.split(" ").includes(shown.split(" ").at(-1)));
  assert.equal(nextUpLine({ next: {} }), null);
  assert.equal(nextUpLine({}), null);
  assert.equal(nextUpLine(null), null);
});

test("a finished answer leaves the stand after the hold, a working one never does", () => {
  const done = { question: "Who is this?", status: "done", steps: [], answer: { spoken: "The host.", blocks: [] }, error: null };
  assert.ok(answerView(done, AT, AT));
  assert.ok(answerView(done, AT + STAND_ANSWER_HOLD_MS, AT));
  assert.equal(answerView(done, AT + STAND_ANSWER_HOLD_MS + 1, AT), null);
  const failed = { ...done, status: "failed", answer: null, error: "no" };
  assert.equal(answerView(failed, AT, AT).status, "No answer");
  assert.equal(answerView(failed, AT + STAND_ANSWER_HOLD_MS + 1, AT), null);
  const working = { question: "q", status: "working", steps: [{ seq: 1, kind: "context" }, { seq: 2, kind: "vision" }], answer: null };
  assert.equal(answerView(working, AT + 10 * STAND_ANSWER_HOLD_MS, AT).status, "Picture");
  assert.equal(answerView(null, AT, AT), null);
});

test("the open answer carries the question, the last step, the spoken answer and nothing of a spoiler", () => {
  const question = "Q".repeat(STAND_QUESTION_MAX_CHARS + 30);
  const spoken = "S".repeat(STAND_ANSWER_MAX_CHARS + 30);
  const current = {
    question,
    status: "working",
    steps: [{ seq: 1, kind: "read" }],
    answer: {
      spoken,
      blocks: [
        { type: "text", markdown: "safe" },
        { type: "spoiler", warning: "The last scene", markdown: "KILLER_DIES_AT_THE_END" },
      ],
    },
    error: null,
  };
  const view = answerView(current, AT, AT);
  assert.equal(view.question.length, STAND_QUESTION_MAX_CHARS + 1);
  assert.ok(view.question.endsWith("…"));
  assert.equal(view.status, "Reading");
  assert.equal(view.text.length, STAND_ANSWER_MAX_CHARS + 1);
  assert.ok(view.text.endsWith("…"));
  assert.equal(view.spoiler, "Spoiler hidden: The last scene");
  for (const value of Object.values(view)) assert.ok(!String(value).includes("KILLER_DIES_AT_THE_END"));
  const before = answerView({ question: "Who dies?", status: "queued", steps: [], answer: null }, AT, AT);
  assert.deepEqual(before, { question: "Who dies?", status: "", text: "", spoiler: null });
});

test("a voice turn says only what it is doing", () => {
  assert.equal(voiceLine("recording"), "Listening");
  assert.equal(voiceLine("transcribing"), "Understanding");
  assert.equal(voiceLine("idle"), "");
  assert.equal(voiceLine(null), "");
});

test("a thousand drift steps stay inside the screen and never repeat a place", () => {
  for (const [w, h] of [[360, 800], [800, 360]]) {
    const rand = seeded(7);
    const screen = { w, h };
    const block = { w: Math.round(w * STAND_BLOCK_MAX), h: Math.round(h * STAND_BLOCK_MAX) };
    let prev = { x: 0, y: 0 };
    for (let i = 0; i < 1000; i += 1) {
      const spot = driftStep(prev, block, screen, rand);
      assert.ok(spot.x >= 0 && spot.x <= screen.w - block.w, `x ${spot.x} of ${screen.w - block.w}`);
      assert.ok(spot.y >= 0 && spot.y <= screen.h - block.h, `y ${spot.y} of ${screen.h - block.h}`);
      const dx = Math.abs(spot.x - prev.x);
      const dy = Math.abs(spot.y - prev.y);
      assert.ok(dx >= STAND_DRIFT_MIN_PX || dy >= STAND_DRIFT_MIN_PX, `no move on ${w} x ${h} at ${i}`);
      prev = spot;
    }
  }
});

test("a drift moves only the axis that has room, and a block that fills the screen does not move", () => {
  const rand = seeded(3);
  const narrow = driftStep({ x: 0, y: 0 }, { w: 350, h: 100 }, { w: 360, h: 800 }, rand);
  assert.equal(narrow.x, 0);
  assert.ok(narrow.y >= STAND_DRIFT_MIN_PX);
  const still = driftStep({ x: 40, y: 400 }, { w: 360, h: 800 }, { w: 360, h: 800 }, rand);
  assert.deepEqual(still, { x: 0, y: 0 });
  const bigger = driftStep({ x: 40, y: 400 }, { w: 500, h: 900 }, { w: 360, h: 800 }, rand);
  assert.deepEqual(bigger, { x: 0, y: 0 });
});