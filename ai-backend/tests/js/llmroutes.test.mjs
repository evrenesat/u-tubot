// Frontend tests for the LLM routing admin page (one row per route, its flags and last-day numbers).
// Runs with `node --test` using the DOM stub; it never touches the network.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { fmtNumber } from "../../src/utubot/web/ui/js/components.js";
import { llmRoutesPage } from "../../src/utubot/web/ui/js/pages/llmroutes.js";

function route(overrides = {}) {
  return {
    route: "question",
    alias: "heavy",
    fallback: ["backup"],
    priority: "interactive",
    cloud_ok: false,
    personal: false,
    timeout_s: 30,
    max_prompt_tokens: 26000,
    calls: 12,
    errors: 1,
    fallbacks: 2,
    p50_ms: 420.4,
    p90_ms: 980.2,
    ttft_p50_ms: 120.6,
    prompt_tokens: 1500,
    completion_tokens: 300,
    aliases: { heavy: 11, backup: 1 },
    ...overrides,
  };
}

// Point fetch at one fixed routing document; any other path is a 404.
function installFetch(doc) {
  globalThis.fetch = async (url) => {
    const path = String(url).split("?")[0];
    if (path === "/v1/admin/llm-routes") {
      return { ok: true, status: 200, json: async () => doc };
    }
    return { ok: false, status: 404, json: async () => ({ error: "unexpected " + path }) };
  };
}

function* walk(node) {
  yield node;
  for (const c of node.children) yield* walk(c);
}

function byClass(root, cls) {
  return [...walk(root)].filter((n) => n.className.split(/\s+/).includes(cls));
}

function bodyRows(root) {
  return [...walk(root)].filter((n) => n.tagName === "TR" && n.children.some((c) => c.tagName === "TD"));
}

function buttons(root) {
  return [...walk(root)].filter((n) => n.tagName === "BUTTON");
}

async function settle() {
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
}

async function renderPage(doc) {
  installFetch(doc);
  const view = document.createElement("div");
  await llmRoutesPage(view);
  await settle();
  return view;
}

test("renders a row for a route with calls, its alias, flags and last-day numbers", async () => {
  const view = await renderPage({ window_hours: 24, routes: [route()] });
  const rows = bodyRows(view);
  assert.equal(rows.length, 1);
  const cells = rows[0].children.filter((c) => c.tagName === "TD").map((c) => c.textContent);
  assert.ok(cells[0].includes("question"));
  assert.ok(cells[0].includes("timeout 30 s"));
  assert.ok(cells[0].includes("prompt ≤ " + fmtNumber(26000) + " tokens"));
  assert.ok(cells[1].includes("heavy"));
  assert.ok(cells[1].includes("then backup"));
  assert.ok(cells[2].includes("interactive"));
  assert.equal(cells[3], fmtNumber(12));
  assert.equal(cells[4], fmtNumber(420) + " ms");
  assert.equal(cells[5], fmtNumber(980) + " ms");
  assert.equal(cells[6], fmtNumber(121) + " ms");
  assert.equal(cells[7], fmtNumber(1800));
  assert.equal(cells[8], "heavy " + fmtNumber(11) + ", backup " + fmtNumber(1));
  assert.equal(cells[9], fmtNumber(2) + " / " + fmtNumber(1));
});

test("renders dashes for null times on a route with no calls", async () => {
  const view = await renderPage({
    window_hours: 24,
    routes: [
      route({
        calls: 0,
        errors: 0,
        fallbacks: 0,
        p50_ms: null,
        p90_ms: null,
        ttft_p50_ms: null,
        prompt_tokens: 0,
        completion_tokens: 0,
        aliases: {},
      }),
    ],
  });
  const cells = bodyRows(view)[0].children.filter((c) => c.tagName === "TD").map((c) => c.textContent);
  assert.equal(cells[3], "0");
  assert.equal(cells[4], "—");
  assert.equal(cells[5], "—");
  assert.equal(cells[6], "—");
  assert.equal(cells[8], "—");
});

test("renders a dash for a route with no timeout_s", async () => {
  const view = await renderPage({ window_hours: 24, routes: [route({ timeout_s: null })] });
  const cells = bodyRows(view)[0].children.filter((c) => c.tagName === "TD").map((c) => c.textContent);
  assert.ok(cells[0].includes("question"));
  assert.ok(cells[0].includes("timeout —"));
  assert.ok(!cells[0].includes("null"));
  assert.ok(cells[0].includes("prompt ≤ " + fmtNumber(26000) + " tokens"));
});

test("shows the empty line and a docs link when no route is configured", async () => {
  const view = await renderPage({ window_hours: 24, routes: [] });
  assert.ok(byClass(view, "empty").some((e) => e.textContent.includes("No [llm.tasks.<name>] route is configured.")));
  assert.equal(bodyRows(view).length, 0);
  assert.ok(
    [...walk(view)].some((n) => n.tagName === "A" && String(n.attributes.href || "").includes("docs/server.md")),
    "a link to the docs is shown with the empty line",
  );
});

test("shows the failure box with a retry when the fetch rejects", async () => {
  globalThis.fetch = async () => {
    throw new Error("offline");
  };
  const view = document.createElement("div");
  await llmRoutesPage(view);
  await settle();
  assert.ok(byClass(view, "bad").some((e) => e.textContent.includes("The server is not reachable")));
  assert.ok(buttons(view).some((b) => b.textContent === "Try again"));
});
