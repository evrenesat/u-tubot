"""The device installers (scripts/devices): a preview reaches a TV only when the happy-path pass names the tested APK.

Both scripts run for real against a fake adb, gh, aapt2 and uvx on PATH, so no test here touches a device, a network or GitHub.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

DEVICES = Path(__file__).resolve().parent.parent / "devices"
TV_INSTALL = DEVICES / "tv-install"
PHONE_INSTALL = DEVICES / "phone-install"
INSTALL_SH = DEVICES / "install.sh"

VERSION = "0.3.13-pr641"
OLD_VERSION = "0.3.12"
RELEASE_VERSION = "0.3.13"
PREVIEW_NAME = f"u-tubot_{VERSION}_preview_armeabi-v7a.apk"
TESTED_NAME = f"u-tubot_{RELEASE_VERSION}_x86.apk"
PHONE_APK = "utubot-phone-0.3.13.apk"
DEFAULT_SERIAL = "R5GL10H7K8N"
TCL = "192.168.1.195:5555"
FRONT_ON_APP = "    mResumedActivity: ActivityRecord{u0 dev.utubot.tv/dev.stutubot.tv.ui.MainActivity t42}"

ADB_STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$ADB_LOG"
case "$*" in
  *"dumpsys package dev.utubot.tv.preview"*) echo "    versionName=$(cat "$ADB_PREVIEW_FILE" 2>/dev/null)" ;;
  *"dumpsys package"*) echo "    versionName=$(cat "$ADB_RELEASE_FILE" 2>/dev/null)" ;;
  *"dumpsys activity"*) echo "$ADB_FRONT" ;;
  *"dumpsys media_session"*) echo "$ADB_SESSION" ;;
  *"get-state"*) echo device ;;
  *"install -r"*) echo Success; echo "$ADB_NOW" > "$ADB_INSTALL_TARGET" ;;
esac
"""

GH_STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
case "$1" in
  api) printf 'utubot-v%s\nutubot-v%s\n' "$GH_NEWEST" "$GH_NEWEST" ;;
  release)
    dir=""; apk=""
    while [ $# -gt 0 ]; do
      case "$1" in
        -D) dir=$2; shift 2 ;;
        -p) [ "$2" = SHA256SUMS ] || apk=$2; shift 2 ;;
        *) shift ;;
      esac
    done
    echo "fake apk" > "$dir/$apk"
    (cd "$dir" && sha256sum "$apk" > SHA256SUMS)
    ;;
esac
"""

PHONE_ADB_STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$ADB_LOG"
case "$*" in
  connect*) echo "connected to $2" ;;
  *"get-state"*) echo device ;;
  *"dumpsys package"*) echo "    versionCode=$ADB_HAVE_CODE minSdk=21" ;;
  *"install -r"*) echo Success ;;
esac
"""

AAPT2_STUB = r"""#!/usr/bin/env bash
echo "package: name='dev.utubot.phone' versionCode='$NEW_CODE' versionName='0.3.13'"
"""

UVX_STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$UVX_LOG"
case "$*" in
  *_adb-tls-connect*) echo "192.0.2.7:5555" ;;
esac
"""


class ScriptTests(unittest.TestCase):
    """A temporary home for one run: the stubs on PATH, the logs they write and the pass files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.passes = self.tmp / "passes"
        self.passes.mkdir()
        self.dir = self.tmp / "tv-install"
        self.adb_log = self.tmp / "adb.log"
        self.gh_log = self.tmp / "gh.log"
        self.release_file = self.tmp / "release-version.txt"
        self.release_file.write_text(OLD_VERSION)
        self.preview_file = self.tmp / "preview-version.txt"
        self.preview_file.write_text("")
        self.front = ""

    def stub(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)
        return path

    def apk(self, name, content=b"build"):
        path = self.tmp / name
        path.write_bytes(content)
        return path

    def write_pass(self, digest, result="pass", version=VERSION):
        (self.passes / f"pass-{version}.json").write_text(
            json.dumps({"result": result, "version": version, "apk_sha256": digest})
        )

    def run_script(self, script, args, **extra):
        return subprocess.run(
            [str(script), *args], env=self.env(**extra), capture_output=True, text=True, timeout=120
        )

    def env(self, **extra):
        raise NotImplementedError


class TvInstallTests(ScriptTests):
    def setUp(self):
        super().setUp()
        self.stub("adb", ADB_STUB)
        self.stub("gh", GH_STUB)
        self.install_target = self.preview_file
        self.now = VERSION
        self.tv = "tv.example:5555"

    def env(self, **extra):
        base = dict(
            os.environ,
            PATH=f"{self.bin}:{os.environ['PATH']}",
            INSTALL_LOCK_DIR=str(self.tmp / "lock"),
            PASS_DIR=str(self.passes),
            TV_INSTALL_DIR=str(self.dir),
            ADB_LOG=str(self.adb_log),
            GH_LOG=str(self.gh_log),
            ADB_RELEASE_FILE=str(self.release_file),
            ADB_PREVIEW_FILE=str(self.preview_file),
            ADB_INSTALL_TARGET=str(self.install_target),
            ADB_NOW=self.now,
            ADB_FRONT=self.front,
            ADB_SESSION="",
            GH_NEWEST=RELEASE_VERSION,
            TV=self.tv,
            WAIT_MAX_S="0",
        )
        base.pop("PHONE_SERIAL", None)
        base.update({key: str(value) for key, value in extra.items()})
        return base

    def log_text(self):
        return self.adb_log.read_text() if self.adb_log.exists() else ""

    def preview(self):
        return self.apk(PREVIEW_NAME, b"arm preview")

    def x86_apk(self):
        return self.apk(TESTED_NAME, b"x86 build")

    def test_preview_installs_when_the_pass_names_the_tested_apk(self):
        tested = self.x86_apk()
        self.write_pass(hashlib.sha256(b"x86 build").hexdigest())
        done = self.run_script(TV_INSTALL, ["--preview", str(self.preview()), "--tested-apk", str(tested)])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"install -r {self.tmp / PREVIEW_NAME}", self.log_text())
        self.assertNotIn("monkey", self.log_text())
        self.assertNotIn("LEANBACK_LAUNCHER", self.log_text())
        self.assertIn("not launched", done.stdout)

    def test_preview_is_refused_without_a_pass_for_the_tested_apk(self):
        tested = self.x86_apk()
        self.write_pass(hashlib.sha256(b"another build").hexdigest())
        done = self.run_script(TV_INSTALL, ["--preview", str(self.preview()), "--tested-apk", str(tested)])
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertNotIn("install -r", self.log_text())
        self.assertIn("REFUSED", (self.dir / "log.txt").read_text())

    def test_preview_is_refused_when_the_pass_failed(self):
        tested = self.x86_apk()
        self.write_pass(hashlib.sha256(b"x86 build").hexdigest(), result="fail")
        done = self.run_script(TV_INSTALL, ["--preview", str(self.preview()), "--tested-apk", str(tested)])
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertNotIn("install -r", self.log_text())

    def test_preview_is_refused_without_the_tested_apk_argument(self):
        done = self.run_script(TV_INSTALL, ["--preview", str(self.preview())])
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertNotIn("install -r", self.log_text())

    def test_preview_refuses_a_missing_or_misnamed_apk_with_exit_2(self):
        missing = self.run_script(TV_INSTALL, ["--preview", str(self.tmp / "no-such.apk")])
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)
        release_named = self.run_script(
            TV_INSTALL, ["--preview", str(self.apk(f"u-tubot_{RELEASE_VERSION}_armeabi-v7a.apk"))]
        )
        self.assertEqual(release_named.returncode, 2, release_named.stdout + release_named.stderr)
        self.assertNotIn("install -r", self.log_text())

    def test_preview_success_reads_the_preview_package_version(self):
        # the release app stays at the old version: a script that reads dev.utubot.tv instead of the preview one fails here
        tested = self.x86_apk()
        self.write_pass(hashlib.sha256(b"x86 build").hexdigest())
        done = self.run_script(TV_INSTALL, ["--preview", str(self.preview()), "--tested-apk", str(tested)])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("dumpsys package dev.utubot.tv.preview", self.log_text())
        self.assertEqual(self.release_file.read_text().strip(), OLD_VERSION)
        self.assertEqual(self.preview_file.read_text().strip(), VERSION)

    def test_preview_fails_when_the_preview_package_shows_another_version(self):
        self.preview_file.write_text(OLD_VERSION)
        self.now = "0.3.13-pr999"
        tested = self.x86_apk()
        self.write_pass(hashlib.sha256(b"x86 build").hexdigest())
        done = self.run_script(TV_INSTALL, ["--preview", str(self.preview()), "--tested-apk", str(tested)])
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(f"tv-install: TV {OLD_VERSION} -> {self.now}", done.stdout)

    def test_a_release_install_still_needs_its_pass_file(self):
        self.install_target = self.release_file
        self.now = RELEASE_VERSION
        refused = self.run_script(TV_INSTALL, ["--require-pass", RELEASE_VERSION])
        self.assertEqual(refused.returncode, 5, refused.stdout + refused.stderr)
        self.assertNotIn("install -r", self.log_text())
        self.write_pass("any", version=RELEASE_VERSION)
        done = self.run_script(TV_INSTALL, ["--require-pass", RELEASE_VERSION])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"u-tubot_{RELEASE_VERSION}_armeabi-v7a.apk", self.log_text())

    def test_the_tcl_tv_is_never_launched(self):
        self.tv = TCL
        self.front = FRONT_ON_APP
        self.install_target = self.release_file
        self.now = RELEASE_VERSION
        done = self.run_script(TV_INSTALL, [RELEASE_VERSION])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"not launching the app on {TCL} (owner rule)", done.stdout)
        self.assertNotIn("monkey", self.log_text())
        # the same run on another TV does launch it, so the rule above is what kept it back
        self.adb_log.write_text("")
        self.release_file.write_text(OLD_VERSION)
        self.tv = "192.0.2.10:5555"
        other = self.run_script(TV_INSTALL, [RELEASE_VERSION])
        self.assertEqual(other.returncode, 0, other.stdout + other.stderr)
        self.assertIn("monkey -p dev.utubot.tv", self.log_text())


class PhoneInstallTests(ScriptTests):
    def setUp(self):
        super().setUp()
        self.stub("adb", PHONE_ADB_STUB)
        self.aapt2 = self.stub("aapt2", AAPT2_STUB)
        self.stub("uvx", UVX_STUB)
        self.uvx_log = self.tmp / "uvx.log"
        self.phone_log = self.tmp / "phone-log.txt"
        self.apk_dir = self.tmp / "apks"
        self.apk_dir.mkdir()
        self.have_code = "3012"
        self.new_code = "3013"

    def env(self, **extra):
        base = dict(
            os.environ,
            PATH=f"{self.bin}:{os.environ['PATH']}",
            INSTALL_LOCK_DIR=str(self.tmp / "lock"),
            PHONE_APK_DIR=str(self.apk_dir),
            PHONE_INSTALL_LOG=str(self.phone_log),
            AAPT2=str(self.aapt2),
            ADB_LOG=str(self.adb_log),
            UVX_LOG=str(self.uvx_log),
            ADB_HAVE_CODE=self.have_code,
            NEW_CODE=self.new_code,
        )
        base.pop("PHONE_SERIAL", None)
        base.update({key: str(value) for key, value in extra.items()})
        return base

    def test_phone_install_keeps_the_default_serial_and_takes_a_serial_from_the_environment(self):
        apk = self.apk(PHONE_APK)
        done = self.run_script(PHONE_INSTALL, [str(apk)])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(DEFAULT_SERIAL, self.uvx_log.read_text())
        self.uvx_log.write_text("")
        done = self.run_script(PHONE_INSTALL, [str(apk)], PHONE_SERIAL="phone-serial-test")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        text = self.uvx_log.read_text()
        self.assertIn("phone-serial-test", text)
        self.assertNotIn(DEFAULT_SERIAL, text)

    def test_phone_install_skips_an_equal_or_older_version_code(self):
        apk = self.apk(PHONE_APK)
        for have, new in (("3013", "3013"), ("3014", "3013")):
            with self.subTest(have_code=have, new_code=new):
                self.adb_log.write_text("")
                self.phone_log.write_text("")
                done = self.run_script(PHONE_INSTALL, [str(apk)], ADB_HAVE_CODE=have, NEW_CODE=new)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertNotIn("install -r", self.adb_log.read_text())
                self.assertIn("nothing to do", self.phone_log.read_text())

    def test_phone_install_survives_a_missing_sdk(self):
        apk = self.apk(PHONE_APK)
        done = self.run_script(PHONE_INSTALL, [str(apk)], AAPT2=str(self.tmp / "no-sdk" / "aapt2"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"install -r {apk}", self.adb_log.read_text())


class InstallShTests(ScriptTests):
    def test_install_sh_copies_both_and_checks_syntax(self):
        dest = self.tmp / "dest"
        done = subprocess.run(
            [str(INSTALL_SH)], env=dict(os.environ, DEST=str(dest)), capture_output=True, text=True, timeout=60
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for name in ("tv-install", "phone-install"):
            installed = dest / name
            self.assertTrue(installed.is_file(), name)
            self.assertEqual(installed.stat().st_mode & 0o777, 0o755, name)
            self.assertEqual(installed.read_bytes(), (DEVICES / name).read_bytes(), name)
        src = self.tmp / "src"
        src.mkdir()
        for name in ("install.sh", "phone-install"):
            shutil.copy(DEVICES / name, src / name)
        (src / "tv-install").write_text("#!/usr/bin/env bash\nif [ 1 ]; then\n")
        broken = subprocess.run(
            [str(src / "install.sh")], env=dict(os.environ, DEST=str(dest)), capture_output=True, text=True, timeout=60
        )
        self.assertNotEqual(broken.returncode, 0, broken.stdout + broken.stderr)


if __name__ == "__main__":
    unittest.main()