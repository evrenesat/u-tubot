// The briefing template: the pure model (URL checks, page types, key steps) and the renderer under the DOM stub.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import "./dom-stub.mjs";
import { assetOf, fitScale, normalise, PAGE_TYPES, sameOriginUrl } from "../../src/utubot/web/ui/briefing/js/model.js";
import { renderPages } from "../../src/utubot/web/ui/briefing/js/render.js";
import { briefingId, currentIndex, demoRequested, keyStep, loadSource, showPage } from "../../src/utubot/web/ui/briefing/js/main.js";

const BASE = "https://utubot.example.com/ui/briefing/index.html";
const fixture = JSON.parse(
  readFileSync(new URL("../../src/utubot/web/ui/briefing/fixtures/demo.json", import.meta.url), "utf8"),
);

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];

test("only the same origin is ever a picture address", () => {
  assert.equal(sameOriginUrl("/ui/briefing/fixtures/img/dune.png", BASE), "https://utubot.example.com/ui/briefing/fixtures/img/dune.png");
  assert.equal(sameOriginUrl("https://evil.example.com/x.png", BASE), null);
  assert.equal(sameOriginUrl("//evil.example.com/x.png", BASE), null);
  assert.equal(sameOriginUrl("javascript:alert(1)", BASE), null);
  assert.equal(sameOriginUrl("data:image/png;base64,AAAA", BASE), null);
  assert.equal(sameOriginUrl("", BASE), null);
  assert.equal(sameOriginUrl(null, BASE), null);
});

test("a slot with no usable asset resolves to nothing, so the page falls back to type", () => {
  assert.equal(assetOf({ query: "x" }, BASE), null);
  assert.equal(assetOf({ asset: { url: "https://other.example/a.png" } }, BASE), null);
  const asset = assetOf({ query: "dunes", asset: { url: "/a.png", credit: "Wikimedia", origin: "generated" } }, BASE);
  assert.equal(asset.origin, "generated");
  assert.equal(asset.alt, "dunes");
  assert.equal(asset.credit, "Wikimedia");
});

test("unknown page types become text pages and the page count is capped", () => {
  const b = normalise({ title: "T", pages: [{ type: "hologram" }, { type: "quote", text: "q" }] });
  assert.deepEqual(b.pages.map((p) => p.type), ["text", "quote"]);
  assert.equal(b.language, "en");
  const many = normalise({ pages: Array.from({ length: 60 }, () => ({ type: "text" })) });
  assert.equal(many.pages.length, 40);
  assert.deepEqual(normalise(null).pages, []);
});

test("the fixture covers every page type", () => {
  const types = new Set(normalise(fixture).pages.map((p) => p.type));
  for (const type of PAGE_TYPES) assert.ok(types.has(type), type);
});

test("keys move one page, jump to the ends and never leave the range", () => {
  assert.equal(keyStep("ArrowRight"), 1);
  assert.equal(keyStep("Enter"), 1);
  assert.equal(keyStep("ArrowLeft"), -1);
  assert.equal(keyStep("Escape"), 0);
  assert.equal(keyStep("constructor"), 0);
  assert.equal(keyStep("toString"), 0);
  assert.equal(keyStep("Home"), "start");
  assert.equal(keyStep("End"), "end");
  assert.equal(currentIndex(0, -1, 5), 0);
  assert.equal(currentIndex(4, 1, 5), 4);
  assert.equal(currentIndex(0, 1, 0), 0);
});

test("the briefing id in the query is a short safe token or nothing", () => {
  assert.equal(briefingId("?id=abc-123_x"), "abc-123_x");
  assert.equal(briefingId("?id=../../etc"), "");
  assert.equal(briefingId("?id=" + "a".repeat(65)), "");
  assert.equal(briefingId(""), "");
});

test("the fixture is shown only when asked for with demo=1", async () => {
  const fetched = [];
  const win = (search) => ({
    location: { search },
    fetch: async (url) => {
      fetched.push(url);
      return { ok: true, json: async () => ({ pages: [] }) };
    },
  });
  assert.equal(demoRequested("?demo=1"), true);
  assert.equal(demoRequested("?demo=0"), false);
  await assert.rejects(loadSource(win("")), /no briefing id/);
  await loadSource(win("?demo=1"));
  await loadSource(win("?id=abc"));
  assert.deepEqual(fetched, ["/ui/briefing/fixtures/demo.json", "/v1/me/briefings/abc"]);
});

test("the scale fits 1920x1080 to any viewport, both ways", () => {
  assert.equal(fitScale(1920, 1080), 1);
  assert.equal(fitScale(1280, 720), 2 / 3);
  assert.ok(Math.abs(fitScale(1280, 800) - 2 / 3) < 1e-9);
});

test("the renderer makes one section per page with text nodes only", () => {
  const stage = document.createElement("main");
  const briefing = normalise({
    pages: [
      { type: "text", heading: "<img src=x onerror=alert(1)>", text: "a\n\nb" },
      { type: "image", heading: "H", text: "t", slot: { query: "none" } },
      { type: "gallery", slots: [{ asset: { url: "/a.png", alt: "a" } }, { query: "x" }] },
    ],
  });
  const sections = renderPages(stage, briefing, BASE);
  assert.equal(sections.length, 3);
  assert.equal(stage.children.length, 3);
  const nodes = all(stage);
  assert.ok(!nodes.some((n) => n.tagName === "SCRIPT"));
  assert.ok(nodes.some((n) => n.textContent === "<img src=x onerror=alert(1)>"));
  const imgs = nodes.filter((n) => n.tagName === "IMG");
  assert.equal(imgs.length, 1);
  assert.equal(imgs[0].src, "https://utubot.example.com/a.png");
  assert.equal(sections[0].dataset.type, "text");
  assert.equal(sections[0].attributes["aria-label"], "Page 1 of 3");
});

test("showPage hides every other page and marks the current one", () => {
  const sections = [{ hidden: false, setAttribute() {} }, { hidden: true, setAttribute() {} }];
  showPage(sections, 1);
  assert.equal(sections[0].hidden, true);
  assert.equal(sections[1].hidden, false);
});
