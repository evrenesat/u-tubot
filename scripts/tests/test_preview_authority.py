#!/usr/bin/env python3
"""The search provider authority of the TV app follows the application id of the variant (no Android SDK needed).

    python3 -m unittest discover -s scripts/tests -p "test_preview_authority.py"

A preview build (`-PappIdSuffix=.preview`) has to install beside the owner's release app: its provider authority is
`dev.utubot.tv.preview`, not the main manifest's `org.smarttube` literal the release app keeps, because provider
authorities are unique per device and a second app declaring one makes the install fail
(`INSTALL_FAILED_CONFLICTING_PROVIDER`). The `stutubot` flavor manifest therefore replaces the provider with
`${applicationId}` like the stbeta/ststable ones, and the search resources name the same authority: the flavor's
strings carry the release value, the app flavor's resValue carries the suffixed one for a preview build, and the
flavor's searchable.xml references the strings so no literal points at another app's authority.
"""
from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ANDROID = "http://schemas.android.com/apk/res/android"
TOOLS = "http://schemas.android.com/tools"
FLAVOR = ROOT / "leanbackassistant" / "src" / "stutubot"


def xml(path: Path) -> ET.Element:
    return ET.parse(path).getroot()


def provider(root: ET.Element) -> ET.Element:
    found = [
        node
        for node in root.iter("provider")
        if node.get(f"{{{ANDROID}}}name", "").endswith(".search.VideoContentProvider")
    ]
    assert len(found) == 1, f"expected one VideoContentProvider, found {len(found)}"
    return found[0]


def flavor_manifests() -> dict[str, ET.Element]:
    """The flavor manifest of every leanbackassistant flavor that has one."""
    src = ROOT / "leanbackassistant" / "src"
    return {
        flavor.name: xml(manifest)
        for flavor in sorted(src.iterdir())
        if (manifest := flavor / "AndroidManifest.xml").exists() and flavor.name != "main"
    }


def string(resources: ET.Element, name: str) -> str:
    found = [node.text for node in resources.iter("string") if node.get("name") == name]
    assert len(found) == 1, f"expected one string {name}, found {len(found)}"
    return found[0]


class PreviewAuthorityTests(unittest.TestCase):
    def test_the_stutubot_flavor_manifest_replaces_the_provider_authority_with_the_application_id(self):
        node = provider(xml(FLAVOR / "AndroidManifest.xml"))
        self.assertEqual(node.get(f"{{{ANDROID}}}authorities"), "${applicationId}")
        self.assertEqual(node.get(f"{{{TOOLS}}}node"), "replace")

    def test_the_search_resources_reference_the_strings_that_carry_the_authority(self):
        searchable = xml(FLAVOR / "res" / "xml" / "searchable.xml")
        self.assertEqual(searchable.get(f"{{{ANDROID}}}searchSuggestAuthority"), "@string/search_authority")
        self.assertEqual(searchable.get(f"{{{ANDROID}}}searchSuggestIntentData"), "@string/search_suggest_intent_data")
        resources = xml(FLAVOR / "res" / "values" / "strings.xml")
        self.assertEqual(string(resources, "search_authority"), "dev.utubot.tv")
        self.assertEqual(string(resources, "search_suggest_intent_data"), "content://dev.utubot.tv/video")

    def test_a_preview_build_overrides_both_strings_with_the_suffixed_authority(self):
        text = (ROOT / "smarttubetv" / "build.gradle").read_text(encoding="utf-8")
        self.assertIn('def utubotAppId = "dev.utubot.tv"', text)
        self.assertIn('applicationId utubotAppId', text)
        self.assertIn('resValue "string", "search_authority", utubotAppId + utubotAppIdSuffix', text)
        self.assertIn('resValue "string", "search_suggest_intent_data", "content://" + utubotAppId + utubotAppIdSuffix + "/video"', text)

    def test_no_stutubot_source_keeps_a_literal_authority(self):
        for path in sorted(FLAVOR.rglob("*")):
            if path.is_file():
                self.assertNotIn("org.smarttube", path.read_text(encoding="utf-8"), str(path))

    def test_no_flavor_declares_the_shared_literal_authority(self):
        for flavor, root in flavor_manifests().items():
            authorities = provider(root).get(f"{{{ANDROID}}}authorities")
            self.assertIn("${", authorities, f"{flavor} declares a literal authority")
        self.assertIn("stutubot", flavor_manifests())


if __name__ == "__main__":
    unittest.main()