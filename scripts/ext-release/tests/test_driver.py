import base64
import contextlib
import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import driver  # noqa: E402
import plan  # noqa: E402

SHA = "b" * 40
VIDEO = "dQw4w9WgXcQ"
START = 2_000_000.0


def archive(version):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in (
            ("u-tubot/extension/version", version),
            ("u-tubot/extension/tests/e2e/tools.lock", "{}"),
            ("u-tubot/extension/tests/e2e/user.js", "// prefs"),
        ):
            data = body.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def signed_package(version):
    out = io.BytesIO()
    manifest = {"version": version, "browser_specific_settings": {"gecko": {"id": driver.EXTENSION_ID}}}
    with zipfile.ZipFile(out, "w") as bundle:
        bundle.writestr("manifest.json", json.dumps(manifest))
        bundle.writestr("META-INF/mozilla.rsa", "signature")
    return out.getvalue()


def updates_json(version, package):
    entry = {"version": version, "update_hash": "sha256:" + hashlib.sha256(package).hexdigest()}
    return json.dumps({"addons": {driver.EXTENSION_ID: {"updates": [entry]}}})


class FakeHost(driver.Host):
    def __init__(self, directory, version="0.0.11", served="0.0.10", gate="success"):
        super().__init__(Path(directory))
        self.t = START
        self.now = lambda: self.t
        self.version, self.served, self.gate = version, served, gate
        self.calls, self.svc_scripts, self.swarm, self.revoked = [], [], [], []
        self.fail_on = {}
        self.devices = ["old1"]
        self.in_window = ["new1"]
        self.published = {}
        self.package = signed_package(version)

    def command(self, argv):
        return argv[0]

    def run(self, argv, **kwargs):
        program = argv[0]
        self.calls.append(argv)
        code = self.fail_on.get(program, 0)
        out = ""
        if code == 0 and program == "vault-run":
            target = Path(argv[-1])
            (target / f"u-tubot-{self.version}.xpi").write_bytes(self.package)
            (target / "updates.json").write_text(updates_json(self.version, self.package))
        elif program == "python3":
            tools = Path(argv[-1])
            (tools / "firefox").mkdir(parents=True)
            (tools / "firefox" / "firefox").write_text("")
            (tools / "geckodriver").write_text("")
        elif program == "conduktor-swarm":
            self.swarm.append(argv[-1])
        elif program == "uv" and code == 0:
            out = "ok {}"
            self.devices.append("new1")
            Path(argv[argv.index("--window-file") + 1]).write_text(json.dumps({"from": 1.0, "to": 2.0}))
        elif program == "uv":
            out = "FAIL summarize: the panel stayed 120px high after Summarize"
        return SimpleNamespace(returncode=code, stdout=out, stderr="" if code == 0 else f"{program} broke")

    def http(self, url, *, auth=False, binary=False):
        if url.endswith("/branches/main"):
            return {"commit": {"id": SHA}}
        if "/contents/extension/version" in url:
            return {"content": base64.b64encode(self.version.encode()).decode()}
        if url.endswith("/status"):
            return {"statuses": [{"context": "conduktor/gate", "status": self.gate}]}
        if "/archive/" in url:
            return archive(self.version)
        if url == driver.UPDATES_URL:
            return json.loads(updates_json(self.served, b"x"))
        if url == driver.PACKAGE_URL.format(version=self.version):
            return self.published["package"]
        raise OSError(url)

    def svc(self, script):
        self.svc_scripts.append(script)
        out = ""
        if "date +%s" in script:
            out = f"1700000000\n{VIDEO}|2\n"
        elif "user devices" in script:
            out = "".join(f"{device}  owner  name\n" for device in self.devices)
        elif "user pair" in script:
            out = "pairing code for owner: ABCD-1234\nvalid for 15 minutes, single use\n"
        elif "from device_tokens" in script:
            out = "".join(f"{device}\n" for device in self.in_window)
        elif "user revoke" in script:
            device = script.split("user revoke ")[1].split()[0]
            self.revoked.append(device)
            self.devices.remove(device)
        elif "select video_id, source" in script:
            out = f"{VIDEO}|youtube_captions|1\n"
        elif "journalctl" in script:
            out = "1\n"
        elif "base64 -d" in script:
            self.published["script"] = script
            self.published["package"] = self.package
            self.served = self.version
        return SimpleNamespace(returncode=self.fail_on.get("svc", 0), stdout=out, stderr="")

    def sleep(self, seconds):
        self.t += seconds


def tick(host, dry_run=False):
    code, lines = driver.tick(host, dry_run=dry_run)
    return code, lines


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.host = FakeHost(self.tmp.name)

    def programs(self):
        return [call[0] for call in self.host.calls]

    def test_the_whole_release_runs_in_order(self):
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertIn("released", lines[-1])
        self.assertEqual(self.programs()[:4], ["npm", "node", "vault-run", "python3"])
        script = self.host.published["script"]
        self.assertLess(script.index("put u-tubot-0.0.11.xpi"), script.index("put updates.json"))
        self.assertEqual(self.host.revoked, ["new1"])
        self.assertEqual(self.host.swarm, ["ext-release: 0.0.11 is released: signed, checked in Firefox, published, public download matches"])
        state = json.loads((self.host.dir / "state.json").read_text())
        self.assertTrue(state["signed"]["published"])
        self.assertEqual(len(state["sign_tries"]), 1)

    def test_signing_gets_the_version_guard_and_no_secret_on_the_command_line(self):
        tick(self.host)
        sign_call = next(call for call in self.host.calls if call[0] == "vault-run")
        self.assertEqual(sign_call[1:3], [driver.AMO_KEY_ITEM, "--"])
        self.assertIn("0.0.11", sign_call)

    def test_a_published_version_is_idle_at_the_next_tick(self):
        tick(self.host)
        self.host.calls.clear()
        code, lines = tick(self.host)
        self.assertEqual(code, 0)
        self.assertIn("idle", lines[-1])
        self.assertEqual(self.host.calls, [])

    def test_a_signing_failure_is_reported_once_and_not_retried_at_once(self):
        self.host.fail_on["vault-run"] = 1
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at sign", lines[-1])
        self.assertEqual(len(self.host.swarm), 1)
        self.assertIn("sign", self.host.swarm[0])
        before = self.programs().count("vault-run")
        self.host.t += 600
        code, lines = tick(self.host)
        self.assertEqual(code, 75)
        self.assertEqual(self.programs().count("vault-run"), before)

    def test_at_most_three_signing_tries_a_day(self):
        self.host.fail_on["vault-run"] = 1
        for _ in range(6):
            tick(self.host)
            self.host.t += plan.RETRY_AFTER_S + 1
        self.assertEqual(self.programs().count("vault-run"), plan.SIGN_TRIES_PER_DAY)
        self.assertEqual(len(self.host.swarm), 1)

    def test_a_live_check_failure_keeps_the_signed_file_and_it_is_reused(self):
        self.host.fail_on["uv"] = 1
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("live_check", lines[-1])
        self.assertIn("panel stayed", lines[-1])
        self.assertEqual(self.host.revoked, [])
        self.assertTrue((self.host.dir / "signed" / "u-tubot-0.0.11.xpi").exists())
        self.host.fail_on.clear()
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 1)

    def test_the_test_device_is_revoked_when_the_check_fails_after_pairing(self):
        self.host.fail_on["uv"] = 1
        original = self.host.run

        def pairing_then_failing(argv, **kwargs):
            if argv[0] == "uv":
                self.host.devices.append("new1")
                Path(argv[argv.index("--window-file") + 1]).write_text(json.dumps({"from": 1.0, "to": 2.0}))
            return original(argv, **kwargs)

        self.host.run = pairing_then_failing
        tick(self.host)
        self.assertEqual(self.host.revoked, ["new1"])

    def test_two_devices_in_the_pairing_window_are_not_revoked(self):
        self.host.in_window = ["new1", "other9"]
        original = self.host.run

        def with_other(argv, **kwargs):
            result = original(argv, **kwargs)
            if argv[0] == "uv":
                self.host.devices.append("other9")
            return result

        self.host.run = with_other
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertEqual(self.host.revoked, [])
        self.assertIn("could not be told from others", lines[-1])
        self.assertIn("new1", lines[-1])

    def test_a_transcript_fetch_during_the_check_fails_it(self):
        calls = iter(["a|youtube_captions|1\n", "a|youtube_captions|2\n"])
        original = self.host.svc

        def moving(script):
            if "select video_id, source" in script:
                return SimpleNamespace(returncode=0, stdout=next(calls), stderr="")
            return original(script)

        self.host.svc = moving
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("fetched a transcript", lines[-1])

    def test_a_publish_failure_does_not_sign_again(self):
        original = self.host.svc

        def broken(script):
            if "base64 -d" in script:
                return SimpleNamespace(returncode=1, stdout="", stderr="disk full")
            return original(script)

        self.host.svc = broken
        code, lines = tick(self.host)
        self.assertIn("publish", lines[-1])
        self.host.svc = original
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 1)
        self.assertEqual(self.programs().count("uv"), 1)

    def test_a_public_download_that_differs_fails_verify(self):
        original = self.host.svc

        def corrupt(script):
            result = original(script)
            if "base64 -d" in script:
                self.host.published["package"] = b"something else"
            return result

        self.host.svc = corrupt
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at verify", lines[-1])

    def test_a_wrong_version_in_the_commit_fails_the_checkout(self):
        original = self.host.http
        self.host.http = lambda url, **kw: archive("0.0.12") if "/archive/" in url else original(url, **kw)
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at checkout", lines[-1])
        self.assertNotIn("vault-run", self.programs())

    def test_zero_one_zero_is_never_signed(self):
        host = FakeHost(self.tmp.name, version="0.1.0")
        code, lines = tick(host)
        self.assertEqual(code, 1)
        self.assertIn("refuse", lines[-1])
        self.assertEqual(host.calls, [])

    def test_a_gate_that_has_not_passed_does_nothing(self):
        host = FakeHost(self.tmp.name, gate="pending")
        code, lines = tick(host)
        self.assertEqual(code, 75)
        self.assertEqual(host.calls, [])

    def test_the_hold_file_stops_a_tick(self):
        (self.host.dir / "hold").write_text("")
        code, lines = tick(self.host)
        self.assertEqual(code, 75)
        self.assertEqual(self.host.calls, [])

    def test_a_dry_run_only_reads(self):
        code, lines = tick(self.host, dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.host.calls, [])
        self.assertIn("would do:", "\n".join(lines))
        self.assertTrue(lines[-1].endswith("(dry run)"))
        for script in self.host.svc_scripts:
            self.assertNotIn("revoke", script)
            self.assertNotIn("pair", script)
            self.assertNotIn("base64", script)
        self.assertFalse((self.host.dir / "state.json").exists())

    def test_a_second_tick_cannot_run_while_one_holds_the_lock(self):
        first = driver.locked(self.host)
        self.assertIsNotNone(first)
        self.assertIsNone(driver.locked(self.host))
        first.close()

    def test_the_status_command_reads_the_last_tick(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            self.assertEqual(driver.main(["status"], self.host), 75)
        tick(self.host)
        with contextlib.redirect_stdout(buffer):
            self.assertEqual(driver.main(["status"], self.host), 0)
        self.assertIn("ext-release: released", buffer.getvalue())

    def test_child_processes_get_no_forge_token(self):
        with unittest.mock.patch.dict("os.environ", {"FORGEJO_TOKEN": "secret-token", "HOME": "/root", "PATH": "/bin"}):
            env = driver.child_env(UTUBOT_PAIR_CODE="x")
        self.assertNotIn("FORGEJO_TOKEN", env)
        self.assertEqual(env["UTUBOT_PAIR_CODE"], "x")


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
