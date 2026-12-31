#!/usr/bin/env python3
"""The subtitle sync walked on the emulator, one mode per run: every line of plan section 4, seen on the TV (checkpoint b4).

Not part of the release gate (`scripts/happy_path.sh` walks the `shift` mode only, as its step 3b): this script runs each mode of
`fixtures.MODES` once, asserts the line the TV shows for it and — for the failures — that the subtitle file on the TV did not
change, and saves one screenshot of that line under `docs/screenshots/films/sync/`.

It stands up its own backend per mode (a fresh data dir, so no stored result answers it), points the app's settings at it and walks
the film. Everything is on loopback; no real service is contacted.

    cd ai-backend && HP_APK=... HP_WORK=/tmp/utubot-happy-path HP_FILMS=18851 HP_SERIAL=emulator-5554 \\
        uv run --offline python ../scripts/happy_path/sync_walk.py [MODE ...]

(The backend's environment, not the system python3: the fixtures import httpx.)

The environment is the happy-path suite's (`scripts/happy_path.sh`), with the emulator up as uid nobody.
"""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

RUN = os.environ["HP_RUN"]
# droid reads HP_SHOTS when it is imported, and this file imports it before run.py: without this line the walk's own
# screenshots (the frames of a player check, a failure's shot) land in the working directory instead of the run's.
os.environ.setdefault("HP_SHOTS", os.path.join(RUN, "shots"))
import droid  # noqa: E402
import fixtures  # noqa: E402
import run as hp  # noqa: E402  (the suite's own steps: the prefs, the film card, the player)
from droid import StepFailed, has_text, key, wait_for  # noqa: E402

REPO = hp.REPO
PKG = droid.PKG
SUBS_DIR = "cache/utubot_film_subtitles"
BACKEND = int(os.environ.get("HP_BACKEND", "18852"))
SHOT_DIR = os.path.join(REPO, "docs", "screenshots", "films", "sync")

# The line the TV shows for each mode: the server's own line for a finished job (`subsync_service.py`, plan section 4) and the
# TV's own line where the job never starts (`busy`, the 409 the route answers).
LINES = {
    "shift": "syncing moves every cue 2.4 s later",
    "in_sync": "The subtitles already match the film. Nothing was changed.",
    "uncertain": "The subtitles could not be checked against the film closely enough. Nothing was changed.",
    "other_language": "The film is spoken in another language than these subtitles, so they cannot be checked.",
    "film_unreadable": "The film stream could not be read for syncing.",
    "asr_unavailable": "Speech to text failed for this film.",
    "timeout": "Checking the subtitles against the film took too long; nothing was changed.",
    "busy": "Subtitle sync could not start. Try again later.",
}
# The modes that need a setting of their own: a job that must outlast a short timeout, and a server that takes no job at all
# and one that calls no answer sure: the TV asks before it moves the subtitles
MODE_FILES = {"unsure_shift": {"mode": "shift", "sync": {"high_anchors": 10000}}, "timeout": {"mode": "timeout", "sync": {"job_timeout_s": 15}}, "busy": {"mode": "busy", "sync": {"max_jobs": 0}}}
SHOTS = {"shift": "moved-later", "in_sync": "in-sync", "uncertain": "not-sure", "other_language": "other-language",
         "film_unreadable": "film-unreadable", "asr_unavailable": "asr-unavailable", "timeout": "timed-out", "busy": "busy",
         "unsure_shift": "asks-first"}
# The failures: the subtitle on the TV must be the one it was before the sync
UNSAFE = ("film_unreadable", "asr_unavailable", "timeout", "busy")


# The answer the server is not sure of: a question on the TV instead of a line
MODES = fixtures.MODES + ("unsure_shift",)
QUESTION = "Move the subtitles?"
APPLY = "Apply +2.4 s"
KEEP = "Keep as it is"
CLEARED_S = 3  # Android removes the old windows' task up to a second after a clear and kills an app that starts in that time
APPLIED = "Subtitles synced."


def log(msg):
    print("[sync] %s" % msg, flush=True)


def write_mode(mode, data_dir):
    with open(os.path.join(data_dir, "sync-mode"), "w") as handle:
        handle.write(json.dumps(MODE_FILES[mode]) if mode in MODE_FILES else mode + "\n")


def config_of(data_dir, port):
    """The suite's config on its own data dir and port, so every mode starts from an empty database."""
    text = open(os.path.join(os.environ["HP_WORK"], "config.toml")).read()
    text = text.replace(os.environ["HP_WORK"], data_dir)
    text = re.sub(r"(?m)^port = \d+$", "port = %d" % port, text, count=1)
    text = re.sub(r"(?m)^public_base_url = .*$", 'public_base_url = "http://10.0.2.2:%d"' % port, text)
    path = os.path.join(data_dir, "config.toml")
    with open(path, "w") as handle:
        handle.write(text)
    return path


def start_backend(data_dir, port):
    # The mode file lives beside this backend's own config, one per mode: the suite's HP_WORK must not reach the
    # backend, or fixtures.state_dir would read one file for every mode and every mode would answer `shift`.
    env = dict(os.environ, UTUBOT_CONFIG=os.path.join(data_dir, "config.toml"))
    env.pop("HP_WORK", None)
    said = os.path.join(data_dir, "backend.log")  # a file: a pipe nobody reads stops the backend once it is full
    process = subprocess.Popen(
        ["uv", "run", "--offline", "python", os.path.join(HERE, "backend.py"), "serve", config_of(data_dir, port), str(port)],
        cwd=os.path.join(REPO, "ai-backend"), env=env,
        stdout=open(said, "w"), stderr=subprocess.STDOUT)
    deadline = time.time() + 60

    while time.time() < deadline:
        if process.poll() is not None:
            raise StepFailed("the backend did not start: %s" % open(said).read()[-400:])
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/v1/health" % port, timeout=2)
            return process
        except Exception:  # noqa: BLE001 - not up yet
            time.sleep(0.5)

    process.kill()
    raise StepFailed("the backend of this mode did not answer /v1/health within 60 s")


def free_port(start):
    """The first port from `start` that nothing listens on.

    Every mode stands up its own backend, and the suite's own stubs hold 18851-18853 beside the walk: a mode that was
    simply given `start + n` landed on the suite's model port and its backend died with "address already in use" (the
    second mode of a run)."""
    port = start
    while port < start + 400:
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return port
            except OSError:
                port += 1
    raise StepFailed("no free port for a mode from %d" % start)


def stremio_login(port):
    """The suite's fixture login, which happy_path.sh does once for its one backend: every mode here has its own
    database, so each of them needs the account of the fixtures before its Films rows exist."""
    request = urllib.request.Request(
        "http://127.0.0.1:%d/v1/films/stremio/login" % port,
        data=json.dumps({"email": "viewer@example.com", "password": "fixture"}).encode(),
        headers={"Authorization": "Bearer happy-path-token", "content-type": "application/json"})
    urllib.request.urlopen(request, timeout=30)


def point_app_at(port):
    """The app's settings on this backend, and the app restarted on the main screen.

    The app is cleared first: a mode's film must start at its beginning. The app keeps the watch progress on the device,
    so a later mode resumed a film near its end and the film ended while the walk still read the player's screen (the
    walk's dumps take seconds on a loaded host); the clear also drops the settings of the previous mode."""
    droid.shell("pkill uiautomator")  # a screen read the last mode left behind makes every later one fail
    droid.shell("pm clear " + PKG)
    time.sleep(CLEARED_S)
    prefs = hp.PREFS % {"backend": port, "films": os.environ["HP_FILMS"]}
    done = subprocess.run(
        ["adb", "-s", droid.SERIAL, "shell",
         "run-as %s sh -c 'mkdir -p shared_prefs; cat > shared_prefs/utubot_settings.xml'" % PKG],
        input=prefs.encode(), capture_output=True, env=dict(os.environ, HOME=os.environ["HP_ADB_HOME"]))

    if done.returncode:
        raise StepFailed("could not write the app's settings: %s" % done.stderr.decode()[:200])
    droid.shell("am force-stop " + PKG)
    droid.shell("am start -n %s/%s" % (PKG, hp.HOME_ACTIVITY))
    wait_for("the main screen", lambda n: hp.text_of(n, "modern_top_bar_search"), timeout=60)


def subtitle_files():
    """Every subtitle file the TV keeps, with its hash: what a failed sync must not change."""
    return droid.shell("run-as %s sh -c 'find %s -type f 2>/dev/null | sort | xargs -r md5sum'" % (PKG, SUBS_DIR)).strip()


def shot(mode):
    return shutil.copyfile(droid.screenshot("sync-" + SHOTS[mode]), os.path.join(SHOT_DIR, SHOTS[mode] + ".png"))


def walk(mode):
    """The film, its best internet subtitle, and the sync of it: the line the TV shows for this mode."""
    hp.go_to_films()
    hp.focus_node(lambda ns: [n for n in ns if n.rid.endswith("modern_card_title") and n.text == hp.SYNC_FILM_TITLE][:1], "the film card")
    key("DPAD_CENTER", pause=0)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True), timeout=15)
    key("DPAD_CENTER", pause=0)  # the details page opens on its Play button: one press starts the film (as the suite's step 3 does)
    hp.player_up("film of the %s walk" % mode)
    before = subtitle_files()
    hp.sync_row("Sync this subtitle")
    if mode == "unsure_shift":
        return ask_walk(mode)
    took = droid.toast_after(lambda: key("DPAD_CENTER", pause=0), LINES[mode], timeout=200,
                             while_shown=lambda: shot(mode))
    log("%s: the line after %.1f s" % (mode, took))

    if mode in UNSAFE and subtitle_files() != before:
        raise StepFailed("the %s mode changed the subtitle file on the TV" % mode)

    log("%s: done%s" % (mode, "; the subtitle file on the TV did not change" if mode in UNSAFE else ""))


def ask_walk(mode):
    """The TV asks, and moves the subtitles only after the viewer said yes; the dialog then offers the way back."""
    key("DPAD_CENTER", pause=0)
    wait_for("the question", lambda n: has_text(n, QUESTION) and has_text(n, APPLY, exact=True), timeout=200)
    path = shot(mode)
    nodes = droid.dump()
    row, other = ([n for n in nodes if n.text == text][0] for text in (APPLY, KEEP))
    # the row itself, not the list around both rows: the list reports the focus too when no row of it has it
    if not [n for n in nodes if n.focused and n.t <= row.cy <= n.b and not n.t <= other.cy <= n.b]:
        raise StepFailed("the question opened without the focus on Apply; focused: %s" % [(n, n.t, n.b) for n in nodes if n.focused])
    droid.toast_after(lambda: key("DPAD_CENTER", pause=0), APPLIED, timeout=30)
    droid.wait_playing("the film after the question")
    hp.sync_row("Undo sync")
    log("%s: asked, applied, and Undo sync is offered" % mode)
    return path


def main():
    modes = sys.argv[1:] or list(MODES)
    unknown = [mode for mode in modes if mode not in MODES]

    if unknown:
        print("unknown mode(s): %s (the modes are %s)" % (unknown, ", ".join(MODES)))
        return 2

    os.makedirs(SHOT_DIR, exist_ok=True)
    os.makedirs(os.environ["HP_SHOTS"], exist_ok=True)
    hp.install_and_start()  # the APK on the emulator, once; every mode then writes its own settings
    failed = []

    for mode in modes:
        data_dir = os.path.join(RUN, "sync-" + mode)
        os.makedirs(data_dir, exist_ok=True)
        write_mode(mode, data_dir)
        port = free_port(BACKEND)  # a port nothing holds: the suite's stubs sit beside the walk and a mode's own backend
        process = start_backend(data_dir, port)

        try:
            stremio_login(port)
            point_app_at(port)
            walk(mode)
            print("mode %s PASS -> %s" % (mode, os.path.join(SHOT_DIR, SHOTS[mode] + ".png")), flush=True)
        except Exception as exc:  # noqa: BLE001 - every mode is walked whatever the others did
            failed.append(mode)
            droid.screenshot("FAIL-sync-" + mode)
            with open(os.path.join(RUN, "logcat-sync-%s.txt" % mode), "w") as f:
                f.write(droid.shell("logcat -d -t 4000 | grep -v AccessibilityNodeInfoDumper"))
            print("mode %s FAIL: %s" % (mode, exc), flush=True)
        finally:
            process.send_signal(signal.SIGTERM)
            process.wait(timeout=30)

    print("sync walk: %s" % ("pass" if not failed else "fail (%s)" % ", ".join(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())