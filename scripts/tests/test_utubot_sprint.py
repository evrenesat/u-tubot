"""scripts/utubot-sprint: build/install split, await and the exit table (no git, no Gradle, no TV, no systemd).

    python3 -m pytest -q scripts/tests/test_utubot_sprint.py

Every outside tool is a fake recording its arguments: git, the preview script, systemd-run,
systemctl and the installer. The free-space reading is patched too.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = ROOT / "scripts" / "utubot-sprint"
PREVIEW_SCRIPT = ROOT / "scripts" / "utubot-preview"

loader = importlib.machinery.SourceFileLoader("utubot_sprint", str(SCRIPT))
spec = importlib.util.spec_from_loader("utubot_sprint", loader)
sprint = importlib.util.module_from_spec(spec)
sys.modules["utubot_sprint"] = sprint
loader.exec_module(sprint)

preview_loader = importlib.machinery.SourceFileLoader("utubot_preview", str(PREVIEW_SCRIPT))
preview_spec = importlib.util.spec_from_loader("utubot_preview", preview_loader)
preview = importlib.util.module_from_spec(preview_spec)
sys.modules["utubot_preview"] = preview
preview_loader.exec_module(preview)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TargetsTests(unittest.TestCase):
    def test_parse_targets_reads_name_address_and_optional_serial(self):
        text = "# comment\n\ntv-tcl 192.168.1.195:5555\ntv-onn\t192.168.1.130:5555 GUSA2431032935\n"
        self.assertEqual(sprint.parse_targets(text), {
            "tv-tcl": sprint.Target("192.168.1.195:5555"),
            "tv-onn": sprint.Target("192.168.1.130:5555", "GUSA2431032935"),
        })

    def test_an_old_targets_file_without_a_serial_still_works(self):
        text = "tv-tcl 192.168.1.195:5555\ntv-onn 192.168.1.130:5555\n"
        self.assertEqual(sprint.parse_targets(text), {
            "tv-tcl": sprint.Target("192.168.1.195:5555"),
            "tv-onn": sprint.Target("192.168.1.130:5555"),
        })

    def test_shipped_targets_name_the_onn_box_serial(self):
        targets = sprint.parse_targets((ROOT / "scripts" / "sprint-targets").read_text())
        self.assertEqual(targets["tv-onn"], sprint.Target("192.168.1.130:5555", "GUSA2431032935"))
        self.assertEqual(targets["tv-tcl"], sprint.Target("192.168.1.195:5555"))

    def test_parse_targets_refuses_a_bad_line(self):
        with self.assertRaises(ValueError):
            sprint.parse_targets("tv-onn\n")
        with self.assertRaises(ValueError):
            sprint.parse_targets("tv-onn 192.168.1.130:5555 GUSA2431032935 extra\n")


class SprintBase(unittest.TestCase):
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
        self.targets_file = self.root / "sprint-targets"
        self.targets_file.write_text(f"tv-tcl 192.168.1.195:5555\n{self.TARGET} {self.ADDRESS}\n")
        # The shipped config is walk=after; these tests exercise the old order unless they say otherwise.
        self.config_file = self.root / "sprint-config"
        self.config_file.write_text("walk = before\n")
        self.git_calls: list[list[str]] = []
        self.commands: list[tuple[list[str], dict | None]] = []
        self.devel_head = self.COMMIT
        self.changed = ["common/src/main/java/dev/utubot/Thing.java"]
        self.preview_rc = 0
        self.preview_output = ""
        self.installer_rc = 0
        self.active = False
        self.unit_state = "active"
        self.start_rc = 0
        self.package = sprint.PREVIEW_APP_ID
        self.preview_sha = self.COMMIT
        self.preview_results_override = None
        self.preview_final_override = None
        self.adb_off: set[str] = set()
        self.adb_serials: dict[str, str] = {}
        self.adb_listed: list[str] = []
        self.adb_mdns = ""

    # -- fakes ---------------------------------------------------------
    def fake_adb(self, argv):
        address = argv[2] if len(argv) > 2 and argv[1] == "-s" else ""
        if argv[1:] == ["devices"]:
            return 0, "List of devices attached\n" + "".join(f"{name}\tdevice\n" for name in self.adb_listed)
        if argv[1:] == ["mdns", "services"]:
            return 0, self.adb_mdns
        if argv[1:] == ["connect"] or (argv[1] == "connect" and len(argv) > 2):
            return 0, "connected\n"
        if argv[1] == "-s" and "get-state" in argv:
            return (1, "error\n") if address in self.adb_off else (0, "device\n")
        if argv[1] == "-s" and "getprop" in argv:
            return 0, self.adb_serials.get(address, "") + "\n"
        raise AssertionError(f"adb command not faked: {argv}")
    def fake_git(self, *args):
        self.git_calls.append(list(args))
        if args[0] == "fetch":
            return ""
        if args[0] == "rev-parse" and "devel" in args[1]:
            return self.devel_head
        if args[0] == "rev-parse":
            return "b" * 40
        if args[0] == "diff":
            return "\n".join(self.changed)
        raise AssertionError(f"git {' '.join(args)} not faked")

    def fake_preview(self, argv, env, out_dir: Path):
        """What `utubot-preview devel --build-only` leaves: timings line and both APKs, nothing installed."""
        if "--build-only" not in argv:
            raise AssertionError(f"preview called without --build-only: {argv}")
        if "tv-install" in str(argv) or "adb" in str(argv):
            raise AssertionError(f"preview called with a device tool: {argv}")
        home = Path((env or {}).get("UTUBOT_PREVIEW_HOME", str(self.preview_home)))
        apks = home / "apks" / preview.slug("devel")
        apks.mkdir(parents=True, exist_ok=True)
        (apks / preview.apk_names(self.VERSION, preview.X86_ABI)[0]).write_bytes(b"x86 apk")
        (apks / preview.apk_names(self.VERSION, preview.TV_ABI)[1]).write_bytes(b"tv apk bytes")
        record = {"branch": "devel", "sha": self.preview_sha, "version": self.VERSION,
                  "results": {"build_x86": "pass", "happy_path": "pass", "build_arm": "pass"},
                  "exit": self.preview_rc, "final": "built, not installed (--build-only)"}
        if self.preview_rc != 0:
            record["results"] = {"build_x86": "pass", "happy_path": "fail"}
            record["final"] = "failed at happy_path"
        if self.preview_results_override is not None:
            record["results"] = self.preview_results_override
        if self.preview_final_override is not None:
            record["final"] = self.preview_final_override
        with (home / "timings.jsonl").open("a") as log:
            log.write(json.dumps(record) + "\n")
        return self.preview_rc, self.preview_output

    def fake_run_command(self, argv, env=None, timeout=None):
        self.commands.append((list(argv), dict(env or {})))
        if Path(argv[0]).name == "systemctl":
            if argv[1] == "stop":
                self.active = False
                return 0, ""
            return (0, f"{self.unit_state}\n") if self.active else (3, "inactive\n")
        if Path(argv[0]).name == "aapt2":
            return (0, f"{self.package}\n") if self.package else (1, "error: bad APK\n")
        if Path(argv[0]).name == "systemd-run":
            if self.start_rc:
                self.active = True
            return self.start_rc, "Running as unit: utubot-sprint-b42.service\n"
        if "utubot-preview" in argv[0] or Path(argv[0]).name == "utubot-preview":
            return self.fake_preview(argv, env, self.home)
        if argv[0] == "adb":
            return self.fake_adb(argv)
        if argv[0] in ("fake-build", "fake-install", "fake-installer"):
            return self.installer_rc if argv[0] == "fake-installer" else 0, "fake ok\n"
        raise AssertionError(f"command not faked: {argv}")

    def run_main(self, *argv, free=sprint.MIN_FREE_BYTES * 2, preview_rc=0, preview_output="",
                 preview_home_env=None):
        self.preview_rc = preview_rc
        self.preview_output = preview_output
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(sprint, "git", self.fake_git),
                mock.patch.object(sprint, "run_command", self.fake_run_command),
                mock.patch.object(sprint, "free_bytes", lambda path: free),
                mock.patch.dict(os.environ, {"UTUBOT_PREVIEW_HOME": str(preview_home_env or self.preview_home),
                                             "UTUBOT_SPRINT_CONFIG": str(self.config_file)}),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                stack.enter_context(patch)
            code = sprint.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def build_ok(self, **kwargs):
        code, out, err = self.run_main(
            "build", self.COMMIT, self.NUMBER, self.TARGET,
            "--home", str(self.home), "--targets", str(self.targets_file),
            "--preview", str(PREVIEW_SCRIPT), **kwargs)
        self.assertEqual(code, 0, (out, err))
        return code, out, err

    def make_build_json(self, *, apk_bytes=b"tv apk bytes", walk="pass", app_id=sprint.PREVIEW_APP_ID,
                        target=None, version=None) -> Path:
        out = sprint.job_dir(self.home, self.NUMBER)
        out.mkdir(parents=True, exist_ok=True)
        apk = out / f"u-tubot_{version or self.VERSION}_preview_armeabi-v7a.apk"
        apk.write_bytes(apk_bytes)
        record = {"commit": self.COMMIT, "number": self.NUMBER, "target": target or self.TARGET,
                  "apk": str(apk), "sha256": sha256(apk_bytes), "walk": walk, "happy_path": walk,
                  "version": version or self.VERSION, "app_id": app_id,
                  "tested_apk": "", "tested_sha256": "", "pass_dir": str(self.preview_home / "happy-path")}
        (out / "build.json").write_text(json.dumps(record))
        return apk

    # -- build ---------------------------------------------------------
    def test_disk_low_exits_75_before_git_or_preview(self):
        code, out, _err = self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file),
                                        free=sprint.MIN_FREE_BYTES - 1)
        self.assertEqual(code, 75)
        self.assertIn("disk_low", out)
        self.assertEqual(self.git_calls, [])
        self.assertEqual(self.commands, [])

    def test_stale_devel_exits_3(self):
        self.devel_head = "c" * 40
        code, out, _err = self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 3)
        self.assertIn("stale", out)
        self.assertFalse([c for c in self.commands if "utubot-preview" in c[0][0]])

    def test_no_app_change_exits_0_and_builds_nothing(self):
        self.changed = ["docs/notes.md", "scripts/utubot-sprint"]
        code, out, _err = self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 0)
        self.assertIn(f"sprint: nothing to install on {self.TARGET} (no TV app change)", out)
        self.assertEqual(self.commands, [])

    def test_build_writes_one_apk_and_json_and_never_installs(self):
        _code, out, _err = self.build_ok()
        out_dir = sprint.job_dir(self.home, self.NUMBER)
        record = json.loads((out_dir / "build.json").read_text())
        self.assertEqual(record["commit"], self.COMMIT)
        self.assertEqual(record["number"], self.NUMBER)
        self.assertEqual(record["target"], self.TARGET)
        self.assertEqual(record["walk"], "pass")
        self.assertEqual(record["app_id"], sprint.PREVIEW_APP_ID)
        self.assertEqual(record["sha256"], sha256(b"tv apk bytes"))
        apk = Path(record["apk"])
        self.assertTrue(apk.is_file())
        self.assertEqual(apk.parent, out_dir)
        self.assertIn("_preview_", apk.name)
        self.assertEqual(sorted(p.name for p in out_dir.iterdir()), sorted([apk.name, "build.json"]))
        tested = Path(record["tested_apk"])
        self.assertTrue(tested.is_file())
        self.assertNotEqual(tested.parent, out_dir)
        self.assertEqual(record["tested_sha256"], sha256(b"x86 apk"))
        # The preview call used an empty device list outside the deliverable: no adb, no tv-install anywhere.
        preview_calls = [c for c in self.commands if "utubot-preview" in c[0][0]]
        self.assertEqual(len(preview_calls), 1)
        devices = Path(preview_calls[0][0][preview_calls[0][0].index("--devices") + 1])
        self.assertEqual(devices.read_text(), "")
        self.assertNotEqual(devices.parent, out_dir)
        self.assertFalse(any("tv-install" in str(c) or "adb" in str(c) for c in self.commands))

    def test_build_uses_the_preview_home_option(self):
        ph = self.root / "custom-preview"
        code, _out, _err = self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--preview", str(PREVIEW_SCRIPT), "--preview-home", str(ph))
        self.assertEqual(code, 0)
        preview_calls = [c for c in self.commands if "utubot-preview" in c[0][0]]
        self.assertEqual(len(preview_calls), 1)
        self.assertEqual(preview_calls[0][1]["UTUBOT_PREVIEW_HOME"], str(ph))
        self.assertTrue(list(ph.glob(f"apks/**/{sprint.apk_name(self.VERSION, sprint.TV_ABI, True)}")))

    def test_build_failed_happy_path_exits_1_naming_stage_and_steps(self):
        code, out, _err = self.run_main(
            "build", self.COMMIT, self.NUMBER, self.TARGET,
            "--home", str(self.home), "--targets", str(self.targets_file),
            "--preview", str(PREVIEW_SCRIPT), preview_rc=1,
            preview_output="step 3 play a stream\nstep 3 FAIL: the film never played\n")
        self.assertEqual(code, 1)
        self.assertIn("happy_path", out)
        self.assertIn("step 3", out)
        self.assertFalse((sprint.job_dir(self.home, self.NUMBER) / "build.json").exists())

    def test_build_busy_lease_propagates_75(self):
        code, out, _err = self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file),
                                        "--preview", str(PREVIEW_SCRIPT), preview_rc=75)
        self.assertEqual(code, 75)

    def test_build_checkout_failure_names_checkout_stage(self):
        self.preview_sha = ""
        self.preview_results_override = {}
        self.preview_final_override = "failed at checkout"
        code, out, _err = self.run_main(
            "build", self.COMMIT, self.NUMBER, self.TARGET,
            "--home", str(self.home), "--targets", str(self.targets_file),
            "--preview", str(PREVIEW_SCRIPT), preview_rc=1,
            preview_output="preview: failed at checkout\n")
        self.assertEqual(code, 1)
        self.assertIn("sprint: failed at checkout (exit 1)", out)
        self.assertNotIn("failed at preview", out)
        self.assertFalse((sprint.job_dir(self.home, self.NUMBER) / "build.json").exists())

    # -- install -------------------------------------------------------
    def test_install_refuses_a_changed_apk_before_the_installer(self):
        apk = self.make_build_json()
        apk.write_bytes(b"tampered")
        code, _out, _err = self.run_main("install", self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--installer", "fake-installer --preview")
        self.assertEqual(code, 4)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_install_refuses_a_wrong_application_id(self):
        self.make_build_json(app_id="dev.utubot.tv")
        code, _out, _err = self.run_main("install", self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--installer", "fake-installer --preview")
        self.assertEqual(code, 4)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_install_refuses_an_unlisted_target(self):
        self.make_build_json(target="tv-unknown")
        code, _out, _err = self.run_main("install", self.NUMBER, "tv-unknown",
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--installer", "fake-installer --preview")
        self.assertEqual(code, 4)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_install_refuses_a_missing_walk_pass(self):
        self.make_build_json(walk="fail")
        code, _out, _err = self.run_main("install", self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--installer", str(PREVIEW_SCRIPT) and "fake-installer --preview")
        self.assertEqual(code, 4)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_install_calls_the_installer_once_with_the_preview_apk(self):
        apk = self.make_build_json()
        code, out, _err = self.run_main("install", self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file),
                                        "--installer", "fake-installer --preview")
        self.assertEqual(code, 0)
        self.assertIn(f"sprint: live: {self.VERSION} is installed on {self.TARGET}", out)
        installs = [c for c in self.commands if c[0][0] == "fake-installer"]
        self.assertEqual(len(installs), 1)
        self.assertEqual(installs[0][0], ["fake-installer", "--preview", str(apk)])
        self.assertEqual(installs[0][1]["TV"], self.ADDRESS)

    def test_install_passes_the_tested_apk_from_the_preview_home(self):
        self.build_ok()
        record = json.loads((sprint.job_dir(self.home, self.NUMBER) / "build.json").read_text())
        code, out, _err = self.run_main("install", self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file),
                                        "--installer", "fake-installer --preview")
        self.assertEqual(code, 0)
        self.assertIn(f"sprint: live: {self.VERSION} is installed on {self.TARGET}", out)
        installs = [c for c in self.commands if c[0][0] == "fake-installer"]
        self.assertEqual(len(installs), 1)
        self.assertEqual(installs[0][0],
                         ["fake-installer", "--preview", record["apk"], "--tested-apk", record["tested_apk"]])

    def test_install_maps_tv_install_exits(self):
        self.make_build_json()
        for rc, suffix in ((3, f" | device_off: {self.TARGET}"), (4, f" | device_in_use: {self.TARGET}"), (6, "")):
            with self.subTest(rc=rc):
                self.installer_rc = rc
                self.commands.clear()
                code, out, _err = self.run_main("install", self.NUMBER, self.TARGET,
                                                "--home", str(self.home), "--targets", str(self.targets_file),
                                                "--installer", "fake-installer --preview")
                self.assertEqual(code, 75)
                if suffix:
                    self.assertTrue(out.strip().splitlines()[-1].endswith(suffix), out)

    def use_serial_target(self):
        self.targets_file.write_text(f"tv-tcl 192.168.1.195:5555\n{self.TARGET} {self.ADDRESS} {self.SERIAL}\n")

    def install_with_serial(self):
        return self.run_main("install", self.NUMBER, self.TARGET,
                             "--home", str(self.home), "--targets", str(self.targets_file),
                             "--installer", "fake-installer --preview")

    def installer_tv(self):
        calls = [c for c in self.commands if c[0][0] == "fake-installer"]
        self.assertEqual(len(calls), 1, self.commands)
        return calls[0][1]["TV"]

    def test_install_uses_the_first_guess_when_its_serial_matches(self):
        self.use_serial_target()
        self.adb_serials = {self.ADDRESS: self.SERIAL}
        self.make_build_json()
        code, _out, _err = self.install_with_serial()
        self.assertEqual(code, 0)
        self.assertEqual(self.installer_tv(), self.ADDRESS)

    def test_install_finds_the_box_at_another_address_listed_by_adb_devices(self):
        self.use_serial_target()
        moved = "192.168.1.140:5555"
        self.adb_off = {self.ADDRESS}
        self.adb_listed = [moved]
        self.adb_serials = {moved: self.SERIAL}
        self.make_build_json()
        code, _out, _err = self.install_with_serial()
        self.assertEqual(code, 0)
        self.assertEqual(self.installer_tv(), moved)

    def test_install_does_not_use_the_old_address_when_another_device_answers_there(self):
        self.use_serial_target()
        moved = "192.168.1.141:5555"
        self.adb_serials = {self.ADDRESS: "OTHER1234567890", moved: self.SERIAL}
        self.adb_listed = [self.ADDRESS, moved]
        self.make_build_json()
        code, _out, _err = self.install_with_serial()
        self.assertEqual(code, 0)
        self.assertEqual(self.installer_tv(), moved)

    def test_install_finds_the_box_at_an_mdns_address(self):
        self.use_serial_target()
        moved = "192.168.1.142:5555"
        self.adb_off = {self.ADDRESS}
        self.adb_mdns = f"adb-GUSA2431032935 _adb-tls-connect._tcp {moved}\n"
        self.adb_serials = {moved: self.SERIAL}
        self.make_build_json()
        code, _out, _err = self.install_with_serial()
        self.assertEqual(code, 0)
        self.assertEqual(self.installer_tv(), moved)

    def test_install_is_off_when_no_device_has_the_serial(self):
        self.use_serial_target()
        self.adb_off = {self.ADDRESS}
        self.make_build_json()
        code, out, _err = self.install_with_serial()
        self.assertEqual(code, 75)
        self.assertIn(f"sprint: waiting | device_off: {self.TARGET}", out)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_an_old_targets_file_without_a_serial_still_installs_at_the_address(self):
        self.make_build_json()
        code, _out, _err = self.install_with_serial()
        self.assertEqual(code, 0)
        self.assertEqual(self.installer_tv(), self.ADDRESS)
        self.assertFalse([c for c in self.commands if c[0][0] == "adb"])

    # -- run -----------------------------------------------------------
    def test_run_installs_only_after_a_successful_build(self):
        code, _out, _err = self.run_main("run", self.COMMIT, self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--build-prefix", "fake-build", "--install-prefix", "fake-install")
        self.assertEqual(code, 0)
        self.assertEqual([c[0][0] for c in self.commands], ["fake-build", "fake-install"])

    def test_run_completes_a_no_app_change_without_installing(self):
        def no_change(argv, env=None, timeout=None):
            self.commands.append((list(argv), dict(env or {})))
            return (0, f"sprint: nothing to install on {self.TARGET} (no TV app change)\n")
        with mock.patch.object(sprint, "run_command", no_change), \
             mock.patch.object(sprint, "free_bytes", lambda path: sprint.MIN_FREE_BYTES * 2), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = sprint.main(["run", self.COMMIT, self.NUMBER, self.TARGET,
                                "--home", str(self.home), "--targets", str(self.targets_file),
                                "--build-prefix", "fake-build", "--install-prefix", "fake-install"])
        self.assertEqual(code, 0)
        self.assertEqual([c[0][0] for c in self.commands], ["fake-build"])
        result = json.loads((sprint.job_dir(self.home, self.NUMBER) / "result.json").read_text())
        self.assertEqual(result["exit"], 0)
        self.assertEqual(result["commit"], self.COMMIT)
        self.assertEqual(result["target"], self.TARGET)

    def test_run_forwards_preview_home_to_the_build(self):
        ph = str(self.root / "custom-preview")
        code, _out, _err = self.run_main("run", self.COMMIT, self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--build-prefix", "fake-build", "--install-prefix", "fake-install",
                                         "--preview-home", ph)
        self.assertEqual(code, 0)
        build = [c[0] for c in self.commands if c[0][0] == "fake-build"][0]
        self.assertEqual(build[build.index("--preview-home") + 1], ph)

    def test_run_forwards_preview_home_from_the_environment_to_the_build(self):
        ph = str(self.root / "env-preview")
        code, _out, _err = self.run_main("run", self.COMMIT, self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file),
                                         "--build-prefix", "fake-build", "--install-prefix", "fake-install",
                                         preview_home_env=ph)
        self.assertEqual(code, 0)
        build = [c[0] for c in self.commands if c[0][0] == "fake-build"][0]
        self.assertEqual(build[build.index("--preview-home") + 1], ph)

    def test_run_never_installs_after_a_failed_build(self):
        def failing(argv, env=None, timeout=None):
            self.commands.append((list(argv), dict(env or {})))
            return (1, "build broke\n") if argv[0] == "fake-build" else (0, "should not run\n")
        with mock.patch.object(sprint, "run_command", failing), \
             mock.patch.object(sprint, "free_bytes", lambda path: sprint.MIN_FREE_BYTES * 2), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = sprint.main(["run", self.COMMIT, self.NUMBER, self.TARGET,
                                "--home", str(self.home), "--targets", str(self.targets_file),
                                "--build-prefix", "fake-build", "--install-prefix", "fake-install"])
        self.assertEqual(code, 1)
        self.assertEqual([c[0][0] for c in self.commands], ["fake-build"])

    def test_a_second_build_of_the_same_commit_reuses_the_tested_apk(self):
        self.build_ok()
        self.commands.clear()
        _code, out, _err = self.build_ok()
        self.assertIn("already built", out)
        self.assertEqual(self.commands, [])

    def test_a_changed_or_missing_apk_is_built_again(self):
        for damage in (lambda path: path.write_bytes(b"other"), lambda path: path.unlink()):
            for key in ("apk", "tested_apk"):
                with self.subTest(key=key):
                    self.build_ok()
                    record = json.loads((sprint.job_dir(self.home, self.NUMBER) / "build.json").read_text())
                    damage(Path(record[key]))
                    self.commands.clear()
                    self.build_ok()
                    self.assertEqual(len([c for c in self.commands if "utubot-preview" in c[0][0]]), 1)

    def test_a_built_apk_of_an_older_devel_is_still_stale(self):
        self.build_ok()
        self.devel_head = "c" * 40
        code, _out, _err = self.run_main("build", self.COMMIT, self.NUMBER, self.TARGET,
                                         "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 3)

    def install(self):
        return self.run_main("install", self.NUMBER, self.TARGET, "--home", str(self.home),
                             "--targets", str(self.targets_file), "--installer", "fake-installer")

    def test_build_takes_the_apks_of_devel_and_not_of_another_branch_with_the_same_version(self):
        self.assertEqual(sprint.branch_apks(self.preview_home, "devel"),
                         self.preview_home / "apks" / preview.slug("devel"))
        for branch in ("a-first", "zz-last"):
            other = self.preview_home / "apks" / preview.slug(branch)
            other.mkdir(parents=True)
            (other / preview.apk_names(self.VERSION, preview.X86_ABI)[0]).write_bytes(b"other x86")
            (other / preview.apk_names(self.VERSION, preview.TV_ABI)[1]).write_bytes(b"other tv")
        self.build_ok()
        record = json.loads((sprint.job_dir(self.home, self.NUMBER) / "build.json").read_text())
        self.assertEqual(Path(record["apk"]).read_bytes(), b"tv apk bytes")
        self.assertEqual(Path(record["tested_apk"]).parent.name, preview.slug("devel"))

    def test_build_fails_when_the_apk_is_not_the_preview_app(self):
        for package in (sprint.RELEASE_APP_ID, ""):
            with self.subTest(package=package):
                self.package = package
                code, out, _err = self.run_main(
                    "build", self.COMMIT, self.NUMBER, self.TARGET, "--home", str(self.home),
                    "--targets", str(self.targets_file), "--preview", str(PREVIEW_SCRIPT))
                self.assertEqual(code, 1)
                self.assertIn("failed at build_arm", out)
                self.assertIn("not dev.utubot.tv.preview", out)
                self.assertFalse((sprint.job_dir(self.home, self.NUMBER) / "build.json").exists())

    def test_a_no_change_or_failed_build_never_leaves_an_older_build_to_install(self):
        for later in ("no_change", "failed", "stale", "disk_low"):
            with self.subTest(later=later):
                self.devel_head, self.preview_sha = self.COMMIT, self.COMMIT
                self.changed = ["common/src/main/java/dev/utubot/Thing.java"]
                self.build_ok()
                newer = "b" * 40
                self.devel_head = self.COMMIT if later == "stale" else newer
                self.changed = ["docs/notes.md"] if later == "no_change" else self.changed
                extra = {"failed": {"preview_rc": 1}, "disk_low": {"free": 1}}.get(later, {})
                self.run_main("build", newer, self.NUMBER, self.TARGET, "--home", str(self.home),
                              "--targets", str(self.targets_file), "--preview", str(PREVIEW_SCRIPT), **extra)
                self.commands.clear()
                code, _out, err = self.install()
                self.assertEqual(code, 4, err)
                self.assertEqual(self.commands, [])

    def test_install_reads_the_application_id_from_the_apk_itself(self):
        for package in (sprint.RELEASE_APP_ID, ""):
            with self.subTest(package=package):
                self.make_build_json()
                self.package = package
                code, _out, err = self.install()
                self.assertEqual(code, 4)
                self.assertIn("not dev.utubot.tv.preview", err)
        self.assertFalse([c for c in self.commands if c[0][0] == "fake-installer"])

    def test_install_refuses_a_changed_tested_apk_before_the_installer(self):
        self.build_ok()
        record = json.loads((sprint.job_dir(self.home, self.NUMBER) / "build.json").read_text())
        Path(record["tested_apk"]).write_bytes(b"another apk")
        self.commands.clear()
        code, _out, err = self.install()
        self.assertEqual(code, 4)
        self.assertIn("sha256", err)
        self.assertEqual(self.commands, [])

    # -- await ---------------------------------------------------------
    def test_a_second_await_while_the_unit_is_starting_starts_nothing(self):
        argv = ("await", self.COMMIT, self.NUMBER, self.TARGET, "--home", str(self.home),
                "--targets", str(self.targets_file))
        self.run_main(*argv)
        self.active = True
        for state in sprint.RUNNING_STATES:
            with self.subTest(state=state):
                self.unit_state = state
                self.commands.clear()
                code, out, _err = self.run_main(*argv)
                self.assertEqual(code, 75)
                self.assertIn("running starting", out)
                self.assertEqual([c[0][1] for c in self.commands], ["is-active"])

    def test_a_start_that_lost_the_race_waits_and_does_not_fail(self):
        self.start_rc = 1
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET, "--home",
                                        str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 75)
        self.assertIn("running starting", out)

    def test_await_starts_the_job_again_after_a_result_that_said_wait(self):
        folder = sprint.job_dir(self.home, self.NUMBER)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "result.json").write_text(json.dumps({
            "commit": self.COMMIT, "number": self.NUMBER, "target": self.TARGET,
            "exit": 75, "lines": ["sprint: waiting | device_off: tv-onn"],
        }))
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 75)
        self.assertIn("device_off: tv-onn", out)
        self.assertEqual(len([c for c in self.commands if Path(c[0][0]).name == "systemd-run"]), 1)

    def test_await_starts_one_detached_job(self):
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 75)
        self.assertIn("sprint: started", out)
        starts = [c for c in self.commands if Path(c[0][0]).name == "systemd-run"]
        self.assertEqual(len(starts), 1)
        self.assertIn(f"--unit=utubot-sprint-b{self.NUMBER}", starts[0][0])
        self.assertIn("run", starts[0][0])

    def test_await_forwards_preview_home_to_the_job(self):
        ph = str(self.root / "custom-preview")
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file),
                                        "--preview-home", ph)
        self.assertEqual(code, 75)
        self.assertIn("sprint: started", out)
        starts = [c[0] for c in self.commands if Path(c[0][0]).name == "systemd-run"]
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0][starts[0].index("--preview-home") + 1], ph)

    def test_await_forwards_preview_home_from_the_environment_to_the_job(self):
        ph = str(self.root / "env-preview")
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file),
                                        preview_home_env=ph)
        self.assertEqual(code, 75)
        self.assertIn("sprint: started", out)
        starts = [c[0] for c in self.commands if Path(c[0][0]).name == "systemd-run"]
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0][starts[0].index("--preview-home") + 1], ph)

    def test_await_while_running_starts_no_second_job(self):
        self.active = True
        status = sprint.job_dir(self.home, self.NUMBER)
        status.mkdir(parents=True, exist_ok=True)
        (status / "status").write_text(json.dumps({
            "commit": self.COMMIT, "number": self.NUMBER, "target": self.TARGET, "stage": "install",
        }))
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 75)
        self.assertIn("install", out)
        self.assertFalse([c for c in self.commands if Path(c[0][0]).name == "systemd-run"])

    def test_await_after_the_end_repeats_the_result(self):
        status = sprint.job_dir(self.home, self.NUMBER)
        status.mkdir(parents=True, exist_ok=True)
        (status / "result.json").write_text(json.dumps({
            "commit": self.COMMIT, "number": self.NUMBER, "target": self.TARGET,
            "exit": 0, "lines": ["sprint: live: 0.3.13-x is installed on tv-onn"],
        }))
        code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                        "--home", str(self.home), "--targets", str(self.targets_file))
        self.assertEqual(code, 0)
        self.assertIn("sprint: live:", out)
        self.assertEqual(self.commands, [])

    def test_await_does_not_reuse_a_result_for_another_commit_or_target(self):
        status = sprint.job_dir(self.home, self.NUMBER)
        status.mkdir(parents=True, exist_ok=True)
        for old_commit, old_target in (("c" * 40, self.TARGET), (self.COMMIT, "tv-tcl")):
            with self.subTest(old_commit=old_commit, old_target=old_target):
                self.commands.clear()
                (status / "result.json").write_text(json.dumps({
                    "commit": old_commit, "number": self.NUMBER, "target": old_target,
                    "exit": 0, "lines": ["sprint: live: old result"],
                }))
                code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                                "--home", str(self.home), "--targets", str(self.targets_file))
                self.assertEqual(code, 75)
                self.assertIn("sprint: started", out)
                self.assertNotIn("old result", out)
                starts = [c[0] for c in self.commands if Path(c[0][0]).name == "systemd-run"]
                self.assertEqual(len(starts), 1)
                self.assertIn(self.COMMIT, starts[0])

    def test_await_stops_and_restarts_a_running_job_for_another_commit_or_target(self):
        self.active = True
        status = sprint.job_dir(self.home, self.NUMBER)
        status.mkdir(parents=True, exist_ok=True)
        for old_commit, old_target in (("c" * 40, self.TARGET), (self.COMMIT, "tv-tcl")):
            with self.subTest(old_commit=old_commit, old_target=old_target):
                self.active = True
                self.commands.clear()
                (status / "status").write_text(json.dumps({
                    "commit": old_commit, "number": self.NUMBER, "target": old_target, "stage": "install",
                }))
                code, out, _err = self.run_main("await", self.COMMIT, self.NUMBER, self.TARGET,
                                                "--home", str(self.home), "--targets", str(self.targets_file))
                self.assertEqual(code, 75)
                self.assertIn("sprint: started", out)
                self.assertNotIn("running install", out)
                stops = [c[0] for c in self.commands if Path(c[0][0]).name == "systemctl"
                         and len(c[0]) > 1 and c[0][1] == "stop"]
                starts = [c[0] for c in self.commands if Path(c[0][0]).name == "systemd-run"]
                self.assertEqual(len(stops), 1)
                self.assertEqual(len(starts), 1)

    def test_help_exits_0(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(sprint.main(["--help"]), 0)
        self.assertIn("build", out.getvalue())
        self.assertIn("install", out.getvalue())


if __name__ == "__main__":
    unittest.main()
