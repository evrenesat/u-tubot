/**
 * release.mjs: one release of the `firefox-unlisted` build, from the version file to a published
 * update.
 *
 *   node scripts/release.mjs [--dry-run] [--out DIR] [--publish-dir DIR]
 *
 * It reads `version`, refuses to run without `UTUBOT_EXT_UPDATE_URL` (the owner's own update
 * address, an https URL), builds the variant, lints it with web-ext (0 errors) and, unless
 * `--dry-run`, signs it with the web-ext library on the `unlisted` channel with the keys from
 * `AMO_JWT_ISSUER` and `AMO_JWT_SECRET` in the environment (never an argument, never a file, never
 * printed) and a 15 minute approval timeout. The package is named `u-tubot-<version>.xpi` and the
 * out directory gets `SHA256SUMS` and `updates.json`. With `--publish-dir` the package is copied
 * first and `updates.json` last, each through a temporary name and a rename, and the five newest
 * packages are kept. A dry run puts the unsigned zip in place of the package and sends nothing.
 */
import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import webExt from "web-ext";

import { buildVariant, updateUrlFromEnvironment, UPDATE_URL_VARIABLE } from "../build.mjs";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const usage = "usage: node scripts/release.mjs [--dry-run] [--out DIR] [--publish-dir DIR]";
const packagePrefix = "u-tubot";
const keepPackages = 5;
const approvalTimeout = 15 * 60 * 1000;
const signingNotice = "Signing keys are not in the environment; nothing was signed";

export function parseArgs(argv) {
  const options = { dryRun: false, out: "release", publishDir: null };

  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];

    if (argument === "--dry-run") {
      options.dryRun = true;
    } else if (argument === "--out" || argument === "--publish-dir") {
      const value = argv[index + 1];

      if (!value || value.startsWith("--")) {
        throw new Error(usage);
      }

      if (argument === "--out") {
        options.out = value;
      } else {
        options.publishDir = value;
      }

      index += 1;
    } else {
      throw new Error(usage);
    }
  }

  return options;
}

export function packageName(version) {
  return `${packagePrefix}-${version}.xpi`;
}

export function updateLink(updateUrl, fileName) {
  return `${updateUrl.slice(0, updateUrl.lastIndexOf("/") + 1)}${fileName}`;
}

export function updatesDocument({ id, version, link, hash, strictMinVersion }) {
  return {
    addons: {
      [id]: {
        updates: [
          {
            version,
            update_link: link,
            update_hash: `sha256:${hash}`,
            applications: { gecko: { strict_min_version: strictMinVersion } },
          },
        ],
      },
    },
  };
}

export function sha256File(path) {
  return createHash("sha256").update(readFileSync(path)).digest("hex");
}

export function signingKeys(env) {
  const issuer = (env.AMO_JWT_ISSUER ?? "").trim();
  const secret = (env.AMO_JWT_SECRET ?? "").trim();

  return issuer && secret ? { issuer, secret } : null;
}

export function publishAtomically(sourcePath, targetDir, fileName) {
  mkdirSync(targetDir, { recursive: true });

  const temporary = join(targetDir, `.${fileName}.${process.pid}.tmp`);

  copyFileSync(sourcePath, temporary);
  renameSync(temporary, join(targetDir, fileName));
}

export function prunePackages(publishDir, keep = keepPackages) {
  const packages = readdirSync(publishDir)
    .filter((name) => name.startsWith(`${packagePrefix}-`) && name.endsWith(".xpi"))
    .map((name) => ({ name, modified: statSync(join(publishDir, name)).mtimeMs }))
    .sort((left, right) => right.modified - left.modified || left.name.localeCompare(right.name));
  const dropped = packages.slice(keep);

  for (const entry of dropped) {
    rmSync(join(publishDir, entry.name), { force: true });
  }

  return dropped.map((entry) => entry.name);
}

async function packagePath(options, distDir, workDir, keys) {
  if (options.dryRun) {
    const built = await webExt.cmd.build(
      { sourceDir: distDir, artifactsDir: workDir, overwriteDest: true, filename: `${packagePrefix}-{version}.xpi` },
      { showReadyMessage: false },
    );

    return built.extensionPath;
  }

  const signed = await webExt.cmd.sign({
    sourceDir: distDir,
    artifactsDir: workDir,
    channel: "unlisted",
    apiKey: keys.issuer,
    apiSecret: keys.secret,
    approvalTimeout,
  });
  const [signedPath] = signed.downloadedFiles ?? [];

  if (!signedPath) {
    throw new Error("signing returned no file");
  }

  return signedPath;
}

export async function main(argv, env = process.env) {
  let options;

  try {
    options = parseArgs(argv);
  } catch (error) {
    console.error(error.message);
    return 1;
  }

  const version = readFileSync(join(root, "version"), "utf8").trim();
  const updateUrl = updateUrlFromEnvironment();

  if (!updateUrl) {
    console.error(`${UPDATE_URL_VARIABLE} is not set; a release needs the update address`);
    return 1;
  }

  const keys = options.dryRun ? null : signingKeys(env);

  if (!options.dryRun && !keys) {
    console.log(signingNotice);
    return 2;
  }

  const outDir = resolve(root, options.out);

  mkdirSync(outDir, { recursive: true });

  const workDir = mkdtempSync(join(outDir, ".work-"));

  try {
    const distDir = await buildVariant("firefox-unlisted");
    const lint = await webExt.cmd.lint({ sourceDir: distDir, selfHosted: true }, { shouldExitProgram: false });

    if (lint.errors.length > 0) {
      console.error(`web-ext lint found ${lint.errors.length} error(s)`);
      return 1;
    }

    const fileName = packageName(version);
    const packagePathIn = await packagePath(options, distDir, workDir, keys);
    const hash = sha256File(packagePathIn);

    renameSync(packagePathIn, join(outDir, fileName));

    const manifest = JSON.parse(readFileSync(join(distDir, "manifest.json"), "utf8"));
    const gecko = manifest.browser_specific_settings.gecko;

    writeFileSync(join(outDir, "SHA256SUMS"), `${hash}  ${fileName}\n`);
    writeFileSync(
      join(outDir, "updates.json"),
      JSON.stringify(
        updatesDocument({
          id: gecko.id,
          version,
          link: updateLink(updateUrl, fileName),
          hash,
          strictMinVersion: gecko.strict_min_version,
        }),
        null,
        2,
      ) + "\n",
    );

    if (options.publishDir) {
      const publishDir = resolve(root, options.publishDir);

      publishAtomically(join(outDir, fileName), publishDir, fileName);
      prunePackages(publishDir);
      publishAtomically(join(outDir, "updates.json"), publishDir, "updates.json");
    }

    console.log(`${options.dryRun ? "dry run" : "release"} ${fileName} (${version}) -> ${outDir}`);
    return 0;
  } finally {
    rmSync(workDir, { recursive: true, force: true });
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    process.exitCode = await main(process.argv.slice(2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}