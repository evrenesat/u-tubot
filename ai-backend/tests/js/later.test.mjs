// Frontend tests for the Later page: the two groups of GET /v1/shelf and the state and progress of
// a tile. A video whose work is finished is not on this page, so no tile carries a result.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { render } from "../../src/utubot/web/ui/js/pages/later.js";

function* walk(n) {
  yield n;
  for (const c of n.children) yield* walk(c);
}
const find = (root, pred) => [...walk(root)].filter(pred);
const settle = async () => {
  for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0));
};

function install(groups) {
  globalThis.fetch = async (url) => {
    assert.equal(url, "/v1/shelf?limit=50");
    return { ok: true, status: 200, json: async () => ({ groups }) };
  };
}

const at = Date.now() / 1000 - 30;

test("the two groups list each video with its state and progress", async () => {
  install([
    {
      state: "waiting",
      videos: [
        { video_id: "waiting0001", title: "Waiting video", thumbnail: null, duration_s: 120, state: "waiting", progress: 0, updated_at: at },
      ],
    },
    {
      state: "processing",
      videos: [
        { video_id: "running0001", title: "Running video", thumbnail: "https://i.ytimg.com/vi/running0001/hqdefault.jpg", duration_s: 60, state: "processing", progress: 0.4, updated_at: at },
      ],
    },
  ]);
  const view = document.createElement("div");
  const stop = await render(view);
  await settle();

  const text = view.textContent;
  for (const word of ["Waiting", "Processing", "Waiting video", "Running video", "40%"]) {
    assert.ok(text.includes(word), word);
  }
  assert.ok(!text.includes("Ready"), text);
  const pills = find(view, (n) => n.className.split(/\s+/).includes("pill")).map((n) => n.textContent);
  assert.deepEqual(pills, ["waiting", "processing"]);
  const links = find(view, (n) => n.tagName === "A").map((n) => n.attributes.href);
  assert.ok(links.includes("https://www.youtube.com/watch?v=waiting0001"));
  const imgs = find(view, (n) => n.tagName === "IMG").map((n) => n.attributes.src);
  assert.ok(imgs.includes("https://i.ytimg.com/vi/waiting0001/mqdefault.jpg"));
  assert.ok(imgs.includes("https://i.ytimg.com/vi/running0001/hqdefault.jpg"));
  const progress = find(view, (n) => n.tagName === "PROGRESS");
  assert.equal(progress.length, 1);
  assert.equal(progress[0].value, 0.4);
  stop();
});

test("empty groups say so and a video without a YouTube id has no link or picture", async () => {
  install([
    { state: "waiting", videos: [{ video_id: "film-id-1", title: "Film", thumbnail: "https://example.test/poster.jpg", duration_s: 3600, state: "waiting", progress: 0, updated_at: at }] },
    { state: "processing", videos: [] },
  ]);
  const view = document.createElement("div");
  const stop = await render(view);
  await settle();

  const text = view.textContent;
  assert.ok(text.includes("Film") && text.includes("Nothing is running."));
  assert.equal(find(view, (n) => n.tagName === "A").length, 0);
  assert.equal(find(view, (n) => n.tagName === "IMG").length, 0);
  stop();
});

test("a ready group a server still sends is not drawn", async () => {
  install([
    { state: "waiting", videos: [] },
    { state: "processing", videos: [] },
    { state: "ready", videos: [{ video_id: "ready0001", title: "Finished", thumbnail: null, duration_s: null, state: "ready", progress: 0, updated_at: at }] },
  ]);
  const view = document.createElement("div");
  const stop = await render(view);
  await settle();

  const text = view.textContent;
  assert.ok(!text.includes("Film") && !text.includes("Ready"));
  assert.equal(find(view, (n) => n.tagName === "A").length, 0);
  stop();
});
