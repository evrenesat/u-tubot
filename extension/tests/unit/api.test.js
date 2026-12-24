import assert from "node:assert/strict";
import { test } from "node:test";

let answer = null;

globalThis.chrome = {
  runtime: {
    lastError: null,
    getManifest: () => ({ version: "0.0.10" }),
    sendMessage: (message, callback) => callback(answer),
  },
};

const { extensionVersion, sendMessage } = await import("../../src/shared/api.js");

test("the version the server is told about is the manifest's", async () => {
  assert.equal(extensionVersion(), "0.0.10");
});

test("a failed answer of the background rejects with its code, status and retry_after_s", async () => {
  answer = { error: "HTTP 429: slow down", code: "rate_limited", status: 429, retry_after_s: 7 };

  await assert.rejects(
    () => sendMessage({ type: "summary" }),
    (error) => error.message === "HTTP 429: slow down" && error.code === "rate_limited" && error.status === 429 && error.retry_after_s === 7,
  );
});

test("a failure without a code of its own still rejects, with a null code", async () => {
  answer = { error: "Bad message", code: null, status: null, retry_after_s: null };

  await assert.rejects(() => sendMessage({ type: "summary" }), (error) => error.message === "Bad message" && error.code === null);
});

test("a failed video's summary or transcript that says error is an answer, not a failure", async () => {
  answer = { status: "failed", error: "the language model request failed", reason: null };

  assert.deepEqual(await sendMessage({ type: "summary" }), answer);
});
