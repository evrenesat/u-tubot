import assert from "node:assert/strict";
import { test } from "node:test";
import { pathToFileURL } from "node:url";

import { createRouter } from "../../src/background/router.js";
import { VERSION_HEADER } from "../../src/background/client.js";
import { revive } from "../../src/shared/models.js";

const BASE = "http://127.0.0.2:8790";
const PAGE = { url: "moz-extension://test/pages/options.html" };
const CONTENT = { url: "https://www.youtube.com/watch?v=abcdefghijk", tab: { id: 1 } };
const VIDEO = "abcdefghijk";

function serialized(value) {
  return value === undefined ? undefined : structuredClone(value);
}

function memory() {
  const areas = { local: {}, session: {} };
  return {
    areas,
    local: {
      async get(keys) {
        if (keys === null) {
          return serialized(areas.local);
        }
        const result = {};
        for (const key of keys) {
          if (key in areas.local) {
            result[key] = serialized(areas.local[key]);
          }
        }
        return result;
      },
      async set(values) {
        for (const [key, value] of Object.entries(values)) {
          areas.local[key] = serialized(value);
        }
      },
      async remove(keys) {
        for (const key of Array.isArray(keys) ? keys : [keys]) {
          delete areas.local[key];
        }
      },
    },
    session: {
      async get(keys) {
        if (keys === null) {
          return serialized(areas.session);
        }
        const result = {};
        for (const key of keys) {
          if (key in areas.session) {
            result[key] = serialized(areas.session[key]);
          }
        }
        return result;
      },
      async set(values) {
        for (const [key, value] of Object.entries(values)) {
          areas.session[key] = serialized(value);
        }
      },
      async remove(keys) {
        for (const key of Array.isArray(keys) ? keys : [keys]) {
          delete areas.session[key];
        }
      },
    },
  };
}

function fakeFetch(answer = {}, settingsVersion = 1) {
  const calls = [];
  const fake = { calls, settingsVersion };
  fake.fetchImpl = async (url, options) => {
    calls.push({ url: new URL(url), options });
    const isMe = new URL(url).pathname.endsWith("/v1/me");
    const body = isMe ? { user: "emu", features: {}, settings_version: fake.settingsVersion } : answer;
    const payload = typeof body === "string" ? body : JSON.stringify(body);
    return {
      ok: true,
      status: 200,
      text: async () => payload,
      arrayBuffer: async () => new TextEncoder().encode(payload),
    };
  };
  return fake;
}

function statusFetch(status, headers = {}) {
  const calls = [];
  return {
    calls,
    fetchImpl: async (url) => {
      calls.push({ url: new URL(url) });
      return {
        ok: false,
        status,
        headers: { get: (name) => headers[String(name).toLowerCase()] ?? null },
        text: async () => JSON.stringify({ error: "no" }),
        arrayBuffer: async () => new TextEncoder().encode("{}"),
      };
    },
  };
}

function rejectingFetch(error) {
  const calls = [];
  return {
    calls,
    fetchImpl: async (url) => {
      calls.push({ url: new URL(url) });
      throw error;
    },
  };
}

function summaryCalls(fake) {
  return fake.calls.filter((call) => call.url.pathname.endsWith("/summary")).length;
}

function prepared(storage) {
  storage.areas.local["utubot.backend"] = BASE;
  storage.areas.local["utubot.token"] = "secret-token";
  storage.areas.local["utubot.user"] = "emu";
}

test("a page-only message from a content script is rejected", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(
    () => router.handleMessage({ type: "setup.apply", payload: { setup: { backendUrl: BASE } } }, CONTENT),
    /extension page only/,
  );
});

test("a foreign sender and an unknown message are rejected", async () => {
  const storage = memory();
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "health", payload: {} }, { url: "https://evil.example/" }), /not allowed/);
  await assert.rejects(() => router.handleMessage({ type: "no.such", payload: {} }, PAGE), /Unknown message/);
});

test("a bad video id is rejected", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "summary", payload: { video_id: "short" } }, CONTENT), /Bad video id/);
});

test("a content script may read settings and list prompts", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ default: "builtin/tldr", sets: [] });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const settings = await router.handleMessage({ type: "settings.read", payload: {} }, CONTENT);
  assert.equal(settings.wait_ms, 1200);
  const prompts = await router.handleMessage({ type: "prompts.list", payload: {} }, CONTENT);
  assert.equal(prompts.defaultKey, "builtin/tldr");
  assert.equal(fake.calls[0].url.pathname, "/v1/prompts");
});

test("the router tells the backend which version this build is", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ default: "builtin/tldr", sets: [] });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", extensionVersion: "0.0.11" });
  await router.handleMessage({ type: "prompts.list", payload: {} }, PAGE);
  assert.equal(fake.calls[0].options.headers[VERSION_HEADER], "0.0.11");
});

test("a second summary request for the same video and prompt makes no backend call", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const message = { type: "summary", payload: { video_id: VIDEO, prompt: "panel" } };

  const first = await router.handleMessage(message, CONTENT);
  const second = await router.handleMessage(message, CONTENT);

  assert.deepEqual(second, first);
  assert.equal(summaryCalls(fake), 1);
});

test("a Retry asks the backend again and drops the summaries of its video only", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "builtin/tldr" } }, CONTENT);
  await router.handleMessage({ type: "summary", payload: { video_id: "bbbbbbbbbbb", prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 3);

  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel", retry: true } }, CONTENT);
  assert.equal(summaryCalls(fake), 4);

  await router.handleMessage({ type: "summary", payload: { video_id: "bbbbbbbbbbb", prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 4);
});

test("a settings version change on the server asks the summaries again", async (t) => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" }, 3);
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const start = Date.now();
  t.mock.method(Date, "now", () => start);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 1);

  fake.settingsVersion = 4;
  t.mock.method(Date, "now", () => start + 61000);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "builtin/tldr" } }, CONTENT);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  assert.equal(summaryCalls(fake), 3);
});

test("a re-focus of a cached summary after the settings window makes no summary request", async (t) => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" }, 3);
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const start = Date.now();
  t.mock.method(Date, "now", () => start);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 1);

  t.mock.method(Date, "now", () => start + 61000);
  const answer = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  // The cached answer is drawn at once. Past the throttle the settings version is re-read (a /v1/me, not a summary), but the
  // version did not move, so the cache is kept and no summary request is made.
  assert.equal(answer.status, "ready");
  assert.equal(summaryCalls(fake), 1);
});

test("a re-focus after a settings version move asks the summary again", async (t) => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" }, 3);
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const start = Date.now();
  t.mock.method(Date, "now", () => start);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 1);

  fake.settingsVersion = 4;
  t.mock.method(Date, "now", () => start + 61000);
  const answer = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  // A version move clears the cache on the re-focus, so the cached (old-language) answer is not served: the backend is asked again.
  assert.equal(answer.status, "ready");
  assert.equal(summaryCalls(fake), 2);
});

test("a failed settings read keeps the cached summary", async (t) => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" }, 3);
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const start = Date.now();
  t.mock.method(Date, "now", () => start);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  t.mock.method(Date, "now", () => start + 61000);
  const failing = fakeFetch("down");
  failing.fetchImpl = async (url) => {
    if (new URL(url).pathname.endsWith("/v1/me")) {
      throw new TypeError("network down");
    }
    return fake.fetchImpl(url);
  };
  const failingRouter = createRouter({ storage, fetchImpl: failing.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const answer = await failingRouter.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  assert.equal(answer.status, "ready");
  assert.equal(summaryCalls(fake), 1);
});

test("a settings version change is seen on the next miss after the settings window", async (t) => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" }, 3);
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const start = Date.now();
  t.mock.method(Date, "now", () => start);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 1);

  fake.settingsVersion = 4;
  t.mock.method(Date, "now", () => start + 61000);
  await router.handleMessage({ type: "summary", payload: { video_id: "bbbbbbbbbbb", prompt: "panel" } }, CONTENT);
  const answer = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  assert.equal(answer.status, "ready");
  assert.equal(summaryCalls(fake), 3);
});

test("a settings version that did not move keeps the summaries", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" }, 3);
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  await router.handleMessage({ type: "summary", payload: { video_id: "bbbbbbbbbbb", prompt: "panel" } }, CONTENT);

  assert.equal(summaryCalls(fake), 2);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(summaryCalls(fake), 2);
});

test("a ready summary that is a transcript state is not cached", async (t) => {
  const storage = memory();
  prepared(storage);
  let phase = 0;
  const fake = { calls: [], settingsVersion: 1 };
  fake.fetchImpl = async (url) => {
    fake.calls.push(url);
    const isSummary = new URL(url).pathname.endsWith("/summary");
    const body = isSummary
      ? (phase++ === 0 ? { status: "ready", text: "T", transcript_status: "delayed" } : { status: "ready", text: "T" })
      : { user: "emu", features: {}, settings_version: 1 };
    const payload = JSON.stringify(body);
    return { ok: true, status: 200, text: async () => payload, arrayBuffer: async () => new TextEncoder().encode(payload) };
  };
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });

  const first = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  const second = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  // The first answer is ready but a transcript state, so it is not kept (the TV's SummaryCache rejects it too): the re-focus
  // is a miss and the backend is asked again.
  assert.equal(first.status, "ready");
  assert.equal(second.status, "ready");
  assert.equal(fake.calls.filter((call) => new URL(call).pathname.endsWith("/summary")).length, 2);
});

test("a prompt default change clears the summaries", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  await router.handleMessage({ type: "prompts.default", payload: { key: "builtin/tldr" } }, PAGE);
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);

  assert.equal(fake.calls.filter((call) => call.url.pathname.endsWith("/summary")).length, 2);
});

test("the test variant accepts the loopback content page", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: fakeFetch({ status: "ready" }).fetchImpl, extensionBase: "moz-extension://test/", isTest: true });
  const answer = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, { url: "http://127.0.0.1:8123/watch", tab: { id: 1 } });
  assert.equal(answer.status, "ready");
});

test("the router answers from storage after the module is loaded afresh", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" });
  const extensionBase = "moz-extension://test/";
  const first = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase, isTest: false });
  const firstAnswer = await first.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  const freshUrl = pathToFileURL(new URL("../../src/background/router.js?fresh=2", import.meta.url).pathname).href;
  const fresh = await import(freshUrl);
  const second = fresh.createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase, isTest: false });
  const secondAnswer = await second.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.deepEqual(secondAnswer, firstAnswer);
  assert.equal(summaryCalls(fake), 1);
  assert.equal(typeof firstAnswer.isReady, "undefined");
  assert.equal(revive("summary", structuredClone(secondAnswer)).isReady(), true);
});

test("setup.fetch parses the setup from the given address without a token", async () => {
  const storage = memory();
  const fake = fakeFetch({ utubot_setup: 1, backend_url: BASE, defaults: { assess: true } });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const setup = await router.handleMessage({ type: "setup.fetch", payload: { url: `${BASE}/setup.json` } }, PAGE);
  assert.equal(setup.backendUrl, BASE);
  assert.equal(fake.calls[0].options.credentials, "omit");
  assert.equal(fake.calls[0].options.headers?.Authorization ?? undefined, undefined);
});

test("settings.read returns the TV's defaults and settings.write keeps the switches", async () => {
  const storage = memory();
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const defaults = await router.handleMessage({ type: "settings.read", payload: {} }, PAGE);
  assert.equal(defaults.assess, true);
  assert.equal(defaults.mark_only, false);
  assert.equal(defaults.summary_panel, false);
  assert.equal(defaults.auto_captions, true);
  assert.equal(defaults.auto_cuts, false);
  assert.equal(defaults.cuts_model, null);
  assert.equal(defaults.panel_delay_ms, 1800);
  const written = await router.handleMessage({ type: "settings.write", payload: { settings: { summary_panel: true, panel_delay_ms: 3000 } } }, PAGE);
  assert.equal(written.summary_panel, true);
  assert.equal(written.panel_delay_ms, 3000);
  assert.equal(written.assess, true);

  // cuts_model takes a model alias or null; a wrong type is dropped, keeping the previous value.
  const withModel = await router.handleMessage({ type: "settings.write", payload: { settings: { cuts_model: "qwen3:14b" } } }, PAGE);
  assert.equal(withModel.cuts_model, "qwen3:14b");
  const badModel = await router.handleMessage({ type: "settings.write", payload: { settings: { cuts_model: 5 } } }, PAGE);
  assert.equal(badModel.cuts_model, "qwen3:14b");
});

test("a cut request carries the viewer's cuts_model default and one x-session-id per video", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ request_id: "cut-1", state: "waiting" });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const bodyOf = (call) => call.options.body ? JSON.parse(call.options.body) : null;

  // Every request carries one x-session-id for the video; with no cuts_model set the body carries
  // no model and the server uses its [llm.cuts].model.
  await router.handleMessage({ type: "cuts.request", payload: { video_id: VIDEO, prompt: "keep the good bits" } }, CONTENT);
  assert.deepEqual(bodyOf(fake.calls[0]), { prompt: "keep the good bits" });
  const firstId = fake.calls[0].options.headers["x-session-id"];
  assert.equal(typeof firstId, "string");

  // The viewer's cuts_model names the model; the id is stable for the video across calls.
  await router.handleMessage({ type: "settings.write", payload: { settings: { cuts_model: "qwen3:14b" } } }, PAGE);
  await router.handleMessage({ type: "cuts.request", payload: { video_id: VIDEO, preset: "cut-demo" } }, CONTENT);
  assert.deepEqual(bodyOf(fake.calls[1]), { preset: "cut-demo", model: "qwen3:14b" });
  assert.equal(fake.calls[1].options.headers["x-session-id"], firstId);

  await router.handleMessage({ type: "cuts.request", payload: { video_id: VIDEO, preset: "cut-demo" } }, CONTENT);
  assert.equal(fake.calls[2].options.headers["x-session-id"], firstId);

  // An explicit model in the payload overrides the viewer's default for this request only.
  await router.handleMessage({ type: "cuts.request", payload: { video_id: VIDEO, prompt: "again", model: "llama3:8b" } }, CONTENT);
  assert.deepEqual(bodyOf(fake.calls[3]), { prompt: "again", model: "llama3:8b" });
});

test("a backend change drops the token when the origin changes and clears the session caches", async () => {
  const storage = memory();
  prepared(storage);
  storage.areas.session["utubot.cache.summaries"] = [{ key: "abcdefghijk|panel", value: { status: "ready" }, at: 1 }];
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "backend.set", payload: { url: "http://127.0.0.3:8790" } }, PAGE);
  assert.equal(storage.areas.local["utubot.backend"], "http://127.0.0.3:8790");
  assert.equal(storage.areas.local["utubot.token"], "");
  assert.equal(storage.areas.session["utubot.cache.summaries"], undefined);
});

test("connection.read answers the address and whether a token is stored, and never the token", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });

  assert.deepEqual(await router.handleMessage({ type: "connection.read", payload: {} }, PAGE), { backend: BASE, token: true });

  await router.handleMessage({ type: "token.set", payload: { token: "" } }, PAGE);
  assert.deepEqual(await router.handleMessage({ type: "connection.read", payload: {} }, PAGE), { backend: BASE, token: false });
  assert.equal(storage.areas.local["utubot.token"], "");

  await assert.rejects(() => router.handleMessage({ type: "connection.read", payload: {} }, CONTENT), /extension page only/);
});

test("backend.clear removes the address, its token and the user, and names the address it removed", async () => {
  const storage = memory();
  prepared(storage);
  storage.areas.session["utubot.cache.summaries"] = [{ key: "abcdefghijk|panel", value: { status: "ready" }, at: 1 }];
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });

  assert.deepEqual(await router.handleMessage({ type: "backend.clear", payload: {} }, PAGE), { cleared: true, backend: BASE });
  assert.equal(storage.areas.local["utubot.backend"], "");
  assert.equal(storage.areas.local["utubot.token"], "");
  assert.equal(storage.areas.local["utubot.user"], "");
  assert.equal(storage.areas.session["utubot.cache.summaries"], undefined);
  assert.deepEqual(await router.handleMessage({ type: "connection.read", payload: {} }, PAGE), { backend: "", token: false });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "not_configured");

  await assert.rejects(() => router.handleMessage({ type: "backend.clear", payload: {} }, CONTENT), /extension page only/);
});

test("open.set writes a one-shot request and open.take removes it", async () => {
  const storage = memory();
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "open.set", payload: { video_id: VIDEO, request: { kind: "captions" } } }, PAGE);
  const taken = await router.handleMessage({ type: "open.take", payload: { video_id: VIDEO } }, CONTENT);
  assert.deepEqual(taken, { kind: "captions" });
  assert.equal(await router.handleMessage({ type: "open.take", payload: { video_id: VIDEO } }, CONTENT), null);
});

test("a Retry calls the backend's retry first and asks the summary again", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  const warm = fake.calls.length;

  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel", retry: true } }, CONTENT);

  const paths = fake.calls.slice(warm).map((call) => call.url.pathname);
  assert.deepEqual(paths, [`/v1/videos/${VIDEO}/retry`, `/v1/videos/${VIDEO}/summary`]);
});

test("a Retry goes on whatever the retry call answered", async () => {
  const storage = memory();
  prepared(storage);
  const fake = { calls: [], settingsVersion: 1 };
  fake.fetchImpl = async (url) => {
    fake.calls.push(new URL(url));
    const pathname = new URL(url).pathname;

    if (pathname.endsWith("/retry")) {
      return { ok: false, status: 500, text: async () => "boom", arrayBuffer: async () => new Uint8Array() };
    }

    const body = pathname.endsWith("/me") ? { user: "emu", features: {}, settings_version: 1 } : { status: "ready", text: "T" };
    const payload = JSON.stringify(body);
    return { ok: true, status: 200, text: async () => payload, arrayBuffer: async () => new TextEncoder().encode(payload) };
  };
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const answer = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel", retry: true } }, CONTENT);

  assert.equal(answer.status, "ready");
  const paths = fake.calls.map((call) => call.pathname).filter((path) => !path.endsWith("/ledger") && !path.endsWith("/me"));
  assert.deepEqual(paths, [`/v1/videos/${VIDEO}/retry`, `/v1/videos/${VIDEO}/summary`]);
});

test("summary.cached answers the cached ready summary and makes no network call", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ status: "ready", text: "T" });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  const warm = fake.calls.length;

  const cached = await router.handleMessage({ type: "summary.cached", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(cached.status, "ready");
  assert.equal(cached.text, "T");

  const missing = await router.handleMessage({ type: "summary.cached", payload: { video_id: "bbbbbbbbbbb", prompt: "panel" } }, CONTENT);
  assert.equal(missing, null);
  assert.equal(fake.calls.length, warm);
});

function promptsAndSummary() {
  const calls = [];
  return {
    calls,
    fetchImpl: async (url) => {
      const target = new URL(url);
      calls.push(target);
      const pathname = target.pathname;
      let body;

      if (pathname.endsWith("/me")) {
        body = { user: "emu", features: {}, settings_version: 1 };
      } else if (pathname.endsWith("/prompts")) {
        body = { default: "builtin/tldr", sets: [{ id: "builtin", prompts: [{ key: "builtin/tldr", label: "TL;DR" }] }] };
      } else {
        body = { status: "ready", text: "T" };
      }

      const payload = JSON.stringify(body);
      return { ok: true, status: 200, text: async () => payload, arrayBuffer: async () => new TextEncoder().encode(payload) };
    },
  };
}

test("prompts.list keeps the default key, and a summary asked without a prompt is cached under it", async () => {
  const storage = memory();
  prepared(storage);
  const fake = promptsAndSummary();
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });

  await router.handleMessage({ type: "prompts.list", payload: {} }, CONTENT);
  assert.deepEqual(storage.areas.session["utubot.cache.defaultPrompt"], { key: "builtin/tldr" });

  await router.handleMessage({ type: "summary", payload: { video_id: VIDEO } }, CONTENT);
  assert.deepEqual(storage.areas.session["utubot.cache.summaries"].map((entry) => entry.key), [`${VIDEO}|builtin/tldr`]);

  const cached = await router.handleMessage({ type: "summary.cached", payload: { video_id: VIDEO } }, CONTENT);
  assert.equal(cached.status, "ready");
  assert.equal(cached.text, "T");
});

test("the kept default key goes with the session caches on a connection change", async () => {
  const storage = memory();
  prepared(storage);
  storage.areas.session["utubot.cache.defaultPrompt"] = { key: "builtin/tldr" };
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });

  await router.handleMessage({ type: "backend.set", payload: { url: "http://127.0.0.3:8790" } }, PAGE);
  assert.equal(storage.areas.session["utubot.cache.defaultPrompt"], undefined);
});

test("options.open opens the options page and takes no payload", async () => {
  const storage = memory();
  let opened = 0;
  const router = createRouter({
    storage,
    fetchImpl: fakeFetch().fetchImpl,
    extensionBase: "moz-extension://test/",
    isTest: false,
    openOptions: () => {
      opened += 1;
    },
  });
  const answer = await router.handleMessage({ type: "options.open", payload: {} }, CONTENT);
  assert.deepEqual(answer, { ok: true });
  assert.equal(opened, 1);
});

test("the kept prompt is written and read back, and only a real key is kept", async () => {
  const storage = memory();
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });

  assert.deepEqual(await router.handleMessage({ type: "prompt.kept.read", payload: {} }, CONTENT), { key: null });
  await router.handleMessage({ type: "prompt.kept.write", payload: { key: "brief" } }, CONTENT);
  await router.handleMessage({ type: "prompt.kept.write", payload: { key: 7 } }, CONTENT);
  assert.deepEqual(await router.handleMessage({ type: "prompt.kept.read", payload: {} }, CONTENT), { key: "brief" });
  await assert.rejects(() => router.handleMessage({ type: "prompt.kept.read", payload: {} }, { url: "https://evil.example/" }));
});

test("a backend call with no backend stored is not_configured", async () => {
  const storage = memory();
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "not_configured");
});

test("a call that needs a token without one is not_paired", async () => {
  const storage = memory();
  storage.areas.local["utubot.backend"] = BASE;
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "not_paired");
});

test("a 401 or 403 to a request that carried the token is refused", async () => {
  for (const status of [401, 403]) {
    const storage = memory();
    prepared(storage);
    const router = createRouter({ storage, fetchImpl: statusFetch(status).fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
    await assert.rejects(
      () => router.handleMessage({ type: "me", payload: {} }, PAGE),
      (error) => error.code === "refused" && error.status === status,
    );
  }
});

test("a 403 to the pairing itself is not_paired, so the options page can read the wrong code", async () => {
  const storage = memory();
  storage.areas.local["utubot.backend"] = BASE;
  const router = createRouter({ storage, fetchImpl: statusFetch(403).fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(
    () => router.handleMessage({ type: "pair", payload: { code: "123456", device: "emu" } }, PAGE),
    (error) => error.code === "not_paired" && error.status === 403,
  );
});

test("a 429 is rate_limited with retry_after_s bounded to 1..600 and a default of 10", async () => {
  const checked = [];
  const cases = [
    [{ "retry-after": "30" }, 30],
    [{}, 10],
    [{ "retry-after": "soon" }, 10],
    [{ "retry-after": "0" }, 1],
    [{ "retry-after": "900" }, 600],
  ];

  for (const [headers, expected] of cases) {
    const storage = memory();
    prepared(storage);
    const router = createRouter({
      storage,
      fetchImpl: statusFetch(429, headers).fetchImpl,
      extensionBase: "moz-extension://test/",
      isTest: false,
      hasOrigin: async (origin) => {
        checked.push(origin);
        return true;
      },
    });
    await assert.rejects(
      () => router.handleMessage({ type: "me", payload: {} }, PAGE),
      (error) => error.code === "rate_limited" && error.status === 429 && error.retryAfterSec === expected,
    );
  }

  // The permission is checked only after a network failure, never for an HTTP answer.
  assert.deepEqual(checked, []);
});

test("a 5xx is server with its status and another status is http with its status", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: statusFetch(503).fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "server" && error.status === 503);

  const other = memory();
  prepared(other);
  const otherRouter = createRouter({ storage: other, fetchImpl: statusFetch(400).fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => otherRouter.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "http" && error.status === 400);
});

test("a network failure checks the permission first, then says unreachable", async () => {
  const checked = [];
  const storage = memory();
  prepared(storage);
  const router = createRouter({
    storage,
    fetchImpl: rejectingFetch(new TypeError("network down")).fetchImpl,
    extensionBase: "moz-extension://test/",
    isTest: false,
    hasOrigin: async (origin) => {
      checked.push(origin);
      return false;
    },
  });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "no_permission");
  assert.deepEqual(checked, ["http://127.0.0.2:8790"]);
});

test("a network failure with the origin granted is unreachable", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({
    storage,
    fetchImpl: rejectingFetch(new TypeError("network down")).fetchImpl,
    extensionBase: "moz-extension://test/",
    isTest: false,
    hasOrigin: async () => true,
  });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "unreachable");
});

test("a network failure without a permission check is unreachable", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: rejectingFetch(new TypeError("network down")).fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "unreachable");
});

test("a timeout is timeout and checks no permission", async () => {
  const checked = [];
  const storage = memory();
  prepared(storage);
  const router = createRouter({
    storage,
    fetchImpl: rejectingFetch(Object.assign(new Error("the operation was aborted"), { name: "AbortError" })).fetchImpl,
    extensionBase: "moz-extension://test/",
    isTest: false,
    hasOrigin: async (origin) => {
      checked.push(origin);
      return false;
    },
  });
  await assert.rejects(() => router.handleMessage({ type: "me", payload: {} }, PAGE), (error) => error.code === "timeout");
  assert.deepEqual(checked, []);
});

test("a refused message is bad_request", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(() => router.handleMessage({ type: "no.such", payload: {} }, PAGE), (error) => error.code === "bad_request");
  await assert.rejects(() => router.handleMessage({ type: "health", payload: {} }, { url: "https://evil.example/" }), (error) => error.code === "bad_request");
  await assert.rejects(() => router.handleMessage({ type: "summary", payload: { video_id: "short" } }, CONTENT), (error) => error.code === "bad_request");
});

function lateFetch(delay, answer) {
  const calls = [];
  return {
    calls,
    fetchImpl: async (url, options) => {
      calls.push({ url: new URL(url), options });
      const path = new URL(url).pathname;

      if (path.endsWith("/ledger")) {
        return { ok: true, status: 200, text: async () => "{}", arrayBuffer: async () => new TextEncoder().encode("{}") };
      }

      await new Promise((resolve, reject) => {
        const timer = setTimeout(resolve, delay);
        options.signal.addEventListener("abort", () => {
          clearTimeout(timer);
          reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
        });
      });

      const body = path.endsWith("/me") ? { user: "emu", features: {}, settings_version: 1 } : answer;
      const payload = JSON.stringify(body);
      return { ok: true, status: 200, text: async () => payload, arrayBuffer: async () => new TextEncoder().encode(payload) };
    },
  };
}

test("the stored test ceiling cuts the summary request and leaves every other request alone", async () => {
  const storage = memory();
  prepared(storage);
  storage.areas.session["utubot.testTimeoutMs"] = 20;
  const router = createRouter({ storage, fetchImpl: lateFetch(40, { status: "ready", text: "T" }).fetchImpl, extensionBase: "moz-extension://test/", isTest: true });

  await assert.rejects(
    () => router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT),
    (error) => error.code === "timeout",
  );

  const me = await router.handleMessage({ type: "me", payload: {} }, PAGE);
  assert.equal(me.user, "emu");
});

test("without the stored flag the test build's summary request keeps its own timeout", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: lateFetch(40, { status: "ready", text: "T" }).fetchImpl, extensionBase: "moz-extension://test/", isTest: true });
  const answer = await router.handleMessage({ type: "summary", payload: { video_id: VIDEO, prompt: "panel" } }, CONTENT);
  assert.equal(answer.text, "T");
});

test("films.search from the page sender returns the parsed rows", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({
    connected: true,
    rows: [
      {
        key: "row1",
        title: "Movies",
        addon: "cinemeta",
        type: "movie",
        items: [{ id: "item1", type: "movie", name: "Dune", poster: null, year: "2021" }],
      },
    ],
  });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const answer = await router.handleMessage({ type: "films.search", payload: { query: "dune" } }, PAGE);
  assert.equal(answer.connected, true);
  assert.equal(answer.rows.length, 1);
  assert.equal(answer.rows[0].key, "row1");
  assert.equal(fake.calls[0].url.pathname, "/v1/films/search");
  assert.equal(fake.calls[0].url.searchParams.get("q"), "dune");
});

test("films.search from the content sender throws extension page only", async () => {
  const storage = memory();
  prepared(storage);
  const router = createRouter({ storage, fetchImpl: fakeFetch().fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(
    () => router.handleMessage({ type: "films.search", payload: { query: "dune" } }, CONTENT),
    /extension page only/,
  );
});

test("captions.client sends the page's track to the backend and returns its answer", async () => {
  const storage = memory();
  prepared(storage);
  const fake = fakeFetch({ stored: true, reason: "stored", lang: "tr", kind: "manual", tracks: 1 });
  const router = createRouter({ storage, fetchImpl: fake.fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  const answer = await router.handleMessage(
    {
      type: "captions.client",
      payload: {
        video_id: VIDEO,
        tracks: [{ lang: "tr", kind: "manual", name: "Turkish", format: "json3", body: "{\"events\":[]}", original: true }],
        meta: { title: "T", channel: "C", durationSec: 120 },
      },
    },
    CONTENT,
  );
  assert.equal(answer.stored, true);
  const call = fake.calls.find((entry) => entry.url.pathname === `/v1/videos/${VIDEO}/captions/client`);
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.searchParams.get("title"), "T");
  assert.equal(call.url.searchParams.get("duration_s"), "120");
  assert.deepEqual(JSON.parse(call.options.body), {
    tracks: [{ lang: "tr", kind: "manual", name: "Turkish", format: "json3", body: "{\"events\":[]}", original: true }],
  });
});

test("a caption upload that is refused is answered with the typed failure", async () => {
  const storage = memory();
  prepared(storage);
  const { fetchImpl } = statusFetch(413);
  const router = createRouter({ storage, fetchImpl, extensionBase: "moz-extension://test/", isTest: false });
  await assert.rejects(
    () => router.handleMessage({ type: "captions.client", payload: { video_id: VIDEO, tracks: [{ lang: "tr", body: "x" }] } }, CONTENT),
    (error) => error.code === "http" && error.status === 413,
  );
});
