import contextlib
import datetime as dt
import io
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
import self_update  # noqa: E402
import train  # noqa: E402

RELEASES = [
    {"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": True},
    {"tag_name": "utubot-v0.3.170", "draft": False, "prerelease": False},
    {"tag_name": "utubot-v0.3.172", "draft": True, "prerelease": True},
    {"tag_name": "v1.0", "draft": False, "prerelease": False},
    {"tag_name": "utubot-v0.3.170", "draft": True, "prerelease": False},
]


PHONE_APK = b"a signed phone build"

FREE_MACHINE = train.HostLoad(1.0, 8192)
BUSY_MACHINE = train.HostLoad(27.1, 400)

TRAIN_COMMIT = "3f7a1c9e2b4d6f8a0c1e3b5d7f9a2c4e6b8d0f1a"
TRAIN_FILES = {
    "scripts/train/train.py": b"RULES = 'new'\n",
    "scripts/train/driver.py": b"print('train: live: the copy runs')\n",
    "scripts/train/deploy_check.py": b"OK = 'ok'\n",
    "scripts/train/self_update.py": b"NAME = 'new'\n",
    "scripts/utubot_ci_changes.py": b"PREFIX = 'ai-backend/'\n",
    "scripts/devices/tv-install": b"#!/bin/sh\necho new tv\n",
    "scripts/devices/phone-install": b"#!/bin/sh\necho new phone\n",
    "scripts/train/systemd/utubot-train.service": b"[Unit]\n",
    "scripts/train/systemd/utubot-train.timer": b"[Timer]\n",
}


class FakeClock:
    """A clock the tests move: `sleep` only advances it, so waiting for a machine never really waits."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def machine_reads(*readings):
    """A machine that answers with `readings` in order and keeps the last one (the suite reads it twice more)."""
    left = list(readings) or [FREE_MACHINE]

    def load():
        return left.pop(0) if len(left) > 1 else left[0]

    return load


def lease_name(argv):
    """The lease a `conduktor-lease` call holds."""
    return argv[argv.index("--wait") + 2]


def lease_call(host, name):
    """The call that holds `name` and runs a command inside it (the free-space probe of the tick is not one)."""
    return next(c for c in host.calls if c[0] == driver.LEASE and lease_name(c) == name and c[-1] != "true")


def release(version, phone=""):
    """A release as the listing gives it, carrying a phone build when `phone` names its version."""
    assets = [{"name": f"utubot-phone-{phone}.apk"}] if phone else []
    return {"tag_name": f"utubot-v{version}", "draft": False, "prerelease": False, "assets": assets}


class FakeHost:
    """Answers the commands the driver runs; records them."""

    def __init__(self, releases=RELEASES, tv_installed="0.3.170", gate_code=0, tv_code=0, lease_code=0, phone_code=0, mdns="", off=(), lease_acquires=True, manifest=b"{}", machine=None, suite_lease_code=0):
        self.releases, self.tv_installed, self.mdns = releases, tv_installed, mdns
        self.gate_code, self.tv_code, self.lease_code, self.phone_code = gate_code, tv_code, lease_code, phone_code
        self.off, self.lease_acquires, self.manifest = set(off), lease_acquires, manifest
        self.machine = machine or (lambda: FREE_MACHINE)
        self.suite_lease_code = suite_lease_code
        self.clock = FakeClock()
        self.stall = lambda: 0.0
        self.machine_wait_s = driver.GATE_MACHINE_WAIT_S
        self.calls = []
        self.cwds = []
        self.leases = []
        self.on_gate = lambda: None
        self.on_install = lambda address: None
        self.serials = {address: serial for _name, _kind, address, serial in driver.DEVICES if serial}
        self.listed = []

    def per_device(self, value, address):
        return value.get(address, 0) if isinstance(value, dict) else value

    def wait_for_machine(self):
        return driver.wait_for_machine(self.machine_wait_s, driver.GATE_MACHINE_POLL_S, self.machine, self.clock.sleep, self.clock)

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        self.cwds.append(kwargs.get("cwd"))
        program = os.path.basename(argv[0])
        address = argv[2] if program == "adb" and argv[1:2] == ["-s"] else (kwargs.get("env") or {}).get("TV", "")
        out, code = "", 0
        if program == "gh" and argv[1] == "api":
            out = json.dumps(self.releases)
        elif program == "conduktor-lease" and argv[-1] == "true":
            code = self.lease_code
        elif program == "conduktor-lease":
            name = lease_name(argv)
            self.leases.append(name)
            held = self.suite_lease_code == 0 if name == driver.SUITE_LEASE_NAME else self.lease_acquires
            if not held:
                code = 75
            else:
                done = self(argv[argv.index("--", argv.index("--wait")) + 1:], **kwargs)
                code, out = done.returncode, done.stdout
        elif program == os.path.basename(sys.executable) and argv[-1] == "gate-exec":
            driver.gate_exec(self, load=self.machine, stall=self.stall)
        elif program == "bash":
            self.on_gate()
            code = self.gate_code
        elif program == "git" and "show" in argv:
            out = "#!/bin/bash\n"
        elif program == "git":
            code = 0
        elif program == "adb" and "mdns" in argv:
            out = self.mdns
        elif program == "adb" and argv[1:] == ["devices"]:
            out = "List of devices attached\n" + "".join(f"{name}\tdevice\n" for name in self.listed)
        elif program == "adb" and "get-state" in argv:
            code, out = (1, "error") if address in self.off else (0, "device")
        elif program == "adb" and "getprop" in argv:
            code, out = (1, "error") if address in self.off else (0, self.serials.get(address, "") + "\n")
        elif program == "adb" and "package" in argv:
            version = self.per_device(self.tv_installed, address) or ""
            out = f"    versionName={version}\n"
        elif program == "tv-install":
            self.on_install(address)
            code = self.per_device(self.tv_code, address)
            out = "tv-install: TV done\n" if code == 0 else "tv-install: not reachable\n"
        elif program == "gh" and argv[1] == "release" and "download" in argv:
            folder = Path(argv[argv.index("--dir") + 1])
            folder.mkdir(parents=True, exist_ok=True)
            name = argv[argv.index("--pattern") + 1]
            (folder / name).write_bytes(PHONE_APK if name.endswith(".apk") else self.manifest)
        elif program == "phone-install":
            code = self.phone_code
            out = "installed\n"
        return SimpleNamespace(returncode=code, stdout=out, stderr="")

    def kinds(self):
        return [os.path.basename(c[0]) + (" " + c[1] if os.path.basename(c[0]) in ("gh",) else "") for c in self.calls]

    def spawned(self):
        return [c for c in self.calls if os.path.basename(c[0]) == driver.SYSTEMD_RUN]


class MirrorHost(FakeHost):
    """FakeHost with a mirror behind the train's own update: main holds TRAIN_FILES, `rev-parse` answers TRAIN_COMMIT and the staged
    copy answers `status` with a train line, so a tick really compares, stages and replaces the installed set."""

    def __call__(self, argv, **kwargs):
        done = self.self_update(argv)
        if done is not None:
            self.calls.append(argv)
            self.cwds.append(kwargs.get("cwd"))
            return done
        return super().__call__(argv, **kwargs)

    def self_update(self, argv):
        """The answers the self update needs, or None for everything the plain FakeHost handles."""
        if os.path.basename(argv[0]) == os.path.basename(sys.executable) and argv[-2:] == ["driver.py", "status"]:
            return SimpleNamespace(returncode=75, stdout=b"train: wait: the staged copy runs\n", stderr="")
        if "-C" not in argv or argv[argv.index("-C") + 1] != str(self_update.MIRROR):
            return None
        args = argv[argv.index("-C") + 2:]
        if args[:1] == ["rev-parse"]:
            return SimpleNamespace(returncode=0, stdout=TRAIN_COMMIT.encode(), stderr="")
        if args[:1] == ["show"]:
            return SimpleNamespace(returncode=0, stdout=TRAIN_FILES.get(args[1].split(":", 1)[-1], b""), stderr="")
        return None


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "pass").mkdir()
        (root / "state").mkdir()
        (root / "phone").mkdir()
        self.patches = [
            (driver, "STATE_DIR", root / "state"),
            (driver, "PASS_DIR", root / "pass"),
            (driver, "PHONE_DIR", root / "phone"),
            (driver, "MIRROR", root / "state" / "repo.git"),
            (driver, "ANDROID_LOCK", str(root / "android.lock")),
            (driver, "LEASE_DIR", root / "lease"),
            (self_update, "STATE_DIR", root / "state"),
            (self_update, "MIRROR", root / "state" / "repo.git"),
            (self_update, "PREVIOUS", root / "state" / "previous"),
            (self_update, "LIB", root / "lib"),
            (self_update, "TOOLS_DIR", root / "bin"),
            (self_update, "UNITS_DIR", root / "units"),
        ]
        self.saved = [(module, name, getattr(module, name)) for module, name, _ in self.patches]
        for module, name, value in self.patches:
            setattr(module, name, value)
        self.env = unittest.mock.patch.dict(os.environ, {"UTUBOT_HEALTH_URL": "https://backend.example.com/v1/health"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.health = ""
        self.known = set()
        self.mocks = [
            unittest.mock.patch.object(deploy_check, "read_health", lambda url, opener=None: {"commit": self.health} if self.health else {}),
            unittest.mock.patch.object(deploy_check, "resolve", lambda repo, ref, run=None: ref if ref in self.known else ""),
        ]
        for mock in self.mocks:
            mock.start()
        self.root = root

    def tearDown(self):
        for mock in self.mocks:
            mock.stop()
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

    def run_worker(self, host, version="0.3.171", priority=False):
        """What the transient unit a tick starts does; the tick before it has written the target."""
        if not (self.root / "state" / "gate-target.json").exists():
            driver.tick(run=host)
        return driver.gate_worker(version, priority, host, wait_machine=host.wait_for_machine)

    def seen_today(self, *names):
        """Devices the train has seen before (one never seen is not mentioned as off: it may not exist any more)."""
        path = self.root / "state" / "state.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        for name in names:
            state.setdefault("devices", {}).setdefault(name, {})["last_seen"] = driver.stamp()
        path.write_text(json.dumps(state))

    def test_a_free_host_starts_the_gate_as_its_own_unit_and_the_tick_does_not_wait_for_it(self):
        host = FakeHost()
        record = driver.tick(run=host)
        unit = host.spawned()[0]
        self.assertIn("--no-block", unit)
        self.assertEqual(unit[-2:], ["gate-worker", "0.3.171"])
        self.assertNotIn("--priority", unit)
        self.assertIn("gate 0.3.171: started", record["did"])
        self.assertFalse([c for c in host.calls if c[0] == "bash"], "the tick itself ran no suite")
        self.assertEqual(json.loads((self.root / "state" / "gate-target.json").read_text())["version"], "0.3.171")

    def install(self, folder, entries, content):
        folder.mkdir(parents=True, exist_ok=True)
        for name, repo_path in entries:
            (folder / name).write_bytes(content(name, repo_path))

    def old_train_code(self):
        """The installed set as it was before the tick: old code and installers, the units main already has."""
        self.install(self_update.LIB, self_update.CODE, lambda name, _: f"OLD {name}\n".encode())
        self.install(self_update.TOOLS_DIR, self_update.TOOLS, lambda name, _: f"OLD {name}\n".encode())
        self.install(self_update.UNITS_DIR, self_update.UNITS, lambda _, repo: TRAIN_FILES[repo])

    def test_a_tick_installs_the_code_of_main_and_records_its_commit(self):
        self.old_train_code()
        record = driver.tick(run=MirrorHost())
        self.assertEqual(record["train_commit"], TRAIN_COMMIT)
        self.assertIn(TRAIN_COMMIT[:7], record["train_update"])
        self.assertEqual(self.status()["train_commit"], TRAIN_COMMIT)
        self.assertEqual((self_update.LIB / "train.py").read_bytes(), TRAIN_FILES["scripts/train/train.py"])
        self.assertEqual((self_update.TOOLS_DIR / "tv-install").read_bytes(), TRAIN_FILES["scripts/devices/tv-install"])
        self.assertEqual((self_update.PREVIOUS / "driver.py").read_bytes(), b"OLD driver.py\n")
        self.assertEqual((self_update.LIB / "train.py").stat().st_mode & 0o777, 0o644)
        self.assertEqual((self_update.TOOLS_DIR / "tv-install").stat().st_mode & 0o777, 0o755)
        self.assertFalse([path.name for path in self_update.LIB.iterdir() if path.name.startswith(".")])

    def test_a_tick_compares_itself_with_the_mirror_it_just_fetched(self):
        self.old_train_code()
        host = MirrorHost()
        driver.tick(run=host)
        fetched = next(index for index, call in enumerate(host.calls) if "fetch" in call)
        compared = next(index for index, call in enumerate(host.calls)
                        if "rev-parse" in call and str(self_update.MIRROR) in call)
        self.assertLess(fetched, compared)

    def test_the_worker_takes_the_lease_runs_the_suite_there_and_records_a_pass(self):
        host = FakeHost()
        host.on_gate = lambda: self.write_pass("0.3.171")
        self.run_worker(host)
        lease = lease_call(host, driver.LEASE_NAME)
        self.assertEqual(lease[:5], [driver.LEASE, "--wait", str(driver.GATE_LEASE_WAIT_S), driver.LEASE_NAME, "--"])
        suite = next(c for c in host.calls if c[0] == "bash")
        self.assertEqual(suite[-1], "0.3.171")
        self.assertEqual(host.cwds[host.calls.index(suite)], str(driver.CLONE))
        gates = json.loads((self.root / "state" / "gates.json").read_text())
        self.assertEqual(gates["runs"]["0.3.171"], [dict(outcome=train.PASS, step="", load=1.0, free_mb=8192, load_start=1.0, free_mb_start=8192, stalled=0.0)])
        self.assertFalse((self.root / "state" / "gate-worker.json").exists())
        record = driver.tick(run=host)
        self.assertIn("promote 0.3.171: done", record["did"])
    def test_two_failed_runs_at_the_same_step_turn_the_release_red_and_it_is_not_run_a_third_time(self):
        host = FakeHost(gate_code=1)

        def fail_file():
            (self.root / "pass" / "last-fail-0.3.171.json").write_text(json.dumps({"steps": [{"step": "4", "result": "fail"}]}))

        host.on_gate = fail_file
        driver.tick(run=host)
        self.run_worker(host)
        driver.tick(run=host)
        self.assertEqual(self.status()["state"], train.WAIT)
        self.run_worker(host)
        driver.tick(run=host)
        self.assertEqual(self.status()["state"], train.RED)
        started = len(host.spawned())
        driver.tick(run=host)
        self.assertEqual(len(host.spawned()), started)
        self.assertIn("step 4 failed twice", self.status()["line"])

    def test_a_worker_whose_lease_never_came_records_nothing(self):
        host = FakeHost(lease_acquires=False)
        self.run_worker(host)
        self.assertEqual(json.loads((self.root / "state" / "gates.json").read_text())["runs"], {})
        self.assertFalse((self.root / "state" / "gate-worker.json").exists())

    def test_the_worker_takes_the_suites_own_lease_before_the_build_lease_and_the_suite_runs_inside_both(self):
        host = FakeHost()
        host.on_gate = lambda: self.write_pass("0.3.171")
        self.run_worker(host)
        self.assertEqual(host.leases, [driver.SUITE_LEASE_NAME, driver.LEASE_NAME])
        outside = lease_call(host, driver.SUITE_LEASE_NAME)
        self.assertEqual(outside[1:5], ["--wait", str(driver.GATE_LEASE_WAIT_S), driver.SUITE_LEASE_NAME, "--"])
        self.assertEqual(outside[-1], "gate-exec")

    def test_a_worker_that_cannot_take_the_suites_own_lease_records_nothing(self):
        host = FakeHost(suite_lease_code=75)
        self.run_worker(host)
        self.assertEqual(host.leases, [driver.SUITE_LEASE_NAME])
        self.assertEqual(json.loads((self.root / "state" / "gates.json").read_text())["runs"], {})
        self.assertFalse([c for c in host.calls if c[0] == "bash"])

    def fail_file(self, version="0.3.171", step="4"):
        (self.root / "pass" / f"last-fail-{version}.json").write_text(json.dumps({"steps": [{"step": step, "result": "fail"}]}))

    def test_a_free_machine_starts_the_suite_at_once(self):
        host = FakeHost()
        host.on_gate = lambda: self.write_pass("0.3.171")
        self.run_worker(host)
        self.assertEqual(host.clock.now, 0.0)
        self.assertTrue([c for c in host.calls if c[0] == "bash"])

    def test_a_busy_machine_is_waited_for_and_the_suite_starts_when_it_is_free(self):
        host = FakeHost(machine=machine_reads(BUSY_MACHINE, FREE_MACHINE))
        host.on_gate = lambda: self.write_pass("0.3.171")
        self.run_worker(host)
        self.assertGreaterEqual(host.clock.now, driver.GATE_MACHINE_POLL_S)
        runs = json.loads((self.root / "state" / "gates.json").read_text())["runs"]["0.3.171"]
        self.assertEqual(runs[0]["outcome"], train.PASS)
        self.assertEqual((runs[0]["load_start"], runs[0]["free_mb_start"]), (1.0, 8192))

    def test_a_machine_that_stays_busy_runs_no_suite_and_records_no_run(self):
        host = FakeHost(machine=machine_reads(BUSY_MACHINE))
        self.run_worker(host)
        self.assertGreaterEqual(host.clock.now, driver.GATE_MACHINE_WAIT_S)
        self.assertEqual(host.leases, [], "a machine that is not free is waited for without holding the host")
        self.assertFalse([c for c in host.calls if c[0] == "bash"])
        self.assertEqual(json.loads((self.root / "state" / "gates.json").read_text())["runs"], {})
        self.assertFalse((self.root / "state" / "gate-worker.json").exists())

    def overload_during_the_suite(self, host, version="0.3.171"):
        """A machine that is free when the worker starts and over the limits when the suite ends: the shape of the 28 Dec failures."""
        busy = {"now": False}
        host.machine = lambda: BUSY_MACHINE if busy["now"] else FREE_MACHINE

        def fail_on_an_overloaded_machine():
            busy["now"] = True
            self.fail_file(version)

        host.on_gate = fail_on_an_overloaded_machine
        return busy

    def test_a_worker_waiting_for_a_free_machine_is_shown_with_what_the_machine_looks_like(self):
        import fcntl

        host = FakeHost(lease_code=75)
        with open(self.root / "state" / "gate.lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            (self.root / "state" / "gate-worker.json").write_text(json.dumps({"version": "0.3.171", "phase": train.MACHINE_PHASE}))
            with unittest.mock.patch.object(driver, "host_load", lambda: BUSY_MACHINE):
                record = driver.tick(run=host)
        self.assertEqual(host.spawned(), [])
        self.assertEqual(record["state"], train.WAIT)
        self.assertEqual(record["reasons"][0]["code"], train.GATE_WAITING_MACHINE)
        self.assertEqual(record["line"], "0.3.171 waits for the happy-path suite (waiting for a free machine: load 27.1, 0.4 GB free)")
        self.assertEqual(record["gate"]["machine"], "load 27.1, 0.4 GB free")

    def test_a_run_that_failed_on_an_overloaded_machine_could_not_run_and_is_no_verdict(self):
        host = FakeHost(gate_code=1)
        self.overload_during_the_suite(host)
        self.run_worker(host)
        runs = json.loads((self.root / "state" / "gates.json").read_text())["runs"]["0.3.171"]
        self.assertEqual(runs, [dict(outcome=train.INCONCLUSIVE, step=train.OVERLOAD_STEP, load=27.1, free_mb=400, load_start=1.0, free_mb_start=8192, stalled=0.0)])
        self.assertIn("machine before: load 1.0, 8.0 GB free; at the end: load 27.1, 0.4 GB free",
                      (self.root / "state" / "gate-0.3.171-1.log").read_text())
        record = driver.tick(run=host)
        self.assertEqual(record["state"], train.WAIT, "a machine that was too busy is no verdict on the version")
        self.assertIn("the last run could not run: the machine was too busy", record["line"])

    def test_a_run_that_was_held_up_on_the_processor_is_no_verdict_and_keeps_the_share(self):
        host = FakeHost(gate_code=1)
        waited = iter((10.0, 11.0))
        host.stall = lambda: next(waited)
        host.on_gate = lambda: self.fail_file("0.3.171")
        self.run_worker(host)
        run = json.loads((self.root / "state" / "gates.json").read_text())["runs"]["0.3.171"][0]
        self.assertEqual((run["outcome"], run["step"], run["stalled"]), (train.INCONCLUSIVE, train.OVERLOAD_STEP, 1.0))

    def test_the_suite_unit_goes_first_on_the_processor(self):
        host = FakeHost()
        driver.start_gate(train.Action(train.GATE, "0.3.171"), host)
        self.assertIn(f"--property=CPUWeight={driver.GATE_CPU_WEIGHT}", host.calls[-1])

    def test_the_wait_for_the_processor_comes_from_the_units_own_group(self):
        (self.root / "cgroup").write_text("0::/system.slice/gate.service\n")
        group = self.root / "system.slice" / "gate.service"
        group.mkdir(parents=True)
        (group / "cpu.pressure").write_text("some avg10=0.00 avg60=0.00 avg300=0.00 total=2500000\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=1\n")
        with unittest.mock.patch.object(driver, "CGROUP_FILE", str(self.root / "cgroup")), unittest.mock.patch.object(driver, "CGROUP_ROOT", self.root):
            self.assertEqual(driver.cpu_stall_s(), 2.5)
        with unittest.mock.patch.object(driver, "CGROUP_FILE", str(self.root / "gone")):
            self.assertEqual(driver.cpu_stall_s(), 0.0)

    def test_a_failure_on_a_free_machine_is_still_a_failure_of_the_version(self):
        host = FakeHost(gate_code=1)
        host.on_gate = lambda: self.fail_file()
        self.run_worker(host)
        runs = json.loads((self.root / "state" / "gates.json").read_text())["runs"]["0.3.171"]
        self.assertEqual(runs, [dict(outcome=train.FAIL, step="4", load=1.0, free_mb=8192, load_start=1.0, free_mb_start=8192, stalled=0.0)])

    def test_three_runs_that_could_not_run_are_stuck_and_the_line_names_the_machine(self):
        host = FakeHost(gate_code=1)
        busy = self.overload_during_the_suite(host)
        for _ in range(3):
            driver.tick(run=host)
            self.run_worker(host)
            busy["now"] = False  # the next worker starts on a machine that is free again
        record = driver.tick(run=host)
        self.assertEqual(record["state"], train.RED)
        self.assertIn("the suite could not run", record["line"])
        self.assertIn(train.OVERLOAD_STEP, record["line"])

    def test_the_machine_reading_comes_from_proc_and_an_unreadable_file_holds_the_suite_back(self):
        (self.root / "loadavg").write_text("27.10 15.08 20.07 16/1158 3190115\n")
        (self.root / "meminfo").write_text("MemTotal:  16384000 kB\nMemFree:    4700808 kB\nMemAvailable: 512000 kB\n")
        (self.root / "free-only").write_text("MemFree:    4700808 kB\n")
        with unittest.mock.patch.object(driver, "LOADAVG_FILE", str(self.root / "loadavg")), unittest.mock.patch.object(driver, "MEMINFO_FILE", str(self.root / "meminfo")):
            reading = driver.host_load()
        self.assertEqual((reading.load, reading.free_mb), (27.1, 500))
        self.assertTrue(reading.busy())
        with unittest.mock.patch.object(driver, "LOADAVG_FILE", str(self.root / "loadavg")), unittest.mock.patch.object(driver, "MEMINFO_FILE", str(self.root / "free-only")):
            self.assertEqual(driver.host_load().free_mb, 4590)
        with unittest.mock.patch.object(driver, "LOADAVG_FILE", str(self.root / "gone")), unittest.mock.patch.object(driver, "MEMINFO_FILE", str(self.root / "gone")):
            self.assertEqual(driver.host_load(), train.HostLoad(0.0, 0), "nothing read holds a suite back")

    def test_the_suite_runs_for_the_newest_release_when_the_lease_comes_and_skips_the_ones_in_between(self):
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.190", "draft": False, "prerelease": True}, {"tag_name": "utubot-v0.3.189", "draft": False, "prerelease": False}])
        driver.tick(run=host)
        (self.root / "state" / "gate-target.json").write_text(json.dumps({"version": "0.3.191"}))
        host.on_gate = lambda: self.write_pass("0.3.191")
        self.run_worker(host, "0.3.190")
        suite = next(c for c in host.calls if c[0] == "bash")
        self.assertEqual(suite[-1], "0.3.191")
        self.assertIn("0.3.191", json.loads((self.root / "state" / "gates.json").read_text())["runs"])
        self.assertNotIn("0.3.190", json.loads((self.root / "state" / "gates.json").read_text())["runs"])

    def test_a_target_that_already_passed_or_is_red_runs_nothing(self):
        host = FakeHost()
        (self.root / "state" / "gate-target.json").write_text(json.dumps({"version": "0.3.171"}))
        self.write_pass("0.3.171")
        self.run_worker(host)
        self.assertFalse([c for c in host.calls if c[0] == "bash"])

    def test_the_runs_an_older_version_kept_in_state_json_move_to_gates_json(self):
        (self.root / "state" / "state.json").write_text(json.dumps({"gate_runs": {"0.3.171": [{"outcome": train.FAIL, "step": "4"}]}}))
        driver.tick(run=FakeHost())
        self.assertEqual(json.loads((self.root / "state" / "gates.json").read_text())["runs"]["0.3.171"][0]["step"], "4")
        self.assertNotIn("gate_runs", json.loads((self.root / "state" / "state.json").read_text()))
    def hold_lease(self, minutes_ago=0):
        (self.root / "lease").mkdir(exist_ok=True)
        (self.root / "lease" / "android-build.lock").write_text("pid 1\nsince x\ncommand ./gradlew --no-daemon :common:testDebugUnitTest\n")

    def test_a_busy_host_starts_nothing_at_first_and_the_waiting_is_shown_with_who_holds_it(self):
        self.hold_lease()
        host = FakeHost(lease_code=75)
        record = driver.tick(run=host)
        self.assertEqual(record["did"], "idle")
        self.assertEqual(record["state"], train.WAIT)
        self.assertEqual(host.spawned(), [])
        self.assertIn("host busy", record["line"])
        reason = record["reasons"][0]
        self.assertEqual((reason["code"], reason["subject"]), (train.GATE_WAITING_HOST, "0.3.171"))
        self.assertIn("gradlew", reason["holder"])

    def test_after_thirty_minutes_of_waiting_the_suite_asks_for_priority_and_a_niced_up_unit(self):
        self.hold_lease()
        host = FakeHost(lease_code=75)
        driver.tick(run=host)
        state = json.loads((self.root / "state" / "state.json").read_text())
        state["gate_busy_since"] = (driver.now() - dt.timedelta(minutes=train.PRIORITY_AFTER_MIN + 1)).isoformat(timespec="seconds")
        (self.root / "state" / "state.json").write_text(json.dumps(state))
        record = driver.tick(run=host)
        unit = host.spawned()[0]
        self.assertEqual(unit[-3:], ["gate-worker", "0.3.171", "--priority"])
        self.assertIn(f"--nice={driver.GATE_PRIORITY_NICE}", unit)
        self.assertIn("with priority", record["did"])

    def test_the_priority_worker_asks_the_lease_for_priority_and_waits_up_to_an_hour(self):
        host = FakeHost()
        self.run_worker(host, priority=True)
        lease = lease_call(host, driver.LEASE_NAME)
        self.assertEqual(lease[1:6], ["--priority", "--wait", str(driver.GATE_PRIORITY_WAIT_S), driver.LEASE_NAME, "--"])
        outside = lease_call(host, driver.SUITE_LEASE_NAME)
        self.assertEqual(outside[1:5], ["--priority", "--wait", str(driver.GATE_LEASE_WAIT_S), driver.SUITE_LEASE_NAME])

    def test_a_worker_that_waits_is_shown_and_no_second_one_is_started(self):
        self.hold_lease()
        host = FakeHost(lease_code=75)
        (self.root / "state").mkdir(exist_ok=True)
        import fcntl

        with open(self.root / "state" / "gate.lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            (self.root / "state" / "gate-worker.json").write_text(json.dumps({"version": "0.3.171", "phase": "waiting"}))
            record = driver.tick(run=host)
        self.assertEqual(host.spawned(), [])
        self.assertEqual(record["reasons"][0]["code"], train.GATE_WAITING_HOST)
        self.assertIn("the suite goes next", record["line"])
        self.assertEqual(record["gate"]["phase"], "waiting")

    def test_a_running_suite_is_shown_as_gate_running(self):
        host = FakeHost(lease_code=75)
        import fcntl

        with open(self.root / "state" / "gate.lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            (self.root / "state" / "gate-worker.json").write_text(json.dumps({"version": "0.3.171", "phase": "running"}))
            record = driver.tick(run=host)
        self.assertEqual((record["reasons"][0]["code"], record["reasons"][0]["subject"]), (train.GATE_RUNNING, "0.3.171"))
    def test_a_pass_promotes_and_installs_in_the_same_tick_and_reports_the_record_per_device(self):
        self.write_pass("0.3.171")
        host = FakeHost()
        record = driver.tick(run=host)
        self.assertIn("promote 0.3.171: done", record["did"])
        self.assertIn("install 0.3.171 on tv-tcl: done", record["did"])
        edit = next(c for c in host.calls if c[:3] == ["gh", "release", "edit"])
        self.assertIn("--prerelease=false", edit)
        install = next(c for c in host.calls if c[0] == "tv-install")
        self.assertEqual(install, ["tv-install", "--require-pass", "0.3.171"])
        self.assertEqual(set(record["devices"]["tv-tcl"]), {"wanted", "installed", "last_error", "state"})
        self.assertEqual(record["devices"]["tv-tcl"]["wanted"], "0.3.171")
    def test_a_refusal_of_the_install_is_not_a_failure_and_the_device_is_tried_again_next_tick(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_code=3)
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-tcl: off", record["did"])
        state = json.loads((self.root / "state" / "state.json").read_text())
        self.assertEqual(state["devices"]["tv-tcl"].get("failures", 0), 0)
        self.assertNotIn("off_until", state["devices"]["tv-tcl"])
        installs = sum(1 for c in host.calls if c[0] == "tv-install")
        driver.tick(run=host)
        self.assertGreater(sum(1 for c in host.calls if c[0] == "tv-install"), installs)

    def test_an_install_another_installer_is_doing_is_busy_not_a_failure(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_code=driver.INSTALL_BUSY)
        for _ in range(5):
            record = driver.tick(run=host)
        self.assertIn("tv-tcl: busy", record["did"])
        self.assertNotEqual(record["state"], train.RED)
        state = json.loads((self.root / "state" / "state.json").read_text())
        self.assertEqual(state["devices"]["tv-tcl"].get("failures", 0), 0)

    def test_every_device_that_is_behind_gets_the_install_in_one_tick_at_the_same_time(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[release("0.3.171", phone="0.3.171")])
        host.mdns = "adb-R5GL10H7K8N-abc _adb-tls-connect._tcp 192.168.1.45:34781\n"
        record = driver.tick(run=host)
        for name in ("tv-tcl", "tv-onn", "phone-xcover7"):
            self.assertIn(f"on {name}: done", record["did"])

    def test_this_mornings_sequence(self):
        """0.3.189 passed and was promoted, the TCL is behind and the onn box is off; 0.3.190 appears and the host is busy."""
        tcl, onn = "192.168.1.195:5555", "192.168.1.130:5555"
        published = [{"tag_name": "utubot-v0.3.190", "draft": False, "prerelease": True}, {"tag_name": "utubot-v0.3.189", "draft": False, "prerelease": False}]
        self.write_pass("0.3.189")
        self.hold_lease()
        host = FakeHost(releases=published, tv_installed={tcl: "0.3.188", onn: "0.3.188"}, off=[onn], lease_code=75)
        self.seen_today("tv-tcl", "tv-onn")
        record = driver.tick(run=host)
        self.assertIn(f"install 0.3.189 on tv-tcl: done", record["did"])
        self.assertEqual(record["state"], train.WAIT)  # 0.3.190 has not passed
        codes = [(r["code"], r.get("subject")) for r in record["reasons"]]
        self.assertIn((train.GATE_WAITING_HOST, "0.3.190"), codes)
        self.assertIn((train.DEVICE_OFF, "tv-onn"), codes)
        self.assertEqual(host.spawned(), [])
        # the suite for 0.3.190 passes later; both devices that are on have 0.3.189 already
        self.write_pass("0.3.190")
        host.tv_installed = {tcl: "0.3.189", onn: "0.3.188"}
        host.lease_code = 0
        host.on_install = lambda address: host.tv_installed.update({address: "0.3.190"})
        host.releases = [{"tag_name": "utubot-v0.3.190", "draft": False, "prerelease": False}, *published[1:]]
        record = driver.tick(run=host)
        self.assertEqual(record["state"], train.LIVE)
        self.assertIn("install 0.3.190 on tv-tcl: done", record["did"])
        self.assertNotIn("tv-onn", record["did"])  # off: nothing was tried
        self.assertIn((train.DEVICE_OFF, "tv-onn"), [(r["code"], r.get("subject")) for r in record["reasons"]])
        self.assertTrue(driver.status_line(record["state"], record["line"], driver.reasons_of(record)).endswith("| device_off: tv-onn"))

    def test_the_onn_box_is_found_at_its_first_guess_when_its_serial_matches(self):
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed="0.3.170")
        installed = []
        host.on_install = installed.append
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-onn: done", record["did"])
        self.assertIn("192.168.1.130:5555", installed)
        self.assertNotIn("192.168.1.182:5555", installed)

    def test_the_onn_box_is_found_at_another_address_when_it_moved(self):
        self.write_pass("0.3.171")
        old, moved = "192.168.1.130:5555", "192.168.1.160:5555"
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed="0.3.170", off=[old])
        host.listed = [moved]
        host.serials = {moved: "GUSA2431032935"}
        installed = []
        host.on_install = installed.append
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-onn: done", record["did"])
        self.assertIn(moved, installed)
        self.assertNotIn(old, installed)

    def test_the_onn_box_is_found_by_mdns_when_it_moved(self):
        self.write_pass("0.3.171")
        old, moved = "192.168.1.130:5555", "192.168.1.161:5555"
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed="0.3.170", off=[old])
        host.mdns = f"adb-GUSA2431032935 _adb-tls-connect._tcp {moved}\n"
        host.serials = {moved: "GUSA2431032935"}
        installed = []
        host.on_install = installed.append
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-onn: done", record["did"])
        self.assertIn(moved, installed)
        self.assertNotIn(old, installed)

    def test_the_onn_box_is_not_installed_on_a_device_at_its_old_address(self):
        self.write_pass("0.3.171")
        old, moved = "192.168.1.130:5555", "192.168.1.162:5555"
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed="0.3.170")
        host.listed = [old, moved]
        host.serials = {old: "OTHER1234567890", moved: "GUSA2431032935"}
        installed = []
        host.on_install = installed.append
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-onn: done", record["did"])
        self.assertIn(moved, installed)
        self.assertNotIn(old, installed)

    def test_the_onn_box_is_off_when_no_device_has_its_serial(self):
        self.write_pass("0.3.171")
        old, other = "192.168.1.130:5555", "192.168.1.163:5555"
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed="0.3.170", off=[old])
        host.listed = [other]
        host.serials = {other: "OTHER1234567890"}
        self.seen_today("tv-onn")
        installed = []
        host.on_install = installed.append
        record = driver.tick(run=host)
        self.assertNotIn("tv-onn", record["did"])
        self.assertIn((train.DEVICE_OFF, "tv-onn"), [(r["code"], r.get("subject")) for r in record["reasons"]])
        self.assertNotIn(old, installed)
        self.assertNotIn(other, installed)

    def test_a_device_that_comes_on_is_installed_in_the_very_next_tick(self):
        tcl = "192.168.1.195:5555"
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed={tcl: "0.3.170"}, off=[tcl])
        self.seen_today("tv-tcl")
        record = driver.tick(run=host)
        self.assertNotIn("on tv-tcl", record["did"])
        self.assertIn(("device_off", "tv-tcl"), [(r["code"], r.get("subject")) for r in record["reasons"]])
        host.off.clear()
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-tcl: done", record["did"])

    def test_a_device_that_went_off_after_failed_installs_starts_again_when_it_comes_back(self):
        tcl = "192.168.1.195:5555"
        self.write_pass("0.3.171")
        host = FakeHost(releases=[{"tag_name": "utubot-v0.3.171", "draft": False, "prerelease": False}], tv_installed={tcl: "0.3.170"}, tv_code={tcl: 1})
        for _ in range(4):
            driver.tick(run=host)
        self.assertEqual(json.loads((self.root / "state" / "state.json").read_text())["devices"]["tv-tcl"]["failures"], 3)
        host.off.add(tcl)
        driver.tick(run=host)
        host.off.clear()
        host.tv_code = {}
        record = driver.tick(run=host)
        self.assertIn("install 0.3.171 on tv-tcl: done", record["did"])

    def mirror_fetches(self, host):
        return sum(1 for c in host.calls if c[0] == "git" and "fetch" in c and str(driver.MIRROR) in c)

    def test_a_backend_commit_the_mirror_does_not_know_refreshes_the_mirror_once_and_is_remembered_until_it_is_known(self):
        """flow-378: the backend runs the newest main right after a deploy, and the mirror (fetched by the tick) has not seen it."""
        host = FakeHost()
        self.health = "990524b"
        before = driver.tick(run=host)
        backend = before["backend"]
        self.assertEqual((backend["commit"], backend["known"]), ("990524b", False))
        first = backend["unknown_since"]
        self.assertGreater(first, 0)
        self.assertEqual(self.mirror_fetches(host), 2, "the tick's own refresh and one more for the unknown commit")
        again = driver.tick(run=host)["backend"]
        self.assertEqual(again["unknown_since"], first, "the first time it was seen is kept")
        self.known.add("990524b")
        done = driver.tick(run=host)["backend"]
        self.assertEqual((done["known"], done["unknown_since"]), (True, 0))

    def test_await_gives_the_deploy_check_since_when_the_backend_has_reported_nothing_known(self):
        status = {"state": train.LIVE, "line": "x", "newest_commit": "b" * 40, "backend": {"commit": "990524b", "known": False, "unknown_since": 1234.0}}
        with unittest.mock.patch.object(deploy_check, "check", return_value=(deploy_check.WAIT, "why")) as check:
            driver.await_state(status, "abc")
        self.assertEqual(check.call_args.args[8], 1234.0)
        self.assertIs(check.call_args.args[9], driver.refresh_if_root)

    def test_health_url_without_the_url_raises_a_clear_error(self):
        """UTUBOT_HEALTH_URL has no default: without it the await check stops with a message that names the variable and the docs."""
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("UTUBOT_HEALTH_URL", None)
            with self.assertRaises(RuntimeError) as ctx:
                driver.health_url()
        self.assertIn("UTUBOT_HEALTH_URL is not set", str(ctx.exception))
        self.assertIn("docs/development.md", str(ctx.exception))

    def test_a_second_tick_while_one_runs_does_nothing(self):
        import fcntl

        with open(self.root / "state" / "tick.lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            host = FakeHost()
            record = driver.tick(run=host)
        self.assertEqual(record["did"], "another tick is running")
        self.assertEqual(host.calls, [])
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
        self.assertFalse((self.root / "state" / "gate-target.json").exists())
    def test_a_phone_installs_the_newest_release_build_and_remembers_it(self):
        host = FakeHost(releases=[release("0.3.171", phone="0.3.171")], mdns="adb-R5GL10H7K8N-abc _adb-tls-connect._tcp 192.168.1.45:34781\n")
        record = driver.tick(run=host)
        self.assertIn("phone-install", host.kinds())
        self.assertIn("on phone-xcover7: done", record["did"])
        self.assertEqual(record["devices"]["phone-xcover7"]["installed"], "0.3.171")

    def test_a_phone_follows_the_newest_build_when_two_releases_carry_one(self):
        releases = [release("0.3.170", phone="0.3.170"), release("0.3.171", phone="0.3.171")]
        host = FakeHost(releases=releases, mdns="adb-R5GL10H7K8N-abc _adb-tls-connect._tcp 192.168.1.45:34781\n")
        record = driver.tick(run=host)
        self.assertEqual(record["devices"]["phone-xcover7"]["installed"], "0.3.171")

    def test_a_phone_build_whose_hash_is_not_the_release_s_own_is_not_installed(self):
        host = FakeHost(releases=[release("0.3.171", phone="0.3.171")], mdns="adb-R5GL10H7K8N-abc _adb-tls-connect._tcp 192.168.1.45:34781\n")
        host.manifest = json.dumps({"phone": {"sha256": "0" * 64}}).encode()
        record = driver.tick(run=host)
        self.assertNotIn("phone-install", host.kinds())
        self.assertEqual(record["devices"]["phone-xcover7"].get("last_error", ""), "the release 0.3.171 has no phone build to install")

    def test_a_release_without_a_phone_build_leaves_the_phones_alone(self):
        host = FakeHost(releases=[release("0.3.171")], mdns="adb-R5GL10H7K8N-abc _adb-tls-connect._tcp 192.168.1.45:34781\n")
        record = driver.tick(run=host)
        self.assertNotIn("phone-install", host.kinds())
        self.assertEqual(record["devices"]["phone-xcover7"]["state"], "done")

    def test_status_exit_codes(self):
        for state, code in ((train.LIVE, 0), (train.WAIT, 75), (train.RED, 1)):
            (self.root / "state" / "status.json").write_text(json.dumps({"state": state, "line": "x"}))
            self.assertEqual(driver.main(["status"]), code)

    def test_the_last_line_of_status_and_await_ends_with_the_reasons_and_json_has_the_whole_record(self):
        record = {"state": train.LIVE, "line": "0.3.189 is installed on tv-onn; waiting for: tv-tcl", "newest_commit": "",
                  "reasons": [{"code": "device_off", "subject": "tv-tcl", "device": "tv-tcl"}, {"code": "device_in_use", "subject": "tv-x"}]}
        (self.root / "state" / "status.json").write_text(json.dumps(record))
        expected = "train: live: 0.3.189 is installed on tv-onn; waiting for: tv-tcl | device_off: tv-tcl, device_in_use: tv-x"
        for argv in (["status"], ["await"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = driver.main(argv)
            self.assertEqual((out.getvalue().splitlines()[-1], code), (expected, 0))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            driver.main(["await", "--json"])
        self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["reasons"], record["reasons"])

    def test_a_status_without_reasons_has_no_separator(self):
        self.assertEqual(driver.status_line("live", "x", []), "train: live: x")
    def test_await_returns_at_once_for_a_settled_state_and_times_out_on_a_wait(self):
        (self.root / "state" / "status.json").write_text(json.dumps({"state": train.RED, "line": "x"}))
        with unittest.mock.patch.object(deploy_check, "own_release", return_value=(deploy_check.OK, "")):
            self.assertEqual(driver.main(["await", "abc"]), 1)
        with unittest.mock.patch.object(deploy_check, "own_release", return_value=(deploy_check.WAIT, "no release contains it yet")):
            self.assertEqual(driver.main(["await", "abc", "--timeout", "0"]), 75)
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

    def test_await_state_without_a_ref_does_not_look_at_git(self):
        with unittest.mock.patch.object(deploy_check, "check", side_effect=AssertionError):
            self.assertEqual(driver.await_state({"state": train.LIVE, "line": "x"}, ""), (train.LIVE, "x"))
            self.assertEqual(driver.await_state({"state": train.RED, "line": "x"}, ""), (train.RED, "x"))

    def test_a_red_release_is_no_verdict_on_a_commit_that_waits_for_its_own(self):
        status = {"state": train.RED, "line": "0.3.171 failed", "newest_commit": "b" * 40}
        cases = (
            ((deploy_check.WAIT, "no release contains it yet"), (train.WAIT, "no release contains it yet (0.3.171 failed)")),
            ((deploy_check.RED, "no release contains it after 4 h"), (train.RED, "no release contains it after 4 h")),
            ((deploy_check.OK, "the newest release contains it"), (train.RED, "0.3.171 failed")),
        )
        for answer, expected in cases:
            with unittest.mock.patch.object(deploy_check, "own_release", return_value=answer):
                self.assertEqual(driver.await_state(status, "abc"), expected)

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
