// The answer page's reading order: the answer, then the follow-up questions and controls, the Sources last.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { answerPageSections, renderSources, sourceId } from "../../src/utubot/web/ui/js/phone/article.js";
import { h } from "../../src/utubot/web/ui/js/dom.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];
const classed = (node, name) => all(node).filter((n) => n.className.split(/\s+/).includes(name));

const LINKS = [
  { title: "One", site: "a.example", url: "https://a.example/1" },
  { title: "Two", site: "b.example", url: "https://b.example/2" },
];

function page() {
  const sections = {
    bar: h("div", { class: "doc-bar" }, h("button", { class: "back", type: "button" }, "Back")),
    heroBox: h("header", { class: "doc-hero" }, h("h1", { text: "Title" })),
    meta: h("div", { class: "doc-meta" }, h("span", { text: "Quick" })),
    player: h("div", { class: "player" }, h("button", { class: "play-btn", type: "button" })),
    held: null,
    body: [h("div", { class: "doc-body" }, h("p", { text: "The answer" })), h("section", { class: "art-gallery" }, h("h2", { text: "Pictures" }))],
    followUp: h("section", { class: "followup" }, h("h2", { text: "Ask a follow-up" }), h("button", { class: "send", type: "button" }, "Send")),
    sources: renderSources(LINKS),
  };
  return { sections, nodes: answerPageSections(sections) };
}

test("the answer page reads answer, follow-ups, then Sources last", () => {
  const { nodes } = page();
  const order = nodes.flat().filter(Boolean).map((n) => n.className.split(/\s+/)[0]);
  assert.deepEqual(order, ["doc-bar", "doc-hero", "doc-meta", "player", "doc-body", "art-gallery", "followup", "art-sources"]);
});

test("reordering drops no section: every element that showed before is still on the page", () => {
  const { nodes } = page();
  const mounted = h("article", { class: "doc" }, ...nodes);
  const names = all(mounted).map((n) => n.className);
  for (const want of ["doc-bar", "back", "doc-hero", "doc-meta", "player", "play-btn", "doc-body", "art-gallery", "followup", "send", "art-sources", "src"]) {
    assert.ok(names.some((c) => c.split(/\s+/).includes(want)), want);
  }
  assert.equal(classed(mounted, "src").length, LINKS.length);
  assert.equal(all(mounted).filter((n) => n.tagName === "LI" && n.attributes.id).length, LINKS.length);
});

test("citation chips still target the Sources list by id", () => {
  const { nodes } = page();
  const mounted = h("article", { class: "doc" }, ...nodes);
  const ids = all(mounted).filter((n) => n.attributes.id).map((n) => n.attributes.id);
  assert.deepEqual(ids, [sourceId(1), sourceId(2)]);
});

test("a page with no sources or no follow-up keeps what it has and has no empty slots", () => {
  const { sections } = page();
  const nodes = answerPageSections({ ...sections, followUp: null, sources: null });
  assert.equal(nodes.flat().filter(Boolean).length, 6);
  assert.equal(nodes[nodes.length - 1], null);
});
