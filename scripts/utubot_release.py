#!/usr/bin/env python3
"""Helpers of the u-tubot release workflow (.github/workflows/utubot-release.yml). Standard library only.

next-version  print the next version of a series from the existing release versions
cert          print the SHA-256 of an APK's signing certificate (nothing when apksigner cannot say)
manifest      write release.json and SHA256SUMS for the APKs in a directory
notes         write the release notes and the lines file beside them; never fails, a release is not held back by its notes
rewrite-notes optional: rewrite the bodies of existing releases in the short form (dry run unless --apply)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parents[1] / "ai-backend" / "src" / "utubot" / "releasenotes.py"
_spec = importlib.util.spec_from_file_location("utubot_releasenotes", RULES_PATH)
RELEASENOTES = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = RELEASENOTES  # the dataclasses of the file resolve their module by name
_spec.loader.exec_module(RELEASENOTES)  # the same rules as the backend's deploy notes

APPLICATION_ID = "dev.utubot.tv"
PHONE_APPLICATION_ID = "dev.utubot.phone"
APK_NAME_RE = re.compile(r"^u-tubot_(?P<version>\d+\.\d+\.\d+)_(?P<abi>[a-z0-9_-]+)\.apk$")
PHONE_APK_NAME_RE = re.compile(r"^utubot-phone-(?P<version>\d+\.\d+\.\d+)\.apk$")
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
SERIES_RE = re.compile(r"^\d+\.\d+$")
BADGING_RE = re.compile(
    r"package: name='(?P<name>[^']+)' versionCode='(?P<code>\d+)' versionName='(?P<version>[^']*)'"
)
BULLET_RE = re.compile(r"^\s*[-*]\s+(\S.*)$")
CERT_RE = re.compile(r"certificate SHA-256 digest: ([0-9a-fA-F]{64})")
ABI_ORDER = ("arm64-v8a", "armeabi-v7a", "x86_64", "x86", "universal")
RELEASE_MANIFEST = "release.json"
CHECKSUMS = "SHA256SUMS"
MANIFEST_SCHEMA = 1
HASH_CHUNK_BYTES = 1 << 20
TOOL_TIMEOUT_S = 120
GH_TIMEOUT_S = 60
MAX_CHANGELOG_LINES = 20
NOTES_FALLBACK = RELEASENOTES.MAINTENANCE_ONLY
COMPARE_PAGE_COMMITS = 250  # the largest page GitHub gives
# The environment the release page's links come from; unset, a line shows its pull request and task as plain text.
PR_URL_BASE_ENV = "UTUBOT_PR_URL_BASE"
TASK_URL_BASE_ENV = "UTUBOT_TASK_URL_BASE"
LINES_FILE_SUFFIX = ".lines.json"
# The compare answer is read in one go: the totals for the cut warning, the messages newest first, merge commits out.
COMPARE_TOTAL_JQ = ".total_commits"
COMPARE_GOT_JQ = ".commits | length"
COMPARE_KEPT_JQ = '[.commits[] | select(.commit.message | startswith("Merge ") | not)] | reverse'
COMPARE_MESSAGES_JQ = f"{COMPARE_KEPT_JQ} | map(.commit.message)"
COMPARE_SHAS_JQ = f"{COMPARE_KEPT_JQ} | map(.sha)"
COMPARE_JQ = (
    f"{{total: ({COMPARE_TOTAL_JQ}), got: ({COMPARE_GOT_JQ}), messages: ({COMPARE_MESSAGES_JQ}), "
    f"shas: ({COMPARE_SHAS_JQ})}}"
)
# A single commit answer lists at most this many files; a commit at the limit has an unknown file list.
COMMIT_FILES_LIMIT = 300
COMMIT_FILES_JQ = "[.files[] | .filename, (.previous_filename // empty)]"


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = VERSION_RE.match(text.strip())
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def known_versions(lines: list[str]) -> list[tuple[int, int, int]]:
    return sorted(v for v in (parse_version(line) for line in lines) if v)


def next_version(series: str, existing: list[str]) -> str:
    """<series>.<highest patch of the series + 1>, refused when it would not be newer than every existing release."""
    if not SERIES_RE.match(series):
        raise ValueError(f"utubot.version must hold <major>.<minor>, found {series!r}")
    major, minor = (int(part) for part in series.split("."))
    versions = known_versions(existing)
    patches = [v[2] for v in versions if v[:2] == (major, minor)]
    candidate = (major, minor, max(patches) + 1 if patches else 0)
    if versions and candidate <= versions[-1]:
        newest = ".".join(map(str, versions[-1]))
        raise ValueError(
            f"series {series} would give {'.'.join(map(str, candidate))}, not newer than the release {newest}"
        )
    return ".".join(map(str, candidate))


def previous_version(version: str, existing: list[str]) -> str | None:
    current = parse_version(version)
    older = [v for v in known_versions(existing) if current and v < current]
    return ".".join(map(str, older[-1])) if older else None


def _run(argv: list[str]) -> str:
    done = subprocess.run(argv, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=True)
    return done.stdout + done.stderr


def apk_badging(aapt2: str, apk: Path) -> tuple[str, int, str]:
    out = subprocess.run(
        [aapt2, "dump", "badging", str(apk)],
        capture_output=True,
        text=True,
        timeout=TOOL_TIMEOUT_S,
        check=True,
    ).stdout
    match = BADGING_RE.search(out)
    if not match:
        raise ValueError(f"no package line in the badging of {apk.name}")
    return match["name"], int(match["code"]), match["version"]


def signing_cert(apksigner: str, apk: Path) -> str | None:
    """SHA-256 of the signing certificate, or None when apksigner cannot say."""
    try:
        match = CERT_RE.search(_run([apksigner, "verify", "--print-certs", str(apk)]))
    except (OSError, subprocess.SubprocessError):
        return None
    return match[1].lower() if match else None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def bullets(text: str) -> list[str]:
    """The "- " / "* " items of a Markdown text; indented continuation lines are joined to their item."""
    items: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        match = BULLET_RE.match(line)
        if match:
            current = [match[1].strip()]
            items.append(current)
        elif current is not None and line.strip() and line[0].isspace():
            current.append(line.strip())
        else:
            current = None
    return [" ".join(parts) for parts in items][:MAX_CHANGELOG_LINES]


def phone_apk_name(version: str) -> str:
    """The name of a release's phone APK: the one `phone-install` and the phone feed look for."""
    return f"utubot-phone-{version}.apk"


def _phone_apk(directory: Path, version: str, aapt2: str) -> dict | None:
    """The phone APK of this release when it is there, checked the way the TV's are: same version, phone package."""
    apk = directory / phone_apk_name(version)
    if not apk.is_file():
        return None
    package, _code, apk_version = apk_badging(aapt2, apk)
    if package != PHONE_APPLICATION_ID or apk_version != version:
        raise ValueError(
            f"{apk.name} is {package} {apk_version}, expected {PHONE_APPLICATION_ID} {version}"
        )
    return {"file": apk.name, "sha256": file_sha256(apk), "size": apk.stat().st_size}


def build_manifest(
    directory: Path,
    tag: str,
    version: str,
    aapt2: str,
    changelog: list[str],
    cert: str | None,
    sources: list[dict] | None = None,
) -> dict:
    apks = sorted(directory.glob("u-tubot_*.apk"))
    if not apks:
        raise ValueError(f"no u-tubot_*.apk in {directory}")
    files: dict[str, dict] = {}
    codes: set[int] = set()
    for apk in apks:
        match = APK_NAME_RE.match(apk.name)
        if not match or match["version"] != version:
            raise ValueError(f"{apk.name} does not look like u-tubot_{version}_<abi>.apk")
        package, code, apk_version = apk_badging(aapt2, apk)
        if package != APPLICATION_ID or apk_version != version:
            raise ValueError(
                f"{apk.name} is {package} {apk_version}, expected {APPLICATION_ID} {version}"
            )
        codes.add(code)
        files[match["abi"]] = {
            "file": apk.name,
            "sha256": file_sha256(apk),
            "size": apk.stat().st_size,
        }
    if len(codes) != 1:
        raise ValueError(f"the APKs disagree on versionCode: {sorted(codes)}")
    abis = [abi for abi in ABI_ORDER if abi in files] + sorted(set(files) - set(ABI_ORDER))
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "tag": tag,
        "version_name": version,
        "version_code": codes.pop(),
        "abis": abis,
        "files": {abi: files[abi] for abi in abis},
        "changelog": changelog,
    }
    if sources is not None:
        manifest["changelog_sources"] = sources
    if cert:
        manifest["signing_cert_sha256"] = cert
    phone = _phone_apk(directory, version, aapt2)
    if phone is not None:
        manifest["phone"] = phone
    return manifest


def write_checksums(directory: Path, manifest: dict) -> None:
    metas = [*manifest["files"].values(), *([manifest["phone"]] if manifest.get("phone") else [])]
    lines = [f"{meta['sha256']}  {meta['file']}\n" for meta in metas]
    (directory / CHECKSUMS).write_text(
        "".join(sorted(lines, key=lambda line: line.split("  ", 1)[1]))
    )


def gh_api(path: str, jq: str) -> str:
    done = subprocess.run(
        ["gh", "api", path, "--jq", jq],
        capture_output=True,
        text=True,
        timeout=GH_TIMEOUT_S,
        check=True,
    )
    return done.stdout.strip()


def commit_messages(repo: str, previous_tag: str | None, sha: str) -> list[str]:
    return [message for message, _sha in commit_log(repo, previous_tag, sha)]


def commit_log(repo: str, previous_tag: str | None, sha: str) -> list[tuple[str, str | None]]:
    """(message, sha) of every commit since the previous release, see `commit_messages`; the sha is None when the answer
    carries none.

    The full message (subject and body) of every commit since the previous release, newest first; merge commits left out.

    The compare answer is asked for one full page; when its `total_commits` is larger than the commits that came, the
    page was cut and the notes may miss lines, so the run warns with both numbers (not silent)."""
    if not previous_tag:
        return []
    answer = json.loads(
        gh_api(
            f"repos/{repo}/compare/{previous_tag}...{sha}?per_page={COMPARE_PAGE_COMMITS}",
            COMPARE_JQ,
        )
    )
    if not isinstance(answer, dict):
        raise ValueError(f"the compare answer is not an object: {type(answer).__name__}")
    total, got = answer.get("total", 0), answer.get("got", 0)
    if total > got:
        print(
            f"::warning::the compare answer holds {total} commits but {got} came; "
            "the release notes may miss lines"
        )
    messages = answer.get("messages", [])
    shas = answer.get("shas", [])
    if len(shas) != len(messages):
        shas = [None] * len(messages)
    return [(message, found) for message, found in zip(messages, shas, strict=True) if message.strip()]


def _fetch_commit_files(repo: str, sha: str) -> list[str]:
    """The files one commit changed; raises when the answer cannot be read."""
    names = json.loads(gh_api(f"repos/{repo}/commits/{sha}", COMMIT_FILES_JQ))
    if not isinstance(names, list):
        raise ValueError("the files answer is not a list")
    return [str(name) for name in names]


def commit_files_batch(repo: str, shas: list[str | None]) -> list[list[str] | None]:
    """The files of every commit, in order; None where they cannot be listed (the commit is then judged by its
    message alone). After the first failed fetch the remaining commits are not asked again: one failure means the
    API is down or refusing, and asking per remaining commit only burns the rate limit."""
    out: list[list[str] | None] = []
    failed = False
    for sha in shas:
        files = None
        if sha and not failed:
            try:
                names = _fetch_commit_files(repo, sha)
                files = None if len(names) >= COMMIT_FILES_LIMIT else names
            except (OSError, subprocess.SubprocessError, ValueError):
                failed = True
        out.append(files)
    return out


def _url_base(env_name: str) -> str:
    return (os.environ.get(env_name) or "").strip().rstrip("/")


def pr_url(pr: int | None) -> str | None:
    """The https address of a pull request, from `UTUBOT_PR_URL_BASE`; None when the variable is not set. Never a
    GitHub link: the `PR:` line of a squash body holds a LAN address over plain http, which a phone off the home
    network cannot open and the web page refuses."""
    base = _url_base(PR_URL_BASE_ENV)
    return f"{base}/{pr}" if base and pr else None


def line_text(line: RELEASENOTES.Line) -> str:
    """One notes line as it reads on the release page: the plain sentence, then its source — the pull request and the
    task key, each a markdown link when the environment gives its base, plain text when it does not."""
    source: list[str] = []
    if line.pr:
        url = pr_url(line.pr)
        source.append(f"[PR {line.pr}]({url})" if url else f"PR {line.pr}")
    if line.task:
        base = _url_base(TASK_URL_BASE_ENV)
        source.append(f"[{line.task}]({base}/{line.task})" if base else line.task)
    text = RELEASENOTES.plain_line(line)
    return f"{text} ({', '.join(source)})" if source else text


def note_lines(
    messages: list[str], files: list[list[str] | None] | None = None
) -> list[RELEASENOTES.Line]:
    """The notes lines of a release's commit messages, grouped; a commit with two `Changelog:` lines warns and uses the
    first. `files` (parallel to the messages) are the files each commit changed: a commit that changed only internal
    files gives no line. The log names every pull request that has none, with the reason."""
    lines: list[RELEASENOTES.Line] = []
    for index, message in enumerate(messages):
        if len(RELEASENOTES.parse_changelog_lines(message)) > 1:
            print("::warning::a commit carries more than one Changelog line; the first is used")
        paths = files[index] if files and index < len(files) else None
        line, reason = RELEASENOTES.explain(message, paths)
        if line is not None:
            lines.append(line)
        elif not RELEASENOTES.fix_round(message.partition("\n")[0]):
            subject = message.partition("\n")[0].strip()
            print(f"::notice::no release line for {subject}: {reason}")
    return RELEASENOTES.grouped(lines)


def release_notes(
    repo: str, version: str, sha: str, existing: list[str], cert: str | None
) -> str:
    """The notes body; `release_notes_with_lines` also gives the lines it renders, for the sources file of `cmd_manifest`."""
    return release_notes_with_lines(repo, version, sha, existing, cert)[0]


def release_notes_with_lines(
    repo: str, version: str, sha: str, existing: list[str], cert: str | None
) -> tuple[str, list[RELEASENOTES.Line]]:
    previous = previous_version(version, existing)
    previous_tag = f"utubot-v{previous}" if previous else None
    lines: list[RELEASENOTES.Line] = []
    try:
        log = commit_log(repo, previous_tag, sha)
        lines = note_lines(
            [message for message, _ in log],
            commit_files_batch(repo, [found for _, found in log]),
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"::warning::commit log unavailable: {exc}")
    parts = ["\n".join(f"- {line_text(line)}" for line in lines) or NOTES_FALLBACK]
    if cert:
        parts.append(f"Signing certificate SHA-256: `{cert}`")
    if previous_tag:
        parts.append(
            f"Full changelog: https://github.com/{repo}/compare/{previous_tag}...utubot-v{version}"
        )
    return "\n\n".join(parts) + "\n", lines


def rewrite_notes(repo: str, apply: bool) -> int:
    """Rewrite the bullet list of every existing u·tubot release body; the certificate and compare lines stay."""
    tags = sorted(
        gh_api(f"repos/{repo}/releases?per_page=100", ".[].tag_name").splitlines(),
        key=lambda tag: parse_version(tag.removeprefix("utubot-v")) or (0, 0, 0),
    )
    tags = [tag for tag in tags if parse_version(tag.removeprefix("utubot-v"))]
    changed = 0
    for index, tag in enumerate(tags):
        previous = tags[index - 1] if index else None
        body = gh_api(f"repos/{repo}/releases/tags/{tag}", ".body // empty")
        kept = [line for line in body.splitlines() if line.strip() and not BULLET_RE.match(line)]
        kept = [line for line in kept if not line.startswith(("  ", "\t"))]
        kept = [line for line in kept if line != "See CHANGELOG.md."]
        lines = RELEASENOTES.normalize(bullets(body))
        head = "\n".join(f"- {line}" for line in lines) or NOTES_FALLBACK
        fresh = "\n\n".join([head, *kept]) + "\n"
        if previous is None or fresh.strip() == body.strip():
            continue
        changed += 1
        print(f"{tag}: {len(bullets(body))} lines -> {len(lines)}")
        if apply:
            subprocess.run(
                ["gh", "release", "edit", tag, "--repo", repo, "--notes", fresh],
                check=True,
                timeout=GH_TIMEOUT_S,
            )
    print(f"{changed} release bodies {'rewritten' if apply else 'would change (use --apply)'}")
    return 0


def cmd_rewrite_notes(args: argparse.Namespace) -> int:
    return rewrite_notes(args.repo, args.apply)


def read_lines(path: str) -> list[str]:
    return Path(path).read_text().splitlines() if path != "-" else sys.stdin.read().splitlines()


def cmd_next_version(args: argparse.Namespace) -> int:
    try:
        print(next_version(args.series.strip(), read_lines(args.tags)))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_cert(args: argparse.Namespace) -> int:
    print(signing_cert(args.apksigner, Path(args.apk)) or "")
    return 0


def read_lines_payload(path: Path) -> dict | None:
    """The lines file `cmd_notes` wrote beside the notes; None when it is missing, with a warning when it does not parse."""
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"::warning::the lines file {path} does not parse: {exc}")
        return None
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("lines"), list)
        or not isinstance(payload.get("sources"), list)
    ):
        print(f"::warning::the lines file {path} does not parse")
        return None
    return payload


def cmd_manifest(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    notes = Path(args.notes)
    lines_path = Path(args.lines) if args.lines else Path(f"{args.notes}{LINES_FILE_SUFFIX}")
    changelog: list[str] = []
    sources: list[dict] | None = None
    payload = read_lines_payload(lines_path)
    if payload is not None:
        changelog, sources = payload["lines"], payload["sources"]
    elif notes.is_file():
        changelog = bullets(notes.read_text(encoding="utf-8"))
    if len(changelog) > MAX_CHANGELOG_LINES:
        cut = len(changelog) - MAX_CHANGELOG_LINES
        print(
            f"::warning::the changelog has {len(changelog)} lines; release.json keeps the first "
            f"{MAX_CHANGELOG_LINES}, {cut} cut"
        )
        changelog = changelog[:MAX_CHANGELOG_LINES]
        if sources is not None:
            sources = sources[:MAX_CHANGELOG_LINES]
    try:
        manifest = build_manifest(
            directory,
            args.tag,
            args.version,
            args.aapt2,
            changelog,
            args.cert or None,
            sources,
        )
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    (directory / RELEASE_MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")
    write_checksums(directory, manifest)
    print(
        f"{manifest['version_name']} versionCode {manifest['version_code']}: {', '.join(manifest['abis'])}"
    )
    return 0


def cmd_notes(args: argparse.Namespace) -> int:
    text = NOTES_FALLBACK + "\n"
    lines: list[RELEASENOTES.Line] = []
    try:
        text, lines = release_notes_with_lines(
            args.repo,
            args.version,
            args.sha,
            read_lines(args.tags),
            args.cert or None,
        )
    except Exception as exc:  # the notes must never stop a release
        print(f"::warning::release notes fell back to a stub: {exc}")
        Path(args.out).write_text(text, encoding="utf-8")
        return 0
    Path(args.out).write_text(text, encoding="utf-8")
    payload = {
        "lines": [RELEASENOTES.plain_line(line) for line in lines],
        "sources": [
            {"pr": line.pr, "task": line.task, "pr_url": pr_url(line.pr)} for line in lines
        ],
    }
    Path(f"{args.out}{LINES_FILE_SUFFIX}").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    nxt = sub.add_parser("next-version")
    nxt.add_argument("--series", required=True, help="major.minor, the content of utubot.version")
    nxt.add_argument(
        "--tags",
        default="-",
        help="file of existing release versions, one per line (default stdin)",
    )
    nxt.set_defaults(func=cmd_next_version)
    cert = sub.add_parser("cert")
    cert.add_argument("--apksigner", required=True)
    cert.add_argument("apk")
    cert.set_defaults(func=cmd_cert)
    man = sub.add_parser("manifest")
    man.add_argument("--dir", required=True, help="directory holding u-tubot_<version>_<abi>.apk")
    man.add_argument("--tag", required=True)
    man.add_argument("--version", required=True)
    man.add_argument("--aapt2", required=True)
    man.add_argument("--cert", help="signing certificate SHA-256 to record")
    man.add_argument(
        "--notes", required=True, help="notes file whose bullet lines become the changelog"
    )
    man.add_argument(
        "--lines",
        help="the lines file cmd_notes wrote beside the notes (default: the notes path plus .lines.json)",
    )
    man.set_defaults(func=cmd_manifest)
    notes = sub.add_parser("notes")
    notes.add_argument("--repo", required=True)
    notes.add_argument("--version", required=True)
    notes.add_argument("--sha", required=True)
    notes.add_argument(
        "--tags", required=True, help="file of existing release versions, one per line"
    )
    notes.add_argument("--cert", help="signing certificate SHA-256 to print in the notes")
    notes.add_argument("--out", required=True)
    notes.set_defaults(func=cmd_notes)
    rewrite = sub.add_parser("rewrite-notes")
    rewrite.add_argument("--repo", required=True)
    rewrite.add_argument("--apply", action="store_true", help="edit the releases (default: dry run)")
    rewrite.set_defaults(func=cmd_rewrite_notes)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
