import assert from "node:assert/strict";
import { test } from "node:test";

import {
  buildDiagnostics,
  diagnosticsLines,
  isMainVideoCandidate,
  siteKindFor,
  videoIdFromUrl,
} from "../../src/content/site.js";

test("the site kind follows the hostname and the test fixture marker", () => {
  assert.equal(siteKindFor({ hostname: "www.youtube.com" }), "www");
  assert.equal(siteKindFor({ hostname: "m.youtube.com" }), "m");
  assert.equal(siteKindFor({ hostname: "www.youtube.com", testSite: "m" }), "m");
  assert.equal(siteKindFor({ hostname: "m.youtube.com", testSite: "www" }), "www");
});

test("watch, shorts and live URLs give their eleven-character video id", () => {
  assert.equal(videoIdFromUrl("https://www.youtube.com/watch?v=abcdefghijk"), "abcdefghijk");
  assert.equal(videoIdFromUrl("/watch?v=abcdefghijk&t=10"), "abcdefghijk");
  assert.equal(videoIdFromUrl("https://www.youtube.com/shorts/abcdefghijk"), "abcdefghijk");
  assert.equal(videoIdFromUrl("https://www.youtube.com/live/abcdefghijk"), "abcdefghijk");
  assert.equal(videoIdFromUrl("https://www.youtube.com/watch?v=short"), null);
  assert.equal(videoIdFromUrl("https://www.youtube.com/watch?v=abc$efghijk"), null);
  assert.equal(videoIdFromUrl("https://www.youtube.com/channel/abcdefghijk"), null);
  assert.equal(videoIdFromUrl("not a url"), null);
});

test("only a visible video with a finite positive duration is the main video", () => {
  assert.equal(isMainVideoCandidate({ visible: true, duration: 240 }), true);
  assert.equal(isMainVideoCandidate({ visible: false, duration: 240 }), false);
  assert.equal(isMainVideoCandidate({ visible: true, duration: 0 }), false);
  assert.equal(isMainVideoCandidate({ visible: true, duration: Number.NaN }), false);
  assert.equal(isMainVideoCandidate({ visible: true, duration: Number.POSITIVE_INFINITY }), false);
});

test("the diagnostics lines report the page shape and never a title or address", () => {
  const report = buildDiagnostics({
    site: "www",
    videoId: "abcdefghijk",
    mainVideo: true,
    durationSec: 240,
    ad: false,
    navigationSignal: "yt-navigate-finish",
    panel: true,
  });
  assert.deepEqual(diagnosticsLines(report), [
    "Site: www",
    "Video: abcdefghijk",
    "Main video: found (240 s)",
    "Ad marker: not seen",
    "Navigation signal: yt-navigate-finish",
    "Panel anchor: found",
  ]);
  assert.deepEqual(diagnosticsLines(null), ["No diagnostics yet"]);
});
