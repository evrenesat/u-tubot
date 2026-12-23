import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { HEARD_MAX_CHARS, heardNotice } from "../../src/utubot/web/ui/js/phone/logic.js";

const CSS = readFileSync(new URL("../../src/utubot/web/ui/phone.css", import.meta.url), "utf8");

test("the toast is a rounded box, never a pill that turns into a circle when its text wraps", () => {
  const rule = CSS.match(/\.toast \{[^}]*\}/)[0];
  const radius = Number(rule.match(/border-radius: *(\d+)px/)[1]);
  assert.ok(radius <= 24, `toast radius ${radius}px would make a multi-line toast round`);
  assert.match(rule, /-webkit-line-clamp: *4/);
});

test("a long heard text is cut for the toast", () => {
  const long = "word ".repeat(100);
  const notice = heardNotice(long);
  assert.ok(notice.length <= "Heard: ".length + HEARD_MAX_CHARS + 1);
  assert.ok(notice.endsWith("…"));
});

test("a short heard text is kept whole", () => {
  assert.equal(heardNotice("  next episode "), "Heard: next episode");
});
