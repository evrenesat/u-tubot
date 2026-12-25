// The stand view in the page: what show() draws, how the minute line follows fake time, the spoiler's
// warning without its text, the drift transform, the timers and the tap-to-exit.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { createStand } from "../../src/utubot/web/ui/js/phone/stand.js";
import { STAND_DRIFT_MS, STAND_TICK_MS, clockText } from "../../src/utubot/web/ui/js/phone/standlogic.js";

function fakeTimers() {
  let seq = 0;
  const live = new Map();
  return {
    set(fn, ms) {
      seq += 1;
      live.set(seq, { fn, ms });
      return seq;
    },
    clear(id) {
      live.delete(id);
    },
    count: () => live.size,
    fire(ms) {
      for (const timer of [...live.values()]) if (timer.ms === ms) timer.fn();
    },
  };
}

function findByClass(node, name) {
  if (String(node.className || "").split(/\s+/).includes(name)) return node;
  for (const kid of node.children || []) {
    const found = findByClass(kid, name);
    if (found) return found;
  }
  return null;
}

function allText(node, acc = []) {
  acc.push(String(node._text != null ? node._text : ""));
  for (const kid of node.children || []) allText(kid, acc);
  return acc;
}

function makeStand(overrides = {}) {
  const root = document.createElement("div");
  const timers = fakeTimers();
  const state = { tv: null, receivedAt: 0, current: null, doneAt: 0, voice: "idle", now: new Date(2026, 0, 1, 9, 5).getTime(), exits: 0, ...overrides };
  const stand = createStand({
    root,
    getTv: () => state.tv,
    getReceivedAt: () => state.receivedAt,
    getCurrent: () => state.current,
    getDoneAt: () => state.doneAt,
    getVoice: () => state.voice,
    exit: () => {
      state.exits += 1;
    },
    now: () => state.now,
    setTimer: timers.set,
    clearTimer: timers.clear,
    screenSize: () => ({ w: 360, h: 800 }),
  });
  return { root, timers, stand, state };
}

const PLAYING = { age_s: 0, state: { screen: "player", title: "A video", position_s: 60, sampled_ago_ms: 0, speed: 1, duration_s: 600 } };

test("show() draws the clock and one block, and hides nothing twice", () => {
  const { root, timers, stand, state } = makeStand();
  stand.show();
  assert.equal(root.hidden, false);
  assert.equal(root.children.length, 1);
  assert.equal(findByClass(root, "stand-clock").textContent, clockText(new Date(state.now)));
  assert.equal(timers.count(), 2);
  stand.show();
  assert.equal(root.children.length, 1);
  assert.equal(timers.count(), 2);
});

test("a playing state shows the title and the minute, and the minute follows the time", () => {
  const { root, timers, stand, state } = makeStand({ tv: PLAYING, receivedAt: new Date(2026, 0, 1, 9, 5).getTime() });
  stand.show();
  assert.equal(findByClass(root, "stand-title").textContent, "A video");
  assert.equal(findByClass(root, "stand-minute").textContent, "1 min of 10");
  state.now += 60_000;
  timers.fire(STAND_TICK_MS);
  assert.equal(findByClass(root, "stand-minute").textContent, "2 min of 10");
});

test("a spoiler answer shows its warning line and never its markdown", () => {
  const { root, stand, state } = makeStand({
    current: { question: "Who dies?", status: "done", steps: [], answer: { spoken: "The butler.", blocks: [{ type: "spoiler", warning: "The last scene", markdown: "KILLER_DIES_AT_THE_END" }] }, error: null },
    doneAt: new Date(2026, 0, 1, 9, 5).getTime(),
  });
  stand.show();
  const text = allText(root).join("|");
  assert.ok(text.includes("Spoiler hidden: The last scene"), text);
  assert.ok(text.includes("The butler."), text);
  assert.ok(!text.includes("KILLER_DIES_AT_THE_END"), text);
  for (const node of [root, ...root.children]) {
    for (const value of Object.values(node.attributes || {})) assert.ok(!String(value).includes("KILLER_DIES_AT_THE_END"));
  }
});

test("the next-up line shows only when there is a next", () => {
  const withNext = makeStand({ tv: { age_s: 0, state: { screen: "player", title: "A video", next: { season: 2, episode: 5 } } } });
  withNext.stand.show();
  const line = findByClass(withNext.root, "stand-next");
  assert.equal(line.hidden, false);
  assert.equal(line.textContent, "Next: S2 E5");
  const without = makeStand({ tv: { age_s: 0, state: { screen: "player", title: "A video" } } });
  without.stand.show();
  const none = findByClass(without.root, "stand-next");
  assert.equal(none.hidden, true);
  assert.equal(none.textContent, "");
});

test("each drift move carries the block to a new place", () => {
  const { root, timers, stand } = makeStand({ tv: PLAYING });
  stand.show();
  const block = findByClass(root, "stand-block");
  const seen = [block.style.transform];
  for (let i = 0; i < 3; i += 1) {
    timers.fire(STAND_DRIFT_MS);
    seen.push(block.style.transform);
  }
  for (let i = 1; i < seen.length; i += 1) assert.notEqual(seen[i], seen[i - 1], seen.join(" "));
  assert.ok(seen.slice(1).every((value) => /^translate\(\d+px, \d+px\)$/.test(value)), seen.join(" "));
});

test("hide() stops both timers and hides the root", () => {
  const { root, timers, stand } = makeStand();
  stand.show();
  assert.equal(timers.count(), 2);
  stand.hide();
  assert.equal(timers.count(), 0);
  assert.equal(root.hidden, true);
});

test("a tap on the stand calls exit once", () => {
  const { root, stand, state } = makeStand();
  stand.show();
  root.dispatch("click");
  assert.equal(state.exits, 1);
});