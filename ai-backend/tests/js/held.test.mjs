// The held card: a question the intent gate did not answer. Nothing spoken, two buttons, "Ask anyway" re-sends with force.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { addHeld, dismissHeld, HELD_KEEP, HELD_TTL_MS, heldLine, isHeld, liveHeld, TV_AUDIO_HELD } from "../../src/utubot/web/ui/js/phone/logic.js";
import { heldCards } from "../../src/utubot/web/ui/js/phone/held.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];
const buttons = (node) => all(node).filter((n) => n.tagName === "BUTTON");
const text = (node) => node.textContent;

test("a held reply is recognised; anything else is not", () => {
  assert.equal(isHeld({ held: true, text: "bye", reason: "filler" }), true);
  assert.equal(isHeld({ id: 4, mode: "auto" }), false);
  assert.equal(isHeld(null), false);
});

test("a TV-audio hold shows the server's message, other holds keep the reason notice", () => {
  assert.equal(heldLine("where is the boat", { reason: "tv_audio_suspect", message: TV_AUDIO_HELD }), TV_AUDIO_HELD);
  assert.equal(heldLine("where is the boat", { reason: "tv_audio_suspect" }), TV_AUDIO_HELD);
  assert.match(heldLine("bye", { reason: "filler" }), /ignored it \(sounds like background noise\)/);
});

test("the last five held questions are kept, newest first, without repeats", () => {
  let list = [];
  for (let i = 0; i < 7; i++) list = addHeld(list, "question " + i, 1000 + i);
  assert.equal(list.length, HELD_KEEP);
  assert.equal(list[0].text, "question 6");
  list = addHeld(list, "question 6", 2000);
  assert.equal(list.filter((c) => c.text === "question 6").length, 1);
  assert.equal(list[0].text, "question 6");
});

test("a held card lives for 24 hours and can be dismissed", () => {
  const list = addHeld([], "the weather", 1000);
  assert.equal(liveHeld(list, 1000 + HELD_TTL_MS - 1).length, 1);
  assert.equal(liveHeld(list, 1000 + HELD_TTL_MS).length, 0);
  assert.equal(dismissHeld(list, list[0].id).length, 0);
});

test("the card shows the text in quotes with two buttons and nothing is spoken", () => {
  const said = [];
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: (t) => said.push(t) };
  const list = addHeld([], "so I was thinking that we", 1000);
  const card = heldCards(list, { now: 1000, onAsk: () => {}, onDismiss: () => {} });
  assert.ok(card, "the card is rendered");
  assert.ok(text(card).includes("I wasn't sure this was a question"));
  assert.ok(text(card).includes("\u201Cso I was thinking that we\u201D"));
  const labels = buttons(card).map((b) => text(b));
  assert.deepEqual(labels, ["Ask anyway", "Dismiss"]);
  assert.deepEqual(said, []);
  delete globalThis.window.UtubotNative;
});

test("no card when nothing is held or the held card is older than 24 hours", () => {
  assert.equal(heldCards([], { now: 1000, onAsk() {}, onDismiss() {} }), null);
  const old = addHeld([], "old", 0);
  assert.equal(heldCards(old, { now: HELD_TTL_MS + 1, onAsk() {}, onDismiss() {} }), null);
});

test("Ask anyway and Dismiss call their handlers with the card", () => {
  const list = addHeld([], "who is that", 1000);
  const asked = [];
  const dismissed = [];
  const card = heldCards(list, { now: 1000, onAsk: (c) => asked.push(c.text), onDismiss: (c) => dismissed.push(c.text) });
  const [ask, dismiss] = buttons(card);
  ask.dispatch("click");
  dismiss.dispatch("click");
  assert.deepEqual(asked, ["who is that"]);
  assert.deepEqual(dismissed, ["who is that"]);
});

test("rendering held cards never speaks, however many are held", () => {
  const said = [];
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: (t) => said.push(t) };
  let list = addHeld([], "thank you", 1000);
  list = addHeld(list, "bye", 1001);
  heldCards(list, { now: 1002, onAsk() {}, onDismiss() {} });
  assert.deepEqual(said, []);
  delete globalThis.window.UtubotNative;
});
