"""scripts/utubot-preview: the version, code, file names and pass-file rules of a preview build (no Android SDK, no device).

    python3 -m unittest discover -s scripts/tests -p "test_utubot_preview.py"

The script is loaded by path (`SourceFileLoader`): it is the one Python tool in `scripts/` without a `.py` suffix.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = ROOT / "scripts" / "utubot-preview"
BUILD_GRADLE = ROOT / "smarttubetv" / "build.gradle"
CHECK_MANIFEST = ROOT / "scripts" / "check_preview_manifest.py"
TV_INSTALL = ROOT / "scripts" / "devices" / "tv-install"

loader = importlib.machinery.SourceFileLoader("utubot_preview", str(SCRIPT))
spec = importlib.util.spec_from_loader("utubot_preview", loader)
preview = importlib.util.module_from_spec(spec)
sys.modules["utubot_preview"] = preview
loader.exec_module(preview)


class VersionTests(unittest.TestCase):
    def test_release_patch_takes_the_highest_patch_in_the_series(self):
        tags = "utubot-v0.3.4\nutubot-v0.3.12\nutubot-v0.3.9\nutubot-v0.30.1\nutubot-v0.3.12-rc1\nutubot-v0.4.2"
        with mock.patch.object(preview, "git", lambda *args, **kwargs: tags):
            self.assertEqual(preview.release_patch("0.3"), 12)

    def test_release_patch_is_zero_without_tags(self):
        with mock.patch.object(preview, "git", lambda *args, **kwargs: ""):
            self.assertEqual(preview.release_patch("0.3"), 0)

    def test_preview_version_is_above_release_and_installed_patch(self):
        self.assertEqual(preview.preview_version("0.3", 12, "pr641"), "0.3.13-pr641")

    def test_preview_version_starts_at_patch_one_without_release_or_install(self):
        self.assertEqual(preview.preview_version("0.3", 0, "sha1234abcd"), "0.3.1-sha1234abcd")

    def test_version_code_is_explicit_and_above_release_and_installed(self):
        self.assertEqual(preview.preview_version_code("0.3", 12), 3013)
        self.assertEqual(preview.preview_version_code("1.2", 0), 1002001)

    def test_the_version_steps_equal_the_ones_in_build_gradle(self):
        source = BUILD_GRADLE.read_text()
        major = re.search(r"def utubotVersionMajorStep = (\d+)", source)
        minor = re.search(r"def utubotVersionMinorStep = (\d+)", source)
        self.assertIsNotNone(major, "utubotVersionMajorStep is gone from build.gradle")
        self.assertIsNotNone(minor, "utubotVersionMinorStep is gone from build.gradle")
        self.assertEqual(preview.VERSION_MAJOR_STEP, int(major.group(1)))
        self.assertEqual(preview.VERSION_MINOR_STEP, int(minor.group(1)))

    def test_pr_suffix_version_keeps_the_name_parseable_for_build_gradle(self):
        source = BUILD_GRADLE.read_text()
        literal = re.search(r"name =~ /(\^[^/]+)/", source)
        self.assertIsNotNone(literal, "utubotVersionCodeOf must match the name with a regex literal")
        pattern = re.compile(literal.group(1))
        name = preview.preview_version("0.3", 12, "pr641")
        self.assertEqual(name, "0.3.13-pr641")
        groups = pattern.match(name).groups()
        self.assertEqual(groups, ("0", "3", "13"))
        self.assertEqual(
            int(groups[0]) * preview.VERSION_MAJOR_STEP
            + int(groups[1]) * preview.VERSION_MINOR_STEP
            + int(groups[2]),
            preview.preview_version_code("0.3", 12),
        )

    def test_preview_apk_name_is_separate_from_the_release_name(self):
        release, preview_name = preview.apk_names("0.3.13-pr641", "arm64-v8a")
        self.assertEqual(release, "u-tubot_0.3.13-pr641_arm64-v8a.apk")
        self.assertEqual(preview_name, "u-tubot_0.3.13-pr641_preview_arm64-v8a.apk")

    def test_preview_apk_name_is_the_one_build_gradle_writes(self):
        source = BUILD_GRADLE.read_text()
        self.assertIn('def previewTag = utubotAppIdSuffix ? "_preview" : ""', source)
        fmt = re.search(r'sprintf\("([^"]+\.apk)", \[project, version, previewTag, arch\]\)', source)
        self.assertIsNotNone(fmt, "the utubot APK name must be built from project, version, previewTag and arch")
        built = fmt.group(1) % ("u-tubot", "0.3.13-pr641", preview.PREVIEW_TAG, "armeabi-v7a")
        self.assertEqual(built, preview.apk_names("0.3.13-pr641", "armeabi-v7a")[1])
        self.assertEqual(preview.PREVIEW_TAG, "_preview")

    def test_slug_keeps_branches_that_sanitise_alike_apart(self):
        self.assertNotEqual(preview.slug("feat/a-b"), preview.slug("feat-a/b"))
        self.assertTrue(preview.slug("feat/a-b").startswith("feat-a-b-"))
        self.assertEqual(preview.slug("feat/x"), preview.slug("feat/x"))


class HappyPathPassTests(unittest.TestCase):
    def test_happy_path_pass_needs_this_exact_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp)
            digest = hashlib.sha256(b"apk bytes").hexdigest()
            record = {"result": "pass", "version": "0.3.13-pr641", "apk_sha256": digest}
            (results / "pass-0.3.13-pr641.json").write_text(json.dumps(record))
            self.assertTrue(preview.happy_path_pass(results, "0.3.13-pr641", digest))
            self.assertFalse(
                preview.happy_path_pass(results, "0.3.13-pr641", hashlib.sha256(b"other").hexdigest())
            )
            self.assertFalse(preview.happy_path_pass(results, "0.3.14-pr641", digest))

    def test_happy_path_pass_refuses_a_failed_or_missing_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp)
            digest = "abc"
            (results / "pass-0.3.13-pr641.json").write_text(
                json.dumps({"result": "fail", "version": "0.3.13-pr641", "apk_sha256": digest})
            )
            self.assertFalse(preview.happy_path_pass(results, "0.3.13-pr641", digest))
            self.assertFalse(preview.happy_path_pass(results, "0.3.99-pr1", digest))

    def test_sha256_of_reads_a_file_in_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apk"
            data = os.urandom(3 * preview.HASH_CHUNK_BYTES + 7)
            path.write_bytes(data)
            self.assertEqual(preview.sha256_of(path), hashlib.sha256(data).hexdigest())


class PreviewAppIdTests(unittest.TestCase):
    def test_the_preview_app_id_agrees_across_the_files_that_carry_it(self):
        gradle = BUILD_GRADLE.read_text()
        app_id = re.search(r'def utubotAppId = "([^"]+)"', gradle)
        self.assertIsNotNone(app_id, "utubotAppId is gone from build.gradle")
        self.assertEqual(preview.APP_ID, app_id.group(1))
        self.assertEqual(preview.PREVIEW_APP_ID, app_id.group(1) + preview.PREVIEW_SUFFIX)
        self.assertIn(f'APP_ID = "{preview.PREVIEW_APP_ID}"', CHECK_MANIFEST.read_text())
        tv_install = TV_INSTALL.read_text()
        self.assertIn(f"PKG={preview.APP_ID}\n", tv_install)
        self.assertIn(f"PREVIEW_PKG={preview.PREVIEW_APP_ID}\n", tv_install)


class FetchBranchTests(unittest.TestCase):
    def test_fetch_branch_takes_the_remote_head_before_the_local_one(self):
        calls = []

        def fake_git(*args):
            calls.append(list(args))
            return "b" * 40

        with mock.patch.object(preview, "git", fake_git):
            self.assertEqual(preview.fetch_branch("feat/x"), "b" * 40)
        self.assertEqual(
            calls,
            [
                ["fetch", "-q", "origin", "+refs/heads/feat/x:refs/remotes/origin/feat/x"],
                ["rev-parse", "refs/remotes/origin/feat/x^{commit}"],
            ],
        )

    def test_fetch_branch_says_when_the_remote_failed_and_uses_the_local_head(self):
        calls = []

        def fake_git(*args):
            calls.append(list(args))
            if args[0] == "fetch":
                raise RuntimeError("no route to host")
            return "c" * 40

        notes = []
        with mock.patch.object(preview, "git", fake_git):
            with mock.patch.object(sys, "stderr") as err:
                err.write.side_effect = lambda text: notes.append(text)
                self.assertEqual(preview.fetch_branch("feat/x"), "c" * 40)
        self.assertEqual(calls[-1], ["rev-parse", "feat/x^{commit}"])
        self.assertTrue(any("no route to host" in note and "feat/x" in note for note in notes), notes)

    def test_a_branch_nowhere_exits_2(self):
        def fake_git(*args):
            raise RuntimeError("no such branch")

        with mock.patch.object(preview, "git", fake_git):
            with mock.patch.object(sys, "stderr"):
                with self.assertRaises(SystemExit) as caught:
                    preview.fetch_branch("nope/nope")
        self.assertEqual(caught.exception.code, 2)


class InstalledPatchTests(unittest.TestCase):
    def test_installed_patch_continues_past_a_timed_out_package(self):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv[-1])
            if argv[-1] == preview.APP_ID:
                raise subprocess.TimeoutExpired(argv, preview.DEVICE_QUERY_TIMEOUT_S)

            class Out:
                stdout = "    versionName=0.3.7\n"

            return Out()

        with mock.patch.object(preview.subprocess, "run", fake_run):
            self.assertEqual(preview.installed_patch("0.3", "adb", ["dev1:5555"]), 7)
        self.assertIn(preview.PREVIEW_APP_ID, calls)

    def test_installed_patch_ignores_an_unreachable_device_and_says_so(self):
        stderr = []

        def fake_run(argv, **kwargs):
            raise OSError("no adb here")

        with mock.patch.object(preview.subprocess, "run", fake_run):
            with mock.patch.object(sys, "stderr") as err:
                err.write.side_effect = lambda text: stderr.append(text)
                self.assertEqual(preview.installed_patch("0.3", "adb", ["dev1:5555"]), 0)
        self.assertTrue(any("dev1:5555" in line and preview.APP_ID in line for line in stderr), stderr)


class PlanTests(unittest.TestCase):
    def run_plan(self, argv, release=12, sha="a" * 40):
        def never_run(*args, **kwargs):
            raise AssertionError("the plan must not build or install anything")

        out = []
        with mock.patch.object(preview, "series", lambda: "0.3"):
            with mock.patch.object(preview, "fetch_branch", lambda branch: sha):
                with mock.patch.object(preview, "release_patch", lambda series_name: release):
                    with mock.patch.object(preview.subprocess, "run", never_run):
                        with mock.patch.object(sys.stdout, "write", side_effect=lambda text: out.append(text)):
                            rc = preview.main(["--plan"] + argv)
        return rc, "".join(out)

    def test_plan_prints_version_code_and_names_without_building(self):
        rc, text = self.run_plan(["feat/x", "--pr", "641"])
        self.assertEqual(rc, 0)
        self.assertIn("version 0.3.13-pr641 (versionCode 3013)", text)
        self.assertIn("u-tubot_0.3.13-pr641_preview_armeabi-v7a.apk", text)
        self.assertIn("aaaaaaaa", text)

    def test_plan_says_when_the_installed_build_is_not_considered(self):
        rc, text = self.run_plan(["feat/x"], release=99)
        self.assertEqual(rc, 0)
        self.assertIn(
            "base patch 99 (the newest release; the installed build is not considered, "
            "pass --installed-patch N when a TV carries one)",
            text,
        )
        self.assertIn("version 0.3.100-shaaaaaaaaa (versionCode 3100)", text)

    def test_plan_takes_the_installed_patch_above_the_newest_release(self):
        rc, text = self.run_plan(["feat/x", "--pr", "641", "--installed-patch", "101"], release=99)
        self.assertEqual(rc, 0)
        self.assertIn("base patch 101 (the newest release 99, the installed build 101)", text)
        self.assertIn("version 0.3.102-pr641 (versionCode 3102)", text)
        self.assertIn("u-tubot_0.3.102-pr641_preview_x86.apk", text)

    def test_help_exits_0_and_shows_the_documented_command(self):
        out = []
        with mock.patch.object(sys.stdout, "write", side_effect=lambda text: out.append(text)):
            rc = preview.main(["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("--plan BRANCH", "".join(out))

    def test_an_unknown_branch_exits_2(self):
        with mock.patch.object(preview, "git", side_effect=RuntimeError("no such branch")):
            with mock.patch.object(sys, "stderr"):
                with self.assertRaises(SystemExit) as caught:
                    preview.main(["--plan", "nope/nope"])
        self.assertEqual(caught.exception.code, 2)

    def test_a_series_file_that_is_not_major_minor_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            series_file = Path(tmp) / "utubot.version"
            series_file.write_text("0.3.1")
            with mock.patch.object(preview, "SERIES_FILE", series_file):
                with self.assertRaises(SystemExit) as caught:
                    preview.main(["--plan", "feat/x"])
        self.assertEqual(caught.exception.code, 2)


class PipelineTests(unittest.TestCase):
    """The whole pipeline with every outside tool replaced by a fake that records its arguments: git, Gradle, the happy-path
    suite and tv-install (the pattern of scripts/tests/test_check.py). Nothing is built, no emulator starts, no TV is touched."""

    BRANCH = "conduktor/UTB-1145"
    SHA = "a1b2c3d4" + "e" * 32
    SERIES = "0.3"
    RELEASE_PATCH = 12
    TV = "192.168.1.195:5555"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.worktrees = self.root / "worktrees"
        self.devices_file = self.root / "adb-devices"
        self.worktree = self.worktrees / f"preview-{preview.slug(self.BRANCH)}"
        self.out = self.home / "apks" / preview.slug(self.BRANCH)
        self.porcelain: list[Path] = []
        self.gradle: list[tuple[int, str]] = []
        self.suite_code = 0
        self.suite_output: list[str] = []
        self.sign_off = True
        self.installs: list[int] = []
        self.runs: list[tuple[list[str], dict, Path | None]] = []
        self.git_calls: list[list[str]] = []
        self.apks: list[Path] = []
        self.env = {
            "UTUBOT_PREVIEW_HOME": str(self.home),
            "UTUBOT_PREVIEW_WORKTREES": str(self.worktrees),
            "UTUBOT_PREVIEW_REMOTE": "origin",
        }

    @property
    def version(self) -> str:
        return preview.preview_version(self.SERIES, self.RELEASE_PATCH, f"sha{self.SHA[:8]}")

    def write_devices(self, *addresses: str) -> None:
        """The gitignored device list; no addresses means no list at all."""
        if addresses:
            self.devices_file.write_text("\n".join(addresses) + "\n")
        elif self.devices_file.exists():
            self.devices_file.unlink()

    def run_pipeline(self, *argv: str) -> tuple[int, str, str]:
        """One run; the device list is always the temporary one, so a test never reads the owner's `adb-devices`."""
        if "--devices" not in argv:
            argv = (*argv, "--devices", str(self.devices_file))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(preview, "git", self.fake_git),
                mock.patch.object(preview, "series", lambda: self.SERIES),
                mock.patch.object(preview, "release_patch", lambda series_name: self.RELEASE_PATCH),
                mock.patch.object(preview, "run_stream", self.fake_run_stream),
                mock.patch.object(preview, "run", self.fake_run),
                mock.patch.object(preview.shutil, "which", lambda name: f"/usr/local/bin/{name}"),
                mock.patch.object(preview.subprocess, "run", lambda argv, **kwargs: SimpleNamespace(returncode=0, stdout="")),
                mock.patch.dict(os.environ, self.env),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                stack.enter_context(patch)
            code = preview.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def fake_git(self, *args):
        self.git_calls.append(list(args))
        if args[0] == "fetch":
            return ""
        if args[0] == "rev-parse":
            return self.SHA
        if list(args)[:2] == ["worktree", "list"]:
            return "\n".join(f"worktree {path}" for path in self.porcelain)
        if list(args)[:2] == ["worktree", "remove"]:
            self.porcelain = [path for path in self.porcelain if str(path) != args[3]]
            shutil.rmtree(args[3], ignore_errors=True)
            return ""
        if list(args)[:2] == ["worktree", "prune"]:
            return ""
        if list(args)[:2] == ["worktree", "add"]:
            path = Path(args[4])
            path.mkdir(parents=True, exist_ok=True)
            self.porcelain.append(path)
            return ""
        raise AssertionError(f"the pipeline ran git {' '.join(args)}, which this test does not fake")

    def fake_run_stream(self, argv, cwd=None, env=None, timeout=None, keep=preview.OUTPUT_TAIL_LINES):
        self.runs.append((list(argv), dict(env or {}), Path(cwd) if cwd else None))
        inner = self.unlease(argv)
        if Path(inner[0]).name == "gradlew":
            code, output = self.gradle.pop(0) if self.gradle else (0, "")
            if code == 0:
                self.make_apk(cwd, env or {}, inner)
            return code, output.splitlines()[-keep:] if output else []
        if Path(inner[0]).name == "happy_path.sh":
            self.sign_off_apk(Path(inner[1]), env or {})
            return self.suite_code, list(self.suite_output)
        raise AssertionError(f"the pipeline ran {argv[0]}, which this test does not fake")

    def fake_run(self, argv, cwd=None, env=None, timeout=None):
        self.runs.append((list(argv), dict(env or {}), Path(cwd) if cwd else None))
        return self.installs.pop(0) if self.installs else 0

    @staticmethod
    def unlease(argv: list[str]) -> list[str]:
        return argv[argv.index("--") + 1:] if argv and argv[0] == preview.LEASE_PROGRAM else list(argv)

    def make_apk(self, cwd, env, inner) -> None:
        """What Gradle writes: one APK of the ABI the run asked for, named for UTUBOT_VERSION_NAME and `-PappIdSuffix`."""
        version = env["UTUBOT_VERSION_NAME"]
        suffixed = any(arg == f"-P{preview.APP_ID_PROPERTY}={preview.PREVIEW_SUFFIX}" for arg in inner)
        abi = preview.TV_ABI if suffixed else preview.X86_ABI
        name = preview.apk_names(version, abi)[1 if suffixed else 0]
        outputs = Path(cwd) / preview.APK_OUTPUT
        outputs.mkdir(parents=True, exist_ok=True)
        (outputs / name).write_bytes(f"{name} bytes".encode())
        self.apks.append(outputs / name)

    def sign_off_apk(self, apk: Path, env) -> None:
        """What the suite writes when it passes: `pass-<version>.json` naming this exact APK."""
        if not self.sign_off:
            return
        version = apk.name[len("u-tubot_"):-len("_x86.apk")]
        results = Path(env["HP_RESULTS"])
        results.mkdir(parents=True, exist_ok=True)
        record = {"result": "pass", "version": version, "apk_sha256": preview.sha256_of(apk)}
        (results / f"pass-{version}.json").write_text(json.dumps(record))

    def timings(self) -> list[dict]:
        path = self.home / "timings.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def calls(self, tool: str) -> list[list[str]]:
        found = []
        for argv, _env, _cwd in self.runs:
            inner = self.unlease(argv)
            if Path(inner[0]).name == tool:
                found.append(inner)
        return found

    def env_of(self, tool: str) -> dict:
        for argv, env, _cwd in self.runs:
            if Path(argv[0]).name == tool:
                return env
        raise AssertionError(f"{tool} was never run")

    def last_line(self, out: str) -> str:
        return out.strip().splitlines()[-1]

    def test_the_stages_run_in_order_and_each_is_timed(self):
        self.write_devices(self.TV)
        code, out, _err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, 0)
        self.assertEqual(self.last_line(out), "preview: installed on 1 device(s)")
        record = self.timings()[-1]
        self.assertEqual(list(record["stages_s"]), list(preview.STAGES))
        self.assertTrue(all(isinstance(seconds, float) and seconds >= 0 for seconds in record["stages_s"].values()))
        self.assertEqual(
            record["results"], {"build_x86": "pass", "happy_path": "pass", "build_arm": "pass", "install": "pass"}
        )
        tools = [Path(argv[0]).name for argv, _env, _cwd in self.runs]
        self.assertEqual(tools, ["conduktor-lease", "happy_path.sh", "conduktor-lease", "tv-install"])

    def test_gradle_runs_under_the_android_build_lease_and_never_under_flock(self):
        self.write_devices(self.TV)
        with mock.patch.dict(os.environ, {preview.LEASE_WAIT_ENV: "42"}):
            code, _out, _err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, 0)
        gradle = self.calls("gradlew")
        self.assertEqual(len(gradle), 2)
        for argv, _env, _cwd in self.runs:
            if argv[0] == preview.LEASE_PROGRAM:
                self.assertEqual(argv[:5], [preview.LEASE_PROGRAM, "--wait", "42", preview.LEASE_NAME, "--"])
        for argv in gradle:
            self.assertEqual(argv[0], str(self.worktree / "gradlew"))
            self.assertIn(preview.GRADLE_TASK, argv)
        self.assertIn(f"-P{preview.APP_ID_PROPERTY}={preview.PREVIEW_SUFFIX}", gradle[1])
        self.assertNotIn(f"-P{preview.APP_ID_PROPERTY}={preview.PREVIEW_SUFFIX}", gradle[0])
        flat = [arg for argv, _env, _cwd in self.runs for arg in argv]
        self.assertNotIn("flock", flat)
        self.assertFalse([arg for arg in flat if "utubot-android.lock" in arg or "utubot-emulator.lock" in arg])

    def test_the_happy_path_is_not_started_under_a_lock_held_by_the_script(self):
        code, _out, _err = self.run_pipeline(self.BRANCH, "--no-install")
        self.assertEqual(code, 0)
        suite = [argv for argv, _env, _cwd in self.runs if Path(argv[0]).name == "happy_path.sh"]
        self.assertEqual(len(suite), 1)
        self.assertEqual(suite[0][0], str(self.worktree / "scripts" / "happy_path.sh"))
        self.assertEqual(suite[0][1], str(self.out / preview.apk_names(self.version, preview.X86_ABI)[0]))
        env = self.env_of("happy_path.sh")
        self.assertEqual(env["HP_RESULTS"], str(self.home / "happy-path"))
        self.assertNotIn("HP_LOCKED", env)
        self.assertNotIn("HP_EMU_LOCKED", env)
        self.assertEqual(Path(suite[0][0]).name, "happy_path.sh")
        self.assertEqual(len(suite[0]), 2)

    def test_a_busy_lease_stops_with_no_verdict_and_exit_75_and_does_not_retry(self):
        self.write_devices(self.TV)
        self.gradle = [(preview.EXIT_LEASE_BUSY, "the lease is held")]
        code, out, _err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, preview.EXIT_LEASE_BUSY)
        self.assertIn("preview: no verdict (build lease busy)", out)
        self.assertEqual(self.last_line(out), "preview: failed at build_x86")
        self.assertEqual(len(self.calls("gradlew")), 1)
        self.assertEqual([Path(argv[0]).name for argv, _e, _c in self.runs], ["conduktor-lease"])
        self.assertEqual(self.timings()[-1]["exit"], preview.EXIT_LEASE_BUSY)

    def test_a_failed_build_exits_1_and_prints_the_tail(self):
        lines = [f"gradle line {number:03d}" for number in range(60)]
        self.gradle = [(1, "\n".join(lines))]
        code, out, err = self.run_pipeline(self.BRANCH, "--no-install")
        self.assertEqual(code, 1)
        self.assertEqual(self.last_line(out), "preview: failed at build_x86")
        self.assertIn("gradle line 059", err)
        self.assertNotIn("gradle line 000", err)
        self.assertEqual(sum(1 for line in err.splitlines() if line.startswith("  | gradle line")), preview.OUTPUT_TAIL_LINES)

    def test_no_pass_for_the_tested_apk_means_no_arm_build_and_no_install(self):
        self.write_devices(self.TV)
        self.sign_off = False
        self.suite_output = ["step 3 play a stream, Back returns to the browse screen", "step 3 FAIL: the film never played"]
        code, out, err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, 1)
        self.assertEqual(self.last_line(out), "preview: failed at happy_path")
        self.assertIn("step 3 failed: the film never played", err)
        self.assertEqual(len(self.calls("gradlew")), 1)
        self.assertEqual(self.calls("tv-install"), [])
        self.assertEqual(self.timings()[-1]["results"]["happy_path"], "fail")

    def test_build_only_makes_the_tv_apk_but_never_installs(self):
        self.write_devices(self.TV)
        code, out, _err = self.run_pipeline(self.BRANCH, "--build-only")
        self.assertEqual(code, 0)
        self.assertEqual(self.last_line(out), "preview: built, not installed (--build-only)")
        self.assertEqual(len(self.calls("gradlew")), 2)
        self.assertIn(f"-P{preview.APP_ID_PROPERTY}={preview.PREVIEW_SUFFIX}", self.calls("gradlew")[1])
        self.assertEqual(self.calls("tv-install"), [])
        self.assertEqual(self.timings()[-1]["results"], {"build_x86": "pass", "happy_path": "pass", "build_arm": "pass"})
        self.assertIn(preview.apk_names(self.version, preview.TV_ABI)[1], out)

    def test_build_only_makes_the_tv_apk_even_with_no_devices(self):
        self.write_devices()
        code, out, _err = self.run_pipeline(self.BRANCH, "--build-only")
        self.assertEqual(code, 0)
        self.assertEqual(self.last_line(out), "preview: built, not installed (--build-only)")
        self.assertEqual(len(self.calls("gradlew")), 2)
        self.assertEqual(self.timings()[-1]["results"], {"build_x86": "pass", "happy_path": "pass", "build_arm": "pass"})
        self.assertEqual(self.calls("tv-install"), [])

    def test_skip_happy_refuses_the_install(self):
        self.write_devices(self.TV)
        code, out, err = self.run_pipeline(self.BRANCH, "--skip-happy")
        self.assertEqual(code, 4)
        self.assertIn("preview: not installed, the happy path did not run", err)
        self.assertEqual(self.last_line(out), "preview: built, not installed (the happy path did not run)")
        self.assertEqual([Path(argv[0]).name for argv, _e, _c in self.runs], ["conduktor-lease"])
        self.write_devices()
        code, out, _err = self.run_pipeline(self.BRANCH, "--skip-happy", "--no-install")
        self.assertEqual(code, 0)
        self.assertEqual(self.last_line(out), "preview: built, not installed (--no-install)")

    def test_install_passes_the_tested_apk_and_the_pass_dir_to_tv_install(self):
        self.write_devices(self.TV)
        code, _out, _err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, 0)
        installs = [(argv, env) for argv, env, _cwd in self.runs if Path(argv[0]).name == "tv-install"]
        self.assertEqual(len(installs), 1)
        argv, env = installs[0]
        self.assertEqual(
            argv,
            [
                str(preview.TV_INSTALL_SCRIPT),
                "--preview",
                str(self.out / preview.apk_names(self.version, preview.TV_ABI)[1]),
                "--tested-apk",
                str(self.out / preview.apk_names(self.version, preview.X86_ABI)[0]),
            ],
        )
        self.assertIn(preview.PREVIEW_TAG, argv[2])
        self.assertNotIn(preview.PREVIEW_TAG, argv[4])
        self.assertEqual(env["TV"], self.TV)
        self.assertEqual(env["PASS_DIR"], str(self.home / "happy-path"))

    def test_one_failing_device_does_not_stop_the_others(self):
        second = "192.168.1.200:5555"
        self.write_devices(self.TV, second)
        self.installs = [3, 0]
        code, out, _err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, 0)
        self.assertIn(f"{self.TV}: failed (exit 3)", out)
        self.assertIn(f"{second}: installed", out)
        self.assertEqual(len(self.calls("tv-install")), 2)
        self.assertEqual(self.last_line(out), "preview: installed on 1 device(s)")
        self.assertEqual(self.timings()[-1]["devices"], {self.TV: "failed (exit 3)", second: "installed"})

    def test_no_devices_file_stops_after_the_suite_and_says_where_the_apks_are(self):
        self.write_devices()
        absent = self.root / "absent"
        code, out, _err = self.run_pipeline(self.BRANCH, "--devices", str(absent))
        self.assertEqual(code, 0)
        self.assertEqual(self.last_line(out), f"preview: built, not installed (no devices in {absent})")
        self.assertIn(f"preview: the APKs are in {self.out}", out)
        self.assertIn(preview.apk_names(self.version, preview.X86_ABI)[0], out)
        self.assertEqual(len(self.calls("gradlew")), 1)
        self.assertEqual(self.calls("tv-install"), [])

    def test_a_worktree_outside_the_preview_directory_is_refused(self):
        elsewhere = self.root / "elsewhere" / f"preview-{preview.slug(self.BRANCH)}"
        self.porcelain = [elsewhere]
        with self.assertRaises(SystemExit) as caught:
            self.run_pipeline(self.BRANCH)
        self.assertEqual(caught.exception.code, preview.EXIT_USAGE)
        self.assertEqual(self.calls("gradlew"), [])
        self.assertFalse([args for args in self.git_calls if list(args)[:2] == ["worktree", "remove"]])
        self.assertFalse(elsewhere.exists())

    def test_a_stale_preview_worktree_inside_the_directory_is_removed_first(self):
        self.write_devices(self.TV)
        self.porcelain = [self.worktree]
        (self.worktree).mkdir(parents=True)
        code, out, _err = self.run_pipeline(self.BRANCH)
        self.assertEqual(code, 0)
        self.assertEqual(self.last_line(out), "preview: installed on 1 device(s)")
        self.assertIn(["worktree", "remove", "--force", str(self.worktree)], self.git_calls)
        self.assertEqual(
            self.git_calls[-2:], [["worktree", "prune"], ["worktree", "add", "-q", "--detach", str(self.worktree), self.SHA]]
        )

    def test_the_timings_line_is_written_when_a_stage_fails(self):
        self.gradle = [(1, "boom")]
        code, out, _err = self.run_pipeline(self.BRANCH, "--pr", "657")
        self.assertEqual(code, 1)
        record = self.timings()[-1]
        self.assertEqual(record["branch"], self.BRANCH)
        self.assertEqual(record["sha"], self.SHA)
        self.assertEqual(record["version"], preview.preview_version(self.SERIES, self.RELEASE_PATCH, "pr657"))
        self.assertEqual(record["results"], {"build_x86": "fail"})
        self.assertEqual(record["exit"], 1)
        self.assertEqual(record["final"], "failed at build_x86")
        self.assertIn("checkout", record["stages_s"])
        self.assertEqual(self.last_line(out), "preview: failed at build_x86")

    def test_the_version_name_and_code_reach_gradle_as_environment(self):
        for argv, expected in (
            (["--pr", "657"], preview.preview_version(self.SERIES, self.RELEASE_PATCH, "pr657")),
            ([], self.version),
        ):
            self.runs.clear()
            self.apks.clear()
            self.write_devices(self.TV)
            code, _out, _err = self.run_pipeline(self.BRANCH, *argv)
            self.assertEqual(code, 0)
            gradle = [(argv_, env) for argv_, env, _c in self.runs if Path(argv_[0]).name == "conduktor-lease"]
            self.assertEqual(len(gradle), 2)
            for _argv, env in gradle:
                self.assertEqual(env["UTUBOT_VERSION_NAME"], expected)
                self.assertEqual(env["UTUBOT_VERSION_CODE"], str(preview.preview_version_code(self.SERIES, self.RELEASE_PATCH)))
            self.assertEqual(preview.preview_version_code(self.SERIES, self.RELEASE_PATCH), 3013)


if __name__ == "__main__":
    unittest.main()
