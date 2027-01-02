"""Sprint install-first (UTB-3678): the TV build goes on the TV before the walk.

`tv-install --sprint` accepts only a preview-id APK and needs no pass file;
`utubot-preview --install-first` builds the TV ABI, installs it, then builds
x86 and walks; `utubot-sprint` with `walk = after` passes `--install-first`
and reports the walk afterwards, exit 0 even when the walk is red.

No real device, Gradle or network: fake adb/aapt2 on PATH, faked git,
Gradle, suite and installer commands.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
TV_INSTALL = ROOT / "scripts" / "devices" / "tv-install"
PREVIEW_SCRIPT = ROOT / "scripts" / "utubot-preview"
SPRINT_SCRIPT = ROOT / "scripts" / "utubot-sprint"
SPRINT_CONFIG = ROOT / "scripts" / "sprint-config"
VERSION = "0.3.13-pr641"
PREVIEW_NAME = f"u-tubot_{VERSION}_preview_armeabi-v7a.apk"
OLD_VERSION = "0.3.12"

loader = importlib.machinery.SourceFileLoader("utubot_preview_if", str(PREVIEW_SCRIPT))
preview_spec = importlib.util.spec_from_loader("utubot_preview_if", loader)
preview = importlib.util.module_from_spec(preview_spec)
sys.modules["utubot_preview_if"] = preview
loader.exec_module(preview)

sprint_loader = importlib.machinery.SourceFileLoader("utubot_sprint_if", str(SPRINT_SCRIPT))
sprint_spec = importlib.util.spec_from_loader("utubot_sprint_if", sprint_loader)
sprint = importlib.util.module_from_spec(sprint_spec)
sys.modules["utubot_sprint_if"] = sprint
sprint_loader.exec_module(sprint)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


ADB_STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$ADB_LOG"
case "$*" in
  *"dumpsys package dev.utubot.tv.preview"*) echo "    versionName=$(cat "$ADB_PREVIEW_FILE" 2>/dev/null)" ;;
  *"dumpsys package"*) echo "    versionName=$(cat "$ADB_RELEASE_FILE" 2>/dev/null)" ;;
  *"dumpsys activity"*) echo "$ADB_FRONT" ;;
  *"dumpsys media_session"*) echo "$ADB_SESSION" ;;
  *"get-state"*) echo device ;;
  *"install -r"*) echo Success; echo "$ADB_NOW" > "$ADB_INSTALL_TARGET" ;;
esac
"""

AAPT2_STUB = r"""#!/usr/bin/env bash
echo "$AAPT2_PACKAGE"
"""


class TvInstallSprintTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name, text in (("adb", ADB_STUB), ("aapt2", AAPT2_STUB)):
            path = self.bin / name
            path.write_text(text)
            path.chmod(0o755)
        self.passes = self.tmp / "passes"
        self.passes.mkdir()
        self.dir = self.tmp / "tv-install"
        self.adb_log = self.tmp / "adb.log"
        self.release_file = self.tmp / "release-version.txt"
        self.release_file.write_text(OLD_VERSION)
        self.preview_file = self.tmp / "preview-version.txt"
        self.preview_file.write_text(OLD_VERSION)
        self.now = VERSION
        self.package = "dev.utubot.tv.preview"

    def run_sprint(self, args, **extra):
        env = dict(
            os.environ,
            PATH=f"{self.bin}:{os.environ['PATH']}",
            INSTALL_LOCK_DIR=str(self.tmp / "lock"),
            PASS_DIR=str(self.passes),
            TV_INSTALL_DIR=str(self.dir),
            ADB_LOG=str(self.adb_log),
            ADB_RELEASE_FILE=str(self.release_file),
            ADB_PREVIEW_FILE=str(self.preview_file),
            ADB_INSTALL_TARGET=str(self.preview_file),
            ADB_NOW=self.now,
            ADB_FRONT="",
            ADB_SESSION="",
            AAPT2=str(self.bin / "aapt2"),
            AAPT2_PACKAGE=self.package,
            TV="tv.example:5555",
            WAIT_MAX_S="0",
        )
        env.update({k: str(v) for k, v in extra.items()})
        return subprocess.run([str(TV_INSTALL), *args], env=env, capture_output=True, text=True, timeout=60)

    def apk(self):
        path = self.tmp / PREVIEW_NAME
        path.write_bytes(b"arm preview")
        return path

    def log(self):
        return self.adb_log.read_text() if self.adb_log.exists() else ""

    def test_sprint_installs_a_preview_id_apk_without_any_pass_file(self):
        done = self.run_sprint(["--sprint", str(self.apk())])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"install -r {self.apk()}", self.log())
        self.assertNotIn("monkey", self.log())
        self.assertIn("not launched", done.stdout)
        self.assertEqual(self.preview_file.read_text().strip(), VERSION)
        self.assertFalse(list(self.passes.iterdir()))

    def test_sprint_refuses_the_release_id_even_with_a_preview_name(self):
        self.package = "dev.utubot.tv"
        done = self.run_sprint(["--sprint", str(self.apk())])
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertNotIn("install -r", self.log())
        self.assertIn("REFUSED", (self.dir / "log.txt").read_text())

    def test_sprint_refuses_a_misnamed_apk(self):
        path = self.tmp / f"u-tubot_{VERSION}_armeabi-v7a.apk"
        path.write_bytes(b"release apk")
        done = self.run_sprint(["--sprint", str(path)])
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertNotIn("install -r", self.log())

    def test_sprint_waits_while_the_tv_is_playing(self):
        done = self.run_sprint(["--sprint", str(self.apk())], ADB_SESSION="package=dev.utubot.tv.preview state=3")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertNotIn("install -r", self.log())


class PreviewInstallFirstTests(unittest.TestCase):
    BRANCH = "devel"
    SHA = "a1b2c3d4" + "e" * 32
    SERIES = "0.3"
    RELEASE_PATCH = 12
    TV = "192.168.1.130:5555"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.worktrees = self.root / "worktrees"
        self.devices_file = self.root / "adb-devices"
        self.devices_file.write_text(self.TV + "\n")
        self.worktree = self.worktrees / f"preview-{preview.slug(self.BRANCH)}"
        self.out = self.home / "apks" / preview.slug(self.BRANCH)
        self.porcelain: list[Path] = []
        self.suite_code = 0
        self.suite_output: list[str] = []
        self.sign_off = True
        self.runs: list[tuple[list[str], dict, Path | None]] = []

    @property
    def version(self):
        return preview.preview_version(self.SERIES, self.RELEASE_PATCH, f"sha{self.SHA[:8]}")

    def run_pipeline(self, *argv):
        if "--devices" not in argv:
            argv = (*argv, "--devices", str(self.devices_file))
        out, err = io.StringIO(), io.StringIO()
        env = {"UTUBOT_PREVIEW_HOME": str(self.home), "UTUBOT_PREVIEW_WORKTREES": str(self.worktrees),
               "UTUBOT_PREVIEW_REMOTE": "origin"}
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(preview, "git", self.fake_git),
                mock.patch.object(preview, "series", lambda: self.SERIES),
                mock.patch.object(preview, "release_patch", lambda s: self.RELEASE_PATCH),
                mock.patch.object(preview, "run_stream", self.fake_run_stream),
                mock.patch.object(preview, "run", self.fake_run),
                mock.patch.object(preview.shutil, "which", lambda name: f"/usr/local/bin/{name}"),
                mock.patch.object(preview.subprocess, "run", lambda argv, **kw: SimpleNamespace(returncode=0, stdout="")),
                mock.patch.dict(os.environ, env),
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err),
            ):
                stack.enter_context(patch)
            code = preview.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def fake_git(self, *args):
        if args[0] == "fetch":
            return ""
        if args[0] == "rev-parse":
            return self.SHA
        if list(args)[:2] == ["worktree", "list"]:
            return "\n".join(f"worktree {p}" for p in self.porcelain)
        if list(args)[:2] == ["worktree", "add"]:
            path = Path(args[4])
            path.mkdir(parents=True, exist_ok=True)
            self.porcelain.append(path)
            return ""
        return ""

    def unlease(self, argv):
        return argv[argv.index("--") + 1:] if argv and argv[0] == preview.LEASE_PROGRAM else list(argv)

    def fake_run_stream(self, argv, cwd=None, env=None, timeout=None, keep=preview.OUTPUT_TAIL_LINES):
        self.runs.append((list(argv), dict(env or {}), Path(cwd) if cwd else None))
        inner = self.unlease(argv)
        if Path(inner[0]).name == "gradlew":
            version = env["UTUBOT_VERSION_NAME"]
            suffixed = any(a == f"-P{preview.APP_ID_PROPERTY}={preview.PREVIEW_SUFFIX}" for a in inner)
            abi = preview.TV_ABI if suffixed else preview.X86_ABI
            outputs = Path(cwd) / preview.APK_OUTPUT
            outputs.mkdir(parents=True, exist_ok=True)
            (outputs / preview.apk_names(version, abi)[1 if suffixed else 0]).write_bytes(f"{abi} bytes".encode())
            return 0, []
        if Path(inner[0]).name == "happy_path.sh":
            if self.sign_off:
                version = Path(inner[1]).name[len("u-tubot_"):-len("_x86.apk")]
                results = Path(env["HP_RESULTS"])
                results.mkdir(parents=True, exist_ok=True)
                (results / f"pass-{version}.json").write_text(json.dumps(
                    {"result": "pass", "version": version, "apk_sha256": preview.sha256_of(Path(inner[1]))}))
            return self.suite_code, list(self.suite_output)
        raise AssertionError(f"unexpected {argv[0]}")

    def fake_run(self, argv, cwd=None, env=None, timeout=None):
        self.runs.append((list(argv), dict(env or {}), Path(cwd) if cwd else None))
        return 0

    def tools(self):
        return [Path(self.unlease(argv)[0]).name for argv, _e, _c in self.runs]

    def test_install_first_installs_the_tv_apk_before_building_x86(self):
        code, out, _err = self.run_pipeline(self.BRANCH, "--install-first")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tools(), ["gradlew", "tv-install", "gradlew", "happy_path.sh"])
        install = [argv for argv, _e, _c in self.runs if Path(argv[0]).name == "tv-install"][0]
        self.assertEqual(install, [str(preview.TV_INSTALL_SCRIPT), "--sprint",
                                   str(self.out / preview.apk_names(self.version, preview.TV_ABI)[1])])
        record = json.loads((self.home / "timings.jsonl").read_text().strip().splitlines()[-1])
        self.assertEqual(record["results"], {"build_arm": "pass", "install": "pass", "build_x86": "pass", "happy_path": "pass"})

    def test_install_first_still_installs_when_the_walk_is_red(self):
        self.suite_code = 1
        self.sign_off = False
        self.suite_output = ["step 3 FAIL: the film never played"]
        code, _out, _err = self.run_pipeline(self.BRANCH, "--install-first")
        self.assertEqual(code, 1)
        self.assertIn("tv-install", self.tools())
        self.assertLess(self.tools().index("tv-install"), self.tools().index("happy_path.sh"))


class SprintWalkAfterTests(unittest.TestCase):
    COMMIT = "a" * 40
    NUMBER = "42"
    TARGET = "tv-onn"
    ADDRESS = "192.168.1.130:5555"
    SERIAL = "GUSA2431032935"
    VERSION = "0.3.13-sha" + "a" * 8

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "sprint"
        self.preview_home = self.root / "preview-home"
        self.targets = self.root / "sprint-targets"
        self.targets.write_text(f"{self.TARGET} {self.ADDRESS}\n")
        self.after_config = self.root / "sprint-config-after"
        self.after_config.write_text("walk = after\n")
        self.before_config = self.root / "sprint-config-before"
        self.before_config.write_text("walk = before\n")
        self.commands: list[tuple[list[str], dict]] = []
        self.preview_rc = 0
        self.happy_fail = False
        self.package = sprint.PREVIEW_APP_ID
        self.adb_off: set[str] = set()
        self.adb_serials: dict[str, str] = {}
        self.adb_listed: list[str] = []
        self.adb_mdns = ""

    def fake_adb(self, argv):
        address = argv[2] if len(argv) > 2 and argv[1] == "-s" else ""
        if argv[1:] == ["devices"]:
            return 0, "List of devices attached\n" + "".join(f"{name}\tdevice\n" for name in self.adb_listed)
        if argv[1:] == ["mdns", "services"]:
            return 0, self.adb_mdns
        if argv[1] == "connect":
            return 0, "connected\n"
        if argv[1] == "-s" and "get-state" in argv:
            return (1, "error\n") if address in self.adb_off else (0, "device\n")
        if argv[1] == "-s" and "getprop" in argv:
            return 0, self.adb_serials.get(address, "") + "\n"
        raise AssertionError(f"adb command not faked: {argv}")

    def fake_git(self, *args):
        if args[0] == "fetch":
            return ""
        if args[0] == "rev-parse" and "devel" in args[1]:
            return self.COMMIT
        if args[0] == "rev-parse":
            return "b" * 40
        if args[0] == "diff":
            return "common/src/main/java/dev/utubot/Thing.java"
        raise AssertionError(f"git {' '.join(args)}")

    def fake_preview(self, argv, env):
        if "--install-first" not in argv and "--build-only" not in argv:
            raise AssertionError(f"preview without a mode: {argv}")
        home = Path((env or {}).get("UTUBOT_PREVIEW_HOME", str(self.preview_home)))
        apks = home / "apks" / preview.slug("devel")
        apks.mkdir(parents=True, exist_ok=True)
        (apks / preview.apk_names(self.VERSION, preview.X86_ABI)[0]).write_bytes(b"x86 apk")
        (apks / preview.apk_names(self.VERSION, preview.TV_ABI)[1]).write_bytes(b"tv apk bytes")
        install_first = "--install-first" in argv
        results = {"build_arm": "pass", "build_x86": "pass",
                   "happy_path": "fail" if self.happy_fail else "pass"}
        if install_first:
            results = {"build_arm": "pass", "install": "pass", **results}
        record = {"branch": "devel", "sha": self.COMMIT, "version": self.VERSION, "results": results,
                  "exit": 1 if self.happy_fail else 0,
                  "final": "failed at happy_path" if self.happy_fail else
                           "installed on 1 device(s)" if install_first else "built, not installed (--build-only)"}
        with (home / "timings.jsonl").open("a") as log:
            log.write(json.dumps(record) + "\n")
        return (1 if self.happy_fail else 0,
                "step 3 FAIL: the film never played\n" if self.happy_fail else "")

    def fake_run_command(self, argv, env=None, timeout=None):
        self.commands.append((list(argv), dict(env or {})))
        if Path(argv[0]).name == "aapt2":
            return 0, f"{self.package}\n"
        if "utubot-preview" in argv[0] or Path(argv[0]).name == "utubot-preview":
            return self.fake_preview(argv, env)
        if argv[0] == "fake-installer":
            return 0, "fake ok\n"
        if argv[0] == "adb":
            return self.fake_adb(argv)
        raise AssertionError(f"command not faked: {argv}")

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(sprint, "git", self.fake_git),
                mock.patch.object(sprint, "run_command", self.fake_run_command),
                mock.patch.object(sprint, "free_bytes", lambda path: sprint.MIN_FREE_BYTES * 2),
                mock.patch.dict(os.environ, {"UTUBOT_PREVIEW_HOME": str(self.preview_home)}),
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err),
            ):
                stack.enter_context(patch)
            code = sprint.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def build(self, config):
        return self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                             "--home", str(self.home), "--targets", str(self.targets),
                             "--preview", str(PREVIEW_SCRIPT), "--config", str(config))

    def test_shipped_config_defaults_to_walk_after(self):
        self.assertEqual(sprint.read_config(SPRINT_CONFIG).get("walk"), "after")
        self.assertTrue(sprint.walk_after(sprint.read_config(SPRINT_CONFIG)))

    def test_walk_after_passes_install_first_and_installs_before_the_walk(self):
        code, out, err = self.build(self.after_config)
        self.assertEqual(code, 0, (out, err))
        self.assertIn("sprint: walk: pass", out)
        preview_calls = [c for c in self.commands if "utubot-preview" in c[0][0]]
        self.assertEqual(len(preview_calls), 1)
        self.assertIn("--install-first", preview_calls[0][0])
        self.assertNotIn("--build-only", preview_calls[0][0])
        devices = Path(preview_calls[0][0][preview_calls[0][0].index("--devices") + 1])
        self.assertEqual(devices.read_text().strip(), self.ADDRESS)

    def test_red_walk_after_install_leaves_the_build_installed_and_exits_0(self):
        self.happy_fail = True
        code, out, err = self.build(self.after_config)
        self.assertEqual(code, 0, (out, err))
        self.assertIn("sprint: walk: fail step 3 failed: the film never played", out)
        record = json.loads((sprint.job_dir(self.home, self.NUMBER) / "build.json").read_text())
        self.assertEqual(record["walk"], "fail")
        self.assertTrue(record["installed"])
        self.commands.clear()
        code, out, err = self.run_main("install", self.NUMBER, self.TARGET,
                                       "--home", str(self.home), "--targets", str(self.targets),
                                       "--installer", "fake-installer", "--config", str(self.after_config))
        self.assertEqual(code, 0, (out, err))
        self.assertIn("sprint: walk: fail step 3 failed: the film never played", out)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_walk_before_still_gates_the_build_on_the_walk(self):
        self.happy_fail = True
        code, _out, _err = self.build(self.before_config)
        self.assertEqual(code, 1)
        self.assertFalse((sprint.job_dir(self.home, self.NUMBER) / "build.json").exists())

    def test_walk_after_build_uses_the_serial_to_write_the_found_address(self):
        self.targets.write_text(f"{self.TARGET} {self.ADDRESS} {self.SERIAL}\n")
        moved = "192.168.1.150:5555"
        self.adb_off = {self.ADDRESS}
        self.adb_listed = [moved]
        self.adb_serials = {moved: self.SERIAL}
        code, out, err = self.build(self.after_config)
        self.assertEqual(code, 0, (out, err))
        preview_calls = [c for c in self.commands if "utubot-preview" in c[0][0]]
        devices = Path(preview_calls[0][0][preview_calls[0][0].index("--devices") + 1])
        self.assertEqual(devices.read_text().strip(), moved)

    def test_walk_after_build_is_off_when_no_device_has_the_serial(self):
        self.targets.write_text(f"{self.TARGET} {self.ADDRESS} {self.SERIAL}\n")
        self.adb_off = {self.ADDRESS}
        code, out, _err = self.build(self.after_config)
        self.assertEqual(code, 75)
        self.assertIn(f"sprint: waiting | device_off: {self.TARGET}", out)
        self.assertFalse([c for c in self.commands if "utubot-preview" in c[0][0]])


if __name__ == "__main__":
    unittest.main()
