import assert from "node:assert/strict";
import { test } from "node:test";

import { createCache, MAX_SUMMARIES } from "../../src/background/cache.js";

function memory() {
  const session = {};
  return {
    session,
    storage: {
      session: {
        async get(keys) {
          const result = {};
          for (const key of keys ?? Object.keys(session)) {
            if (key in session) {
              result[key] = structuredClone(session[key]);
            }
          }
          return result;
        },
        async set(values) {
          for (const [key, value] of Object.entries(values)) {
            session[key] = structuredClone(value);
          }
        },
        async remove(keys) {
          for (const key of keys) {
            delete session[key];
          }
        },
      },
    },
  };
}

test("the summary cache holds 500 entries", () => {
  assert.equal(MAX_SUMMARIES, 500);
});

test("a stored ready summary is hit by its key and a miss is null", async () => {
  const { storage } = memory();
  const cache = createCache(storage, "summaries", 10);

  await cache.set("aaaaaaaaaaa|panel", { status: "ready", text: "one" });

  assert.deepEqual(await cache.get("aaaaaaaaaaa|panel"), { status: "ready", text: "one" });
  assert.equal(await cache.get("aaaaaaaaaaa|builtin/tldr"), null);
});

test("beyond the limit the least recently used entry goes, a hit counts as a use", async () => {
  const { storage } = memory();
  const cache = createCache(storage, "summaries", 2);

  await cache.set("a", { status: "ready" });
  await new Promise((resolve) => setTimeout(resolve, 2));
  await cache.set("b", { status: "ready" });
  await new Promise((resolve) => setTimeout(resolve, 2));
  await cache.get("a");
  await new Promise((resolve) => setTimeout(resolve, 2));
  await cache.set("c", { status: "ready" });

  assert.notEqual(await cache.get("a"), null);
  assert.equal(await cache.get("b"), null);
  assert.notEqual(await cache.get("c"), null);
});

test("deleteWhere drops the entries whose key matches and keeps the others", async () => {
  const { storage } = memory();
  const cache = createCache(storage, "summaries", 10);
  await cache.set("aaaaaaaaaaa|panel", { status: "ready" });
  await cache.set("aaaaaaaaaaa|builtin/tldr", { status: "ready" });
  await cache.set("bbbbbbbbbbb|panel", { status: "ready" });

  await cache.deleteWhere((key) => key.startsWith("aaaaaaaaaaa|"));

  assert.equal(await cache.get("aaaaaaaaaaa|panel"), null);
  assert.equal(await cache.get("aaaaaaaaaaa|builtin/tldr"), null);
  assert.notEqual(await cache.get("bbbbbbbbbbb|panel"), null);
});

test("clear empties the cache", async () => {
  const { storage } = memory();
  const cache = createCache(storage, "summaries", 10);
  await cache.set("aaaaaaaaaaa|panel", { status: "ready" });

  await cache.clear();

  assert.equal(await cache.get("aaaaaaaaaaa|panel"), null);
});

test("concurrent sets and hits keep every stored entry", async () => {
  const { storage } = memory();
  const cache = createCache(storage, "summaries", 10);
  await cache.set("aaaaaaaaaaa|panel", { status: "ready", text: "one" });

  await Promise.all([
    cache.get("aaaaaaaaaaa|panel"),
    cache.set("bbbbbbbbbbb|panel", { status: "ready", text: "two" }),
    cache.get("aaaaaaaaaaa|panel"),
    cache.set("ccccccccccc|panel", { status: "ready", text: "three" }),
  ]);

  assert.notEqual(await cache.get("aaaaaaaaaaa|panel"), null);
  assert.notEqual(await cache.get("bbbbbbbbbbb|panel"), null);
  assert.notEqual(await cache.get("ccccccccccc|panel"), null);
});
