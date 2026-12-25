"""scripts/utubot-preview: the version, code, file names and pass-file rules of a preview build (no Android SDK, no device).

    python3 -m unittest discover -s scripts/tests -p "test_utubot_preview.py"

The script is loaded by path (`SourceFileLoader`): it is the one Python tool in `scripts/` without a `.py` suffix.
"""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
