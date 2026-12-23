/**
 * release.mjs: builds the signed unlisted Firefox package and its update files.
 *
 *   node scripts/release.mjs --dry-run [--out DIR]
 *   node scripts/release.mjs [--out DIR] [--publish-dir DIR]
 *
 * Reads extension/version; refuses when UTUBOT_EXT_UPDATE_URL is missing (the update address comes from the
 * environment, never from a constant in the tree). Builds firefox-unlisted, runs web-ext lint (0 errors), and without
 * --dry-run signs with the web-ext library's sign command (channel unlisted) taking the keys from AMO_JWT_ISSUER and
 * AMO_JWT_SECRET in the environment only. Writes u-tubot-<version>.xpi, SHA256SUMS and updates.json into --out
 * (default release/). With --publish-dir copies the package first and updates.json last, each through a temporary
 * name and a rename, keeping the newest five packages. With --dry-run the unsigned zip stands in for the package and
 * nothing is sent anywhere. Missing signing keys without --dry-run end with exit code 2 and one line:
 * "Signing keys are not in the environment; nothing was signed".
 */
import { createHash } from "node:crypto";
import { cpSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));

export const PACKAGE_NAME = (version) => `u-tubot-${version}.xpi`;
export const KEEP_PACKAGES = 5;

export function parseArgs(argv) {
  const options = { dryRun: false, out: join(root, "release"), publishDir: null };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];

    if (arg === "--dry-run") {
      options.dryRun = true;
    } else if (arg === "--out" || arg === "--publish-dir") {
      const value = argv[i + 1];

      if (!value || value.startsWith("--")) {
        throw new Error(`${arg} needs a directory`);
      }

      if (arg === "--out") {
        options.out = value;
      } else {
        options.publishDir = value;
      }

      i += 1;
    } else {
      throw new Error(`usage: node scripts/release.mjs [--dry-run] [--out DIR] [--publish-dir DIR], got ${arg}`);
    }
  }

  return options;
}

export function readVersion() {
  const version = readFileSync(join(root, "version"), "utf8").trim();

  if (!/^\d+\.\d+\.\d+$/.test(version)) {
    throw new Error(`extension/version is not a plain X.Y.Z version: ${JSON.stringify(version)}`);
  }

  return version;
}

export function updateAddress(env) {
  const value = env.UTUBOT_EXT_UPDATE_URL?.trim();

  if (!value) {
    return null;
  }

  let url;

  try {
    url = new URL(value);
  } catch {
    throw new Error("UTUBOT_EXT_UPDATE_URL is not a valid URL");
  }

  if (url.protocol !== "https:") {
    throw new Error("UTUBOT_EXT_UPDATE_URL must be an https URL");
  }

  return value;
}

export function signingKeys(env) {
  const issuer = env.AMO_JWT_ISSUER?.trim();
  const secret = env.AMO_JWT_SECRET?.trim();

  if (!issuer || !secret) {
    return null;
  }

  return { issuer, secret };
}

export function sha256Hex(filePath) {
  return createHash("sha256").update(readFileSync(filePath)).digest("hex");
}

export function updateLinkFor(updateUrl, fileName) {
  if (!updateUrl.endsWith("updates.json")) {
    throw new Error(`UTUBOT_EXT_UPDATE_URL does not end with updates.json: ${updateUrl}`);
  }

  return updateUrl.slice(0, -"updates.json".length) + fileName;
}

export function buildUpdatesJson({ id, version, updateLink, updateHash, strictMinVersion }) {
  return {
    addons: {
      [id]: {
        updates: [
          {
            version,
            update_link: updateLink,
            update_hash: `sha256:${updateHash}`,
            applications: {
              gecko: { strict_min_version: strictMinVersion },
            },
          },
        ],
      },
    },
  };
}

export function publishFiles({ publishDir, packageFile, sumsFile, updatesFile }) {
  mkdirSync(publishDir, { recursive: true });

  const staged = [];

  try {
    for (const source of [packageFile, sumsFile]) {
      const name = source.split("/").pop();
      const tempName = join(publishDir, `.${name}.tmp-${process.pid}`);
      cpSync(source, tempName);
      renameSync(tempName, join(publishDir, name));
      staged.push(name);
    }

    const updatesTemp = join(publishDir, `.updates.json.tmp-${process.pid}`);
    cpSync(updatesFile, updatesTemp);
    renameSync(updatesTemp, join(publishDir, "updates.json"));
    staged.push("updates.json");
  } catch (error) {
    for (const name of staged) {
      rmSync(join(publishDir, name), { force: true });
    }

    throw error;
  }

  const packages = readdirSync(publishDir)
    .filter((name) => /^u-tubot-\d+\.\d+\.\d+\.xpi$/.test(name))
    .map((name) => ({ name, mtimeMs: statSync(join(publishDir, name)).mtimeMs }))
    .sort((a, b) => b.mtimeMs - a.mtimeMs);

  for (const stale of packages.slice(KEEP_PACKAGES)) {
    rmSync(join(publishDir, stale.name), { force: true });
  }
}

export async function release({ env = process.env, dryRun = false, out, publishDir = null, buildVariant, lint, sign, makePackage } = {}) {
  const version = readVersion();
  const updateUrl = updateAddress(env);

  if (!updateUrl) {
    throw new Error("UTUBOT_EXT_UPDATE_URL is not set; the release needs the update address");
  }

  const keys = signingKeys(env);

  if (!keys && !dryRun) {
    console.log("Signing keys are not in the environment; nothing was signed");
    return { code: 2, version };
  }

  mkdirSync(out, { recursive: true });

  const builtDir = await buildVariant("firefox-unlisted");
  const lintResult = await lint(builtDir);

  if (lintResult.errorCount > 0) {
    throw new Error(`web-ext lint found ${lintResult.errorCount} error(s)`);
  }

  const fileName = PACKAGE_NAME(version);
  const packageFile = join(out, fileName);

  if (dryRun) {
    await makePackage(builtDir, packageFile);
  } else {
    const artifactsDir = join(root, "web-ext-artifacts");
    rmSync(artifactsDir, { recursive: true, force: true });
    mkdirSync(artifactsDir, { recursive: true });
    await sign({ sourceDir: builtDir, channel: "unlisted", apiKey: keys.issuer, apiSecret: keys.secret, artifactsDir, approvalTimeout: 900000 });
    const signed = readdirSync(artifactsDir).filter((name) => name.endsWith(".xpi")).map((name) => join(artifactsDir, name));

    if (signed.length !== 1) {
      throw new Error(`web-ext sign left ${signed.length} .xpi files in web-ext-artifacts`);
    }

    cpSync(signed[0], packageFile);
  }

  const updateHash = sha256Hex(packageFile);
  writeFileSync(join(out, "SHA256SUMS"), `${updateHash}  ${fileName}\n`);

  const manifest = JSON.parse(readFileSync(join(builtDir, "manifest.json"), "utf8"));
  const id = manifest.browser_specific_settings.gecko.id;
  const strictMinVersion = manifest.browser_specific_settings.gecko.strict_min_version;
  const updatesFile = join(out, "updates.json");
  writeFileSync(updatesFile, JSON.stringify(buildUpdatesJson({ id, version, updateLink: updateLinkFor(updateUrl, fileName), updateHash, strictMinVersion }), null, 2) + "\n");

  if (publishDir) {
    publishFiles({ publishDir, packageFile, sumsFile: join(out, "SHA256SUMS"), updatesFile });
  }

  console.log(`${dryRun ? "dry run" : "release"} ${version}: ${packageFile}, SHA256SUMS, updates.json`);
  return { code: 0, version, packageFile };
}

async function buildZip(sourceDir, targetFile) {
  const { execFileSync } = await import("node:child_process");
  execFileSync("zip", ["-qr", resolve(targetFile), "."], { cwd: sourceDir, stdio: "pipe" });
}

export async function zipPackage(builtDir, packageFile) {
  await buildZip(builtDir, packageFile);
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const webExt = await import("web-ext");
  const { buildVariant } = await import("../build.mjs");
  const result = await release({
    env: process.env,
    dryRun: options.dryRun,
    out: options.out,
    publishDir: options.publishDir,
    buildVariant,
    lint: (sourceDir) => webExt.cmd.lint({ sourceDir, selfHosted: true }, { shouldExitProgram: false }),
    sign: (params) => webExt.cmd.sign(params, { shouldExitProgram: false }),
    makePackage: zipPackage,
  });

  if (result.code !== 0) {
    process.exitCode = result.code;
  }
}

if (process.argv[1] && import.meta.url === new URL(`file://${process.argv[1]}`).href) {
  await main();
}