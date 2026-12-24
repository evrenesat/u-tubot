// The language the recogniser heard a spoken question in (UTB-1663): what the shell hands over with the transcript and
// what the page sends as `question_language`, so the server answers in the language the question was spoken in.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { install } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { askBody, spokenLanguage } from "../../src/utubot/web/ui/js/phone/logic.js";

test("the language the recogniser heard is read as the plain code the server answers in", () => {
  assert.equal(spokenLanguage({ language: "tr" }), "tr");
  assert.equal(spokenLanguage({ language: " NL " }), "nl");
  assert.equal(spokenLanguage({ language: "tr-TR" }), "tr");
  assert.equal(spokenLanguage({ language: "" }), null);
  assert.equal(spokenLanguage({ language: "turkish, please" }), null);
  assert.equal(spokenLanguage({ language: 7 }), null);
  assert.equal(spokenLanguage({ onset_ago_ms: 300 }), null);
  assert.equal(spokenLanguage(null), null);
});

test("the shell's language reaches the ask of a spoken question, and nothing of a typed one", () => {
  const heard = [];
  const api = install({ ask: (_question, _mode, meta) => heard.push(meta) });
  api.ready();
  globalThis.window.utubotPhone.ask("Bu köprü neden önemli?", "auto", { language: "tr", onset_ago_ms: 300 });
  assert.equal(heard.length, 1);
  assert.deepEqual(
    askBody("Bu köprü neden önemli?", "auto", "medium", {
      source: "voice",
      question_language: spokenLanguage(heard[0]) || undefined,
    }),
    {
      question: "Bu köprü neden önemli?",
      mode: "auto",
      spoken_detail: "medium",
      source: "voice",
      question_language: "tr",
    },
  );
  assert.deepEqual(askBody("why?", "auto", "medium", { source: "text" }), {
    question: "why?",
    mode: "auto",
    spoken_detail: "medium",
    source: "text",
  });
});
