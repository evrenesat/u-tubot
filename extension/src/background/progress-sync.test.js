import assert from "node:assert/strict";
import { test } from "node:test";
import { deflateSync } from "node:zlib";

import { DEFAULT_DEVICE, progressItemForEpisode, createProgressSync } from "./progress-sync.js";
import { createStremioHook, finishedEpisodeOf, parseStremioEpisode } from "./stremio-hook.js";
import { createRouter } from "./router.js";

const BASE = "http://127.0.0.2:8790";
const TOKEN = "secret-token";
const TITLE = "tt1234567";
const DURATION_MS = 2_700_000;
const NOW = 1_800_000_000_000;

function memory() {
  const local = {};
  return {
    local: {
      async get(keys) {
        const result = {};
        for (const key of Array.isArray(keys) ? keys : [keys]) {
          if (key in local) {
            result[key] = structuredClone(local[key]);
          }
        }
        return result;
      },
      async set(values) {
        for (const [key, value] of Object.entries(values)) {
          local[key] = structuredClone(value);
        }
      },
    },
  };
}

function prepared() {
  const storage = memory();
  storage.local.set({
    "utubot.backend": BASE,
    "utubot.token": TOKEN,
    "utubot.user": "owner",
  });
  return storage;
}

/**
 * A stand-in server for the existing progress and Continue routes: PUT stores the newest item per id and GET
 * /v1/films/continue derives a "Next:" card from a finished episode. No real service is contacted.
 */
function mockServer({ failWrites = 0 } = {}) {
  const calls = [];
  const rows = new Map();
  let seq = 0;
  let writes = 0;

  const fetchImpl = async (url, options) => {
    calls.push({ url: new URL(url), options });
    const path = new URL(url).pathname;

    if (path === "/v1/films/progress" && options.method === "PUT") {
      writes += 1;
      if (writes <= failWrites) {
        return { ok: false, status: 500, text: async () => JSON.stringify({ error: "server down" }) };
      }

      const body = JSON.parse(options.body);
      let stored = 0;

      for (const item of body.items ?? []) {
        if (item.duration_ms <= 0 || item.position_ms < 0 || item.position_ms > item.duration_ms * 1.1) {
          return { ok: false, status: 400, text: async () => JSON.stringify({ error: `bad item ${item.id}` }) };
        }

        seq += 1;
        rows.set(item.id, { ...item, seq });
        stored += 1;
      }

      return { ok: true, status: 200, text: async () => JSON.stringify({ ok: true, stored, ignored: 0, seq }) };
    }

    if (path === "/v1/films/continue" && options.method === "GET") {
      const items = [];
      const byTitle = new Map();

      for (const row of rows.values()) {
        const known = byTitle.get(row.title_id);
        if (!known || row.updated_ms > known.updated_ms) {
          byTitle.set(row.title_id, row);
        }
      }

      for (const row of byTitle.values()) {
        if (row.position_ms >= row.duration_ms * 0.9) {
          items.push({
            title_id: row.title_id,
            type: "series",
            name: row.name,
            kind: "next",
            season: row.season,
            episode: row.episode + 1,
            subtitle: `Next: S${String(row.season).padStart(2, "0")}E${String(row.episode + 1).padStart(2, "0")}`,
          });
        } else {
          items.push({
            title_id: row.title_id,
            type: "series",
            name: row.name,
            kind: "resume",
            season: row.season,
            episode: row.episode,
          });
        }
      }

      return { ok: true, status: 200, text: async () => JSON.stringify({ seq, items, hidden: [], more: false }) };
    }

    return { ok: false, status: 404, text: async () => JSON.stringify({ error: "not found" }) };
  };

  return { calls, fetchImpl, rows };
}

test("a finished Stremio episode writes title_id, season, episode, position_ms and duration_ms", async () => {
  const server = mockServer();
  const hook = createStremioHook({ storage: prepared(), fetchImpl: server.fetchImpl, now: () => NOW });
  const result = await hook.report({
    title_id: TITLE,
    name: "Harbour Lights",
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  });

  assert.equal(result.ok, true);
  assert.equal(server.calls.length, 1);
  const call = server.calls[0];
  assert.equal(call.url.pathname, "/v1/films/progress");
  assert.equal(call.options.method, "PUT");
  assert.equal(call.options.credentials, "omit");
  assert.equal(call.options.cache, "no-store");
  assert.equal(call.options.headers.Authorization, `Bearer ${TOKEN}`);
  const body = JSON.parse(call.options.body);
  assert.equal(body.sent_ms, NOW);
  assert.equal(body.items.length, 1);
  assert.deepEqual(
    {
      id: body.items[0].id,
      title_id: body.items[0].title_id,
      type: body.items[0].type,
      season: body.items[0].season,
      episode: body.items[0].episode,
      position_ms: body.items[0].position_ms,
      duration_ms: body.items[0].duration_ms,
      updated_ms: body.items[0].updated_ms,
      device: body.items[0].device,
    },
    {
      id: `${TITLE}:1:1`,
      title_id: TITLE,
      type: "series",
      season: 1,
      episode: 1,
      position_ms: DURATION_MS,
      duration_ms: DURATION_MS,
      updated_ms: NOW,
      device: DEFAULT_DEVICE,
    },
  );
});

test("the server's Continue list reflects the Stremio completion on the next fetch by any TV", async () => {
  const server = mockServer();
  const hook = createStremioHook({ storage: prepared(), fetchImpl: server.fetchImpl, now: () => NOW });
  const result = await hook.report({
    title_id: TITLE,
    name: "Harbour Lights",
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  });
  assert.equal(result.ok, true);

  const response = await server.fetchImpl(`${BASE}/v1/films/continue`, { method: "GET" });
  const continueList = JSON.parse(await response.text());
  assert.equal(continueList.items.length, 1);
  assert.equal(continueList.items[0].title_id, TITLE);
  assert.equal(continueList.items[0].kind, "next");
  assert.equal(continueList.items[0].season, 1);
  assert.equal(continueList.items[0].episode, 2);
  assert.equal(continueList.items[0].subtitle, "Next: S01E02");
  assert.equal(continueList.items[0].name, "Harbour Lights");
});

test("a Stremio library item at the end of an episode is recognized as finished", async () => {
  const item = {
    _id: TITLE,
    type: "series",
    name: "Harbour Lights",
    poster: "https://example.com/poster.jpg",
    state: {
      video_id: `${TITLE}:1:1`,
      duration: DURATION_MS,
      timeOffset: Math.round(DURATION_MS * 0.95),
      lastWatched: "2026-12-31T20:00:00.000Z",
    },
  };

  const completion = await finishedEpisodeOf(item);
  assert.equal(completion.titleId, TITLE);
  assert.equal(completion.season, 1);
  assert.equal(completion.episode, 1);
  assert.equal(completion.positionMs, Math.round(DURATION_MS * 0.95));
  assert.equal(completion.durationMs, DURATION_MS);
  assert.equal(completion.finished, true);

  const server = mockServer();
  const hook = createStremioHook({ storage: prepared(), fetchImpl: server.fetchImpl });
  const result = await hook.report(item);
  assert.equal(result.ok, true);
  assert.equal(server.rows.get(`${TITLE}:1:1`).position_ms, Math.round(DURATION_MS * 0.95));
});

test("a report that is not a finished episode sends nothing", async () => {
  const server = mockServer();
  const hook = createStremioHook({ storage: prepared(), fetchImpl: server.fetchImpl });
  const result = await hook.report({
    title_id: TITLE,
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: 100_000,
    finished: false,
  });

  assert.equal(result.skipped, true);
  assert.equal(server.calls.length, 0);
});

test("a failed write is retried once and succeeds on the second attempt", async () => {
  const logs = [];
  const server = mockServer({ failWrites: 1 });
  const hook = createStremioHook({
    storage: prepared(),
    fetchImpl: server.fetchImpl,
    log: (line) => logs.push(line),
    now: () => NOW,
  });
  const result = await hook.report({
    title_id: TITLE,
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  });

  assert.equal(result.ok, true);
  assert.equal(result.attempts, 2);
  assert.equal(server.calls.length, 2);
  assert.equal(logs.length, 0);
  assert.equal(server.rows.has(`${TITLE}:1:1`), true);
});

test("a write that fails twice is logged and never crashes the extension", async () => {
  const logs = [];
  const failing = {
    calls: 0,
    fetchImpl: async () => {
      failing.calls += 1;
      throw new TypeError("network unreachable");
    },
  };
  const hook = createStremioHook({
    storage: prepared(),
    fetchImpl: failing.fetchImpl,
    log: (line) => logs.push(line),
    now: () => NOW,
  });
  const result = await hook.report({
    title_id: TITLE,
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  });

  assert.equal(result.ok, false);
  assert.equal(result.attempts, 2);
  assert.equal(failing.calls, 2);
  assert.equal(logs.length, 1);
  assert.match(logs[0], /stremio progress write failed after retry: network unreachable/);
});

test("an unpaired extension logs once and sends nothing", async () => {
  const logs = [];
  let calls = 0;
  const sync = createProgressSync({
    storage: memory(),
    fetchImpl: async () => {
      calls += 1;
      return { ok: true, status: 200, text: async () => "{}" };
    },
    log: (line) => logs.push(line),
  });
  const result = await sync.send(progressItemForEpisode({
    title_id: TITLE,
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  }));

  assert.equal(result.ok, false);
  assert.equal(calls, 0);
  assert.equal(logs.length, 1);
  assert.match(logs[0], /not paired/);
});

test("Stremio episode ids parse only IMDb episode ids", () => {
  assert.deepEqual(parseStremioEpisode(`${TITLE}:2:13`), { titleId: TITLE, season: 2, episode: 13 });
  assert.equal(parseStremioEpisode("tt1234567"), null);
  assert.equal(parseStremioEpisode("kitsu:123:1:1"), null);
});

function watchedField(titleId, season, episode, anchorLength, bits) {
  const encoded = deflateSync(Buffer.from([bits])).toString("base64");

  return `${titleId}:${season}:${episode}:${anchorLength}:${encoded}`;
}

test("a Stremio library item marked watched by its bit with offset 0 writes the episode", async () => {
  const item = {
    _id: TITLE,
    type: "series",
    name: "Harbour Lights",
    poster: "https://example.com/poster.jpg",
    state: {
      video_id: `${TITLE}:1:1`,
      duration: DURATION_MS,
      timeOffset: 0,
      lastWatched: "2026-12-31T20:00:00.000Z",
      watched: watchedField(TITLE, 1, 1, 1, 1),
    },
  };

  const completion = await finishedEpisodeOf(item);
  assert.equal(completion.titleId, TITLE);
  assert.equal(completion.season, 1);
  assert.equal(completion.episode, 1);
  assert.equal(completion.positionMs, DURATION_MS);
  assert.equal(completion.finished, true);

  const server = mockServer();
  const hook = createStremioHook({ storage: prepared(), fetchImpl: server.fetchImpl, now: () => NOW });
  const result = await hook.report(item);
  assert.equal(result.ok, true);
  const row = server.rows.get(`${TITLE}:1:1`);
  assert.equal(row.position_ms, DURATION_MS);
  assert.equal(row.duration_ms, DURATION_MS);
});

test("a Stremio library item with an unset watched bit and offset 0 sends nothing", async () => {
  const item = {
    _id: TITLE,
    type: "series",
    name: "Harbour Lights",
    state: {
      video_id: `${TITLE}:1:1`,
      duration: DURATION_MS,
      timeOffset: 0,
      watched: watchedField(TITLE, 1, 1, 1, 0),
    },
  };

  assert.equal(await finishedEpisodeOf(item), null);
});

test("a season 0 special episode is accepted", async () => {
  const server = mockServer();
  const hook = createStremioHook({ storage: prepared(), fetchImpl: server.fetchImpl, now: () => NOW });
  const result = await hook.report({
    title_id: TITLE,
    season: 0,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  });

  assert.equal(result.ok, true);
  assert.equal(server.rows.has(`${TITLE}:0:1`), true);
});

test("the hook's device option is used when the report names no device", async () => {
  const server = mockServer();
  const hook = createStremioHook({
    storage: prepared(),
    fetchImpl: server.fetchImpl,
    now: () => NOW,
    device: "Stremio Web",
  });
  const result = await hook.report({
    title_id: TITLE,
    season: 1,
    episode: 1,
    duration_ms: DURATION_MS,
    position_ms: DURATION_MS,
    finished: true,
  });

  assert.equal(result.ok, true);
  assert.equal(server.rows.get(`${TITLE}:1:1`).device, "Stremio Web");
});

test("the background router handles a stremio.report message from Stremio and writes progress", async () => {
  const server = mockServer();
  const router = createRouter({
    storage: prepared(),
    fetchImpl: server.fetchImpl,
    extensionBase: "moz-extension://test/",
  });
  const result = await router.handleMessage({
    type: "stremio.report",
    payload: {
      title_id: TITLE,
      name: "Harbour Lights",
      season: 1,
      episode: 1,
      duration_ms: DURATION_MS,
      position_ms: DURATION_MS,
      finished: true,
    },
  }, { url: "https://web.stremio.com/#/player/tt1234567/tt1234567:1:1", tab: { id: 1 } });

  assert.equal(result.ok, true);
  assert.equal(server.rows.get(`${TITLE}:1:1`).position_ms, DURATION_MS);
});
