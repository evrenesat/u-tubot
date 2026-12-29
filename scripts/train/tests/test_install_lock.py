import os
import subprocess
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "device-tools"
SCRIPTS = {"tv-install": ("tv-192_168_1_195_5555.lock", {"TV": "192.168.1.195:5555"}), "phone-install": ("phone-R5GL10H7K8N.lock", {"PHONE_SERIAL": "R5GL10H7K8N"})}


class InstallLockTests(unittest.TestCase):
    """The train, the watchdog and a person all start tv-install and phone-install: a second install of one device must not start."""

    def test_a_second_install_of_the_same_device_exits_6_at_once_and_says_why(self):
        for script, (lock, env) in SCRIPTS.items():
            with self.subTest(script), tempfile.TemporaryDirectory() as tmp:
                holder = subprocess.Popen(["flock", "-o", str(Path(tmp) / lock), "sleep", "20"])
                try:
                    for _ in range(100):
                        if (Path(tmp) / lock).exists():
                            break
                        subprocess.run(["sleep", "0.05"])
                    done = subprocess.run([str(BIN / script), "--require-pass", "0.0.1"], env={**os.environ, **env, "INSTALL_LOCK_DIR": tmp}, capture_output=True, text=True, timeout=30)
                finally:
                    holder.kill()
                    holder.wait()
                self.assertEqual(done.returncode, 6, done.stdout + done.stderr)
                self.assertIn("another install", done.stdout)

    def test_another_device_is_not_blocked_by_the_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            holder = subprocess.Popen(["flock", "-o", str(Path(tmp) / "tv-192_168_1_195_5555.lock"), "sleep", "20"])
            try:
                for _ in range(100):
                    if (Path(tmp) / "tv-192_168_1_195_5555.lock").exists():
                        break
                    subprocess.run(["sleep", "0.05"])
                env = {**os.environ, "TV": "192.168.1.182:5555", "INSTALL_LOCK_DIR": tmp, "TV_INSTALL_DIR": tmp, "PATH": f"{tmp}:{os.environ['PATH']}"}
                (Path(tmp) / "adb").write_text("#!/bin/sh\nexit 1\n")
                (Path(tmp) / "adb").chmod(0o755)
                done = subprocess.run([str(BIN / "tv-install"), "--require-pass", "0.0.1"], env=env, capture_output=True, text=True, timeout=30)
            finally:
                holder.kill()
                holder.wait()
            self.assertEqual(done.returncode, 3, done.stdout + done.stderr)  # got past the lock: the TV is not reachable (stub adb)


if __name__ == "__main__":
    unittest.main()
