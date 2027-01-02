// The briefing template: the pure model (URL checks, page types, key steps) and the renderer under the DOM stub.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import "./dom-stub.mjs";
import { assetOf, fitScale, normalise, PAGE_TYPES, sameOriginUrl } from "../../src/utubot/web/ui/briefing/js/model.js";
import { renderPages } from "../../src/utubot/web/ui/briefing/js/render.js";
import { assetUrlFor, boot, briefingId, briefingToken, currentIndex, demoRequested, keyStep, loadSource, showPage, startBriefing, swipeStep } from "../../src/utubot/web/ui/briefing/js/main.js";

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

test("a G1 slot resolves its asset through the briefing assets route", () => {
  const slot = { asset_id: "cover-1", query: "dusk", alt: "A lighthouse", credit: "Fixture", origin: "web" };
  assert.equal(assetOf(slot, BASE), null);
  const asset = assetOf(slot, BASE, (id) => `/v1/me/briefings/demo-briefing-01/assets/${id}?token=utbv_test`);
  assert.equal(asset.href, "https://utubot.example.com/v1/me/briefings/demo-briefing-01/assets/cover-1?token=utbv_test");
  assert.equal(asset.alt, "A lighthouse");
  assert.equal(asset.credit, "Fixture");
  assert.equal(asset.origin, "real");
  const generated = assetOf({ asset_id: "cover-1", origin: "generated" }, BASE, () => "/v1/me/briefings/b/assets/cover-1");
  assert.equal(generated.origin, "generated");
  assert.equal(generated.href, "https://utubot.example.com/v1/me/briefings/b/assets/cover-1");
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

test("the view token in the query is a safe token or nothing", () => {
  assert.equal(briefingToken("?token=utbv_abc-123"), "utbv_abc-123");
  assert.equal(briefingToken("?token=../../etc"), "");
  assert.equal(briefingToken("?token=" + "a".repeat(129)), "");
  assert.equal(briefingToken(""), "");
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
  await loadSource(win("?id=abc&token=utbv_test"));
  assert.deepEqual(fetched, ["/ui/briefing/fixtures/demo.json", "/v1/me/briefings/abc", "/v1/me/briefings/abc?token=utbv_test"]);
});

test("the briefing id is read from the /b/<id> view path and the token from the query", async () => {
  assert.equal(briefingId("", "/b/abc"), "abc");
  assert.equal(briefingId("?token=utbv_test", "/b/abc"), "abc");
  assert.equal(briefingId("?id=query-id", "/b/abc"), "query-id");
  assert.equal(briefingId("", "/b/abc/"), "abc");
  assert.equal(briefingId("", "/b/../etc"), "");
  assert.equal(briefingId("", "/briefing/abc"), "");
  assert.equal(assetUrlFor("?token=utbv_test", "/b/abc")("cover-1"), "/v1/me/briefings/abc/assets/cover-1?token=utbv_test");
  assert.equal(assetUrlFor("?token=utbv_test", "/briefing/"), null);
});

test("a view URL with its token loads the briefing document and its pictures", async () => {
  const fetched = [];
  const stage = document.createElement("main");
  const counter = document.createElement("p");
  const doc = {
    createElement: document.createElement,
    createTextNode: document.createTextNode,
    getElementById: (id) => (id === "stage" ? stage : id === "counter" ? counter : null),
    addEventListener: () => {},
  };
  const win = {
    location: { href: "https://utubot.example.com/b/abc?token=utbv_test", pathname: "/b/abc", search: "?token=utbv_test" },
    innerWidth: 1920,
    innerHeight: 1080,
    addEventListener: () => {},
    fetch: async (url) => {
      fetched.push(url);
      return {
        ok: true,
        json: async () => ({
          title: "T",
          pages: [
            {
              type: "cover",
              title: "T",
              slots: [{ asset_id: "cover-1", query: "x", origin: "web", credit: "Fixture", alt: "A picture" }],
            },
          ],
        }),
      };
    },
  };
  await boot(win, doc);
  assert.deepEqual(fetched, ["/v1/me/briefings/abc?token=utbv_test"]);
  assert.equal(counter.textContent, "1 / 1");
  const imgs = all(stage).filter((n) => n.tagName === "IMG");
  assert.equal(imgs.length, 1);
  assert.equal(imgs[0].src, "https://utubot.example.com/v1/me/briefings/abc/assets/cover-1?token=utbv_test");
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

test("the G1 briefing fixture renders every page with its text and assets", () => {
  const g1 = JSON.parse(readFileSync(new URL("../../fixtures/briefing/demo.json", import.meta.url), "utf8"));
  const stage = document.createElement("main");
  const assetUrl = (id) => `/v1/me/briefings/${g1.id}/assets/${id}?token=utbv_test`;
  const sections = renderPages(stage, normalise(g1), BASE, assetUrl);
  assert.equal(sections.length, g1.pages.length);
  assert.ok(sections.every((section) => section.textContent.trim().length > 0));
  const nodes = all(stage);
  assert.ok(nodes.some((n) => n.className.includes("display") && n.textContent === "The lighthouse keepers"));
  assert.ok(nodes.some((n) => n.className.includes("standfirst") && n.textContent === "A short demo briefing"));
  assert.ok(nodes.some((n) => n.className.includes("body") && n.textContent.includes("For more than a century")));
  assert.ok(nodes.some((n) => n.className.includes("quote") && n.textContent.includes("The light is kept burning")));
  assert.ok(nodes.some((n) => n.className.includes("quote-credit") && n.textContent.includes("Synthetic keeper")));
  assert.ok(nodes.some((n) => n.className.includes("caption") && n.textContent === "A tower on the shore"));
  assert.ok(nodes.some((n) => n.className.includes("figure-value") && n.textContent === "12"));
  assert.ok(nodes.some((n) => n.className.includes("when") && n.textContent === "1800s"));
  assert.ok(nodes.some((n) => n.textContent === "A short film about the work"));
  assert.ok(nodes.some((n) => n.textContent === "Sample clip"));
  assert.ok(nodes.some((n) => n.textContent === "Sample related video"));
  assert.ok(nodes.some((n) => n.textContent === "Synthetic source one"));
  assert.ok(nodes.some((n) => n.textContent === "example.com"));
  const imgs = nodes.filter((n) => n.tagName === "IMG");
  assert.equal(imgs.length, 5);
  assert.ok(imgs.every((img) => img.src.includes(`/v1/me/briefings/${g1.id}/assets/`) && img.src.includes("token=utbv_test")));
});

test("showPage hides every other page and marks the current one", () => {
  const sections = [{ hidden: false, setAttribute() {} }, { hidden: true, setAttribute() {} }];
  showPage(sections, 1);
  assert.equal(sections[0].hidden, true);
  assert.equal(sections[1].hidden, false);
});

test("a touch swipe moves one page: right forward, left back, vertical ignored", () => {
  assert.equal(swipeStep(400, 20), 1);
  assert.equal(swipeStep(-400, 20), -1);
  assert.equal(swipeStep(20, 400), 0);
  assert.equal(swipeStep(30, 0), 0);
});

test("the briefing page takes touch: a right swipe and a tap go to the next page, a left swipe goes back", () => {
  const listeners = {};
  const stage = document.createElement("main");
  const counter = document.createElement("p");
  const doc = {
    createElement: document.createElement,
    createTextNode: document.createTextNode,
    getElementById: (id) => (id === "stage" ? stage : id === "counter" ? counter : null),
    addEventListener: (name, fn) => { listeners[name] = fn; },
  };
  const win = {
    location: { href: "https://utubot.example.com/b/abc", pathname: "/b/abc", search: "" },
    innerWidth: 1920,
    innerHeight: 1200,
    addEventListener: () => {},
  };
  startBriefing({ doc, win, source: { title: "T", pages: [{ type: "text", text: "a" }, { type: "text", text: "b" }] } });
  assert.equal(counter.textContent, "1 / 2");
  listeners.touchstart({ changedTouches: [{ clientX: 200, clientY: 400 }] });
  listeners.touchend({ changedTouches: [{ clientX: 900, clientY: 410 }] });
  assert.equal(counter.textContent, "2 / 2");
  listeners.touchstart({ changedTouches: [{ clientX: 900, clientY: 400 }] });
  listeners.touchend({ changedTouches: [{ clientX: 300, clientY: 410 }] });
  assert.equal(counter.textContent, "1 / 2");
  listeners.touchstart({ changedTouches: [{ clientX: 900, clientY: 400 }] });
  listeners.touchend({ changedTouches: [{ clientX: 905, clientY: 403 }] });
  assert.equal(counter.textContent, "2 / 2");
});
