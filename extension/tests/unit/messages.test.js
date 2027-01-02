import assert from "node:assert/strict";
import { test } from "node:test";

import { checkMessage, CONTENT, PAGE_ONLY, STREMIO_ORIGINS } from "../../src/shared/messages.js";

const BASE = "moz-extension://test/";
const PAGE = { url: `${BASE}pages/popup.html` };
const YOUTUBE = { url: "https://www.youtube.com/watch?v=abcdefghijk", tab: { id: 1 } };

test("the two sets keep the page messages apart from the content ones", () => {
  for (const type of ["setup.fetch", "setup.apply", "pair", "backend.set", "backend.clear", "connection.read", "token.set", "health", "me", "prompts.list",
    "prompts.import", "prompts.refresh", "prompts.default", "settings.read", "settings.write", "processed", "open.set", "diagnostics.read", "films.search"]) {
    assert.equal(PAGE_ONLY.has(type), true, type);
  }
  for (const type of ["assess", "summary", "summary.cached", "insight", "transcribe", "transcript", "prompts.list", "captions.status",
    "captions.prepare", "captions.file", "captions.client", "cuts.list", "cuts.request", "cuts.follow", "settings.read", "prompt.kept.read", "prompt.kept.write", "options.open", "open.take", "diagnostics.report", "stremio.report"]) {
    assert.equal(CONTENT.has(type), true, type);
  }
});

test("a YouTube page may read the cached summary and ask for the options page", () => {
  assert.equal(checkMessage({ type: "summary.cached", payload: { video_id: "abcdefghijk", prompt: "panel" } }, YOUTUBE, BASE, false).page, false);
  assert.equal(checkMessage({ type: "options.open", payload: {} }, YOUTUBE, BASE, false).page, false);
});

test("a page may call both sets and a YouTube page only the content set", () => {
  assert.deepEqual(checkMessage({ type: "health", payload: {} }, PAGE, BASE, false), { page: true, payload: {} });
  assert.deepEqual(checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, YOUTUBE, BASE, false), {
    page: false,
    payload: { video_id: "abcdefghijk" },
  });
  assert.deepEqual(checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, PAGE, BASE, false), {
    page: true,
    payload: { video_id: "abcdefghijk" },
  });
  assert.throws(() => checkMessage({ type: "health", payload: {} }, YOUTUBE, BASE, false), /extension page only/);
});

test("a content script may call the names both sets share", () => {
  for (const type of ["settings.read", "prompts.list"]) {
    assert.deepEqual(checkMessage({ type, payload: {} }, YOUTUBE, BASE, false), { page: false, payload: {} });
  }
});

test("the popup's tab channel is no router message and stays out of both sets", () => {
  for (const type of ["page.video", "page.refresh", "page.captions"]) {
    assert.equal(PAGE_ONLY.has(type), false, type);
    assert.equal(CONTENT.has(type), false, type);
    assert.throws(() => checkMessage({ type, payload: {} }, PAGE, BASE, false), /Unknown message/);
  }
});

test("the test variant accepts the fixture page and nothing else", () => {
  const fixture = { url: "http://127.0.0.1:8123/watch", tab: { id: 1 } };
  assert.equal(checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, fixture, BASE, true).page, false);
  assert.throws(() => checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, fixture, BASE, false), /not allowed/);
  assert.throws(() => checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, { url: "http://127.0.0.2:8790/" }, BASE, true), /not allowed/);
  assert.throws(() => checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, { url: "http://127.0.0.10:8123/watch" }, BASE, true), /not allowed/);
  assert.throws(() => checkMessage({ type: "summary", payload: { video_id: "abcdefghijk" } }, { url: "http://127.0.0.1.evil:8123/watch" }, BASE, true), /not allowed/);
});

test("a caption upload from a content script needs a tracks array", () => {
  assert.deepEqual(checkMessage({ type: "captions.client", payload: { video_id: "abcdefghijk", tracks: [] } }, YOUTUBE, BASE, false), {
    page: false,
    payload: { video_id: "abcdefghijk", tracks: [] },
  });
  assert.throws(() => checkMessage({ type: "captions.client", payload: { video_id: "abcdefghijk" } }, YOUTUBE, BASE, false), /Bad message/);
});


test("a Stremio page may report an episode and its episode id is not a YouTube video id", () => {
  const stremio = { url: "https://web.stremio.com/#/player/tt1234567/tt1234567:1:1", tab: { id: 1 } };
  assert.equal(STREMIO_ORIGINS.some((origin) => stremio.url.startsWith(origin)), true);
  assert.deepEqual(
    checkMessage({ type: "stremio.report", payload: { video_id: "tt1234567:1:1", title_id: "tt1234567", season: 1, episode: 1 } }, stremio, BASE, false),
    { page: false, payload: { video_id: "tt1234567:1:1", title_id: "tt1234567", season: 1, episode: 1 } },
  );
  assert.throws(() => checkMessage({ type: "stremio.report", payload: {} }, { url: "https://evil.example/" }, BASE, false), /not allowed/);
});
