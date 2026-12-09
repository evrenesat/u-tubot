// The phone page with no TV reporting: the idle card, the ask box placeholder, the suggestion chips and the empty strip.
import { test } from "node:test";
import assert from "node:assert/strict";

import { askPlaceholder, chipFill, idleCopy, stripTitle, suggestions, stripContent } from "../../src/utubot/web/ui/js/phone/logic.js";

test("no TV reporting: the idle card and placeholder ask anything, not about the TV", () => {
  for (const state of [null, { screen: "away" }]) {
    assert.deepEqual(idleCopy(state), { title: "Ask anything", text: "A person, a place, a product, a news topic or how something works. Answers come with sources." });
    assert.equal(askPlaceholder(state), "Ask anything");
  }
});

test("no TV reporting: the chips are the general starters", () => {
  assert.deepEqual(suggestions(null), ["Explain this topic...", "Latest on..."]);
  assert.deepEqual(suggestions({ screen: "away" }), ["Explain this topic...", "Latest on..."]);
});

test("with a TV on screen the idle card asks about what the TV shows", () => {
  assert.deepEqual(idleCopy({ screen: "browse" }), { title: "Ask about what you see", text: "Who is that, where is this, is it true. Answers come with sources." });
});

test("pinned today: a TV on the browse screen keeps its chips", () => {
  assert.deepEqual(suggestions({ screen: "browse" }), ["What am I seeing?", "What should I watch?"]);
});

test("a film or video on screen gives the questions about it", () => {
  assert.deepEqual(suggestions({ screen: "player" }), ["Who is this?", "Where is this?", "What's happening?", "Is this true?", "More like this"]);
  assert.deepEqual(suggestions({ screen: "film", film: { name: "X" } }), ["Who is this?", "Where is this?", "What's happening?", "Is this true?", "More like this"]);
});

test("no TV reporting: the strip title says no TV is reporting, not that a film is awaited", () => {
  assert.equal(stripTitle(null, "Nothing playing"), "No TV reporting");
  assert.equal(stripTitle({ screen: "away" }, "Nothing playing"), "No TV reporting");
  assert.equal(stripTitle({ screen: "browse" }, "Browsing"), "Browsing");
});

test("a chip ending in ... fills the box with its start, any other chip asks at once", () => {
  assert.equal(chipFill("Explain this topic..."), "Explain this topic ");
  assert.equal(chipFill("Latest on..."), "Latest on ");
  assert.equal(chipFill("Who is this?"), null);
});

test("the empty strip is one line with no card", () => {
  assert.equal(stripContent(null).kind, "none");
  assert.equal(stripContent({ screen: "away" }).kind, "none");
});
