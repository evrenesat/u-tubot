// The answer page's reading order: the answer, then the follow-up box and controls, the Sources last.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { answerPageSections, renderSources, sourceId } from "../../src/utubot/web/ui/js/phone/article.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];

const PARTS = {
  bar: "bar",
  thread: "thread",
  heroBox: "heroBox",
  meta: "meta",
  player: "player",
  held: "held",
  body: "body",
  followUp: "followUp",
  sources: "sources",
};

test("the answer page reads answer, then the follow-up box, the Sources last", () => {
  const out = answerPageSections(PARTS);
  assert.deepEqual(out, [PARTS.bar, PARTS.thread, PARTS.heroBox, PARTS.meta, PARTS.player, PARTS.held, PARTS.body, PARTS.followUp, PARTS.sources]);
  assert.equal(out[out.length - 1], PARTS.sources);
  assert.ok(out.indexOf(PARTS.followUp) < out.indexOf(PARTS.sources));
});

test("missing parts stay null in place, nothing is dropped or added", () => {
  const out = answerPageSections({ ...PARTS, thread: null, held: null, player: null, followUp: null, sources: null });
  assert.deepEqual(out, [PARTS.bar, null, PARTS.heroBox, PARTS.meta, null, null, PARTS.body, null, null]);
});

test("the Sources keep their ids, so a citation chip still scrolls to its source", () => {
  const links = [
    { title: "One", site: "a.example", url: "https://a.example/1" },
    { title: "Two", site: "b.example", url: "https://b.example/2" },
  ];
  const sources = renderSources(links);
  const out = answerPageSections({ ...PARTS, followUp: "followUp", sources });
  assert.equal(out[out.length - 1], sources);
  assert.deepEqual(all(sources).filter((n) => n.attributes.id).map((n) => n.attributes.id), [sourceId(1), sourceId(2)]);
});