// A held question tells the shell its reason code (never the text), so the shell can send its voice log.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import "./dom-stub.mjs";
import { questionHeld } from "../../src/utubot/web/ui/js/phone/bridge.js";

test("the page passes the held reason to the shell and nothing when there is no shell", () => {
  globalThis.window = globalThis.window || {};
  const reasons = [];
  globalThis.window.UtubotNative = { questionHeld: (r) => reasons.push(r) };
  questionHeld("judge-unclear");
  questionHeld(null);
  assert.deepEqual(reasons, ["judge-unclear", ""]);
  delete globalThis.window.UtubotNative;
  assert.doesNotThrow(() => questionHeld("filler"));
});

test("an older shell without questionHeld is left alone", () => {
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: () => {} };
  assert.doesNotThrow(() => questionHeld("filler"));
  delete globalThis.window.UtubotNative;
});

test("both held paths on the phone page call the bridge with the reason", () => {
  const main = readFileSync(new URL("../../src/utubot/web/ui/js/phone/main.js", import.meta.url), "utf8");
  const watch = readFileSync(new URL("../../src/utubot/web/ui/js/phone/watchalong.js", import.meta.url), "utf8");
  assert.match(main, /function holdQuestion\(text, reason\) \{\n  questionHeld\(reason\);/);
  assert.match(watch, /function holdAsk\(text, reason\) \{\n    questionHeld\(reason\);/);
});
