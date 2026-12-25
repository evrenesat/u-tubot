import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { t } from "../../src/shared/strings.js";

const root = fileURLToPath(new URL("../..", import.meta.url));
const sourceRoot = join(root, "src");
const messages = JSON.parse(readFileSync(join(root, "_locales/en/messages.json"), "utf8"));
const CALL = /\bt\(\s*(["'`])([^"'`]+)\1/g;

function sourceFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sourceFiles(path) : path.endsWith(".js") ? [path] : [];
  });
}

function usedKeys() {
  const used = new Map();

  for (const path of sourceFiles(sourceRoot)) {
    const source = readFileSync(path, "utf8");

    for (const match of source.matchAll(CALL)) {
      const key = match[2];

      if (!used.has(key)) {
        used.set(key, path.slice(root.length + 1));
      }
    }
  }

  return used;
}

test("a key of the file comes back with its arguments in order", () => {
  assert.equal(t("utubot_panel_loading"), "Summarizing…");
  assert.equal(t("utubot_panel_retry_in_seconds", 42), "Retrying in 42 s");
  assert.equal(t("utubot_panel_retry_in_minutes", 2, "05"), "Retrying in 2:05");
  assert.equal(t("utubot_panel_transcribing_percent_estimate", 42, 4), "Transcribing… 42% (~4 min)");
  assert.equal(t("utubot_view_source_line", "Summary", "backend"), "Summary · Source: backend");
});

test("a key that is not in the file comes back as itself", () => {
  assert.equal(t("utubot_not_there"), "utubot_not_there");
  assert.equal(t("utubot_not_there", 1), "utubot_not_there");
  assert.equal(t(""), "");
});

test("a placeholder with no argument stays, so a missing argument is visible", () => {
  assert.equal(t("utubot_paired"), "Paired as $1");
});

test("every key src/ uses is in the bundled file", () => {
  const known = new Set(Object.keys(messages));
  const used = usedKeys();

  assert.ok(used.size > 0, "no t() call found in src/, the check is not running");

  const missing = [...used].filter(([key]) => !known.has(key)).map(([key, path]) => `${key} (${path})`);

  assert.deepEqual(missing, [], `keys used in src/ that _locales/en/messages.json does not hold: ${missing.join(", ")}`);
});

test("the module reads the file: every message is a non-empty string the module returns", () => {
  for (const [key, entry] of Object.entries(messages)) {
    assert.equal(typeof entry.message, "string", `${key} has no message`);
    assert.ok(entry.message.length > 0, `${key} has an empty message`);
    assert.equal(t(key), entry.message, `${key} does not come back as the file holds it`);
  }
});