import { test } from "node:test";
import assert from "node:assert/strict";

import { install } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { SEND_AFTER_DEFAULT_S } from "../../src/utubot/web/ui/js/phone/logic.js";

function page() {
  const calls = [];
  const handlers = {
    ask: (...args) => calls.push(["ask", ...args]),
    cancel: () => calls.push(["cancel"]),
    sendAfter: (seconds) => calls.push(["sendAfter", seconds]),
  };
  return { calls, handlers };
}

test("a cancel and a Send after called before the page is ready are replayed on ready()", () => {
  globalThis.window = {};
  const { calls, handlers } = page();
  const api = install(handlers);
  api.setSendAfter(5);
  api.cancel();
  assert.deepEqual(calls, [], "nothing is delivered before ready");
  api.ready();
  assert.deepEqual(calls, [["sendAfter", 5], ["cancel"]]);
});

test("asks and cancels called before ready replay in the order they arrived", () => {
  globalThis.window = {};
  const { calls, handlers } = page();
  const api = install(handlers);
  api.ask("old question", "auto", null);
  api.cancel();
  api.ask("new question", "auto", null);
  api.ready();
  assert.deepEqual(calls, [
    ["sendAfter", SEND_AFTER_DEFAULT_S],
    ["ask", "old question", "auto", null],
    ["cancel"],
    ["ask", "new question", "auto", null],
  ]);
});

test("a cancel before ready is not replayed twice", () => {
  globalThis.window = {};
  const { calls, handlers } = page();
  const api = install(handlers);
  api.cancel();
  api.ready();
  api.ready();
  assert.equal(calls.filter((c) => c[0] === "cancel").length, 1);
});

test("the Send after is kept for a page that is not yet ready, with the default when none is set", () => {
  globalThis.window = {};
  const { calls, handlers } = page();
  const api = install(handlers);
  api.ready();
  assert.deepEqual(calls, [["sendAfter", SEND_AFTER_DEFAULT_S]]);
});
