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
  assert.equal(ignoredNotice("so I was thinking", "judge-unclear"), 'Heard "so I was thinking" and ignored it (not a question)');
  assert.equal(ignoredNotice("the", "short"), 'Heard "the" and ignored it (not a question)');
  assert.equal(ignoredNotice("um", "empty"), 'Heard "um" and ignored it (empty)');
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

function longAnswer(words) {
  const vocab = ["harbour", "bridge", "opera", "steel", "city", "ferry", "tram", "sail", "arch", "river", "tide", "gull", "pier", "dock", "rope", "mast"];
  const out = [];
  for (let i = 0; i < words; i += 1) out.push(`${vocab[(i * 7 + Math.floor(i / 3)) % vocab.length]}${i}`);
  return out.join(" ") + ".";
}

test("the echo window is the speaking time of the spoken text plus a 15 s tail, not a fixed 120 s", () => {
  const minute = 60_000;
  const words = 6000 / 6;
  const text = longAnswer(words);
  const window = ownVoiceWindowMs(text);
  assert.equal(window, Math.ceil((words / 160) * minute) + 15_000);
  const spoken = { text, at: 0 };
  const echo = text.split(" ").slice(100, 110).join(" ");
  assert.equal(isOwnVoice(echo, spoken, 3 * minute), true, "a 3 minute point of a long answer still counts");
  assert.equal(isOwnVoice(echo, spoken, 6 * minute), true, "a 6 minute point of a 6000 character answer still counts");
  assert.equal(isOwnVoice(echo, spoken, window), true);
  assert.equal(isOwnVoice(echo, spoken, window + 1), false);
});

test("a 6000 character answer, heard back at 3 and 6 minutes, is own voice; a real question after it is not", () => {
  const minute = 60_000;
  const text = longAnswer(Math.round(6000 / 6));
  const spoken = { text, at: 0 };
  const stretch = text.split(" ").slice(400, 410).join(" ");
  assert.equal(isOwnVoice(stretch, spoken, 3 * minute), true);
  assert.equal(isOwnVoice(stretch, spoken, 6 * minute), true);
  assert.equal(isOwnVoice("what is the city", spoken, 6 * minute), false);
});

test("after a long answer, questions that only share a few common words are sent", () => {
  const minute = 60_000;
  const filler = "the bridge carries the ferry and the tram across the river past the old city and the harbour";
  const parts = [];
  for (let i = 0; i < 140; i += 1) parts.push(`${filler} number${i}`);
  const text = `${parts.join(". ")}.`;
  const spoken = { text, at: 0 };
  assert.ok(text.length > 800);
  assert.equal(isOwnVoice("what is the city", spoken, minute), false);
  assert.equal(isOwnVoice("can you see the opera", spoken, minute), false);
  assert.deepEqual(turnCheck("what is the city", { fromVoice: true, spoken, now: minute }), { action: "send", reason: null });
  assert.deepEqual(turnCheck("can you see the opera", { fromVoice: true, spoken, now: minute }), { action: "send", reason: null });
});

const SYDNEY = "The harbour bridge opened in 1932 and it carries eight lanes of road, two rail tracks, a cycle path and a footpath "
  + "across the water. From the old quay you can see the white sails of the Opera House on the far shore, and at dusk the "
  + "arch lights up in steel grey and gold. It was built by a team of engineers from Sydney and London, and the steel came "
  + "from the north of England. Its deck rises above the ferries that cross the harbour every few minutes, and the tram "
  + "lines run beside the road towards the city centre. Workers repainted the arch many times since the opening, and the "
  + "bridge is now a landmark for the whole region. Visitors climb the pylons for a view of the bay, the harbour and the "
  + "city skyline. Ferries leave from the quay every ten minutes during the day, and on weekends the walkway fills with "
  + "visitors and street musicians until late.";

test("a question about the scene is sent even when the spoken answer names the same thing", () => {
  const minute = 60_000;
  const spoken = { text: SYDNEY, at: 0 };
  assert.ok(SYDNEY.length >= 850 && SYDNEY.length <= 900, String(SYDNEY.length));
  assert.equal(isOwnVoice("can you see the opera", spoken, minute), false);
  assert.deepEqual(turnCheck("can you see the opera", { fromVoice: true, spoken, now: minute }), { action: "send", reason: null });
  assert.equal(isOwnVoice("you can see the white sails of the opera house", spoken, minute), true);
  assert.equal(isOwnVoice("who built the bridge?", spoken, minute), false);
  assert.equal(isOwnVoice("the harbour bridge opened in 1932", spoken, minute), true);
});

test("a question ending with a question mark is own voice only when every word matches, in order", () => {
  const spoken = { text: "The film is about a lighthouse keeper and his dog.", at: 0 };
  assert.equal(isOwnVoice("the film is about a lighthouse keeper?", spoken, 1000), true);
  assert.equal(isOwnVoice("the film is about a lighthouse?", spoken, 1000), true);
  assert.equal(isOwnVoice("the film is about a dog?", spoken, 1000), false);
  assert.equal(isOwnVoice("the film is about a lighthouse keeper", spoken, 1000), true);
  assert.equal(isOwnVoice("is the film about a lighthouse keeper", spoken, 1000), false);
  assert.equal(isOwnVoice("is a film about lighthouse keeper?", spoken, 1000), false);
  assert.equal(isOwnVoice("the film about lighthouse keeper", spoken, 1000), true);
});

test("a real echo of a stretch of a long answer is ignored, wherever in the answer it is read", () => {
  const minute = 60_000;
  const text = longAnswer(900);
  const words = text.split(" ");
  const spoken = { text, at: 0 };
  assert.equal(isOwnVoice(words.slice(600, 606).join(" "), spoken, minute), true);
  assert.deepEqual(turnCheck(words.slice(600, 606).join(" "), { fromVoice: true, spoken, now: minute }), { action: "ignored", reason: "own-voice" });
});

test("the heard text needs at least 4 words", () => {
  const spoken = { text: "The film is about a lighthouse keeper.", at: 0 };
  assert.equal(isOwnVoice("film is about a", spoken, 1000), true);
  assert.equal(isOwnVoice("film is about", spoken, 1000), false);
  assert.equal(isOwnVoice("is a lighthouse", spoken, 1000), false);
  assert.equal(isOwnVoice("the lighthouse", spoken, 1000), false);
});
