// Frontend tests for hidden spoilers: the box renders with its warning and is blurred until tapped, a tap toggles it,
// the answer toast leaves by itself after its time, and the spoiler check reads only spoiler blocks.
import { test, mock } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { renderBlocks } from "../../src/utubot/web/ui/js/phone/blocks.js";
import { SPOILER_HIDE, SPOILER_SHOW, SPOILER_TOAST, SPOILER_TOAST_MS, hasSpoiler } from "../../src/utubot/web/ui/js/phone/logic.js";
import { createToast } from "../../src/utubot/web/ui/js/phone/toast.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (nodes) => [...walk({ children: [].concat(nodes) })];

const SECRET = "The keeper is the father in the last scene.";
const WARNING = "Spoiler about the ending";
const spoiler = { type: "spoiler", warning: WARNING, markdown: SECRET };

test("a spoiler renders blurred with its warning, and a tap shows then hides it", () => {
  const [box] = renderBlocks([spoiler], { links: [] });
  assert.equal(box.className, "blk spoiler");
  const head = all(box).find((n) => n.className === "spoiler-head");
  const body = all(box).find((n) => n.className === "spoiler-body");
  assert.equal(head.textContent, SPOILER_SHOW + WARNING);
  assert.ok(!box.classList.contains("open"));
  assert.equal(head.attributes["aria-expanded"], "false");
  assert.equal(body.attributes["aria-hidden"], "true");
  head.dispatch("click");
  assert.ok(box.classList.contains("open"));
  assert.equal(head.attributes["aria-expanded"], "true");
  assert.equal(body.attributes["aria-hidden"], "false");
  assert.equal(all(head).find((n) => n.className === "spoiler-label").textContent, SPOILER_HIDE);
  head.dispatch("click");
  assert.ok(!box.classList.contains("open"));
  assert.equal(head.attributes["aria-expanded"], "false");
  assert.equal(all(head).find((n) => n.className === "spoiler-label").textContent, SPOILER_SHOW);
});

test("the spoiler text is in the box only, as text", () => {
  const out = renderBlocks([{ type: "spoiler", warning: "<b>w</b>", markdown: "<i>x</i> plain" }], { links: [] });
  assert.ok(out[0].textContent.includes("plain"));
  assert.equal(all(out).find((n) => n.className === "spoiler-warning").textContent, "<b>w</b>");
  assert.equal(all(out).filter((n) => n.tagName === "I").length, 0);
});

test("the answer check reads only spoiler blocks", () => {
  assert.equal(hasSpoiler({ blocks: [{ type: "text", markdown: "a" }] }), false);
  assert.equal(hasSpoiler({ blocks: [{ type: "text", markdown: "a" }, spoiler] }), true);
  assert.equal(hasSpoiler(null), false);
  assert.equal(hasSpoiler(undefined), false);
});

test("the toast shows its message and leaves by itself after the spoiler time", () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const el = { textContent: "", classList: { set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, contains(c) { return this.set.has(c); } } };
    const toast = createToast(() => el);
    toast(SPOILER_TOAST, SPOILER_TOAST_MS);
    assert.equal(el.textContent, SPOILER_TOAST);
    assert.ok(el.classList.contains("show"));
    mock.timers.tick(SPOILER_TOAST_MS - 1);
    assert.ok(el.classList.contains("show"));
    mock.timers.tick(1);
    assert.ok(!el.classList.contains("show"));
  } finally {
    mock.timers.reset();
  }
});

test("a newer toast restarts the timer of the one before", () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const el = { textContent: "", classList: { set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, contains(c) { return this.set.has(c); } } };
    const toast = createToast(() => el);
    toast("first", SPOILER_TOAST_MS);
    mock.timers.tick(3000);
    toast("second", SPOILER_TOAST_MS);
    mock.timers.tick(3000);
    assert.equal(el.textContent, "second");
    assert.ok(el.classList.contains("show"));
    mock.timers.tick(1000);
    assert.ok(!el.classList.contains("show"));
  } finally {
    mock.timers.reset();
  }
});
