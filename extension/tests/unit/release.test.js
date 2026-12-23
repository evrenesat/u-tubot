import assert from "node:assert/strict";
import { mkdtempSync, readdirSync, readFileSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import {
  main,
  parseArgs,
  packageName,
  prunePackages,
  publishAtomically,
  sha256File,
  signingKeys,
  updateLink,
  updatesDocument,
} from "../../scripts/release.mjs";

const VERSION = readFileSync(new URL("../../version", import.meta.url), "utf8").trim();
const UPDATE_URL = "https://updates.example.invalid/ext/updates.json";

function withEnvironment(values, run) {
  const saved = new Map();

  for (const [name, value] of Object.entries(values)) {
    saved.set(name, process.env[name]);

    if (value === null) {
      delete process.env[name];
    } else {
      process.env[name] = value;
    }
  }

  try {
    return run();
  } finally {
    for (const [name, value] of saved) {
      if (value === undefined) {
        delete process.env[name];
      } else {
        process.env[name] = value;
      }
    }
  }
}

function temporaryDirectory(prefix) {
  return mkdtempSync(join(tmpdir(), prefix));
}

test("the release options are --dry-run, --out and --publish-dir", () => {
  assert.deepEqual(parseArgs([]), { dryRun: false, out: "release", publishDir: null });
  assert.deepEqual(parseArgs(["--dry-run", "--out", "release/dry", "--publish-dir", "release/publish"]), {
    dryRun: true,
    out: "release/dry",
    publishDir: "release/publish",
  });
  assert.throws(() => parseArgs(["--nope"]), /usage/);
  assert.throws(() => parseArgs(["--out"]), /usage/);
});

test("the package is named after the version", () => {
  assert.equal(packageName("1.2.3"), "u-tubot-1.2.3.xpi");
});

test("the update link replaces the file name of the update address", () => {
  assert.equal(updateLink(UPDATE_URL, "u-tubot-1.2.3.xpi"), "https://updates.example.invalid/ext/u-tubot-1.2.3.xpi");
  assert.equal(updateLink("https://updates.example.invalid/updates.json", "u-tubot-1.2.3.xpi"), "https://updates.example.invalid/u-tubot-1.2.3.xpi");
});

test("updates.json carries one update of the gecko add-on", () => {
  assert.deepEqual(updatesDocument({ id: "extension@utubot.dev", version: "1.2.3", link: "https://example.invalid/u-tubot-1.2.3.xpi", hash: "ab", strictMinVersion: "140.0" }), {
    addons: {
      "extension@utubot.dev": {
        updates: [
          {
            version: "1.2.3",
            update_link: "https://example.invalid/u-tubot-1.2.3.xpi",
            update_hash: "sha256:ab",
            applications: { gecko: { strict_min_version: "140.0" } },
          },
        ],
      },
    },
  });
});

test("the checksum is the SHA-256 of the package", () => {
  const dir = temporaryDirectory("utubot-release-");

  try {
    const path = join(dir, "package.xpi");

    writeFileSync(path, "u-tubot");
    assert.equal(sha256File(path), "4b3d6cd41ca55b7e6cd81eb6d1dfa1a9178362378bc2a399c81098a29ad27c0b");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the signing keys come from the environment only", () => {
  assert.deepEqual(withEnvironment({ AMO_JWT_ISSUER: "issuer", AMO_JWT_SECRET: "secret" }, () => signingKeys(process.env)), {
    issuer: "issuer",
    secret: "secret",
  });
  assert.equal(withEnvironment({ AMO_JWT_ISSUER: "issuer", AMO_JWT_SECRET: null }, () => signingKeys(process.env)), null);
  assert.equal(withEnvironment({ AMO_JWT_ISSUER: null, AMO_JWT_SECRET: null }, () => signingKeys(process.env)), null);
});

test("a published file lands through a temporary name and a rename", () => {
  const dir = temporaryDirectory("utubot-release-");

  try {
    const source = join(dir, "source.xpi");
    const published = join(dir, "published");

    writeFileSync(source, "u-tubot");
    publishAtomically(source, published, "u-tubot-1.2.3.xpi");
    assert.equal(readFileSync(join(published, "u-tubot-1.2.3.xpi"), "utf8"), "u-tubot");
    assert.deepEqual(readdirSync(published), ["u-tubot-1.2.3.xpi"]);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the five newest packages are kept", () => {
  const dir = temporaryDirectory("utubot-release-");

  try {
    const names = ["u-tubot-1.0.0.xpi", "u-tubot-1.0.1.xpi", "u-tubot-1.0.2.xpi", "u-tubot-1.0.3.xpi", "u-tubot-1.0.4.xpi", "u-tubot-1.0.5.xpi", "updates.json"];

    for (const [index, name] of names.entries()) {
      writeFileSync(join(dir, name), name);
      utimesSync(join(dir, name), new Date(1_700_000_000_000 + index * 1000), new Date(1_700_000_000_000 + index * 1000));
    }

    assert.deepEqual(prunePackages(dir), ["u-tubot-1.0.0.xpi"]);
    assert.deepEqual(readdirSync(dir).sort(), ["u-tubot-1.0.1.xpi", "u-tubot-1.0.2.xpi", "u-tubot-1.0.3.xpi", "u-tubot-1.0.4.xpi", "u-tubot-1.0.5.xpi", "updates.json"].sort());
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("a release refuses to run without the update address", async () => {
  const dir = temporaryDirectory("utubot-release-");

  try {
    const code = await withEnvironment({ UTUBOT_EXT_UPDATE_URL: null }, () => main(["--dry-run", "--out", dir]));

    assert.equal(code, 1);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("a release without the signing keys signs nothing and ends with 2", async () => {
  const dir = temporaryDirectory("utubot-release-");

  try {
    const code = await withEnvironment({ UTUBOT_EXT_UPDATE_URL: UPDATE_URL, AMO_JWT_ISSUER: null, AMO_JWT_SECRET: null }, () =>
      main(["--out", join(dir, "out")]),
    );

    assert.equal(code, 2);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the version file names the package of a dry run", () => {
  assert.match(packageName(VERSION), /^u-tubot-\d+\.\d+\.\d+\.xpi$/);
});