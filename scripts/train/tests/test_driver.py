import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deploy_check  # noqa: E402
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

    def __init__(self, releases=RELEASES, tv_installed="0.3.170", gate_code=0, tv_code=0, lease_code=0, phone_code=0, mdns=""):
        self.releases, self.tv_installed, self.mdns = releases, tv_installed, mdns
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
        elif program == "adb" and "mdns" in argv:
            out = self.mdns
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
            (driver, "MIRROR", root / "state" / "repo.git"),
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
        host = FakeHost(releases=[], mdns="adb-R5GL10H7K8N-abc _adb-tls-connect._tcp 192.168.1.45:34781\n")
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
        self.assertEqual(driver.main(["await", "abc"]), 1)
        (self.root / "state" / "status.json").write_text(json.dumps({"state": train.WAIT, "line": "x"}))
        self.assertEqual(driver.main(["await", "--timeout", "0"]), 75)

    def test_await_state_follows_the_deploy_check(self):
        status = {"state": train.LIVE, "line": "0.3.170 is installed", "newest_commit": "b" * 40}
        for verdict, expected in ((deploy_check.OK, train.LIVE), (deploy_check.WAIT, train.WAIT), (deploy_check.RED, train.RED)):
            with unittest.mock.patch.object(deploy_check, "check", return_value=(verdict, "why")):
                state, line = driver.await_state(status, "abc")
            self.assertEqual(state, expected)
        with unittest.mock.patch.object(deploy_check, "check", return_value=(deploy_check.OK, "why")):
            self.assertEqual(driver.await_state(status, "abc")[1], "0.3.170 is installed (why)")

    def test_await_state_without_a_ref_or_when_red_does_not_look_at_git(self):
        with unittest.mock.patch.object(deploy_check, "check", side_effect=AssertionError):
            self.assertEqual(driver.await_state({"state": train.LIVE, "line": "x"}, ""), (train.LIVE, "x"))
            self.assertEqual(driver.await_state({"state": train.RED, "line": "x"}, "abc"), (train.RED, "x"))

    def test_the_waker_wins_over_the_adb_check_and_a_silent_waker_falls_back(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed="0.3.170")
        facts = driver.collect({}, host, waker=lambda name: True)
        self.assertTrue(next(d for d in facts.devices if d.name == "tv-tcl").in_use)
        facts = driver.collect({}, host, waker=lambda name: None)
        self.assertFalse(next(d for d in facts.devices if d.name == "tv-tcl").in_use)

    def test_waker_busy_reads_the_state_and_needs_a_token(self):
        class Reply:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a):
                return self.body

        def opener(request, timeout):
            self.assertIn("tv=tcl", request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer secret")
            return Reply(b'{"busy": true, "reason": "x"}')

        with unittest.mock.patch.dict(os.environ, {driver.WAKER_TOKEN_ENV: "secret"}):
            self.assertIs(driver.waker_busy("tv-tcl", opener), True)
            self.assertIsNone(driver.waker_busy("phone-s24", opener))
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(driver.waker_busy("tv-tcl", opener))

        def broken(request, timeout):
            raise OSError("down")

        with unittest.mock.patch.dict(os.environ, {driver.WAKER_TOKEN_ENV: "secret"}):
            self.assertIsNone(driver.waker_busy("tv-tcl", broken))

    def test_a_device_seen_today_is_not_stale_and_one_never_seen_or_gone_for_a_day_is(self):
        record = {}
        self.assertFalse(driver.seen_state(record, True))
        self.assertFalse(driver.seen_state(record, False))
        record["last_seen"] = (driver.now() - dt.timedelta(hours=25)).isoformat()
        self.assertTrue(driver.seen_state(record, False))
        self.assertTrue(driver.seen_state({}, False))

    def test_a_phone_is_reachable_when_it_is_in_the_mdns_list(self):
        (self.root / "phones" / "utubot-phone-9.apk").write_text("x")
        host = FakeHost(releases=[], mdns="adb-R3CXB0G2CMP-x _adb-tls-connect._tcp 192.168.1.45:1\n")
        facts = driver.collect({}, host)
        phones = {d.name: d for d in facts.devices if d.kind == train.PHONE}
        self.assertTrue(phones["phone-s24"].reachable)
        self.assertFalse(phones["phone-xcover7"].reachable)
        self.assertTrue(phones["phone-xcover7"].stale)

    def test_no_status_yet_is_a_wait(self):
        self.assertEqual(driver.read_status()["state"], train.WAIT)


if __name__ == "__main__":
    unittest.main()
