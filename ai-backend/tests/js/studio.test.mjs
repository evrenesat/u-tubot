// Frontend tests for the Cut studio page: the pure helpers and the video view with a stubbed API.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import "./dom-stub.mjs";
import { axisTicks, barBox, clock, highlight, render, sizeText } from "../../src/utubot/web/ui/js/pages/studio.js";

function* walk(node) {
  yield node;
  for (const c of node.children) yield* walk(c);
}
const byClass = (root, cls) => [...walk(root)].filter((n) => n.className.split(/\s+/).includes(cls));
const settle = async () => {
  for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0));
};

test("clock shows minutes and hours", () => {
  assert.equal(clock(65_000), "1:05");
  assert.equal(clock(3_725_000), "1:02:05");
});

test("axis ticks stay few and start at zero", () => {
  const ticks = axisTicks(862_000);
  assert.ok(ticks.length >= 2 && ticks.length <= 9);
  assert.equal(ticks[0].label, "0:00");
  assert.ok(ticks.every((t) => t.pct >= 0 && t.pct <= 100));
  assert.deepEqual(axisTicks(0), []);
});

test("a kept part becomes a bar inside the track", () => {
  const box = barBox([100_000, 200_000], 1_000_000);
  assert.equal(box.left, "10.00%");
  assert.equal(box.width, "10.00%");
  const edge = barBox([990_000, 1_100_000], 1_000_000);
  assert.ok(parseFloat(edge.left) + parseFloat(edge.width) <= 100.001);
});

test("a snippet's hit marks become mark elements, never markup", () => {
  const parts = highlight("holding a wattmeter <b>x</b>");
  assert.equal(parts[0], "holding a ");
  assert.equal(parts[1].tagName, "MARK");
  assert.equal(parts[1].textContent, "wattmeter");
  assert.equal(parts[2], " <b>x</b>");
});

test("sizes read plainly", () => {
  assert.equal(sizeText(900), "900 B");
  assert.equal(sizeText(7_400), "7 KB");
  assert.equal(sizeText(2_500_000), "2.5 MB");
});

const VIDEO = { video_id: "Hq3xK9aLm2Z", title: "A server rebuild", channel: "Rackworks", duration_s: 600, source_kind: "youtube" };

function cut(id, state, extra = {}) {
  return { request_id: id, state, mode: "quick", label: "Cut " + id, parts: [[0, 60_000]], duration_ms: 600_000, kept_s: 60, calls: 1, tokens: 100, elapsed_ms: 1000, ...extra };
}

function installApi(cuts, detail) {
  globalThis.fetch = async (url) => {
    const path = String(url).split("?")[0];
    let body;
    if (path === "/v1/studio/videos/" + VIDEO.video_id) body = { video: VIDEO, cuts };
    else if (path.startsWith("/v1/studio/requests/")) body = detail(path.split("/").pop());
    else if (path.startsWith("/v1/studio/calls/")) body = { id: 1, messages: [{ role: "system", content: "sys" }, { role: "user", content: "task" }], reasoning: "because", answer: "{}", parsed: {}, error: null };
    else body = {};
    return { ok: true, status: 200, json: async () => body };
  };
}

function detailFor(id) {
  return {
    video: VIDEO,
    sha: "abc",
    cut: { ...cut(id, "ready"), instruction: "Remove the intro", source: "preset", editable: "#/prompts", cut_model: "editor", vision_model: "vision", target_s: null },
    frames: [{ start_ms: 0, end_ms: 60_000, kind: "screen", description: "A terminal", on_screen_text: "ls", same_as_previous: false, frames: [{ t_ms: 1000, thumb: true }, { t_ms: 2000, thumb: false }] }],
    calls: [{ id: 1, seq: 1, step: "Choose the parts", alias: "editor", effort: "high", has_reasoning: true, prompt_tokens: 10, completion_tokens: 5, elapsed_ms: 2500, error: null }],
    kept: [],
  };
}

test("the video view lists every cut on one timeline and shows frames and calls of the selected one", async () => {
  installApi([cut("a", "ready"), cut("b", "ready", { mode: "watched" })], detailFor);
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["Hq3xK9aLm2Z"] });
  await settle();
  try {
    assert.equal(byClass(view, "tl-row2").filter((n) => n.tagName === "BUTTON").length, 2);
    assert.equal(byClass(view, "tl-kept").length, 2, "one kept bar per cut");
    assert.equal(byClass(view, "scene").length, 1);
    const imgs = [...walk(view)].filter((n) => n.tagName === "IMG");
    assert.ok(imgs.some((i) => i.attributes.src === "/v1/studio/frames/Hq3xK9aLm2Z/abc/1000.jpg"));
    assert.equal(byClass(view, "frame-gap").length, 1, "a frame past retention shows a gap, not a broken image");
    assert.equal(byClass(view, "call").length, 1);
    assert.ok(view.textContent.includes("Remove the intro"));
    assert.ok(view.textContent.includes("Edit the preset"));
  } finally {
    stop();
  }
});

test("a building cut shows its stage, progress and a Dismiss button", async () => {
  const live = (id) => {
    const base = detailFor(id);
    return { ...base, cut: { ...base.cut, state: "building", stage: "describing", progress: 0.62, source: "prompt", editable: null }, frames: [] };
  };
  installApi([cut("a", "building", { stage: "describing", progress: 0.62, parts: undefined })], live);
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["Hq3xK9aLm2Z"] });
  await settle();
  try {
    assert.ok(view.textContent.includes("describing the scenes (62%)"));
    assert.ok([...walk(view)].some((n) => n.tagName === "BUTTON" && n.textContent === "Dismiss"));
    assert.ok([...walk(view)].some((n) => n.tagName === "PROGRESS"));
  } finally {
    stop();
  }
});

test("the page does not use innerHTML or eval", () => {
  const source = readFileSync(new URL("../../src/utubot/web/ui/js/pages/studio.js", import.meta.url), "utf8");
  assert.ok(!source.includes("innerHTML") && !source.includes("eval("));
});
