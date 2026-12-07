// The follow-up box stays on the bottom of the viewport: the phone stylesheet pins .followup with sticky at bottom 0.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../../src/utubot/web/ui/phone.css", import.meta.url), "utf8");

function rule(selector) {
  const start = css.indexOf(selector + " {");
  assert.ok(start >= 0, selector + " has a rule");
  return css.slice(start, css.indexOf("}", start));
}

test(".followup is pinned to the viewport bottom with position sticky", () => {
  const body = rule(".followup");
  assert.match(body, /position:\s*sticky/);
  assert.match(body, /bottom:\s*0/);
});

test("the document view adds no bottom padding that would lift the pinned box", () => {
  const body = rule('.shell[data-view="doc"] .stage');
  assert.doesNotMatch(body, /padding:[^;]*[1-9]/);
});

test(".followup heading uses the small uppercase style", () => {
  const body = rule(".followup h2");
  assert.match(body, /font-size:\s*13px/);
  assert.match(body, /letter-spacing:\s*0\.12em/);
  assert.match(body, /text-transform:\s*uppercase/);
  assert.match(body, /color:\s*var\(--muted\)/);
});
