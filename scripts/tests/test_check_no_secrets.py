import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import check_no_secrets as cns  # noqa: E402

# Assembled so this test file never trips the check it tests.
YOUTUBE = "youtube" + ".com"
SHORT_YOUTUBE = "youtu" + ".be"
VIDEO_CDN = "googlevideo" + ".com"
LONG = "aB3dEf4gHi5jKm6nOp7qRs8tUv9wXy0zA1bCd2e"
AKIA_ID = "AKIA" + "IOSFODNN7EXAMPLE"
PUBLIC_IP = "93.184.216." + "34"
PEM_HEADER = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"


def write(tmp: str, name: str, text: str) -> None:
    path = Path(tmp, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def scan(tmp: str, files: dict[str, str], allowlist_text: str = "") -> list[str]:
    write(tmp, "allow.txt", allowlist_text)
    allowlist = cns.load_allowlist(Path(tmp, "allow.txt"))
    findings: list[str] = []
    for name, text in files.items():
        write(tmp, name, text)
        findings += cns.scan_files(tmp, [name], allowlist)
    return findings


class NoSecretsTests(unittest.TestCase):
    def test_a_passing_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {
                "ai-backend/src/utubot/app.py": "def run():\n    return 1\n",
                "docs/development.md": "Run `sh scripts/check.sh --base origin/main`.\n",
                "extension/src/popup.js": "console.log('hi');\n",
            })
        self.assertEqual(findings, [])

    def test_a_youtube_host_in_a_test_file_fails(self):
        for host in (YOUTUBE, SHORT_YOUTUBE, VIDEO_CDN):
            with tempfile.TemporaryDirectory() as tmp:
                findings = scan(tmp, {"ai-backend/tests/test_x.py": f"url = 'https://{host}/watch'\n"})
            self.assertEqual(len(findings), 1, host)
            self.assertIn("test_x.py:1", findings[0])

    def test_a_youtube_host_in_a_check_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {"scripts/check_something.py": f"HOST = '{YOUTUBE}'\n"})
        self.assertEqual(len(findings), 1)

    def test_a_youtube_host_in_a_plain_file_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {"ai-backend/src/utubot/youtube.py": f"BASE = 'https://{YOUTUBE}/api'\n"})
        self.assertEqual(findings, [])

    def test_a_key_in_a_config_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {"ai-backend/config.toml": f'[auth]\ntoken = "{LONG}"\n'})
        self.assertEqual(len(findings), 1)
        self.assertIn("config.toml:2", findings[0])

    def test_aws_keys_private_key_blocks_and_public_ips_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {
                "deploy.env": f"AWS_ACCESS_KEY_ID={AKIA_ID}\nhost = {PUBLIC_IP}\n",
                "keys/id.pem": PEM_HEADER + "\n",
            })
        self.assertEqual(len(findings), 3)

    def test_private_and_local_addresses_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {"net.md": "bind 127.0.0.1:8080, 10.0.0.5, 192.168.1.2, 172.16.0.9\n"})
        self.assertEqual(findings, [])

    def test_a_short_value_after_key_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(tmp, {"app.conf": "key = dev\nsecret = short\n"})
        self.assertEqual(findings, [])

    def test_the_allowlist_suppresses_a_listed_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = scan(
                tmp,
                {"ai-backend/tests/test_live.py": f"url = '{YOUTUBE}'\n"},
                allowlist_text=f"{re.escape(YOUTUBE)} :: a recorded fixture the test reads, never a live call\n",
            )
        self.assertEqual(findings, [])

    def test_an_allowlist_line_without_a_reason_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "allow.txt")
            path.write_text("youtube\\.com\n")
            with self.assertRaises(SystemExit):
                cns.load_allowlist(path)

    def test_main_exits_non_zero_on_a_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "bad.py", f"token = '{LONG}'\n")
            allowlist = Path(tmp, "allow.txt")
            allowlist.write_text("")
            code = cns.main(["bad.py"], root=tmp, allowlist_path=allowlist)
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()