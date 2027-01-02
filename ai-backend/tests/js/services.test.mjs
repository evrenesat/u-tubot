// Frontend tests for the services page (one card per group, the state pills, the Refresh button).
// Runs with `node --test` using the DOM stub; it never touches the network.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { render } from "../../src/utubot/web/ui/js/pages/services.js";

const NOW = Math.round(Date.now() / 1000);

function snapshot(services) {
  return { checked_at: NOW - 120, services };
}

function entry(over) {
  return {
    id: "llm:gate",
    group: "models",
    label: "gate",
    host: "models.example.com:443",
    state: "up",
    detail: "HTTP 200",
    latency_ms: 42,
    checked_at: NOW,
    ...over,
  };
}

const calls = [];

function installFetch(doc) {
  calls.length = 0;
  globalThis.fetch = async (url) => {
    calls.push(url);
    return { ok: true, status: 200, json: async () => doc };
  };
}

function* walk(node) {
  yield node;
  for (const c of node.children) yield* walk(c);
}

function byClass(root, cls) {
  return [...walk(root)].filter((n) => n.className.split(/\s+/).includes(cls));
}

function tags(root, name) {
  return [...walk(root)].filter((n) => n.tagName === name);
}

function buttons(root) {
  return tags(root, "BUTTON");
}

function pills(root) {
  return byClass(root, "pill");
}

async function settle() {
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
}

async function renderServices(view, doc) {
  installFetch(doc);
  await render(view);
  await settle();
}

const TWO_GROUPS = snapshot([
  entry({}),
  entry({ id: "asr:whisper", group: "speech", label: "whisper", host: "asr.example.com", state: "down", detail: "timed out", latency_ms: null }),
]);

test("one card per group, in the named order", async () => {
  const view = document.createElement("div");
  await renderServices(view, TWO_GROUPS);
  assert.equal(byClass(view, "card").length, 2);
  assert.deepEqual(tags(view, "H2").map((n) => n.textContent), ["Language models", "Speech to text"]);
});

test("a row names the label, the host, the state, the detail and the latency", async () => {
  const view = document.createElement("div");
  await renderServices(view, TWO_GROUPS);
  const text = view.textContent;
  assert.ok(text.includes("gate") && text.includes("models.example.com:443"), "the label and its host show");
  assert.ok(text.includes("HTTP 200 · 42 ms"), "the detail and the latency show");
  assert.ok(byClass(view, "mono").some((n) => n.textContent === "models.example.com:443"), "the host is mono");
  // The entry without a latency (a probe that got no answer) shows no "ms".
  assert.ok(!text.includes("null ms"), "a missing latency is not drawn as text");
});

test("up is an ok pill and down is a bad pill", async () => {
  const view = document.createElement("div");
  await renderServices(view, TWO_GROUPS);
  const up = pills(view).find((p) => p.textContent === "up");
  const down = pills(view).find((p) => p.textContent === "down");
  assert.ok(up && up.className.includes("ok"), "an up service is an ok pill");
  assert.ok(down && down.className.includes("bad"), "a down service is a bad pill");
});

test("the top line says when the snapshot was checked", async () => {
  const view = document.createElement("div");
  await renderServices(view, TWO_GROUPS);
  assert.ok(byClass(view, "muted").some((n) => n.textContent === "Checked 2 min ago"), "fmtAgo of checked_at");
});

test("Refresh asks the server again with refresh=true and redraws", async () => {
  const view = document.createElement("div");
  await renderServices(view, TWO_GROUPS);
  const refresh = buttons(view).find((b) => b.textContent === "Refresh");
  assert.ok(refresh, "a Refresh button is offered");
  assert.deepEqual(calls, ["/v1/admin/services"], "the page reads the cached snapshot first");

  installFetch(snapshot([entry({ label: "gate", state: "down", detail: "refused", latency_ms: null })]));
  refresh.dispatch("click");
  await settle();

  assert.deepEqual(calls, ["/v1/admin/services?refresh=true"], "Refresh probes again at once");
  assert.equal(byClass(view, "card").length, 1, "the redrawn page holds the new answer");
  assert.ok(pills(view).some((p) => p.textContent === "down" && p.className.includes("bad")));
  assert.ok(buttons(view).some((b) => b.textContent === "Refresh"), "Refresh is still offered after a redraw");
});

test("an empty list shows the empty text and no card", async () => {
  const view = document.createElement("div");
  await renderServices(view, snapshot([]));
  assert.equal(byClass(view, "card").length, 0);
  assert.ok(byClass(view, "empty").some((e) => e.textContent.includes("No outside services are configured.")));
});

test("an empty group is not drawn", async () => {
  const view = document.createElement("div");
  await renderServices(view, TWO_GROUPS);
  assert.deepEqual(tags(view, "H2").map((n) => n.textContent), ["Language models", "Speech to text"]);
  assert.ok(!view.textContent.includes("Research"), "a group with no entry has no card");
});

test("a group the page does not name keeps its own title", async () => {
  const view = document.createElement("div");
  await renderServices(view, snapshot([entry({ id: "app:forge", group: "app", label: "Forgejo", host: "forge.example.com" })]));
  assert.deepEqual(tags(view, "H2").map((n) => n.textContent), ["App"]);
});

test("a TV behind the newest progress is shown as one plain line", async () => {
  const view = document.createElement("div");
  await renderServices(view, {
    ...TWO_GROUPS,
    continue_behind: [{ device: "living room", age_ms: 2 * 86400 * 1000, missed: 3 }],
  });
  const text = view.textContent;
  assert.ok(text.includes("Old Continue watching lists"), "the card names old lists");
  assert.ok(text.includes("TV living room shows a list from 2 days ago"), "the device line says its name and age");
  assert.ok(text.includes("missing 3 changes"), "the line says how many changes it misses");
});

test("no behind card when every TV is up to date", async () => {
  const view = document.createElement("div");
  await renderServices(view, { ...TWO_GROUPS, continue_behind: [] });
  assert.ok(!view.textContent.includes("Old Continue watching lists"), "nothing is shown when no TV is behind");
});
