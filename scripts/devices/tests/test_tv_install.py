"""scripts/devices/tv-install --preview: the pass file must name the tested APK, and the app is never launched on the TV."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

TV_INSTALL = Path(__file__).resolve().parents[1] / "tv-install"
VERSION = "0.3.13-pr641"
PREVIEW_NAME = f"u-tubot_{VERSION}_preview_armeabi-v7a.apk"
ADB_STUB = """#!/usr/bin/env bash
echo "$*" >> "$ADB_LOG"
case "$*" in
  *"shell dumpsys package"*)
    if [ -s "$ADB_HAVE_FILE" ]; then echo "    versionName=$(cat "$ADB_HAVE_FILE")"; else echo "    versionName=$ADB_HAVE"; fi ;;
  *"shell dumpsys activity"*) echo "" ;;
  *"shell dumpsys media_session"*) echo "" ;;
  *"get-state"*) echo device ;;
  *"install -r"*) echo Success; echo "$ADB_NOW" > "$ADB_HAVE_FILE" ;;
esac
"""


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    adb = bin_dir / "adb"
    adb.write_text(ADB_STUB)
    adb.chmod(0o755)
    passes = tmp_path / "passes"
    passes.mkdir()
    log = tmp_path / "adb.log"
    have = tmp_path / "have.txt"
    have.write_text("")
    base = dict(
        os.environ,
        PATH=f"{bin_dir}:{os.environ['PATH']}",
        PASS_DIR=str(passes),
        ADB_LOG=str(log),
        ADB_HAVE="0.3.12",
        ADB_NOW=VERSION,
        ADB_HAVE_FILE=str(have),
        TV="tv.example:5555",
        WAIT_MAX_S="0",
        TV_INSTALL_DIR=str(tmp_path / "log"),
    )
    return {"base": base, "passes": passes, "log": log, "tmp": tmp_path}


def _apk(tmp_path: Path, content: bytes, name: str = PREVIEW_NAME) -> Path:
    apk = tmp_path / name
    apk.write_bytes(content)
    return apk


def _pass(passes: Path, digest: str, result: str = "pass", version: str = VERSION) -> None:
    record = {"result": result, "version": version, "apk_sha256": digest}
    (passes / f"pass-{version}.json").write_text(json.dumps(record))


def _run(env, *args):
    return subprocess.run(
        [str(TV_INSTALL), *args], env=env["base"], capture_output=True, text=True, timeout=60
    )


def test_preview_installs_when_the_pass_names_the_tested_apk(env):
    tested = _apk(env["tmp"], b"x86 build", "u-tubot_0.3.13-pr641_x86.apk")
    preview = _apk(env["tmp"], b"arm preview")
    _pass(env["passes"], hashlib.sha256(b"x86 build").hexdigest())
    done = _run(env, "--preview", str(preview), "--tested-apk", str(tested))
    assert done.returncode == 0, done.stdout + done.stderr
    calls = env["log"].read_text()
    assert "install -r" in calls
    assert "monkey" not in calls and "LEANBACK_LAUNCHER" not in calls


def test_preview_refused_without_a_pass_for_the_tested_apk(env):
    tested = _apk(env["tmp"], b"x86 build", "u-tubot_0.3.13-pr641_x86.apk")
    preview = _apk(env["tmp"], b"arm preview")
    _pass(env["passes"], hashlib.sha256(b"another build").hexdigest())
    done = _run(env, "--preview", str(preview), "--tested-apk", str(tested))
    assert done.returncode == 5
    assert "install -r" not in env["log"].read_text()


def test_preview_refused_when_the_pass_failed(env):
    tested = _apk(env["tmp"], b"x86 build", "u-tubot_0.3.13-pr641_x86.apk")
    preview = _apk(env["tmp"], b"arm preview")
    _pass(env["passes"], hashlib.sha256(b"x86 build").hexdigest(), result="fail")
    assert _run(env, "--preview", str(preview), "--tested-apk", str(tested)).returncode == 5


def test_preview_refused_without_the_tested_apk(env):
    preview = _apk(env["tmp"], b"arm preview")
    assert _run(env, "--preview", str(preview)).returncode == 5


def test_release_install_still_needs_its_pass_file(env):
    done = _run(env, "--require-pass", "0.3.13")
    assert done.returncode == 5


PHONE_INSTALL = Path(__file__).resolve().parents[1] / "phone-install"
PHONE_APK = "utubot-phone-0.3.13_preview_universal.apk"


def _phone_env(tmp_path: Path, have_code: str = "") -> dict:
    bin_dir = tmp_path / "pbin"
    bin_dir.mkdir()
    adb = bin_dir / "adb"
    adb.write_text(
        "#!/usr/bin/env bash\n"
        'echo "$*" >> "$ADB_LOG"\n'
        'case "$*" in\n'
        '  connect*) echo "connected to $2" ;;\n'
        '  *"get-state"*) echo device ;;\n'
        '  *"shell dumpsys package"*) echo "    versionCode=$ADB_HAVE_CODE minSdk=21" ;;\n'
        '  *"install -r"*) echo Success ;;\n'
        "esac\n"
    )
    adb.chmod(0o755)
    aapt2 = bin_dir / "aapt2"
    aapt2.write_text(
        f"#!/usr/bin/env bash\necho \"package: name='x' versionCode='{os.environ.get('NEW_CODE', '3013')}'\"\n"
    )
    aapt2.chmod(0o755)
    mdns = bin_dir / "uvx"
    mdns.write_text(
        '#!/usr/bin/env bash\nif [[ "$*" == *_adb-tls-connect* ]]; then echo "192.0.2.7:5555"; fi\n'
    )
    mdns.chmod(0o755)
    apk_dir = tmp_path / "apks"
    apk_dir.mkdir()
    return {
        "base": dict(
            os.environ,
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            PHONE_SERIAL="phone-serial-test",
            PHONE_APK_DIR=str(apk_dir),
            PHONE_INSTALL_LOG=str(tmp_path / "phone-log.txt"),
            AAPT2=str(aapt2),
            ADB_LOG=str(tmp_path / "padb.log"),
            ADB_HAVE_CODE=have_code,
            NEW_CODE="3013",
        ),
        "log": tmp_path / "padb.log",
        "tmp": tmp_path,
    }


def _phone_run(env, *args):
    return subprocess.run(
        [str(PHONE_INSTALL), *args], env=env["base"], capture_output=True, text=True, timeout=60
    )


def test_phone_preview_refuses_a_non_preview_apk(tmp_path):
    env = _phone_env(tmp_path)
    release = _apk(tmp_path, b"release", "utubot-phone-0.3.13.apk")
    done = _phone_run(env, "--preview", str(release))
    assert done.returncode == 2
    assert not env["log"].exists()


def test_phone_preview_installs_a_higher_version_code(tmp_path):
    env = _phone_env(tmp_path, have_code="3012")
    preview = _apk(tmp_path, b"phone preview", PHONE_APK)
    done = _phone_run(env, "--preview", str(preview))
    assert done.returncode == 0, done.stdout + done.stderr
    calls = env["log"].read_text()
    assert f"install -r {preview}" in calls
    assert "installed preview" in (tmp_path / "phone-log.txt").read_text()


def test_phone_preview_skips_an_equal_or_older_version_code(tmp_path):
    env = _phone_env(tmp_path, have_code="3013")
    preview = _apk(tmp_path, b"phone preview", PHONE_APK)
    done = _phone_run(env, "--preview", str(preview))
    assert done.returncode == 0
    assert "install -r" not in env["log"].read_text()
    assert "nothing to do" in (tmp_path / "phone-log.txt").read_text()


def test_phone_install_needs_the_serial_from_the_environment(tmp_path):
    env = _phone_env(tmp_path)
    del env["base"]["PHONE_SERIAL"]
    done = _phone_run(env, "--preview", str(_apk(tmp_path, b"phone preview", PHONE_APK)))
    assert done.returncode != 0
    assert "PHONE_SERIAL" in done.stderr
    assert not env["log"].exists()


def test_phone_install_survives_a_missing_sdk(tmp_path):
    env = _phone_env(tmp_path, have_code="3012")
    env["base"]["AAPT2"] = ""
    env["base"]["ANDROID_HOME"] = str(tmp_path / "no-sdk")
    done = _phone_run(env, "--preview", str(_apk(tmp_path, b"phone preview", PHONE_APK)))
    assert done.returncode == 0, done.stdout + done.stderr
