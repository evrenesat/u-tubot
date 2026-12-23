// What the phone answer page shows for a finished answer with a document and six sources: the article, the pictures,
// the sources (document view and blocks view) and the citation chips. The page itself (title, meta, player, follow-up box)
// is checked in the browser; these pin the parts that render without it.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { renderBlocks, linksOf } from "../../src/utubot/web/ui/js/phone/blocks.js";
import { galleryImages, renderArticle, renderGallery, renderSources, sourceId } from "../../src/utubot/web/ui/js/phone/article.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (nodes) => [...walk({ children: [].concat(nodes) })];
const tags = (nodes, tag) => all(nodes).filter((n) => n.tagName === tag);
const proxy = (n) => "/v1/me/research/image?u=" + encodeURIComponent("https://img.example/" + n + ".jpg");

const SIX = [1, 2, 3, 4, 5, 6].map((n) => ({ title: "Source " + n, url: "https://site" + n + ".example/p", site: "site" + n + ".example" }));
const DOC = [
  "The lead paragraph answers the question [1][2].",
  "",
  "## What you are seeing",
  "",
  "- a point [3]",
  "- another point [4]",
  "",
  "## Background",
  "",
  "Some history [5] and more [6].",
  "",
  "![A picture](" + proxy("a") + ")",
].join("\n");

test("the document view today: article with citation chips, pictures, then the six sources open as a list", () => {
  const cited = [];
  const cite = (n) => {
    cited.push(n);
    return { tagName: "SUP", children: [], textContent: String(n) };
  };
  const article = renderArticle(DOC, { links: SIX, cite });
  assert.deepEqual(tags(article, "H2").map((n) => n.textContent), ["What you are seeing", "Background"]);
  assert.equal(tags(article, "LI").length, 2);
  assert.deepEqual(cited, [1, 2, 3, 4, 5, 6]);
  assert.equal(tags(article, "IMG").length, 1);

  const gallery = renderGallery(galleryImages({ blocks: [{ type: "image", url: proxy("b"), caption: "B" }] }, []));
  assert.equal(tags(gallery, "H2")[0].textContent, "Pictures");
  assert.equal(tags(gallery, "IMG").length, 1);

  const sources = renderSources(SIX);
  assert.equal(sources.tagName, "DETAILS");
  assert.ok(sources.className.includes("art-sources"));
  assert.equal(tags(sources, "SUMMARY")[0].textContent, "Sources (6)");
  assert.equal(sources.attributes.open, undefined);
  assert.equal(tags(sources, "OL").length, 1);
  assert.equal(tags(sources, "LI").length, 6);
  assert.deepEqual(tags(sources, "LI").map((n) => n.attributes.id), [1, 2, 3, 4, 5, 6].map(sourceId));
  assert.equal(tags(sources, "A").length, 6);
});

test("the blocks view today: the sources block is an open list of chips, citations in text link out", () => {
  const blocks = [
    { type: "text", markdown: "Answer [1] and [2]." },
    { type: "links", items: SIX },
  ];
  const out = renderBlocks(blocks, { links: linksOf(blocks) });
  assert.deepEqual(out.map((n) => n.className), ["blk text", "blk sources"]);
  assert.equal(out[1].tagName, "DETAILS");
  assert.equal(out[1].attributes.open, undefined);
  assert.equal(tags(out[1], "SUMMARY")[0].textContent, "Sources (6)");
  assert.equal(tags(out[1], "OL")[0].className, "chips");
  assert.equal(tags(out[1], "LI").length, 6);
  const cites = tags(out[0], "A").filter((a) => a.className === "cite");
  assert.deepEqual(cites.map((a) => a.attributes.href), ["https://site1.example/p", "https://site2.example/p"]);
});
