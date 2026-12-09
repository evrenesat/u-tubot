// Frontend tests for the wake word admin page (the trigger counts, the outcome labels and the empty state).
// Runs with `node --test` using the DOM stub; it never touches the network.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { render } from "../../src/utubot/web/ui/js/pages/wake.js";

function summary(events) {
  const outcomes = {};
  for (const e of events) outcomes[e.outcome] = (outcomes[e.outcome] || 0) + 1;
  const total = events.length;
  return {
    days: 7,
    triggers: total,
    outcomes,
    sent_share: total ? Math.round(((outcomes.sent || 0) / total) * 1000) / 1000 : null,
    events,
  };
}

function installFetch(doc) {
  globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => doc });
}

function* walk(node) {
  yield node;
  for (const c of node.children) yield* walk(c);
}

async function settle() {
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
}

async function renderWake(doc) {
  const view = document.createElement("div");
  installFetch(doc);
  await render(view, { rest: [] });
  await settle();
  return view;
}

test("shows the trigger total, the sent share and the newest triggers", async () => {
  const events = [
    { device_name: "Den TV", score: 0.91, voiced_ms: 1800, rec_s: 3, outcome: "sent" },
    { device_name: "Den TV", score: 0.62, voiced_ms: 0, rec_s: 30, outcome: "no_speech" },
    { device_name: "Hall TV", score: 0.7, voiced_ms: 400, rec_s: 5, outcome: "cancelled" },
  ];
  const view = await renderWake(summary(events));
  const text = [...walk(view)].map((n) => n.textContent).join("|");
  assert.ok(text.includes("Wake word"), "the page title");
  assert.ok(text.includes("33%"), "the sent share of three triggers");
  assert.ok(text.includes("Den TV") && text.includes("Hall TV"), "the device names");
  assert.ok(text.includes("No speech") && text.includes("Cancelled") && text.includes("Sent"), "the outcome labels");
});

test("an empty period says so and shows no sent share", async () => {
  const view = await renderWake(summary([]));
  const text = [...walk(view)].map((n) => n.textContent).join("|");
  assert.ok(text.includes("No wake triggers reported in this period."));
  assert.ok(text.includes("none yet"));
});

test("a non-numeric score is shown empty, never NaN", async () => {
  const view = await renderWake(summary([{ device_name: "TV", score: "high", voiced_ms: 0, rec_s: null, outcome: "sent" }]));
  const text = [...walk(view)].map((n) => n.textContent).join("|");
  assert.ok(!text.includes("NaN"));
});

test("the false-accept share and the held count are shown", async () => {
  const doc = { ...summary([{ device_name: "TV", score: 0.5, voiced_ms: 0, rec_s: 1, outcome: "sent" }]), tv_audio_held: 1, false_accept_share: 1 };
  const view = await renderWake(doc);
  const text = [...walk(view)].map((n) => n.textContent).join("|");
  assert.ok(text.includes("False-accept share") && text.includes("100%"));
  assert.ok(text.includes("Held as the show's own audio"));
});

test("a failed load says so and shows no page", async () => {
  globalThis.fetch = async () => ({ ok: false, status: 500, json: async () => ({ error: "boom" }) });
  const view = document.createElement("div");
  await render(view, { rest: [] });
  await settle();
  const text = [...walk(view)].map((n) => n.textContent).join("|");
  assert.ok(text.includes("could not be loaded"));
});

test("an unknown outcome is shown as-is, never dropped", async () => {
  const view = await renderWake(summary([{ device_name: "TV", score: null, voiced_ms: 0, rec_s: null, outcome: "weird" }]));
  const text = [...walk(view)].map((n) => n.textContent).join("|");
  assert.ok(text.includes("weird"));
});
