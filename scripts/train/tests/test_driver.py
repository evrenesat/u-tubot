import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import driver  # noqa: E402
import train  # noqa: E402

RELEASES = [
    {"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": True},
    {"tag_name": "utubot-v0.3.170", "draft": False, "prerelease": False},
    {"tag_name": "utubot-v0.3.172", "draft": True, "prerelease": True},
    {"tag_name": "v1.0", "draft": False, "prerelease": False},
    {"tag_name": "utubot-v0.3.170", "draft": True, "prerelease": False},
]


class FakeHost:
    """Answers the commands the driver runs; records them."""

    def __init__(self, releases=RELEASES, tv_installed="0.3.170", gate_code=0, tv_code=0, lease_code=0, phone_code=0):
        self.releases, self.tv_installed = releases, tv_installed
        self.gate_code, self.tv_code, self.lease_code, self.phone_code = gate_code, tv_code, lease_code, phone_code
        self.calls = []
        self.cwds = []
        self.on_gate = lambda: None

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        self.cwds.append(kwargs.get("cwd"))
        program = os.path.basename(argv[0])
        out, code = "", 0
        if program == "gh" and argv[1] == "api":
            out = json.dumps(self.releases)
        elif program == "conduktor-lease" and argv[-1] == "true":
            code = self.lease_code
        elif program == "conduktor-lease":
            self.on_gate()
            code = self.gate_code
        elif program == "git" and "show" in argv:
            out = "#!/bin/bash\n"
        elif program == "git":
            code = 0
        elif program == "adb" and "get-state" in argv:
            out = "device"
        elif program == "adb" and "package" in argv:
            out = f"    versionName={self.tv_installed}\n"
        elif program == "tv-install":
            code = self.tv_code
            out = "tv-install: TV done\n" if code == 0 else "tv-install: not reachable\n"
        elif program == "phone-install":
            code = self.phone_code
            out = "installed\n"
        return SimpleNamespace(returncode=code, stdout=out, stderr="")

    def kinds(self):
        return [os.path.basename(c[0]) + (" " + c[1] if os.path.basename(c[0]) in ("gh",) else "") for c in self.calls]


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "pass").mkdir()
        (root / "state").mkdir()
        (root / "phones").mkdir()
        self.patches = [
            (driver, "STATE_DIR", root / "state"),
            (driver, "PASS_DIR", root / "pass"),
            (driver, "PHONE_APK_DIRS", (root / "phones",)),
            (driver, "ANDROID_LOCK", str(root / "android.lock")),
        ]
        self.saved = [(module, name, getattr(module, name)) for module, name, _ in self.patches]
        for module, name, value in self.patches:
            setattr(module, name, value)
        self.root = root

    def tearDown(self):
        for module, name, value in self.saved:
            setattr(module, name, value)
        self.tmp.cleanup()

    def write_pass(self, version, result="pass"):
        (self.root / "pass" / f"pass-{version}.json").write_text(json.dumps({"result": result, "version": version}))

    def status(self):
        return json.loads((self.root / "state" / "status.json").read_text())

    def test_releases_drop_drafts_and_foreign_tags(self):
        got = driver.read_releases(FakeHost())
        self.assertEqual(got, (train.Release("0.3.171", True), train.Release("0.3.170", False)))

    def test_a_listing_error_is_an_error_not_an_empty_list(self):
        def broken(argv, **kwargs):
            return SimpleNamespace(returncode=1, stdout="", stderr="HTTP 502")

        with self.assertRaises(RuntimeError):
            driver.read_releases(broken)

    def test_only_a_pass_file_that_names_its_own_version_counts(self):
        self.write_pass("0.3.1")
        self.write_pass("0.3.2", result="fail")
        (self.root / "pass" / "pass-0.3.3.json").write_text(json.dumps({"result": "pass", "version": "0.3.9"}))
        (self.root / "pass" / "pass-0.3.4.json").write_text("not json")
        self.assertEqual(driver.pass_versions(self.root / "pass"), frozenset({"0.3.1"}))

    def test_failed_step_is_read_only_from_a_file_written_by_this_run(self):
        path = self.root / "pass" / "last-fail-0.3.5.json"
        path.write_text(json.dumps({"steps": [{"step": "1", "result": "pass"}, {"step": "4", "result": "fail"}]}))
        self.assertEqual(driver.failed_step("0.3.5", time.time() - 5, self.root / "pass"), "4")
        self.assertEqual(driver.failed_step("0.3.5", time.time() + 600, self.root / "pass"), "")
        self.assertEqual(driver.failed_step("0.3.6", 0, self.root / "pass"), "")

    def test_a_missing_lock_file_is_free_and_a_held_one_is_not(self):
        import fcntl

        lock = str(self.root / "x.lock")
        self.assertFalse(driver.lock_held(lock))
        with open(lock, "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.assertTrue(driver.lock_held(lock))
        self.assertFalse(driver.lock_held(lock))

    def test_the_gate_runs_under_the_lease_and_a_pass_is_recorded(self):
        host = FakeHost()
        host.on_gate = lambda: self.write_pass("0.3.171")
        record = driver.tick(run=host)
        gate = next(c for c in host.calls if c[0] == driver.LEASE and c[-1] != "true")
        self.assertEqual(gate[:5], [driver.LEASE, "--wait", str(driver.GATE_LEASE_WAIT_S), driver.LEASE_NAME, "--"])
        self.assertEqual(gate[5], "bash")
        self.assertEqual(gate[-1], "0.3.171")
        self.assertEqual(host.cwds[host.calls.index(gate)], str(driver.CLONE))
        self.assertIn("gate 0.3.171: pass", record["did"])

    def test_two_failed_runs_at_the_same_step_turn_the_release_red_and_it_is_not_run_a_third_time(self):
        host = FakeHost(gate_code=1)

        def fail_file():
            (self.root / "pass" / "last-fail-0.3.171.json").write_text(json.dumps({"steps": [{"step": "4", "result": "fail"}]}))

        host.on_gate = fail_file
        driver.tick(run=host)
        self.assertEqual(self.status()["state"], train.WAIT)
        driver.tick(run=host)
        self.assertEqual(self.status()["state"], train.RED)
        gates = sum(1 for c in host.calls if c[0] == driver.LEASE and c[-1] != "true")
        driver.tick(run=host)
        self.assertEqual(sum(1 for c in host.calls if c[0] == driver.LEASE and c[-1] != "true"), gates)
        self.assertIn("step 4 failed twice", self.status()["line"])

    def test_a_busy_lease_runs_nothing_and_waits(self):
        host = FakeHost(lease_code=75)
        record = driver.tick(run=host)
        self.assertEqual(record["did"], "idle")
        self.assertEqual(record["state"], train.WAIT)
        self.assertIn("host busy", record["line"])

    def test_a_pass_promotes_then_installs_on_a_device_and_reports_the_record_per_device(self):
        self.write_pass("0.3.171")
        host = FakeHost()
        record = driver.tick(run=host)
        self.assertIn("promote 0.3.171: done", record["did"])
        edit = next(c for c in host.calls if c[:3] == ["gh", "release", "edit"])
        self.assertIn("--prerelease=false", edit)
        host.releases = [{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}]
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-tcl: done", record["did"])
        install = next(c for c in host.calls if c[0] == "tv-install")
        self.assertEqual(install, ["tv-install", "--require-pass", "0.3.171"])
        self.assertEqual(set(record["devices"]["tv-tcl"]), {"wanted", "installed", "last_error", "state"})
        self.assertEqual(record["devices"]["tv-tcl"]["wanted"], "0.3.171")

    def test_a_device_that_is_off_is_parked_not_failed_and_the_next_one_is_tried(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_code=3)
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-tcl: off", record["did"])
        state = json.loads((self.root / "state" / "state.json").read_text())
        self.assertEqual(state["devices"]["tv-tcl"]["failures"] if "failures" in state["devices"]["tv-tcl"] else 0, 0)
        self.assertTrue(state["devices"]["tv-tcl"]["off_until"])
        self.assertEqual(record["state"], train.WAIT)

    def test_three_real_install_failures_turn_it_red(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_code=1)
        for _ in range(8):
            record = driver.tick(run=host)
            if record["state"] == train.RED:
                break
        self.assertEqual(record["state"], train.RED)
        self.assertIn("could not be installed", record["line"])

    def test_dry_run_changes_nothing(self):
        record = driver.tick(dry_run=True, run=FakeHost())
        self.assertTrue(record["did"].startswith("would gate 0.3.171"))
        self.assertFalse((self.root / "state" / "status.json").exists())

    def test_a_phone_installs_the_newest_apk_and_remembers_it(self):
        (self.root / "phones" / "utubot-phone-9.apk").write_text("x")
        host = FakeHost(releases=[])
        record = driver.tick(run=host)
        self.assertIn("phone-install", host.kinds())
        self.assertIn("on phone-xcover7: done", record["did"])
        self.assertEqual(record["devices"]["phone-xcover7"]["installed"], "utubot-phone-9.apk")

    def test_status_exit_codes(self):
        for state, code in ((train.LIVE, 0), (train.WAIT, 75), (train.RED, 1)):
            (self.root / "state" / "status.json").write_text(json.dumps({"state": state, "line": "x"}))
            self.assertEqual(driver.main(["status"]), code)

    def test_await_returns_at_once_for_a_settled_state_and_times_out_on_a_wait(self):
        (self.root / "state" / "status.json").write_text(json.dumps({"state": train.RED, "line": "x"}))
        self.assertEqual(driver.main(["await", "f9-abc"]), 1)
        (self.root / "state" / "status.json").write_text(json.dumps({"state": train.WAIT, "line": "x"}))
        self.assertEqual(driver.main(["await", "--timeout", "0"]), 75)

    def deploy_host(self, files, commit_in_release=True, tag_known=True):
        def run(argv, **kwargs):
            out, code = "", 0
            if "rev-parse" in argv:
                ref = argv[-1]
                if ref.startswith("f9-") and not tag_known:
                    code = 1
                else:
                    out = "a" * 40
            elif "diff" in argv:
                out = "\n".join(files)
            elif "merge-base" in argv:
                code = 0 if commit_in_release else 1
            return SimpleNamespace(returncode=code, stdout=out, stderr="")

        return run

    def deploy_status(self, state=train.LIVE):
        return {"state": state, "line": "0.3.170 is installed", "newest": "0.3.170", "newest_commit": "b" * 40}

    def test_a_merge_of_an_app_file_waits_until_a_release_contains_it(self):
        run = self.deploy_host(["common/src/A.java"], commit_in_release=False)
        self.assertEqual(driver.await_state(self.deploy_status(), "f9-1", run), (train.WAIT, "no release contains f9-1 yet"))
        run = self.deploy_host(["common/src/A.java"], commit_in_release=True)
        state, line = driver.await_state(self.deploy_status(), "f9-1", run)
        self.assertEqual(state, train.LIVE)
        self.assertIn("0.3.170 is installed", line)

    def test_a_merge_with_no_app_file_makes_no_release_and_is_live_at_once(self):
        state, line = driver.await_state(self.deploy_status(), "f9-1", self.deploy_host(["docs/a.md", "scripts/x.py"]))
        self.assertEqual(state, train.LIVE)
        self.assertIn("changes no app file", line)

    def test_an_unknown_deploy_tag_falls_back_to_the_status_and_says_so(self):
        state, line = driver.await_state(self.deploy_status(), "f9-1", self.deploy_host([], tag_known=False))
        self.assertEqual(state, train.LIVE)
        self.assertIn("was not checked", line)

    def test_red_stays_red_whatever_the_deploy_tag(self):
        status = dict(self.deploy_status(train.RED), line="failed")
        self.assertEqual(driver.await_state(status, "f9-1", self.deploy_host(["common/A.java"], commit_in_release=False)), (train.RED, "failed"))

    def test_the_status_carries_the_commit_of_the_newest_release(self):
        host = FakeHost()
        record = driver.tick(run=host)
        self.assertEqual(len(record["newest_commit"]), 0)  # the fake git has no tag
        self.assertEqual(record["newest"], "0.3.171")

    def test_no_status_yet_is_a_wait(self):
        self.assertEqual(driver.read_status()["state"], train.WAIT)


if __name__ == "__main__":
    unittest.main()
