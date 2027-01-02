from __future__ import annotations

import argparse
import getpass
import json
import re
import sys
import time
from pathlib import Path

from . import appchannel, appsync, forge
from .auth import Auth, PairError, append_user, hash_token, new_token, set_user_prime
from .config import load_config
from .db import Database
from .media_archive import KIND_AUDIO, KIND_VIDEO, MediaArchive, MediaArchiveError, MediaArchiveFull
from .prompts import PromptError, validate_prompt_set
from .webauth import WebAuth


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    cfg = load_config(args.config)
    uvicorn.run(
        "utubot.app:app_factory",
        factory=True,
        host=args.host or cfg.server.host,
        port=args.port or cfg.server.port,
        timeout_keep_alive=cfg.server.keep_alive_s,
        # The app resolves client addresses itself ([security] trusted_proxies); uvicorn must not
        # replace the real peer, or the loopback check of the Tailscale sign-in never passes.
        proxy_headers=False,
    )
    return 0


def cmd_user_add(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    token = new_token()
    try:
        append_user(cfg.users_path, args.name, hash_token(token), admin=args.admin)
    except PairError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"user: {args.name}")
    print(f"token: {token}")
    print(f"hash stored in {cfg.users_path}; the token is not stored and cannot be shown again")
    return 0


def cmd_user_prime(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    if not set_user_prime(cfg.users_path, args.name, args.state == "on"):
        print(f"error: unknown user {args.name!r}", file=sys.stderr)
        return 1
    print(f"prime {'on' if args.state == 'on' else 'off'} for {args.name}")
    return 0


def _auth(args: argparse.Namespace) -> Auth:
    cfg = load_config(args.config)
    return Auth(cfg, Database(cfg.db_path))


def cmd_user_passwd(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    db = Database(cfg.db_path)
    web = WebAuth(cfg, db, Auth(cfg, db))
    if args.stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass(f"New password for {args.name}: ")
        if getpass.getpass("Repeat it: ") != password:
            print("error: the two entries differ", file=sys.stderr)
            return 1
    try:
        web.set_password(args.name, password)
    except PairError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"password set for {args.name}; their web sessions were signed out")
    return 0


def _secret_store(args: argparse.Namespace):
    from .secretstore import SecretStore

    cfg = load_config(args.config)
    db = Database(cfg.db_path)
    auth = Auth(cfg, db)

    def touch(name: str) -> int:
        auth.touch_settings(name)
        return auth.settings_version(name)[0]

    return cfg, db, auth, SecretStore.from_env(db, cfg.security.secrets_key_env, touch)


def cmd_user_secret_set(args: argparse.Namespace) -> int:
    """Store one of a user's secrets; the value comes from stdin, never from the command line."""
    from .secretstore import InvalidSecret
    from .settingsschema import default_schema

    cfg, _db, auth, store = _secret_store(args)
    if auth.user_config(args.user) is None:
        print(f"error: unknown user {args.user!r}", file=sys.stderr)
        return 1
    names = {
        k.split(".", 1)[1] for k, s in default_schema().by_key.items() if s["type"] == "secret"
    }
    name = args.name.removeprefix("secrets.")
    if name not in names:
        print(
            f"error: unknown secret {args.name!r} (one of: {', '.join(sorted(names))})",
            file=sys.stderr,
        )
        return 1
    if not store.available:
        print(
            f"error: secret storage is not set up: set {cfg.security.secrets_key_env} to a base64 32-byte key",
            file=sys.stderr,
        )
        return 1
    value = sys.stdin.readline().rstrip("\r\n")
    try:
        store.set(args.user, name, value, via="cli", by="cli")
    except InvalidSecret as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"{name} stored for {args.user}")
    return 0


def cmd_device_secret_set(args: argparse.Namespace) -> int:
    """Keep a secret for one TV only (by its device id); the value comes from stdin, never from the command line."""
    from .secretstore import RD_PROXY_DIRECT, RD_PROXY_URL, InvalidSecret
    from .settingsschema import default_schema

    cfg, _db, auth, store = _secret_store(args)
    device = next((d for d in auth.list_devices() if d["id"] == args.device_id), None)
    if device is None:
        print(f"error: unknown device {args.device_id!r}", file=sys.stderr)
        return 1
    names = {
        k.split(".", 1)[1] for k, s in default_schema().by_key.items() if s["type"] == "secret"
    }
    name = args.name.removeprefix("secrets.")
    if name not in names:
        print(
            f"error: unknown secret {args.name!r} (one of: {', '.join(sorted(names))})",
            file=sys.stderr,
        )
        return 1
    if not store.available:
        print(
            f"error: secret storage is not set up: set {cfg.security.secrets_key_env} to a base64 32-byte key",
            file=sys.stderr,
        )
        return 1
    if args.clear:
        done = store.delete_for_device(device["user"], args.device_id, name, via="cli", by="cli")
        print(f"{name} {'cleared' if done else 'was not set'} for device {args.device_id}")
        return 0
    if args.direct:
        if name != RD_PROXY_URL:
            print(f"error: --direct is for {RD_PROXY_URL} only", file=sys.stderr)
            return 1
        value = RD_PROXY_DIRECT
    else:
        value = sys.stdin.readline().rstrip("\r\n")
    try:
        store.set_for_device(device["user"], args.device_id, name, value, via="cli", by="cli")
    except InvalidSecret as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"{name} stored for device {args.device_id} ({device['device']})")
    return 0


def cmd_secrets_check(args: argparse.Namespace) -> int:
    _cfg, _db, _auth, store = _secret_store(args)
    if not store.available:
        print("error: secret storage is not set up", file=sys.stderr)
        return 1
    result = store.check()
    print(f"secrets: {result['ok']} decrypt, {result['failed']} fail")
    return 0 if not result["failed"] else 1


def cmd_secrets_rotate(args: argparse.Namespace) -> int:
    """Re-encrypt every secret with the key in another environment variable (the new key is never printed)."""
    import os

    from .secretstore import SecretsUnavailable, parse_master_key

    _cfg, _db, _auth, store = _secret_store(args)
    new_key = parse_master_key(os.environ.get(args.new_key_env))
    if not store.available or new_key is None:
        print(
            "error: the current key and the new key (--new-key-env) must both be set",
            file=sys.stderr,
        )
        return 1
    try:
        count = store.rotate(new_key)
    except SecretsUnavailable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"re-encrypted {count} secret(s); now set {_cfg.security.secrets_key_env} to the new key")
    return 0


def cmd_user_add_tv(args: argparse.Namespace) -> int:
    """Make an account for another TV, share chosen film keys and print one setup link (no value)."""
    from .secretstore import FILM_SECRETS, SecretsUnavailable
    from .tvaccounts import add_tv_account

    cfg, db, auth, store = _secret_store(args)
    web = WebAuth(cfg, db, auth)
    keys = args.key
    if not keys:
        keys = [k for k in FILM_SECRETS if store.describe_one(args.source, k)["set"]]
    try:
        result = add_tv_account(
            cfg,
            db,
            auth,
            web,
            store,
            source=args.source,
            name=args.name,
            keys=keys,
            device=args.device,
            route=args.route,
            revoke_device_id=args.revoke_device_id,
            via="cli",
            by="cli",
        )
    except (PairError, SecretsUnavailable) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"user: {result['user']}")
    print(f"shared: {', '.join(result['shared'])}")
    print(f"device: {result['device']}")
    print(f"route: {result['route']}")
    if result["revoked"]:
        print(f"revoked: {result['revoked']}")
    print(f"link: {result['link']}")
    print(f"valid for {result['expires_in_s'] // 60} minutes, single use")
    return 0


def cmd_user_pair(args: argparse.Namespace) -> int:
    try:
        code, ttl = _auth(args).create_pair_code(args.name)
    except PairError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"pairing code for {args.name}: {code}")
    print(f"valid for {ttl // 60} minutes, single use")
    return 0


def cmd_user_devices(args: argparse.Namespace) -> int:
    auth = _auth(args)
    reported = {row["id"]: row["ext_version"] for row in auth.browsers(args.name)}
    for dev in auth.list_devices(args.name):
        # The extension version a paired browser last reported, when it has reported one (UTB-1641).
        version = f"  ext {reported[dev['id']]}" if dev["id"] in reported else ""
        print(f"{dev['id']}  {dev['user']}  {dev['device']}{version}")
    return 0


def cmd_user_revoke(args: argparse.Namespace) -> int:
    if not _auth(args).revoke(args.device_id):
        print("unknown device id", file=sys.stderr)
        return 1
    print("revoked")
    return 0


def _reports(args: argparse.Namespace):
    from .devicereports import DeviceReports

    cfg = load_config(args.config)
    return DeviceReports(cfg.reports, Database(cfg.db_path))


def cmd_reports_list(args: argparse.Namespace) -> int:
    for r in _reports(args).list(args.user, args.limit):
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["received_at"]))
        print(
            f"{r['id']}  {when}  {r['user']}  {r['device_name'] or r['device_id']}  v{r['app_version']}  "
            f"crashes={r['crashes']} anrs={r['anrs']} errors={r['errors']}  {r['size']}B"
        )
    return 0


def cmd_reports_show(args: argparse.Namespace) -> int:
    found = _reports(args).get(args.id)
    if found is None:
        print("unknown report id", file=sys.stderr)
        return 1
    print(json.dumps(found, indent=2, sort_keys=True))
    return 0


def cmd_app_publish(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    changelog = [line.strip() for line in args.changelog.splitlines() if line.strip()]
    try:
        manifest = appchannel.publish(
            cfg,
            [Path(a) for a in args.apk],
            args.version_name,
            args.version_code,
            changelog,
            args.abi,
        )
    except appchannel.PublishError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"published {args.version_name} ({args.version_code}); manifest: {manifest}")
    return 0


def cmd_app_publish_phone(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    changelog = [line.strip() for line in args.changelog.splitlines() if line.strip()]
    try:
        feed = appchannel.publish_phone(
            cfg, Path(args.apk), args.version_name, args.version_code, changelog
        )
    except appchannel.PublishError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"published phone {args.version_name} ({args.version_code}); feed: {feed}")
    return 0


def cmd_changelog_rebuild(args: argparse.Namespace) -> int:
    from . import buildinfo, changelog

    cfg = load_config(args.config)
    db = Database(cfg.db_path)
    try:
        count = changelog.rebuild(db, buildinfo.detect().root)
    finally:
        db.close()
    print(f"rewrote {count} changelog entries")
    return 0


def cmd_app_sync_release(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    repo = args.repo or cfg.app.github_repo
    if not repo:
        print("error: give --repo OWNER/NAME or set [app] github_repo", file=sys.stderr)
        return 1
    try:
        result = appsync.sync_release(
            cfg,
            repo,
            forge=args.forge,
            include_prerelease=args.prerelease,
            dry_run=args.dry_run,
        )
    except appsync.TransientError as exc:
        if exc.notice:
            retry = "" if exc.rate_limit_reset else "; will retry on the next run"
            print(f"warning: {exc}{retry}", file=sys.stderr)
        if not args.dry_run:
            appchannel.record_sync(cfg, "unreachable", error=str(exc))
        return appsync.EXIT_TEMPFAIL
    except appsync.SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if not args.dry_run:
            appchannel.record_sync(cfg, "error", error=str(exc))
        return 1
    if not args.dry_run:
        appchannel.record_sync(cfg, result.status, result.version_name)
    prefix = "dry run: " if args.dry_run else ""
    for line in result.lines:
        print(f"{prefix}{line}")
    return 0


def cmd_app_sync_github(args: argparse.Namespace) -> int:
    """Alias of `app sync-release --forge github`: the deployed CD script calls it by this name."""
    args.forge = forge.FORGE_GITHUB
    return cmd_app_sync_release(args)


CI_STATE_EXIT = {forge.CI_SUCCESS: 0, forge.CI_FAILURE: 1, forge.CI_PENDING: 2}


def cmd_app_ci_state(args: argparse.Namespace) -> int:
    """Print the CI state of a commit (success|pending|failure) and exit 0, 1 or 2 for it; any error exits 1 or 75."""
    cfg = load_config(args.config)
    repo = args.repo or cfg.app.github_repo
    if not repo:
        print("error: give --repo OWNER/NAME or set [app] github_repo", file=sys.stderr)
        return 1
    if not appsync.REPO_RE.match(repo):
        print(f"error: repository must look like OWNER/NAME, got {repo!r}", file=sys.stderr)
        return 1
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", args.sha or ""):
        print("error: --sha must be a commit id of 7 to 40 hex digits", file=sys.stderr)
        return 1
    try:
        source = forge.resolve_forge(cfg, args.forge)
        client = appsync.new_client(cfg)
        try:
            state = source.commit_ci_state(client, repo, args.sha.lower())
        finally:
            client.close()
    except appsync.TransientError as exc:
        print(f"warning: {exc}", file=sys.stderr)
        return appsync.EXIT_TEMPFAIL
    except appsync.SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(state)
    return CI_STATE_EXIT[state]


def cmd_youtube_record(args: argparse.Namespace) -> int:
    """Record one video's YouTube answers into a cassette. The owner runs this by hand.

    It is the only u-tubot command that reaches YouTube: never run it from tests, CI or an
    agent's verification runs. Cassettes replay in tests and in the offline dev-proxy mode.
    """
    import asyncio

    from .videoref import VIDEO_ID_RE
    from .youtube_fixtures import fixture_dir, record_cassette

    if not VIDEO_ID_RE.match(args.video_id):
        print(
            f"youtube-record failed: {args.video_id!r} is not an 11-character YouTube video id",
            file=sys.stderr,
        )
        return 1
    cfg = load_config(args.config)
    try:
        target = asyncio.run(
            record_cassette(
                cfg,
                args.video_id,
                lang=args.lang,
                out_dir=Path(args.out) if args.out else None,
                note=args.note,
            )
        )
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"youtube-record failed: {exc}", file=sys.stderr)
        return 1
    print(f"recorded {target} ({fixture_dir(cfg)})")
    print("check it in: no signed URL may appear in the file (the recorder strips them)")
    return 0


def cmd_research_probe(args: argparse.Namespace) -> int:
    """Run one research-mode search and read its top pages: hosts, sizes, times and cache state,
    never page text. The owner runs this by hand on the server (checkpoint 2 of the research mode
    plan); it reaches the search engine and the open web, so it refuses under tests and CI."""
    import asyncio

    from .db import Database
    from .researchmode.probe import guard_probe, probe
    from .researchmode.store import ResearchStore

    guard_probe()
    cfg = load_config(args.config)
    database = Database(cfg.db_path)
    try:
        ok = asyncio.run(probe(cfg, ResearchStore(database), args.query))
    finally:
        database.close()
    return 0 if ok else 1


def cmd_captions_score(args: argparse.Namespace) -> int:
    """Score a stored track against windows of its archived audio transcribed by a named engine."""
    import asyncio

    from .captions.score import ScoreError, score_track

    cfg = load_config(args.config)
    db = Database(cfg.db_path)
    try:
        doc = asyncio.run(
            score_track(
                cfg,
                db,
                args.video_id,
                reference=args.reference,
                lang=args.lang,
                spoken=args.spoken,
                at=args.at,
                windows=args.windows,
                window_s=args.window_s,
                review=args.review,
                reference_translation=args.reference_translation,
            )
        )
    except ScoreError as exc:
        print(f"captions-score failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(doc, indent=2))
        return 0
    track = doc["track"]
    version = (
        "no timing version"
        if track["timing_version"] is None
        else f"timing v{track['timing_version']}"
    )
    print(
        f"{doc['video_id']}: scored the {track['lang']} track ({version}, {track['cues']} cues) against {doc['reference']}"
    )
    if not doc["reference_language_ok"]:
        print(
            f"  WARNING: the reference did not answer in the spoken language ({doc['spoken_language']});"
            " its onsets do not describe the speech, do not trust this score"
        )
    print(
        f"  first cue starts at {track['first_cue_start_s']} s, longest cue {track['max_cue_s']} s"
    )
    for win in doc["windows"]:
        print(
            f"  {win['start_s']:>8.1f}s  onsets {win['onsets']:>3}  hit {win['hit']:.2f}"
            f"  loose {win['loose']:.2f}  median {win['median_s']:+.2f}s"
        )
    total = doc["overall"]
    print(
        f"  overall   onsets {total['onsets']:>3}  hit {total['hit']:.2f}  loose {total['loose']:.2f}"
        f"  median {total['median_s']:+.2f}s  p10 {total['p10_s']:+.2f}s  p90 {total['p90_s']:+.2f}s"
        f"  p95 {total['p95_s']:+.2f}s"
    )
    block = doc.get("words")
    if block:
        median = "-" if block["median_s"] is None else f"{block['median_s']:+.2f}s"
        print(
            f"  words     matched {block['matched']} ({block['matched_share']:.0%} of the reference)"
            f"  median {median}  within {block['within_s']:.0%}"
        )
    else:
        print("  words     no cached engine words for this video")
    meaning = doc.get("meaning")
    if meaning:
        print(
            f"  meaning   F1 {meaning['score']:.3f} against {meaning['reference']}"
            f"  ({'passes' if meaning['passed'] else 'under'} the floor)"
        )
    else:
        print("  meaning   no --reference-translation given")
    return 0


def cmd_captions_gate(args: argparse.Namespace) -> int:
    """Compare two score reports (candidate and baseline) against the release thresholds."""
    from .captions.gate import compare, write_attestation

    cfg = load_config(args.config)
    try:
        with open(args.candidate, encoding="utf-8") as fh:
            candidate = json.load(fh)
        with open(args.baseline, encoding="utf-8") as fh:
            baseline = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"captions-gate failed: {exc}", file=sys.stderr)
        return 1
    result = compare(candidate, baseline, cfg.captions)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("PASS" if result["passed"] else "FAIL")
        for line in result["failures"]:
            print(f"  {line}")
        cand = result["candidate"]
        base = result["baseline"]
        print(
            f"  candidate hit {cand['hit']:.3f} loose {cand['loose']:.3f}"
            f" median {cand['median_s']} p95 {cand['p95_s']}"
            f" words {cand['words_within']} meaning {cand['meaning']}"
        )
        print(
            f"  baseline  hit {base['hit']:.3f} loose {base['loose']:.3f}"
            f" median {base['median_s']} p95 {base['p95_s']} meaning {base['meaning']}"
        )
    if args.attestation:
        try:
            write_attestation(args.attestation, result)
        except OSError as exc:
            print(f"captions-gate failed to write the attestation: {exc}", file=sys.stderr)
            return 1
    return 0 if result["passed"] else 1


def cmd_captions_regen(args: argparse.Namespace) -> int:
    """Queue background captions jobs for tracks made before the current timing scheme."""
    from .captions.regen import print_items, regen

    cfg = load_config(args.config)
    if cfg.captions.timing_mode == "legacy":
        print('skipped: [captions] timing_mode is "legacy", a regenerated track would be the same')
        return 0
    db = Database(cfg.db_path)
    items = regen(
        cfg,
        db,
        videos=args.video,
        legacy_only=args.legacy,
        limit=args.limit,
        dry_run=args.dry_run,
    )
    print_items(items, args.dry_run)
    return 0


def cmd_media_import(args: argparse.Namespace) -> int:
    from fastapi import HTTPException

    from .app import check_video_id

    cfg = load_config(args.config)
    db = Database(cfg.db_path)
    archive = MediaArchive(cfg, db)
    source = Path(args.file)
    if not source.is_file():
        print(f"error: {source} does not exist", file=sys.stderr)
        return 1
    try:
        check_video_id(args.video_id)
        archive.require_room()
        entry = archive.store(args.video_id, source, kind=args.kind)
    except (ValueError, MediaArchiveFull, MediaArchiveError, HTTPException) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(
        f"stored {entry['kind']} for {args.video_id}: {entry['size']} bytes, {entry['sha256'][:12]}"
    )
    return 0


def cmd_briefing_check(args: argparse.Namespace) -> int:
    """Validate a briefing document file; print each problem with its path, or the page count."""
    from .briefing import problems

    try:
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"{args.file}: {exc}", file=sys.stderr)
        return 2
    found = problems(raw)
    for line in found:
        print(f"{args.file}: {line}")
    if found:
        return 1
    print(f"{args.file}: valid, {len(raw['pages'])} pages")
    return 0


def cmd_reader_check(args: argparse.Namespace) -> int:
    """Open one URL in the research browser and print what came back (no login or safety check here)."""
    import asyncio

    from .web_reader import ReaderError, WebReader

    cfg = load_config(args.config)

    async def run() -> tuple[str, str]:
        reader = WebReader.from_config(cfg)
        try:
            return await reader.open_page(args.url)
        finally:
            await reader.aclose()

    try:
        final_url, snapshot = asyncio.run(run())
    except ReaderError as exc:
        print(f"outcome: {exc.outcome}")
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"final url: {final_url}")
    print("outcome: ok")
    print(snapshot[:300])
    return 0


def cmd_prompts_validate(args: argparse.Namespace) -> int:
    try:
        with open(args.file, encoding="utf-8") as fh:
            data = json.load(fh)
        pset = validate_prompt_set(data)
    except (OSError, json.JSONDecodeError, PromptError) as exc:
        print(f"invalid: {exc}", file=sys.stderr)
        return 1
    print(f"ok: set '{pset.id}' with {len(pset.prompts)} prompts")
    for prompt in pset.prompts:
        print(f"  {pset.id}/{prompt.id}  {prompt.label}")
    return 0


def cmd_cuts_repair(args: argparse.Namespace) -> int:
    """Rebuild old long-video cuts that kept almost the whole video (also run on server start)."""
    from .app import build_services

    cfg = load_config(args.config)
    svc = build_services(cfg)
    try:
        items = svc.cuts.repair_near_full(dry_run=args.dry_run, limit=args.limit)
        for item in items:
            name = item["preset_id"] or (item["prompt"] or "")[:40]
            queued = ", ".join(f"{n['user']}:{n['request_id']}" for n in item["new"]) or (
                "would queue" if args.dry_run else "no requests"
            )
            print(
                f"{item['video_id']}  {name}  old {item['kept_s']:.0f} s of "
                f"{item['duration_s']:.0f} s ({item['old_share']:.0%})  -> {queued}"
            )
        print(f"{len(items)} cut(s)")
    finally:
        svc.db.close()
    return 0


def cmd_assess_fixup(args: argparse.Namespace) -> int:
    """Re-run the clickbait triage on recent verdicts for subscribed channels.

    After the clickbait prompt gained channel/video context, this re-triages the user's recent
    clickbait verdicts whose channel is subscribed, so a wrong label from the old title-only prompt
    disappears without the owner asking. Runs offline-friendly against the configured LLM.
    """
    import asyncio

    from .app import build_services

    cfg = load_config(args.config)
    svc = build_services(cfg)
    total = 0
    for name in svc.auth.user_names():
        user = svc.auth.user_config(name)
        if user is None:
            continue
        try:
            n = asyncio.run(svc.assessor.reassess_subscribed(name, user.policy, limit=args.limit))
        except Exception as exc:  # noqa: BLE001 - CLI boundary
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if n:
            total += n
            print(f"{name}: re-assessed {n} clickbait verdict(s) on subscribed channels")
    if not total:
        print("no clickbait verdicts on subscribed channels to re-assess")
    svc.db.close()
    return 0


def cmd_films_continue_check(args: argparse.Namespace) -> int:
    """Report the devices that stayed behind the newest Continue watching progress beyond the wait."""
    from .app import build_services
    from .film_continue_seen import check_consistency

    cfg = load_config(args.config)
    svc = build_services(cfg)
    try:
        found = check_consistency(svc)
        for entry in found:
            print(f"{entry['user']}  {entry['message']}")
        if not found:
            print("all devices are within the wait")
    finally:
        svc.db.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="utubot")
    parser.add_argument("--config", help="path to config TOML (default: $UTUBOT_CONFIG)")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the HTTP server")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.set_defaults(func=cmd_serve)
    user = sub.add_parser("user", help="manage users").add_subparsers(dest="sub", required=True)
    add = user.add_parser("add", help="create a user and print a new token once")
    add.add_argument("name")
    add.add_argument("--admin", action="store_true", help="mark the user as admin")
    add.set_defaults(func=cmd_user_add)
    prime = user.add_parser("prime", help="put a user in the prime class or back to normal")
    prime.add_argument("name")
    prime.add_argument("state", choices=("on", "off"))
    prime.set_defaults(func=cmd_user_prime)
    passwd = user.add_parser("passwd", help="set a user's web sign-in password")
    passwd.add_argument("name")
    passwd.add_argument(
        "--stdin", action="store_true", help="read the password from stdin (one line), no prompt"
    )
    passwd.set_defaults(func=cmd_user_passwd)
    secret = user.add_parser("secret", help="a user's secrets").add_subparsers(
        dest="secret_sub", required=True
    )
    secret_set = secret.add_parser(
        "set", help="store a secret for a user; the value is read from stdin (one line)"
    )
    secret_set.add_argument("user")
    secret_set.add_argument(
        "name", help="for example films_rd_token, films_addon_url or films_rd_proxy_url"
    )
    secret_set.set_defaults(func=cmd_user_secret_set)
    device = sub.add_parser("device", help="one paired TV").add_subparsers(
        dest="device_sub", required=True
    )
    device_secret = device.add_parser(
        "secret", help="a secret kept for one TV only"
    ).add_subparsers(dest="secret_sub", required=True)
    device_secret_set = device_secret.add_parser(
        "set",
        help="store a secret for one TV; the value is read from stdin (one line); it wins over the user's own value on that TV",
    )
    device_secret_set.add_argument("device_id")
    device_secret_set.add_argument(
        "name", help="films_rd_proxy_url, films_rd_proxy_user or films_rd_proxy_password"
    )
    device_secret_set.add_argument(
        "--clear", action="store_true", help="remove the value kept for this TV (no stdin)"
    )
    device_secret_set.add_argument(
        "--direct",
        action="store_true",
        help="films_rd_proxy_url only: this TV goes direct although the user has a proxy (no stdin); --clear removes it",
    )
    device_secret_set.set_defaults(func=cmd_device_secret_set)
    secrets_cmd = sub.add_parser("secrets", help="secret storage").add_subparsers(
        dest="sub", required=True
    )
    secrets_cmd.add_parser("check", help="decrypt every secret and print counts").set_defaults(
        func=cmd_secrets_check
    )
    rotate = secrets_cmd.add_parser("rotate", help="re-encrypt every secret with a new master key")
    rotate.add_argument(
        "--new-key-env", required=True, help="environment variable with the new key"
    )
    rotate.set_defaults(func=cmd_secrets_rotate)
    from .secretstore import FILM_SECRETS

    add_tv = user.add_parser(
        "add-tv",
        help="add an account for another TV, share chosen film keys and print one setup link",
    )
    add_tv.add_argument("source", help="account whose film keys are shared")
    add_tv.add_argument("name", help="name of the new account")
    add_tv.add_argument(
        "--key",
        action="append",
        choices=FILM_SECRETS,
        help="film key to share (repeatable; default: every film key the source has)",
    )
    add_tv.add_argument("--device", default="TV", help="name the TV is linked under")
    add_tv.add_argument(
        "--route",
        choices=("tunnel", "direct"),
        default="tunnel",
        help="tunnel: the TV uses the shared proxy; direct: this TV skips it",
    )
    add_tv.add_argument(
        "--revoke", dest="revoke_device_id", help="old device id to revoke after the link is made"
    )
    add_tv.set_defaults(func=cmd_user_add_tv)
    pair = user.add_parser("pair", help="create a one-time pairing code for a user")
    pair.add_argument("name")
    pair.set_defaults(func=cmd_user_pair)
    devices = user.add_parser("devices", help="list paired device tokens")
    devices.add_argument("name", nargs="?")
    devices.set_defaults(func=cmd_user_devices)
    revoke = user.add_parser("revoke", help="revoke a paired device token")
    revoke.add_argument("device_id")
    revoke.set_defaults(func=cmd_user_revoke)
    reports = sub.add_parser(
        "reports", help="crash reports and player logs of the TVs"
    ).add_subparsers(dest="sub", required=True)
    reports_list = reports.add_parser("list", help="newest first")
    reports_list.add_argument("--user")
    reports_list.add_argument("--limit", type=int, default=50)
    reports_list.set_defaults(func=cmd_reports_list)
    reports_show = reports.add_parser("show", help="one report as JSON")
    reports_show.add_argument("id", type=int)
    reports_show.set_defaults(func=cmd_reports_show)

    app = sub.add_parser("app", help="app update channel").add_subparsers(dest="sub", required=True)
    publish = app.add_parser(
        "publish", help="publish APKs (one per ABI, named ..._<abi>.apk) and rewrite update.json"
    )
    publish.add_argument("apk", nargs="+")
    publish.add_argument("--abi", help="ABI of a single APK whose name does not say it")
    publish.add_argument("--version-name", required=True)
    publish.add_argument("--version-code", type=int, required=True)
    publish.add_argument("--changelog", default="")
    publish.set_defaults(func=cmd_app_publish)
    phone = app.add_parser(
        "publish-phone",
        help="publish a signed phone APK and write the phone's update feed (phone.json)",
    )
    phone.add_argument("apk")
    phone.add_argument("--version-name", required=True)
    phone.add_argument("--version-code", type=int, required=True)
    phone.add_argument("--changelog", default="")
    phone.set_defaults(func=cmd_app_publish_phone)
    for name, help_text in (
        (
            "sync-release",
            "publish the newest release of the app (GitHub or Forgejo) into the update channel",
        ),
        (
            "sync-github",
            "alias of sync-release --forge github (the deployed CD script uses this name)",
        ),
    ):
        sync = app.add_parser(name, help=help_text)
        sync.add_argument("--repo", help="OWNER/NAME (default: [app] github_repo)")
        sync.add_argument(
            "--prerelease", action="store_true", help="consider releases marked as prereleases"
        )
        sync.add_argument(
            "--dry-run",
            action="store_true",
            help="say what would happen; download no APK, write nothing",
        )
        if name == "sync-release":
            sync.add_argument(
                "--forge",
                help="github or forgejo (default: UTUBOT_FORGE, then [app] forge, then github)",
            )
            sync.set_defaults(func=cmd_app_sync_release)
        else:
            sync.set_defaults(func=cmd_app_sync_github)
    ci = app.add_parser(
        "ci-state",
        help="print a commit's CI state (success, pending or failure): exit 0, 2 or 1",
    )
    ci.add_argument("--sha", required=True, help="the commit to check")
    ci.add_argument("--repo", help="OWNER/NAME (default: [app] github_repo)")
    ci.add_argument(
        "--forge", help="github or forgejo (default: UTUBOT_FORGE, then [app] forge, then github)"
    )
    ci.set_defaults(func=cmd_app_ci_state)
    clog = sub.add_parser("changelog", help="version history").add_subparsers(
        dest="sub", required=True
    )
    rebuild = clog.add_parser(
        "rebuild", help="rewrite the stored entries in the short, plain form (safe to repeat)"
    )
    rebuild.set_defaults(func=cmd_changelog_rebuild)
    prompts = sub.add_parser("prompts", help="prompt set tools").add_subparsers(
        dest="sub", required=True
    )
    validate = prompts.add_parser("validate", help="validate a prompt set JSON file")
    validate.add_argument("file")
    validate.set_defaults(func=cmd_prompts_validate)
    cuts = sub.add_parser("cuts", help="director's cut tools").add_subparsers(
        dest="sub", required=True
    )
    repair = cuts.add_parser(
        "repair",
        help=(
            "rebuild old long-video cuts that kept almost the whole video (idempotent; the"
            " server also does this on start)"
        ),
    )
    repair.add_argument("--dry-run", action="store_true", help="list them, queue nothing")
    repair.add_argument("--limit", type=int, help="inspect at most this many cuts")
    repair.set_defaults(func=cmd_cuts_repair)
    record = sub.add_parser(
        "youtube-record",
        help=(
            "record one video's YouTube answers into a replay fixture (owner only: this is the"
            " one command that reaches YouTube; never run it from tests, CI or agent checks)"
        ),
    )
    record.add_argument("video_id", help="the 11-character YouTube video id")
    record.add_argument(
        "--lang", help="prefer this caption language (default: [transcripts] default_language)"
    )
    record.add_argument("--out", help="write the cassette here (default: the fixtures directory)")
    record.add_argument("--note", help="a note stored in the cassette, e.g. why it was recorded")
    record.set_defaults(func=cmd_youtube_record)
    probe = sub.add_parser(
        "research-probe",
        help=(
            "run one research-mode search and read its top pages, printing hosts, sizes, times"
            " and cache state, never page text (owner only: it reaches the search engine and"
            " the open web)"
        ),
    )
    probe.add_argument("query", help="the search query to run")
    probe.set_defaults(func=cmd_research_probe)
    score = sub.add_parser(
        "captions-score",
        help=(
            "score a stored caption track against windows of its archived audio transcribed by a"
            " named engine (reads the archive; never touches YouTube)"
        ),
    )
    score.add_argument("video_id")
    score.add_argument(
        "--lang",
        help="language of the track to score (default: the newest track with a timing version, else the newest)",
    )
    score.add_argument("--spoken", help="spoken language of the audio (default: the transcript's)")
    score.add_argument(
        "--at",
        type=float,
        action="append",
        help="window start in seconds (repeatable; replaces --windows)",
    )
    score.add_argument("--reference", required=True, help="name of the reference engine")
    score.add_argument(
        "--windows", type=int, help="number of windows (default: [captions] score_windows)"
    )
    score.add_argument(
        "--window-s", type=float, help="seconds per window (default: [captions] score_window_s)"
    )
    score.add_argument(
        "--reference-translation",
        help="a VTT/SRT/text translation of the video: its token F1 against the track is the report's meaning",
    )
    score.add_argument(
        "--review",
        action="store_true",
        help="also run the chunk review (re-listen, drop hallucinated text) on the reference; off by default so the reference is the engine's own answer",
    )
    score.add_argument("--json", action="store_true", help="print JSON")
    score.set_defaults(func=cmd_captions_score)
    gate = sub.add_parser(
        "captions-gate",
        help=(
            "compare two captions-score JSON reports (candidate vs baseline) against the release"
            " thresholds (offline: reads files only)"
        ),
    )
    gate.add_argument("--candidate", required=True, help="captions-score --json of the new track")
    gate.add_argument("--baseline", required=True, help="captions-score --json of the baseline")
    gate.add_argument("--json", action="store_true", help="print JSON")
    gate.add_argument(
        "--attestation",
        help="write this run's result here (JSON); a gate-required backend reads the same file",
    )
    gate.set_defaults(func=cmd_captions_gate)
    regen = sub.add_parser(
        "captions-regen",
        help="queue captions jobs for tracks made before the current timing scheme",
    )
    regen.add_argument("--video", action="append", help="only this video (repeatable)")
    regen.add_argument(
        "--legacy", action="store_true", help="only tracks with no timing version at all"
    )
    regen.add_argument(
        "--limit",
        type=int,
        help="queue at most this many tracks (default: [captions] regen_limit_default)",
    )
    regen.add_argument("--dry-run", action="store_true", help="list the tracks, queue nothing")
    regen.set_defaults(func=cmd_captions_regen)
    assess = sub.add_parser(
        "assess-fixup",
        help=(
            "re-triage recent clickbait verdicts on subscribed channels so a wrong label from the"
            " title-only prompt disappears (offline-friendly against the configured LLM)"
        ),
    )
    assess.add_argument(
        "--limit",
        type=int,
        help="at most this many verdicts per user (default: [assess] reassess_max_per_run)",
    )
    assess.set_defaults(func=cmd_assess_fixup)
    media = sub.add_parser("media", help="put a local file into the media archive").add_subparsers(
        dest="sub", required=True
    )
    imp = media.add_parser(
        "import",
        help="store an already-downloaded file for a video (no network; works in offline mode)",
    )
    imp.add_argument("video_id")
    imp.add_argument("file")
    imp.add_argument(
        "--kind",
        choices=[KIND_VIDEO, KIND_AUDIO],
        default=KIND_VIDEO,
        help="the pipeline class this file serves (default: video)",
    )
    imp.set_defaults(func=cmd_media_import)
    reader = sub.add_parser(
        "reader-check", help="open one URL in the research browser and print the result"
    )
    reader.add_argument("url")
    reader.set_defaults(func=cmd_reader_check)
    briefing = sub.add_parser("briefing-check", help="validate a briefing document (JSON file)")
    briefing.add_argument("file")
    briefing.set_defaults(func=cmd_briefing_check)
    films = sub.add_parser("films", help="films tools").add_subparsers(dest="sub", required=True)
    continue_check = films.add_parser(
        "continue-check",
        help="report the devices behind the newest Continue watching progress beyond the wait",
    )
    continue_check.set_defaults(func=cmd_films_continue_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
