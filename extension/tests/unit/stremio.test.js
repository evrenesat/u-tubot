import assert from "node:assert/strict";
import { test } from "node:test";

import { createStremioWatcher, stremioEpisodeFromUrl } from "../../src/content/site.js";

function fakeVideo(duration) {
  const listeners = new Map();
  return {
    duration,
    currentTime: 0,
    addEventListener(type, listener) {
      if (!listeners.has(type)) {
        listeners.set(type, []);
      }
      listeners.get(type).push(listener);
    },
    emit(type) {
      for (const listener of listeners.get(type) ?? []) {
        listener();
      }
    },
  };
}

test("a Stremio page address names its episode from the route or hash", () => {
  assert.deepEqual(stremioEpisodeFromUrl({ href: "https://web.stremio.com/#/player/tt1234567/tt1234567:2:13" }), {
    titleId: "tt1234567",
    season: 2,
    episode: 13,
    videoId: "tt1234567:2:13",
  });
  assert.equal(stremioEpisodeFromUrl("https://web.stremio.com/#/board"), null);
  assert.equal(stremioEpisodeFromUrl("https://web.stremio.com/#/player/tt1234567/tt1234567"), null);
});

test("Stremio playback at the watched share sends one stremio.report and the ended event does not send again", async () => {
  const messages = [];
  const video = fakeVideo(100);
  const document = { querySelectorAll: () => [video] };
  const watcher = createStremioWatcher({
    document,
    location: { href: "https://web.stremio.com/#/player/tt1234567/tt1234567:1:1" },
    send: (message) => {
      messages.push(message);
      return Promise.resolve({ ok: true });
    },
    now: () => 1800000000000,
  });

  watcher.start();
  video.currentTime = 95;
  video.emit("timeupdate");
  video.currentTime = 100;
  video.emit("ended");
  await Promise.resolve();

  assert.equal(messages.length, 1);
  assert.equal(messages[0].type, "stremio.report");
  assert.deepEqual(messages[0].payload, {
    title_id: "tt1234567",
    video_id: "tt1234567:1:1",
    season: 1,
    episode: 1,
    duration_ms: 100000,
    position_ms: 95000,
    finished: true,
    updated_ms: 1800000000000,
  });
});

test("Stremio playback below the watched share and a page without an episode send nothing", async () => {
  const messages = [];
  const video = fakeVideo(100);
  const watcher = createStremioWatcher({
    document: { querySelectorAll: () => [video] },
    location: { href: "https://web.stremio.com/#/player/tt1234567/tt1234567:1:1" },
    send: (message) => {
      messages.push(message);
      return Promise.resolve({ ok: true });
    },
  });
  watcher.start();
  video.currentTime = 80;
  video.emit("timeupdate");

  const otherVideo = fakeVideo(100);
  const noEpisode = createStremioWatcher({
    document: { querySelectorAll: () => [otherVideo] },
    location: { href: "https://web.stremio.com/#/board" },
    send: (message) => {
      messages.push(message);
      return Promise.resolve({ ok: true });
    },
  });
  noEpisode.start();
  otherVideo.currentTime = 100;
  otherVideo.emit("ended");
  await Promise.resolve();

  assert.equal(messages.length, 0);
});
