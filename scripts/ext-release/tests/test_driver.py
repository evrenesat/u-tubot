import base64
import contextlib
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
import unittest.mock
import urllib.error
import zipfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import driver  # noqa: E402
import plan  # noqa: E402

SHA = "b" * 40
VIDEO = "dQw4w9WgXcQ"
START = 2_000_000.0


RELEASE_MJS = 'await sign({ sourceDir: builtDir, channel: "unlisted", apiKey: keys.issuer });'


def archive(version, release_mjs=None):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in (
            ("u-tubot/extension/version", version),
            ("u-tubot/extension/tests/e2e/tools.lock", "{}"),
            ("u-tubot/extension/tests/e2e/user.js", "// prefs"),
            ("u-tubot/extension/scripts/release.mjs", release_mjs or RELEASE_MJS),
        ):
            data = body.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def signed_package(version, update_url=None):
    out = io.BytesIO()
    manifest = {"version": version, "browser_specific_settings": {"gecko": {"id": driver.EXTENSION_ID, "update_url": update_url or driver.UPDATES_URL}}}
    with zipfile.ZipFile(out, "w") as bundle:
        bundle.writestr("manifest.json", json.dumps(manifest))
        bundle.writestr("META-INF/mozilla.rsa", "signature")
    return out.getvalue()


def updates_json(version, package):
    entry = {
        "version": version,
        "update_link": driver.PACKAGE_URL.format(version=version),
        "update_hash": "sha256:" + hashlib.sha256(package).hexdigest(),
    }
    return json.dumps({"addons": {driver.EXTENSION_ID: {"updates": [entry]}}})


class FakeHost(driver.Host):
    def __init__(self, directory, version="0.0.11", served="0.0.10", gate="success"):
        super().__init__(Path(directory))
        self.t = START
        self.now = lambda: self.t
        self.version, self.served, self.gate = version, served, gate
        self.calls, self.svc_scripts, self.swarm, self.revoked = [], [], [], []
        self.tags, self.http_calls = {}, []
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

    def http(self, url, *, auth=False, binary=False, method="GET", payload=None):
        self.http_calls.append((method, url, payload))
        tag_path = "https://forge.example.com/api/v1/repos/evrenesat/u-tubot/tags"
        if url == tag_path and method == "POST":
            name = payload["tag_name"]
            if name in self.tags:
                raise urllib.error.HTTPError(url, 409, "tag exists", {}, None)
            self.tags[name] = payload["target"]
            return {"name": name, "commit": {"sha": payload["target"]}}
        if url.startswith(tag_path + "/"):
            name = url[len(tag_path) + 1:]
            if method == "GET":
                if name in self.tags:
                    return {"name": name, "commit": {"sha": self.tags[name]}}
                raise urllib.error.HTTPError(url, 404, "not found", {}, None)
            if method == "DELETE":
                if name not in self.tags:
                    raise urllib.error.HTTPError(url, 404, "not found", {}, None)
                del self.tags[name]
                return None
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
        env = unittest.mock.patch.dict(os.environ, {"UTUBOT_FORGEJO": "https://forge.example.com"})
        env.start()
        self.addCleanup(env.stop)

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
        self.assertEqual(self.host.tags, {"utubot-ext-v0.0.11": SHA})
        state = json.loads((self.host.dir / "state.json").read_text())
        self.assertTrue(state["signed"]["published"])
        self.assertTrue(state["signed"]["tagged"])
        self.assertEqual([row[2] for row in driver.ledger_read(self.host)], ["started", "signed"])

    def test_signing_gets_the_version_guard_and_no_secret_on_the_command_line(self):
        tick(self.host)
        sign_call = next(call for call in self.host.calls if call[0] == "vault-run")
        self.assertEqual(sign_call[1:3], [driver.AMO_KEY_ITEM, "--"])
        self.assertIn("0.0.11", sign_call)

    def test_an_existing_tag_on_the_release_commit_is_kept(self):
        self.host.tags["utubot-ext-v0.0.11"] = SHA
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.host.tags["utubot-ext-v0.0.11"], SHA)
        writes = [call for call in self.host.http_calls if call[0] in ("POST", "DELETE") and "/tags" in call[1]]
        self.assertEqual(writes, [])

    def test_a_stale_tag_is_moved_to_the_release_commit(self):
        self.host.tags["utubot-ext-v0.0.11"] = "c" * 40
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.host.tags["utubot-ext-v0.0.11"], SHA)
        writes = [(call[0], call[1]) for call in self.host.http_calls if "/tags" in call[1] and call[0] != "GET"]
        self.assertEqual([method for method, _ in writes], ["DELETE", "POST"])

    def test_a_tag_failure_keeps_the_signed_package_and_is_retried_without_signing_or_checking_again(self):
        original = self.host.http

        def no_tag(url, **kwargs):
            if kwargs.get("method") == "POST" and url.endswith("/tags"):
                raise urllib.error.HTTPError(url, 500, "tag failed", {}, None)
            return original(url, **kwargs)

        self.host.http = no_tag
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at tag", lines[-1])
        self.assertEqual(self.host.tags, {})
        self.assertEqual(self.host.published, {})
        self.assertTrue((self.host.dir / "signed" / "0.0.11" / "u-tubot-0.0.11.xpi").exists())
        self.host.http = original
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 1)
        self.assertEqual(self.programs().count("uv"), 1)
        self.assertEqual(self.host.tags, {"utubot-ext-v0.0.11": SHA})
        self.assertIn("put updates.json", self.host.published["script"])

    def test_a_stale_tag_of_a_published_version_is_moved_without_signing_checking_or_publishing_again(self):
        tick(self.host)
        self.host.tags["utubot-ext-v0.0.11"] = "c" * 40
        self.host.calls.clear()
        self.host.svc_scripts.clear()
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.host.tags["utubot-ext-v0.0.11"], SHA)
        self.assertEqual(self.programs(), ["conduktor-swarm"])
        self.assertEqual(self.host.svc_scripts, [])

    def test_a_published_version_is_idle_at_the_next_tick(self):
        tick(self.host)
        self.host.calls.clear()
        code, lines = tick(self.host)
        self.assertEqual(code, 0)
        self.assertIn("idle", lines[-1])
        self.assertEqual(self.host.calls, [])

    def test_a_signing_failure_blocks_the_version_and_mozilla_is_never_called_again(self):
        self.host.fail_on["vault-run"] = 1
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at sign", lines[-1])
        self.assertIn("blocked", lines[-1])
        self.assertEqual(len(self.host.swarm), 1)
        for _ in range(5):
            self.host.t += plan.DAY_S
            code, lines = tick(self.host)
            self.assertEqual(code, 1)
            self.assertIn("refuse", lines[-1])
        self.assertEqual(self.programs().count("vault-run"), 1)
        self.assertIn("failed at sign", self.host.swarm[0])
        self.assertTrue(any("allow-resign" in line for line in self.host.swarm[1:]))

    def test_allow_resign_lifts_the_block_once(self):
        self.host.fail_on["vault-run"] = 1
        tick(self.host)
        self.host.fail_on.clear()
        self.assertEqual(driver.main(["allow-resign", "0.0.11"], self.host), 0)
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 2)

    def test_a_failure_before_the_upload_may_be_tried_again_but_only_three_times_a_day(self):
        self.host.fail_on["vault-run"] = 3
        for _ in range(6):
            tick(self.host)
            self.host.t += plan.RETRY_AFTER_S + 1
        self.assertEqual(self.programs().count("vault-run"), plan.SIGN_TRIES_PER_DAY)
        self.assertEqual(len(self.host.swarm), 1)

    def test_a_package_that_fails_its_check_after_signing_is_never_signed_again(self):
        self.host.package = b"not a zip"
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at sign", lines[-1])
        self.host.t += plan.DAY_S
        tick(self.host)
        self.assertEqual(self.programs().count("vault-run"), 1)

    def test_a_lost_state_file_does_not_sign_again_and_the_kept_package_is_adopted(self):
        self.host.fail_on["uv"] = 1
        tick(self.host)
        (self.host.dir / "state.json").unlink()
        self.host.fail_on.clear()
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 1)

    def test_a_corrupt_state_file_is_set_aside_and_the_ledger_still_counts_the_tries(self):
        self.host.fail_on["vault-run"] = 3
        tick(self.host)
        (self.host.dir / "state.json").write_text("{ truncated")
        self.host.t += plan.RETRY_AFTER_S + 1
        tick(self.host)
        self.assertEqual(len(list(self.host.dir.glob("state.json.corrupt-*"))), 1)
        facts, _ = driver.collect_facts(self.host, {})
        self.assertEqual(len(facts.sign_tries), 2)

    def test_the_gate_is_read_again_just_before_signing(self):
        original = self.host.run

        def flip(argv, **kwargs):
            if argv[0] == "node":
                self.host.gate = "failure"
            return original(argv, **kwargs)

        self.host.run = flip
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("no longer success", lines[-1])
        self.assertNotIn("vault-run", self.programs())
        self.assertEqual(driver.ledger_read(self.host), [])

    def test_a_release_script_that_names_another_channel_is_not_run_with_the_keys(self):
        original = self.host.http
        bad = 'sign({ channel: "listed" })'
        self.host.http = lambda url, **kw: archive("0.0.11", bad) if "/archive/" in url else original(url, **kw)
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("not only unlisted", lines[-1])
        self.assertNotIn("vault-run", self.programs())

    def test_the_pairing_code_and_token_like_text_never_reach_a_log_or_a_message(self):
        self.host.fail_on["uv"] = 1
        original = self.host.run

        def noisy(argv, **kwargs):
            result = original(argv, **kwargs)
            if argv[0] == "uv":
                result.stderr = "error: Authorization: JWT eyJhbGciOiJIUzI1NiJ9.abcdefghijkl.mnopqrstuvwx and ABCD-1234"
            return result

        self.host.run = noisy
        tick(self.host)
        text = "".join(path.read_text() for path in (self.host.dir / "logs").glob("*")) + " ".join(self.host.swarm)
        self.assertNotIn("ABCD-1234", text)
        self.assertNotIn("eyJhbGci", text)

    def test_the_package_and_updates_must_point_at_this_server(self):
        self.host.package = signed_package("0.0.11", update_url="https://elsewhere.example/updates.json")
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at sign", lines[-1])

    def test_only_three_live_checks_of_youtube_pages_a_day(self):
        self.host.fail_on["uv"] = 1
        for _ in range(5):
            tick(self.host)
            self.host.t += plan.RETRY_AFTER_S + 1
        self.assertEqual(self.programs().count("uv"), driver.LIVE_TRIES_PER_DAY)

    def test_an_unexpected_exception_is_a_failure_line_with_its_step(self):
        original = self.host.svc

        def broken(script):
            if "base64 -d" in script:
                raise KeyError("boom")
            return original(script)

        self.host.svc = broken
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("failed at publish", lines[-1])
        self.assertEqual(len(self.host.swarm), 1)

    def test_a_swarm_line_that_could_not_be_sent_is_tried_again_at_the_next_failure(self):
        self.host.fail_on["conduktor-swarm"] = 1
        self.host.fail_on["uv"] = 1
        tick(self.host)
        self.assertNotIn("reported_at", json.loads((self.host.dir / "state.json").read_text())["failure"])

    def test_a_live_check_failure_keeps_the_signed_file_and_it_is_reused(self):
        self.host.fail_on["uv"] = 1
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("live_check", lines[-1])
        self.assertIn("panel stayed", lines[-1])
        self.assertEqual(self.host.revoked, [])
        self.assertTrue((self.host.dir / "signed" / "0.0.11" / "u-tubot-0.0.11.xpi").exists())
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

    def test_a_passed_pairing_without_a_device_to_revoke_is_a_failure(self):
        self.host.in_window = []
        code, lines = tick(self.host)
        self.assertEqual(code, 1)
        self.assertIn("was not found", lines[-1])

    def test_a_timeout_kills_the_children_of_the_child_too(self):
        import subprocess
        import time

        marker = f"ext-release-test-{time.time_ns()}"
        host = driver.Host(Path(self.tmp.name))
        with self.assertRaises(subprocess.TimeoutExpired):
            host.run(["bash", "-c", f"sleep 30 & echo {marker} >/dev/null; exec -a {marker} sleep 31"], timeout=0.5)
        time.sleep(0.3)
        alive = subprocess.run(["pgrep", "-f", marker], capture_output=True, text=True).stdout.strip()
        self.assertEqual(alive, "")

    def test_a_torn_ledger_line_cannot_hide_a_later_started(self):
        driver.ledger_append(self.host, "0.2.0", "started", "abc")
        with open(self.host.dir / driver.LEDGER_FILE, "ab") as handle:
            handle.write(b"170000 0.3.0 sta")
        driver.ledger_append(self.host, "0.2.1", "started", "def")
        tries, last, commits = driver.ledger_summary(self.host)
        self.assertEqual(last["0.2.1"], "started")
        self.assertEqual(last["0.3.0"], "started")
        self.assertEqual(len(tries), 3)

    def test_a_package_without_updates_json_is_adopted_and_updates_json_is_rebuilt(self):
        self.host.fail_on["uv"] = 1
        tick(self.host)
        (self.host.dir / "signed" / "0.0.11" / "updates.json").unlink()
        (self.host.dir / "state.json").unlink()
        self.host.fail_on.clear()
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 1)

    def test_a_state_record_whose_package_is_gone_does_not_stop_a_deliberate_resign(self):
        self.host.fail_on["uv"] = 1
        tick(self.host)
        import shutil

        shutil.rmtree(self.host.dir / "signed" / "0.0.11")
        self.host.fail_on.clear()
        driver.main(["allow-resign", "0.0.11"], self.host)
        self.host.t += plan.RETRY_AFTER_S + 1
        code, lines = tick(self.host)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.programs().count("vault-run"), 2)

    def test_the_mozilla_key_shapes_are_redacted(self):
        text = "AMO_JWT_SECRET=abcdef0123 and " + "a1" * 32 + " and api_key: hunter2hunter2"
        cleaned = driver.redact(text)
        self.assertNotIn("abcdef0123", cleaned)
        self.assertNotIn("a1a1a1a1", cleaned)
        self.assertNotIn("hunter2", cleaned)

    def test_allow_resign_while_a_tick_runs_is_not_reported_as_done(self):
        held = driver.locked(self.host)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            self.assertEqual(driver.main(["allow-resign", "0.0.11"], self.host), 1)
        held.close()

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
        self.assertEqual([call[0] for call in host.calls], ["conduktor-swarm"])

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

    def test_forgejo_url_without_the_url_raises_a_clear_error(self):
        """UTUBOT_FORGEJO has no default: without it the first forge() call stops with a message that names the variable and the docs."""
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("UTUBOT_FORGEJO", None)
            with self.assertRaises(RuntimeError) as ctx:
                driver.forgejo_url()
        self.assertIn("UTUBOT_FORGEJO is not set", str(ctx.exception))
        self.assertIn("docs/development.md", str(ctx.exception))


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
