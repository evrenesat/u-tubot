// Ignored input is acknowledged: each reason has its chip text, a blank turn sends nothing, the chip stays six seconds.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { BLANK_NOTICE, NOTICE_MS, ignoredNotice, isOwnVoice, noticeOf, turnCheck, visibleNotice } from "../../src/utubot/web/ui/js/phone/logic.js";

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

test("the chip stays six seconds and then goes", () => {
  assert.equal(NOTICE_MS, 6000);
  const notice = noticeOf("Heard \"um\" and ignored it (empty)", 10_000);
  assert.equal(visibleNotice(notice, 10_000), 'Heard "um" and ignored it (empty)');
  assert.equal(visibleNotice(notice, 15_999), 'Heard "um" and ignored it (empty)');
  assert.equal(visibleNotice(notice, 16_000), null);
  assert.equal(visibleNotice(null, 10_000), null);
});
