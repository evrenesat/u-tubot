import assert from "node:assert/strict";
import { test } from "node:test";

import {
  parseAssess,
  parseCaptions,
  parseCutRequest,
  parseCuts,
  parseFilmSearch,
  parseProcessed,
  parsePrompts,
  parseSummary,
  parseTranscript,
  revive,
  UNKNOWN,
} from "../../src/shared/models.js";

function json(value) {
  return JSON.parse(JSON.stringify(value));
}

function assertPlain(value) {
  assert.deepEqual(structuredClone(value), value);
  assert.deepEqual(json(value), value);
}

test("every parser returns plain data that survives a message or storage boundary", () => {
  assertPlain(parseSummary({ status: "ready", text: "T" }));
  assertPlain(parseAssess({ results: [{ status: "ready" }] }).map((verdict) => verdict));
  assertPlain(parseTranscript({ status: "transcribing", progress: 0.5 }));
  assertPlain(parsePrompts({ default: "a/b", sets: [{ id: "a", prompts: [{ id: "b" }] }] }));
  assertPlain(parseCaptions({ status: "ready", tracks: [{ url: "https://example.test/c.vtt" }] }));
  assertPlain(parseCuts({ configured: true, presets: [{ id: "p", state: "ready", cut: { video_id: "v" } }] }));
  assertPlain(parseCutRequest({ request_id: "r", state: "building" }));
  assertPlain(parseProcessed({
    videos: [{
      video_id: "v",
      captions: [{ job_id: "c", state: "ready" }],
      cuts: [{ request_id: "r", state: "ready" }],
    }],
  }));
});

test("a processed item carries its duration in seconds, or UNKNOWN when unknown", () => {
  const processed = parseProcessed({
    videos: [
      { video_id: "v", duration_s: 633.0, captions: [], cuts: [] },
      { video_id: "w", captions: [], cuts: [] },
    ],
  });
  assert.equal(processed.videos[0].durationSec, 633);
  assert.equal(processed.videos[1].durationSec, UNKNOWN);
});

test("the cut list carries the models a cut may build with, the local one first", () => {
  const cuts = parseCuts({
    configured: true,
    models: [
      { id: "local-1", label: "Local", local: true, default: true },
      { id: "qwen3:14b", label: "Qwen", local: false },
      { label: "no id", local: false },
    ],
    presets: [],
  });
  assert.equal(cuts.models.length, 2);
  assert.deepEqual(cuts.models[0], { id: "local-1", label: "Local", local: true, isDefault: true });
  assert.deepEqual(cuts.models[1], { id: "qwen3:14b", label: "Qwen", local: false, isDefault: false });

  // Without a models list the field is empty; a model with no id is dropped.
  assert.deepEqual(parseCuts({ configured: false }).models, []);
});

test("a cut request and a cut carry the model that built them, or null", () => {
  const request = parseCutRequest({ request_id: "r", state: "building", model: "qwen3:14b" });
  assert.equal(request.model, "qwen3:14b");
  assert.equal(parseCutRequest({ request_id: "r", state: "building" }).model, null);
});

test("a processed item carries its duration in seconds, or UNKNOWN when unknown", () => {
  const processed = parseProcessed({
    videos: [
      { video_id: "v", duration_s: 633.0, captions: [], cuts: [] },
      { video_id: "w", captions: [], cuts: [] },
    ],
  });
  assert.equal(processed.videos[0].durationSec, 633);
  assert.equal(processed.videos[1].durationSec, UNKNOWN);
});

test("revive re-attaches the helpers on the receiving side", () => {
  const summary = revive("summary", parseSummary({ status: "ready" }));
  assert.equal(summary.isReady(), true);
  assert.equal(summary.isTransient(), false);

  const verdict = revive("assess", parseAssess({ results: [{ status: "ready" }] }))[0];
  assert.equal(verdict.isReady(), true);

  const transcript = revive("transcript", parseTranscript({ status: "transcribing" }));
  assert.equal(transcript.isTranscribing(), true);
  assert.equal(transcript.isDone(), false);

  const prompts = revive("prompts.list", parsePrompts({
    default: "a/b",
    sets: [{ id: "a", prompts: [{ id: "b" }] }],
  }));
  assert.equal(prompts.allPrompts().length, 1);
  assert.equal(prompts.first().key, "a/b");
  assert.equal(prompts.find("a/b").label, "b");

  const captions = revive("captions.status", parseCaptions({ status: "ready", tracks: [{ url: "u" }] }));
  assert.equal(captions.isReady(), true);

  const cuts = revive("cuts.list", parseCuts({ presets: [{ id: "p", state: "ready", cut: { video_id: "v" } }] }));
  assert.equal(cuts.presets[0].isReady(), true);

  const waiting = revive("cuts.request", parseCutRequest({ request_id: "r", state: "waiting" }));
  assert.equal(waiting.isWaiting(), true);
  assert.equal(waiting.isBuilding(), false);

  const processed = revive("processed", parseProcessed({
    videos: [{
      video_id: "v",
      captions: [{ job_id: "c", state: "ready" }],
      cuts: [{ request_id: "r", state: "ready" }],
    }],
  }));
  assert.equal(processed.videos[0].captions[0].isReady(), true);
  assert.equal(processed.videos[0].cuts[0].isReady(), true);
});

test("revived helpers stay out of the serialized form", () => {
  const parsed = parseSummary({ status: "ready", text: "T" });
  const revived = revive("summary", parsed);
  assert.deepEqual(json(revived), parsed);
  assert.equal(Object.keys(revived).includes("isReady"), false);
  assert.deepEqual(structuredClone(revived), parsed);
});

test("an unknown type is left untouched", () => {
  const value = { status: "ready" };
  assert.equal(revive("no.such", value), value);
});

test("parseFilmSearch drops rows without key and items without id, returns empty for {}", () => {
  const result = parseFilmSearch({
    connected: true,
    rows: [
      {
        key: "row1",
        title: "Movies",
        addon: "cinemeta",
        type: "movie",
        items: [
          { id: "item1", type: "movie", name: "Dune", poster: "https://example.test/dune.jpg", year: "2021" },
          { type: "movie", name: "No id item" },
        ],
      },
      { title: "No key row", items: [] },
    ],
  });

  assert.equal(result.connected, true);
  assert.equal(result.rows.length, 1);
  assert.equal(result.rows[0].key, "row1");
  assert.equal(result.rows[0].items.length, 1);
  assert.equal(result.rows[0].items[0].id, "item1");

  const empty = parseFilmSearch({});
  assert.equal(empty.connected, false);
  assert.deepEqual(empty.rows, []);
});
