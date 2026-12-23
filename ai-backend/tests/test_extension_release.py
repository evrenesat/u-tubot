from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from utubot_ci_changes import classify_files  # noqa: E402
from utubot_extension_release import updates_manifest, version_guard  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
HASH = "a" * 64


def test_updates_json_carries_the_id_version_link_hash_and_both_minimum_versions():
    manifest = updates_manifest(
        "0.1.0",
        "https://raw.githubusercontent.com/evrenesat/u-tubot/extension-updates/u-tubot-0.1.0.xpi",
        HASH,
    )
    assert manifest == {
        "addons": {
            "extension@utubot.dev": {
                "updates": [
                    {
                        "version": "0.1.0",
                        "update_link": "https://raw.githubusercontent.com/evrenesat/u-tubot/extension-updates/u-tubot-0.1.0.xpi",
                        "update_hash": f"sha256:{HASH}",
                        "applications": {
                            "gecko": {"strict_min_version": "140.0"},
                            "gecko_android": {"strict_min_version": "142.0"},
                        },
                    }
                ]
            }
        }
    }


def test_updates_json_rejects_a_bad_version_link_or_hash():
    for version, link, digest in [
        ("0.1", "https://example.com/u.xpi", HASH),
        ("0.1.0", "http://example.com/u.xpi", HASH),
        ("0.1.0", "https://example.com/u.xpi", "short"),
    ]:
        try:
            updates_manifest(version, link, digest)
        except ValueError:
            pass
        else:
            raise AssertionError((version, link, digest))


def test_version_guard_accepts_only_an_untagged_version_higher_than_every_existing_tag():
    assert version_guard("0.1.0", [])[0] is True
    assert version_guard("0.1.0", ["refs/tags/utubot-ext-v0.0.9"])[0] is True
    assert version_guard("0.1.0", ["utubot-ext-v0.1.0"])[0] is False
    assert version_guard("0.1.0", ["utubot-ext-v0.2.0"])[0] is False
    assert version_guard("0.1.0", ["utubot-v0.3.0"])[0] is True


def test_updates_command_writes_the_manifest(tmp_path):
    out = tmp_path / "updates.json"
    result = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts/utubot_extension_release.py"),
            "updates",
            "--version",
            "0.1.0",
            "--link",
            "https://raw.githubusercontent.com/evrenesat/u-tubot/extension-updates/u-tubot-0.1.0.xpi",
            "--hash",
            HASH,
            "--out",
            str(out),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout == ""
    assert json.loads(out.read_text(encoding="utf-8")) == updates_manifest(
        "0.1.0",
        "https://raw.githubusercontent.com/evrenesat/u-tubot/extension-updates/u-tubot-0.1.0.xpi",
        HASH,
    )


def test_version_guard_command_refuses_a_duplicate_or_lower_version(tmp_path):
    tags = tmp_path / "tags.txt"
    tags.write_text("refs/tags/utubot-ext-v0.2.0\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts/utubot_extension_release.py"),
            "version-guard",
            "--version",
            "0.1.0",
            "--tags-file",
            str(tags),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "not higher" in result.stderr


def test_release_workflow_is_dry_run_safe_and_never_creates_a_github_release():
    workflow = (REPO / ".github" / "workflows" / "utubot-extension-release.yml").read_text(
        encoding="utf-8"
    )
    assert "Extension signing secrets are not configured; nothing was released" in workflow
    assert "extension-updates" in workflow
    assert "sha256sum" in workflow
    assert "updates.json" in workflow
    assert "utubot_extension_release.py" in workflow
    assert "gh release create" not in workflow
    assert "AMO_JWT_ISSUER" in workflow and "AMO_JWT_SECRET" in workflow
    assert "inputs.dry_run" in workflow


def test_extension_release_helper_changes_run_the_backend_tests():
    result = classify_files(["scripts/utubot_extension_release.py"])
    assert result.backend is True
    assert result.extension is False


def test_ci_starts_the_extension_release_only_when_the_variable_is_on():
    workflow = (REPO / ".github" / "workflows" / "utubot-ci.yml").read_text(encoding="utf-8")
    assert "extension-release:" in workflow
    assert "vars.UTUBOT_EXTENSION_RELEASES == 'on'" in workflow
    assert (
        "gh workflow run utubot-extension-release.yml --ref main --field sha=$GITHUB_SHA"
        in workflow
    )
    assert "needs.changes.outputs.extension_release == 'true'" in workflow
    assert "needs.extension.result == 'success'" in workflow
