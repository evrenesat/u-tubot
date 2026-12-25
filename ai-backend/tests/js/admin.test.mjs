// Frontend tests for the admin page's Missing parts box (UTB-1567): a fixture health answer with
// one missing used part shows the line with its effect and install line; with none, the box is absent.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { missingPartsCard, render } from "../../src/utubot/web/ui/js/pages/admin.js";

const HEALTH = {
  ok: true,
  version: "0.3.202612241200+abc1234",
  commit: "abc1234",
  cache_schema: 1,
  optional_missing: [
    {
      part: "research",
      used: true,
      effect: "The language of a typed question is not recognised and research mode reads no web page.",
    },
  ],
};

function* walk(node) {
  yield node;
  for (const c of node.children) yield* walk(c);
}
const settle = async () => {
  for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0));
};

test("a missing used part shows its effect and the install line that fixes it", () => {
  const box = missingPartsCard(HEALTH);
  assert.ok(box, "the box is shown when a part is missing");
  assert.ok(box.textContent.includes("Missing parts"));
  assert.ok(box.textContent.includes("research"));
  assert.ok(box.textContent.includes("in use"));
  assert.ok(box.textContent.includes("The language of a typed question is not recognised"));
  assert.ok(box.textContent.includes("uv sync --extra research"));
});

test("a missing part the config does not use is still shown, marked as not in use", () => {
  const box = missingPartsCard({
    ...HEALTH,
    optional_missing: [{ part: "asr", used: false, effect: "No local transcript." }],
  });
  assert.ok(box.textContent.includes("asr"));
  assert.ok(box.textContent.includes("not in use"));
  assert.ok(box.textContent.includes("uv sync --extra asr"));
});

test("the box is absent when nothing is missing", () => {
  assert.equal(missingPartsCard({ ...HEALTH, optional_missing: [] }), null);
  assert.equal(missingPartsCard({ ...HEALTH, optional_missing: undefined }), null);
  assert.equal(missingPartsCard({ ok: true }), null);
  assert.equal(missingPartsCard(null), null);
});

test("the admin page fetches health and shows the box next to the users", async () => {
  globalThis.fetch = async (url) => {
    const path = String(url).split("?")[0];
    if (path === "/v1/users") return { ok: true, status: 200, json: async () => ({ users: [] }) };
    if (path === "/v1/health") return { ok: true, status: 200, json: async () => HEALTH };
    return { ok: true, status: 200, json: async () => ({}) };
  };
  const view = document.createElement("div");
  await render(view, { rest: [] });
  await settle();
  assert.ok(view.textContent.includes("Missing parts"));
  assert.ok(view.textContent.includes("uv sync --extra research"));
});

test("the admin page shows no box when the health answer lists none", async () => {
  globalThis.fetch = async (url) => {
    const path = String(url).split("?")[0];
    if (path === "/v1/users") return { ok: true, status: 200, json: async () => ({ users: [] }) };
    if (path === "/v1/health") {
      return { ok: true, status: 200, json: async () => ({ ...HEALTH, optional_missing: [] }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };
  const view = document.createElement("div");
  await render(view, { rest: [] });
  await settle();
  assert.ok(!view.textContent.includes("Missing parts"));
});
