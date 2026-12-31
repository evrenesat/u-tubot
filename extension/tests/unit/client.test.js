import assert from "node:assert/strict";
import { test } from "node:test";

import { createClient, HttpError, maskPath, VERSION_HEADER } from "../../src/background/client.js";

const BASE = "http://127.0.0.2:8790";
const TOKEN = "secret-token";
const VIDEO = "abcdefghijk";

function fake(body = {}, status = 200, headers = {}) {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url: new URL(url), options });
    const payload = typeof body === "string" ? body : JSON.stringify(body);
    return {
      ok: status >= 200 && status < 300,
      status,
      headers: { get: (name) => headers[String(name).toLowerCase()] ?? null },
      text: async () => payload,
      arrayBuffer: async () => new TextEncoder().encode(payload),
    };
  };
  return { calls, fetchImpl };
}

async function one(run, body = {}) {
  const { calls, fetchImpl } = fake(body);
  const client = createClient(BASE, TOKEN, fetchImpl);
  await run(client);
  assert.equal(calls.length, 1);
  const call = calls[0];
  assert.equal(call.options.credentials, "omit");
  assert.equal(call.options.cache, "no-store");
  return call;
}

function bodyOf(call) {
  return call.options.body ? JSON.parse(call.options.body) : null;
}

function authOf(call) {
  return call.options.headers.Authorization ?? null;
}

function versionOf(call) {
  return call.options.headers[VERSION_HEADER] ?? null;
}

test("every endpoint has its method, path and query", async () => {
  let call = await one((client) => client.health());
  assert.equal(call.options.method, "GET");
  assert.equal(call.url.pathname, "/v1/health");
  assert.equal(authOf(call), null);

  call = await one((client) => client.pair("123456", "Firefox (desktop)"));
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, "/v1/pair");
  assert.deepEqual(bodyOf(call), { code: "123456", device: "Firefox (desktop)" });
  assert.equal(authOf(call), null);

  call = await one((client) => client.me(), {});
  assert.equal(call.url.pathname, "/v1/me");
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.assess([{ video_id: VIDEO, title: "Title", durationSec: 754 }], "home", 1200), { results: [] });
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, "/v1/assess");
  assert.deepEqual(bodyOf(call).section, "home");
  assert.equal(bodyOf(call).wait_ms, 1200);
  assert.equal(bodyOf(call).videos[0].video_id, VIDEO);
  assert.equal(bodyOf(call).videos[0].duration_s, 754);
  assert.equal(bodyOf(call).videos[0].is_short, false);
  assert.equal(bodyOf(call).videos[0].is_live, false);
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  const meta = { title: "Title & more", channel: "A channel", durationSec: 754 };
  call = await one((client) => client.insight(VIDEO, meta, 20000));
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/insight`);
  assert.equal(call.url.searchParams.get("wait_ms"), "20000");
  assert.equal(call.url.searchParams.get("title"), meta.title);
  assert.equal(call.url.searchParams.get("channel"), meta.channel);
  assert.equal(call.url.searchParams.get("duration_s"), "754");
  assert.equal(call.url.searchParams.has("is_live"), false);

  call = await one((client) => client.summary(VIDEO, "set/prompt", meta, 20000));
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/summary`);
  assert.equal(call.url.searchParams.get("prompt"), "set/prompt");
  assert.equal(call.url.searchParams.get("wait_ms"), "20000");
  assert.equal(call.url.searchParams.get("title"), meta.title);

  call = await one((client) => client.retry(VIDEO), { ok: true, cleared: { fetch: 1, tasks: 0, analysis: 0 } });
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/retry`);
  assert.deepEqual(bodyOf(call), {});
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.transcribe(VIDEO, { title: "Title", channel: "C", durationSec: 600 }));
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/transcribe`);
  assert.equal(call.url.searchParams.get("title"), "Title");
  assert.equal(call.url.searchParams.get("duration_s"), "600");
  assert.deepEqual(bodyOf(call), {});

  call = await one((client) => client.transcript(VIDEO));
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/transcript`);
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.prompts());
  assert.equal(call.url.pathname, "/v1/prompts");
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.importPrompts("https://example.com/p.json"));
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, "/v1/prompts/import");
  assert.deepEqual(bodyOf(call), { url: "https://example.com/p.json" });

  call = await one((client) => client.refreshPrompts());
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, "/v1/prompts/refresh");
  assert.deepEqual(bodyOf(call), {});

  call = await one((client) => client.setDefaultPrompt("builtin/tldr"));
  assert.equal(call.options.method, "PUT");
  assert.equal(call.url.pathname, "/v1/prompts/default");
  assert.deepEqual(bodyOf(call), { key: "builtin/tldr" });

  call = await one((client) => client.captions(VIDEO));
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/captions`);
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.prepareCaptions(VIDEO));
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/captions`);
  assert.deepEqual(bodyOf(call), { lang: "auto", translate_to: null });

  call = await one((client) => client.captionFile(`/v1/videos/${VIDEO}/captions/en.vtt`), "WEBVTT");
  assert.equal(call.options.method, "GET");
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/captions/en.vtt`);
  assert.equal(call.url.origin, "http://127.0.0.2:8790");
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.captionFile("https://other.example/x.vtt"), "WEBVTT");
  assert.equal(call.url.origin, "https://other.example");
  assert.equal(authOf(call), null);

  call = await one((client) => client.cuts(VIDEO), { configured: true, presets: [] });
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/cuts`);
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.requestCut(VIDEO, "cut-demo", null, false, { title: "Title", channel: "C", durationSec: 240, isLive: true }), {});
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/cuts`);
  assert.deepEqual(bodyOf(call), { preset: "cut-demo" });
  assert.equal(call.url.searchParams.get("title"), "Title");
  assert.equal(call.url.searchParams.get("duration_s"), "240");
  assert.equal(call.url.searchParams.get("is_live"), "true");

  // A named model rides in the body; a session id rides as the x-session-id header; without a model
  // the body carries none and the server uses the viewer's cuts_model setting or its [llm.cuts].model.
  call = await one((client) => client.requestCut(VIDEO, null, "keep the good bits", false, null, "qwen3:14b", "session-abc"), {});
  assert.deepEqual(bodyOf(call), { prompt: "keep the good bits", model: "qwen3:14b" });
  assert.equal(call.options.headers["x-session-id"], "session-abc");

  call = await one((client) => client.requestCut(VIDEO, null, null, true, null, null, "session-abc"), {});
  assert.deepEqual(bodyOf(call), { await_prompt: true });
  assert.equal(call.options.headers["x-session-id"], "session-abc");

  call = await one((client) => client.cut("cut1", 10000));
  assert.equal(call.url.pathname, "/v1/cuts/cut1");
  assert.equal(call.url.searchParams.get("wait_ms"), "10000");
  assert.equal(authOf(call), `Bearer ${TOKEN}`);

  call = await one((client) => client.processed(50), { videos: [] });
  assert.equal(call.url.pathname, "/v1/processed");
  assert.equal(call.url.searchParams.get("limit"), "50");
  assert.equal(authOf(call), `Bearer ${TOKEN}`);
});

test("every request carries credentials omit and cache no-store", async () => {
  const requests = [
    (client) => client.health(),
    (client) => client.pair("123456", "TV"),
    (client) => client.me(),
    (client) => client.summary(VIDEO, null, null, 1000),
    (client) => client.captions(VIDEO),
    (client) => client.captionFile("/v1/videos/abcdefghijk/captions/en.vtt"),
    (client) => client.cut("cut1", 0),
  ];
  for (const request of requests) {
    const call = await one(request);
    assert.equal(call.options.credentials, "omit");
    assert.equal(call.options.cache, "no-store");
  }
});

test("the bearer header is only on URLs under the backend", async () => {
  const call = await one((client) => client.captionFile("https://other.example/x.vtt"));
  assert.equal(authOf(call), null);
  assert.equal(createClient("https://u.example.com", TOKEN).authorizationFor("https://u.example.com.evil.net/x"), null);
});

test("the manifest version rides on every call to the backend and nowhere else", async () => {
  const { calls, fetchImpl } = fake({});
  const client = createClient(BASE, TOKEN, fetchImpl, { version: " 0.0.10 " });
  await client.me();
  await client.captionFile("/v1/videos/abcdefghijk/captions/en.vtt");
  await client.captionFile("https://other.example/x.vtt");
  assert.deepEqual(calls.map(versionOf), ["0.0.10", "0.0.10", null]);

  const bare = fake({});
  await createClient(BASE, TOKEN, bare.fetchImpl).me();
  assert.deepEqual(bare.calls.map(versionOf), [null]);
});

test("an error status is an HttpError with the code", async () => {
  const { fetchImpl } = fake('{"error":"unauthorized"}', 401);
  const client = createClient(BASE, TOKEN, fetchImpl);
  await assert.rejects(() => client.me(), (error) => error instanceof HttpError && error.code === 401 && error.isUnauthorized());
});

test("an HttpError says whether the request carried the token", async () => {
  const { fetchImpl } = fake('{"error":"no"}', 403);
  await assert.rejects(() => createClient(BASE, TOKEN, fetchImpl).me(), (error) => error.carriedToken === true);
  await assert.rejects(() => createClient(BASE, "", fetchImpl).pair("123456", "emu"), (error) => error.carriedToken === false);
});

test("a ceiling shortens the timeout of a request that would wait", async () => {
  const never = (url, options) =>
    new Promise((resolve, reject) => {
      options.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
    });
  const started = Date.now();
  await assert.rejects(() => createClient(BASE, TOKEN, never, { maxTimeoutMs: 20 }).me(), (error) => error.message === "Timeout");
  assert.ok(Date.now() - started < 5000, "the ceiling was honoured");
});

test("the retry call answers the backend's plain JSON", async () => {
  const { fetchImpl } = fake({ ok: true, cleared: { fetch: 2, tasks: 1, analysis: 0 } });
  const client = createClient(BASE, TOKEN, fetchImpl);
  const answer = await client.retry(VIDEO);
  assert.deepEqual(answer, { ok: true, cleared: { fetch: 2, tasks: 1, analysis: 0 } });
});

test("a 429 carries the Retry-After seconds; absent or unparsable is null", async () => {
  const withHeader = createClient(BASE, TOKEN, fake('{"error":"slow down"}', 429, { "retry-after": "30" }).fetchImpl);
  await assert.rejects(() => withHeader.me(), (error) => error instanceof HttpError && error.code === 429 && error.retryAfterSec === 30);

  const without = createClient(BASE, TOKEN, fake('{"error":"slow down"}', 429).fetchImpl);
  await assert.rejects(() => without.me(), (error) => error instanceof HttpError && error.code === 429 && error.retryAfterSec === null);

  const junk = createClient(BASE, TOKEN, fake('{"error":"slow down"}', 429, { "retry-after": "soon" }).fetchImpl);
  await assert.rejects(() => junk.me(), (error) => error instanceof HttpError && error.code === 429 && error.retryAfterSec === null);
});

test("a 429 is not reported to the ledger", async () => {
  const urls = [];
  const fetchImpl = async (url) => {
    urls.push(url);
    return new Response("slow down", { status: 429, headers: { "Retry-After": "30" } });
  };
  const client = createClient(BASE, TOKEN, fetchImpl, { reportFailures: true });
  await assert.rejects(() => client.me());
  assert.equal(urls.length, 1);
  assert.equal(urls[0].endsWith("/v1/ledger"), false);
});

test("an assess request carries the channel and video context the meta exposes", async () => {
  const call = await one(
    (client) =>
      client.assess(
        [
          {
            video_id: VIDEO,
            title: "Title",
            isSubscribed: true,
            uploadDate: "2026-11-20",
            likes: 1200,
            dislikes: 40,
            subscriberCount: 900000,
            channelDescription: "The channel",
            channelTitles: ["Show A", "Vlog B"],
          },
        ],
        "home",
        1200,
      ),
    { results: [] },
  );
  const video = bodyOf(call).videos[0];
  assert.equal(video.is_subscribed, true);
  assert.equal(video.upload_date, "2026-11-20");
  assert.equal(video.likes, 1200);
  assert.equal(video.dislikes, 40);
  assert.equal(video.subscriber_count, 900000);
  assert.equal(video.channel_description, "The channel");
  assert.deepEqual(video.channel_titles, ["Show A", "Vlog B"]);
});

test("too many videos in one assess call are refused before a request", async () => {
  const { calls, fetchImpl } = fake({ results: [] });
  const client = createClient(BASE, TOKEN, fetchImpl);
  await assert.rejects(() => client.assess(Array.from({ length: 51 }, (_, index) => ({ video_id: `${index}abcdefghij`.slice(0, 11) })), "home", 1200));
  assert.equal(calls.length, 0);
});

test("a backend call that needs a token is not sent without one", async () => {
  const { calls, fetchImpl } = fake({});
  const client = createClient(BASE, "", fetchImpl);
  for (const request of [
    (c) => c.me(),
    (c) => c.assess([{ video_id: VIDEO }], "home"),
    (c) => c.summary(VIDEO, null, null, 1000),
    (c) => c.captionFile("/v1/videos/abcdefghijk/captions/en.vtt"),
  ]) {
    await assert.rejects(() => request(client), /No token/);
  }
  assert.equal(calls.length, 0);

  const external = await one((c) => c.captionFile("https://other.example/x.vtt"), "WEBVTT");
  assert.equal(external.url.origin, "https://other.example");
  assert.equal(authOf(external), null);
});

test("a caption file over the size cap is refused", async () => {
  const big = "x".repeat(4 * 1024 * 1024 + 1);
  const { fetchImpl } = fake(big);
  await assert.rejects(() => createClient(BASE, TOKEN, fetchImpl).captionFile("/v1/videos/abcdefghijk/captions/en.vtt"));
});

test("ledger operations mask ids and keep route words", () => {
  // This vector must stay in step with the TV's ledgerOperationsMaskIdsAndKeepRouteWords.
  const vectors = [
    ["/videos/abcdefghijk/cuts", "/videos/{id}/cuts"],
    ["/cuts/a1b2c3d4e5f6", "/cuts/{id}"],
    ["/cut-presets", "/cut-presets"],
    ["/cut-requests", "/cut-requests"],
    ["/videos/abcdefghijk/transcripts", "/videos/{id}/transcripts"],
    ["/videos/abcdefghijk/transcript", "/videos/{id}/transcript"],
    ["/films/progress", "/films/progress"],
    ["/videos/abcdefghijkl", "/videos/abcdefghijkl"],
  ];

  for (const [path, masked] of vectors) {
    assert.equal(maskPath(path), masked, path);
  }

  assert.equal(maskPath(""), "");
});

test("a failed call is reported to the ledger once, a rejected one is not", async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, method: init.method, body: init.body });
    if (url.endsWith("/v1/ledger")) {
      return new Response("{}", { status: 200 });
    }
    return new Response("boom", { status: 502 });
  };
  const client = createClient(BASE, TOKEN, fetchImpl, { reportFailures: true });
  await assert.rejects(() => client.me());
  await assert.rejects(() => client.me());
  await new Promise((resolve) => setTimeout(resolve, 10));
  const reports = calls.filter((c) => c.url.endsWith("/v1/ledger"));
  assert.equal(reports.length, 1);
  assert.equal(JSON.parse(reports[0].body).component, "client");

  const rejected = [];
  const reject = async (url) => {
    rejected.push(url);
    return new Response("no", { status: 401 });
  };
  await assert.rejects(() => createClient(BASE, TOKEN, reject, { reportFailures: true }).me());
  assert.equal(rejected.length, 1);
});

test("without the option nothing is reported", async () => {
  const urls = [];
  const fetchImpl = async (url) => {
    urls.push(url);
    return new Response("boom", { status: 502 });
  };
  await assert.rejects(() => createClient(BASE, TOKEN, fetchImpl).me());
  assert.equal(urls.length, 1);
});

test("filmsSearch calls /v1/films/search with q and bearer header", async () => {
  const call = await one(
    (client) => client.filmsSearch("dune"),
    { connected: true, rows: [] },
  );
  assert.equal(call.url.pathname, "/v1/films/search");
  assert.equal(call.url.searchParams.get("q"), "dune");
  assert.equal(authOf(call), `Bearer ${TOKEN}`);
});

test("filmsSearch rejects an empty query before any request", async () => {
  const { calls, fetchImpl } = fake({ connected: false, rows: [] });
  const client = createClient(BASE, TOKEN, fetchImpl);
  await assert.rejects(() => client.filmsSearch(""), /Empty search/);
  await assert.rejects(() => client.filmsSearch("   "), /Empty search/);
  assert.equal(calls.length, 0);
});

test("uploadCaptions posts the page's track to captions/client with only the contract's fields", async () => {
  const track = {
    lang: "tr",
    kind: "manual",
    name: "Turkish",
    format: "json3",
    body: "{\"events\":[]}",
    original: true,
    cookie: "secret",
  };
  const meta = { title: "Title", channel: "Channel", durationSec: 240, isLive: true };
  const call = await one(
    (client) => client.uploadCaptions(VIDEO, [track], meta),
    { stored: true, reason: "stored", lang: "tr", kind: "manual", tracks: 1 },
  );
  assert.equal(call.options.method, "POST");
  assert.equal(call.url.pathname, `/v1/videos/${VIDEO}/captions/client`);
  assert.equal(call.url.searchParams.get("title"), "Title");
  assert.equal(call.url.searchParams.get("channel"), "Channel");
  assert.equal(call.url.searchParams.get("duration_s"), "240");
  assert.equal(call.url.searchParams.get("is_live"), "true");
  assert.deepEqual(bodyOf(call), {
    tracks: [{ lang: "tr", kind: "manual", name: "Turkish", format: "json3", body: "{\"events\":[]}", original: true }],
  });
  assert.equal(authOf(call), `Bearer ${TOKEN}`);
});

test("uploadCaptions carries none only when the caller asked for it", async () => {
  const call = await one((client) => client.uploadCaptions(VIDEO, [], null, true), { stored: false, reason: "no_captions" });
  assert.deepEqual(bodyOf(call), { tracks: [], none: true });
});

test("uploadCaptions needs a token like every backend call", async () => {
  const { calls, fetchImpl } = fake({});
  await assert.rejects(() => createClient(BASE, "", fetchImpl).uploadCaptions(VIDEO, [{ lang: "tr", body: "x" }], null), /No token/);
  assert.equal(calls.length, 0);
});
