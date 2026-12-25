// Ignored input is acknowledged: each reason has its chip text, a blank turn sends nothing, the notice stays six seconds.
import { test } from "node:test";
import assert from "node:assert/strict";

import { readFileSync } from "node:fs";

import "./dom-stub.mjs";
import { BLANK_NOTICE, NOTICE_MS, addHeld, ignoredNotice, isOwnVoice, turnCheck } from "../../src/utubot/web/ui/js/phone/logic.js";
import { heldCards } from "../../src/utubot/web/ui/js/phone/held.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];

test("each ignored reason maps to its plain chip text", () => {
  assert.equal(ignoredNotice("Thank you.", "filler"), 'Heard "Thank you." and ignored it (sounds like background noise)');
  assert.equal(ignoredNotice("so I was thinking", "judge-unclear"), 'Heard "so I was thinking" and ignored it (didn\'t sound like a finished question)');
  assert.equal(ignoredNotice("the", "short"), 'Heard "the" and ignored it (not a question)');
  assert.equal(ignoredNotice("um", "empty"), 'Heard "um" and ignored it (empty)');
  assert.equal(ignoredNotice("long text", "tv_audio_suspect"), 'Heard "long text" and ignored it (sounded like the show)');
  assert.equal(ignoredNotice("the film is about a lighthouse", "own-voice"), 'Heard "the film is about a lighthouse" and ignored it (my own voice)');
  assert.equal(ignoredNotice("  Yes  ", "unknown-code"), 'Heard "Yes" and ignored it (not a question)');
});

test("a blank voice or typed turn sends nothing and says it heard no words", () => {
  for (const text of ["", "   ", "\n\t"]) {
    assert.deepEqual(turnCheck(text, { fromVoice: true }), { action: "blank", reason: "empty" });
    assert.deepEqual(turnCheck(text, { fromVoice: false }), { action: "blank", reason: "empty" });
  }
  assert.equal(BLANK_NOTICE, "I didn't catch any words");
});

test("only the default chip may send the default question on a blank text", () => {
  assert.deepEqual(turnCheck("", { defaultQuestion: true }), { action: "send", reason: null });
  assert.deepEqual(turnCheck("Who is this?", { fromVoice: true }), { action: "send", reason: null });
});

test("a voice echo of the page's own answer is ignored, a real question is not", () => {
  const spoken = { text: "The film is about a lighthouse keeper.", at: 1000 };
  assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 5000), true);
  assert.deepEqual(turnCheck("the film is about a lighthouse", { fromVoice: true, spoken, now: 5000 }), { action: "ignored", reason: "own-voice" });
  assert.equal(isOwnVoice("who is the keeper", spoken, 5000), false);
  assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 1000 + 200_000), false);
  assert.equal(isOwnVoice("lighthouse", spoken, 5000), false);
  assert.deepEqual(turnCheck("the film is about a lighthouse", { fromVoice: false, spoken, now: 5000 }), { action: "send", reason: null });
});

test("the notice stays six seconds", () => {
  assert.equal(NOTICE_MS, 6000);
});

test("the four probe questions after a long answer are real questions, not own voice", () => {
  const spoken = { text: "This hero is Tom Hanks... who is herding sheep", at: 1000 };
  for (const q of ["Is he?", "who is he", "is Tom", "is her"]) {
    assert.equal(isOwnVoice(q, spoken, 5000), false, q);
    assert.deepEqual(turnCheck(q, { fromVoice: true, spoken, now: 5000 }), { action: "send", reason: null }, q);
  }
});

test("a real echo of the spoken answer, 3 or more words, is own voice and keeps the Ask anyway path", () => {
  const spoken = { text: "This hero is Tom Hanks... who is herding sheep", at: 1000 };
  assert.equal(isOwnVoice("this hero is Tom Hanks", spoken, 5000), true);
  assert.equal(isOwnVoice("hero is tom hanks", spoken, 5000), true);
  assert.equal(isOwnVoice("Tom Hanks who is herding", spoken, 5000), true);
  assert.deepEqual(turnCheck("this hero is Tom Hanks", { fromVoice: true, spoken, now: 5000 }), { action: "ignored", reason: "own-voice" });
});

test("a turn shorter than 3 words is never own voice, even when every word is in the answer", () => {
  const spoken = { text: "Tom Hanks is herding sheep", at: 1000 };
  for (const q of ["Tom Hanks", "herding sheep", "sheep", "is Tom"]) assert.equal(isOwnVoice(q, spoken, 5000), false, q);
});

test("whole words only: a word inside another word does not count", () => {
  const spoken = { text: "The lighthouse keeper waits", at: 1000 };
  assert.equal(isOwnVoice("light house keep", spoken, 5000), false);
  assert.equal(isOwnVoice("the light keeper waits", spoken, 5000), false);
});

test("nothing spoken means nothing is own voice", () => {
  assert.equal(isOwnVoice("this hero is Tom Hanks", null, 5000), false);
});

test("an own-voice echo on the answer view gets the Ask anyway card and the click sends the question forced", () => {
  const spoken = { text: "The film is about a lighthouse keeper.", at: 1000 };
  const heard = "the film is about a lighthouse";
  assert.deepEqual(turnCheck(heard, { fromVoice: true, spoken, now: 5000 }), { action: "ignored", reason: "own-voice" });
  const list = addHeld([], heard, 5000);
  const sent = [];
  const card = heldCards(list, { now: 5000, onAsk: (c) => sent.push({ text: c.text, source: "voice", force: true }), onDismiss() {} });
  assert.ok(card, "the card is rendered on the answer view");
  const ask = all(card).find((n) => n.tagName === "BUTTON" && n.textContent === "Ask anyway");
  assert.ok(ask, "the Ask anyway button is there");
  ask.dispatch("click");
  assert.deepEqual(sent, [{ text: heard, source: "voice", force: true }]);
});

test("the answer and document views draw the held cards, and a held question redraws them", () => {
  const source = readFileSync(new URL("../../src/utubot/web/ui/js/phone/main.js", import.meta.url), "utf8");
  assert.equal(source.split("heldSection()").length - 1, 5, "idle, answer, document, definition and conversation");
  assert.ok(source.includes('if (["home", "doc", "session"].includes(app.route.view)) renderStage();'));
  assert.ok(!source.includes("innerHTML"));
});
