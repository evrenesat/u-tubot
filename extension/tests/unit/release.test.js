import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, readFileSync, readdirSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

import { buildUpdatesJson, parseArgs, publishFiles, release, signingKeys, updateAddress, updateLinkFor } from "../../scripts/release.mjs";

const root = dirname(dirname(fileURLToPath(import.meta.url)));

const VERSION = readFileSync(join(dirname(root), "version"), "utf8").trim();
const UPDATE_URL = "https://updates.example.invalid/ext/updates.json";
const ENV = { UTUBOT_EXT_UPDATE_URL: UPDATE_URL };

function tempDir() {
  return mkdtempSync(join(tmpdir(), "utubot-release-"));
}

test("parseArgs reads the three options", () => {
  const defaults = parseArgs([]);
  assert.equal(defaults.dryRun, false);
  assert.match(defaults.out, /extension\/release$/);
  assert.equal(defaults.publishDir, null);
  const options = parseArgs(["--dry-run", "--out", "a", "--publish-dir", "b"]);
  assert.equal(options.dryRun, true);
  assert.equal(options.out, "a");
  assert.equal(options.publishDir, "b");
});

test("parseArgs refuses an unknown option and a missing directory", () => {
  assert.throws(() => parseArgs(["--nope"]), /usage/);
  assert.throws(() => parseArgs(["--out"]), /needs a directory/);
  assert.throws(() => parseArgs(["--publish-dir", "--dry-run"]), /needs a directory/);
});

test("the update address must be https or absent", () => {
  assert.equal(updateAddress(ENV), UPDATE_URL);
  assert.equal(updateAddress({}), null);
  assert.throws(() => updateAddress({ UTUBOT_EXT_UPDATE_URL: "http://updates.example.invalid/updates.json" }), /https/);
});

test("the signing keys come from the environment only", () => {
  assert.equal(signingKeys({}), null);
  assert.equal(signingKeys({ AMO_JWT_ISSUER: "issuer" }), null);
  assert.deepEqual(signingKeys({ AMO_JWT_ISSUER: "issuer", AMO_JWT_SECRET: "secret" }), { issuer: "issuer", secret: "secret" });
});

test("the update link replaces updates.json with the file name", () => {
  assert.equal(updateLinkFor(UPDATE_URL, "u-tubot-1.2.3.xpi"), "https://updates.example.invalid/ext/u-tubot-1.2.3.xpi");
  assert.throws(() => updateLinkFor("https://updates.example.invalid/other.json", "x.xpi"), /updates\.json/);
});

test("updates.json carries the id, version, link, hash and strict_min_version", () => {
  const updates = buildUpdatesJson({
    id: "extension@utubot.dev",
    version: "1.2.3",
    updateLink: "https://updates.example.invalid/ext/u-tubot-1.2.3.xpi",
    updateHash: "ab12",
    strictMinVersion: "140.0",
  });

  assert.deepEqual(updates, {
    addons: {
      "extension@utubot.dev": {
        updates: [
          {
            version: "1.2.3",
            update_link: "https://updates.example.invalid/ext/u-tubot-1.2.3.xpi",
            update_hash: "sha256:ab12",
            applications: { gecko: { strict_min_version: "140.0" } },
          },
        ],
      },
    },
  });
});

function fakeSteps(overrides = {}) {
  return {
    buildVariant: async (variant) => {
      assert.equal(variant, "firefox-unlisted");
      const dir = tempDir();
      writeFileSync(join(dir, "manifest.json"), JSON.stringify({ browser_specific_settings: { gecko: { id: "extension@utubot.dev", strict_min_version: "140.0" } } }));
      return dir;
    },
    lint: async () => ({ errorCount: 0 }),
    sign: async () => {
      throw new Error("sign must not run");
    },
    makePackage: async (builtDir, packageFile) => {
      writeFileSync(packageFile, "unsigned-zip");
    },
    ...overrides,
  };
}

test("the dry run writes the package, SHA256SUMS and updates.json without signing", async () => {
  const out = tempDir();
  const result = await release({ env: ENV, dryRun: true, out, ...fakeSteps() });

  assert.equal(result.code, 0);
  const files = readdirSync(out).sort();
  assert.deepEqual(files, ["SHA256SUMS", `u-tubot-${VERSION}.xpi`, "updates.json"]);
  assert.match(readFileSync(join(out, "SHA256SUMS"), "utf8"), new RegExp(`^[0-9a-f]{64}  u-tubot-${VERSION.replaceAll(".", "\\.")}\\.xpi\\n$`));

  const updates = JSON.parse(readFileSync(join(out, "updates.json"), "utf8"));
  const entry = updates.addons["extension@utubot.dev"].updates[0];
  assert.equal(entry.version, VERSION);
  assert.equal(entry.update_link, `https://updates.example.invalid/ext/u-tubot-${VERSION}.xpi`);
  assert.match(entry.update_hash, /^sha256:[0-9a-f]{64}$/);
  assert.equal(entry.applications.gecko.strict_min_version, "140.0");
});

test("the release refuses without the update address", async () => {
  await assert.rejects(() => release({ env: {}, dryRun: true, out: tempDir(), ...fakeSteps() }), /UTUBOT_EXT_UPDATE_URL is not set/);
});

test("the release refuses to sign when the keys are missing and says so in one line", async () => {
  const lines = [];
  const original = console.log;
  console.log = (line) => lines.push(line);

  try {
    const result = await release({ env: ENV, dryRun: false, out: tempDir(), ...fakeSteps() });
    assert.equal(result.code, 2);
    assert.deepEqual(lines, ["Signing keys are not in the environment; nothing was signed"]);
  } finally {
    console.log = original;
  }
});

test("the release signs with the environment keys and copies the signed package", async () => {
  const out = tempDir();
  mkdirSync(join(root, "web-ext-artifacts"), { recursive: true });
  let signParams = null;
  const steps = fakeSteps({
    sign: async (params) => {
      signParams = params;
      writeFileSync(join(params.artifactsDir, "signed.xpi"), "signed-package");
    },
  });
  const result = await release({ env: { ...ENV, AMO_JWT_ISSUER: "issuer", AMO_JWT_SECRET: "secret" }, dryRun: false, out, ...steps });

  assert.equal(result.code, 0);
  assert.equal(signParams.channel, "unlisted");
  assert.equal(signParams.apiKey, "issuer");
  assert.equal(signParams.apiSecret, "secret");
  assert.equal(signParams.approvalTimeout, 900000);
  assert.equal(readFileSync(join(out, `u-tubot-${VERSION}.xpi`), "utf8"), "signed-package");
});

test("the release refuses a lint with errors", async () => {
  await assert.rejects(() => release({ env: ENV, dryRun: true, out: tempDir(), ...fakeSteps({ lint: async () => ({ errorCount: 1 }) }) }), /1 error/);
});

test("publish copies the package first and updates.json last through temporary names", () => {
  const dir = tempDir();
  const source = tempDir();
  writeFileSync(join(source, "u-tubot-0.1.0.xpi"), "package");
  writeFileSync(join(source, "SHA256SUMS"), "sums");
  writeFileSync(join(source, "updates.json"), "{}");

  publishFiles({
    publishDir: join(dir, "pub"),
    packageFile: join(source, "u-tubot-0.1.0.xpi"),
    sumsFile: join(source, "SHA256SUMS"),
    updatesFile: join(source, "updates.json"),
  });

  assert.deepEqual(readdirSync(join(dir, "pub")).sort(), ["SHA256SUMS", "u-tubot-0.1.0.xpi", "updates.json"]);
});

test("publish keeps the newest five packages", () => {
  const dir = tempDir();
  const pub = join(dir, "pub");
  mkdirSync(pub, { recursive: true });

  for (let i = 1; i <= 7; i += 1) {
    const file = join(pub, `u-tubot-0.0.${i}.xpi`);
    writeFileSync(file, "old");
    const when = new Date(2026, 1, i).getTime() / 1000;
    utimesSync(file, when, when);
  }

  const source = tempDir();
  writeFileSync(join(source, "u-tubot-0.1.0.xpi"), "package");
  writeFileSync(join(source, "SHA256SUMS"), "sums");
  writeFileSync(join(source, "updates.json"), "{}");

  publishFiles({
    publishDir: pub,
    packageFile: join(source, "u-tubot-0.1.0.xpi"),
    sumsFile: join(source, "SHA256SUMS"),
    updatesFile: join(source, "updates.json"),
  });

  const kept = readdirSync(pub).filter((name) => name.endsWith(".xpi")).sort();
  assert.equal(kept.length, 5);
  assert.equal(kept.includes("u-tubot-0.1.0.xpi"), true);
  assert.equal(kept.includes("u-tubot-0.0.1.xpi"), false);
  assert.equal(kept.includes("u-tubot-0.0.2.xpi"), false);

  rmSync(dir, { recursive: true, force: true });
});