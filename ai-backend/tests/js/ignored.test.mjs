// Ignored input is acknowledged: each reason has its chip text, a blank turn sends nothing, the notice stays six seconds.
import { test } from "node:test";
import assert from "node:assert/strict";

import { readFileSync } from "node:fs";

import "./dom-stub.mjs";
import { BLANK_NOTICE, NOTICE_MS, addHeld, ignoredNotice, isOwnVoice, ownVoiceWindowMs, turnCheck } from "../../src/utubot/web/ui/js/phone/logic.js";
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
  assert.equal(ignoredNotice("long text", "tv_audio_subtitles"), 'Heard "long text" and ignored it (sounded like the show)');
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

const MINUTE = 60_000;
const VOCAB = ["harbour", "bridge", "opera", "steel", "city", "ferry", "tram", "sail", "arch", "river", "tide", "gull", "pier", "dock", "rope", "mast"];

// A long answer of `words` distinct words: every word is unique, so a match can only be the answer itself.
function longAnswer(words) {
  const out = [];
  for (let i = 0; i < words; i += 1) out.push(`${VOCAB[(i * 7 + Math.floor(i / 3)) % VOCAB.length]}${i}`);
  return out.join(" ") + ".";
}

test("the echo window is the speaking time of the text plus the tail", () => {
  assert.equal(ownVoiceWindowMs(longAnswer(160)), 60_000 + 15_000);
  assert.equal(ownVoiceWindowMs(longAnswer(1000)), 375_000 + 15_000);
  assert.equal(ownVoiceWindowMs(longAnswer(0)), 15_000);
});

test("an echo of a long answer five minutes in is still own voice", () => {
  const text = longAnswer(1000);
  const spoken = { text, at: 0 };
  const echo = text.split(" ").slice(600, 606).join(" ");
  assert.equal(isOwnVoice(echo, spoken, 5 * MINUTE), true);
  assert.equal(isOwnVoice(echo, spoken, ownVoiceWindowMs(text)), true);
  assert.equal(isOwnVoice(echo, spoken, ownVoiceWindowMs(text) + 1), false);
});

test("a short text stops being own voice after its window", () => {
  const spoken = { text: "The film is about a lighthouse keeper.", at: 1000 };
  const window = ownVoiceWindowMs(spoken.text);
  assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 1000 + window), true);
  assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 1000 + window + 1), false);
});

test("a real question that only shares words in order far apart with a long answer is sent", () => {
  const heard = ["can", "you", "see", "the", "opera"];
  const spread = new Array(1000).fill("bridge");
  heard.forEach((word, i) => { spread[i * 200] = word; });
  const spoken = { text: spread.join(" "), at: 0 };
  for (const word of heard) assert.ok(spoken.text.split(" ").includes(word), word);
  assert.equal(isOwnVoice(heard.join(" "), spoken, MINUTE), false);
  assert.deepEqual(turnCheck(heard.join(" "), { fromVoice: true, spoken, now: MINUTE }), { action: "send", reason: null });
  const near = { text: [...heard, ...new Array(995).fill("bridge")].join(" "), at: 0 };
  assert.equal(isOwnVoice(heard.join(" "), near, MINUTE), true, "the same words close together are the answer's own voice");
});

test("a question word turn must match every word to be own voice", () => {
  const spoken = { text: "The film is about a lighthouse keeper and his dog.", at: 0 };
  assert.equal(isOwnVoice("the film is about a lighthouse keeper?", spoken, 1000), true);
  assert.equal(isOwnVoice("the film is about a lighthouse?", spoken, 1000), true);
  assert.equal(isOwnVoice("the film is about a dog?", spoken, 1000), false);
  assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 1000), true);
  assert.equal(isOwnVoice("is the film about a lighthouse keeper", spoken, 1000), false);
  assert.equal(isOwnVoice("is a film about lighthouse keeper?", spoken, 1000), false);
  assert.equal(isOwnVoice("the film about lighthouse keeper", spoken, 1000), true);
});

test("a heard fragment from the middle of a long answer is own voice", () => {
  const text = longAnswer(900);
  const words = text.split(" ");
  const spoken = { text, at: 0 };
  const heard = words.slice(600, 606).join(" ");
  assert.equal(isOwnVoice(heard, spoken, MINUTE), true);
  assert.deepEqual(turnCheck(heard, { fromVoice: true, spoken, now: MINUTE }), { action: "ignored", reason: "own-voice" });
});

test("an empty spoken text is never own voice", () => {
  for (const text of ["", "   ", null]) {
    const spoken = { text, at: 0 };
    assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 1000), false, String(text));
    assert.deepEqual(turnCheck("the film is about a lighthouse keeper", { fromVoice: true, spoken, now: 1000 }), { action: "send", reason: null });
  }
});
