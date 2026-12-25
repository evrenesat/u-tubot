import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { install, standExit } from "../../src/utubot/web/ui/js/phone/bridge.js";

test("setStand before ready() is delivered by ready()", () => {
  const stands = [];
  const api = install({ ask: () => {}, voice: () => {}, stand: (on) => stands.push(on) });
  globalThis.window.utubotPhone.setStand(true);
  assert.deepEqual(stands, []);
  api.ready();
  assert.deepEqual(stands, [true]);
});

test("setStand after ready() calls the handler directly", () => {
  const stands = [];
  const api = install({ ask: () => {}, voice: () => {}, stand: (on) => stands.push(on) });
  api.ready();
  globalThis.window.utubotPhone.setStand(false);
  globalThis.window.utubotPhone.setStand(true);
  assert.deepEqual(stands, [false, true]);
});

test("setStand keeps the last value for ready()", () => {
  const stands = [];
  const api = install({ ask: () => {}, voice: () => {}, stand: (on) => stands.push(on) });
  globalThis.window.utubotPhone.setStand(true);
  globalThis.window.utubotPhone.setStand(false);
  api.ready();
  assert.deepEqual(stands, [false]);
});

test("standExit without a shell does not throw", () => {
  delete globalThis.window.UtubotNative;
  assert.doesNotThrow(() => standExit());
});

test("standExit calls the shell when it has standExit", () => {
  const calls = [];
  globalThis.window.UtubotNative = { standExit: () => calls.push(true) };
  standExit();
  assert.deepEqual(calls, [true]);
  delete globalThis.window.UtubotNative;
});