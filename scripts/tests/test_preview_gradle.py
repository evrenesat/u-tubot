#!/usr/bin/env python3
"""The preview app id of the TV app, read from `smarttubetv/build.gradle` as text (no Android SDK needed).

    python3 -m unittest discover -s scripts/tests -p "test_preview_gradle.py"

A preview build (`-PappIdSuffix=.preview`) has to install beside the owner's release app: its own application id
(`dev.utubot.tv.preview`) and a file name (`u-tubot_<version>_preview_<abi>.apk`) the release scripts refuse, so it can
never be published as a release by mistake. Without the property no build changes.
"""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
GRADLE = ROOT / "smarttubetv" / "build.gradle"
VERSION = "0.3.999-pr1"
ABI = "arm64-v8a"


def gradle_text() -> str:
    return GRADLE.read_text(encoding="utf-8")


def apk_name_formats(text: str) -> list[tuple[str, str]]:
    """(format string, argument names) of every `sprintf` on the `newApkName` line: u-tubot first, Electric Eel second."""
    line = next(line for line in text.splitlines() if "def newApkName" in line)
    return re.findall(r'sprintf\("([^"]+)", \[([^\]]*)\]\)', line)


def render(fmt: str, args: str, values: dict[str, str]) -> str:
    """What the Groovy `sprintf` of the APK name gives for these argument names."""
    for name in [name.strip() for name in args.split(",")]:
        fmt = fmt.replace("%s", values[name], 1)
    return fmt


def flavor_block(text: str, name: str) -> str:
    """The text of one `productFlavors` entry, braces balanced."""
    start = text.index(f"{name} {{")
    depth = 0
    for offset in range(start, len(text)):
        if text[offset] == "{":
            depth += 1
        elif text[offset] == "}":
            depth -= 1
            if depth == 0:
                return text[start : offset + 1]
    raise AssertionError(f"{name} block is not closed")


def suffix_pattern(text: str) -> re.Pattern[str]:
    """The allowed `appIdSuffix` shape, taken from the Gradle file itself."""
    literal = re.search(r"def utubotAppIdSuffixPattern = ('[^']*')", text).group(1)
    return re.compile(ast.literal_eval(literal))


class PreviewAppIdTests(unittest.TestCase):
    def test_the_suffix_property_is_read_once_and_applied_to_stutubot_only(self):
        text = gradle_text()
        self.assertEqual(len(re.findall(r'findProperty\("appIdSuffix"\)', text)), 1)
        self.assertIn('def utubotAppIdSuffix = project.findProperty("appIdSuffix")?.toString()', text)
        block = flavor_block(text, "stutubot")
        self.assertIn("applicationIdSuffix utubotAppIdSuffix", block)
        self.assertIn("applicationId utubotAppId", block)
        self.assertIn('def utubotAppId = "dev.utubot.tv"', text)
        for flavor in ("stbeta", "ststable"):
            self.assertNotIn("applicationIdSuffix", flavor_block(text, flavor))

    def test_the_preview_file_name_has_preview_before_the_abi(self):
        text = gradle_text()
        self.assertIn('def previewTag = utubotAppIdSuffix ? "_preview" : ""', text)
        fmt, args = apk_name_formats(text)[0]
        self.assertEqual(args, "project, version, previewTag, arch")
        self.assertEqual(render(fmt, args, {"project": "u-tubot", "version": VERSION, "previewTag": "_preview", "arch": ABI}), f"u-tubot_{VERSION}_preview_{ABI}.apk")

    def test_a_build_without_the_property_names_the_release_file_as_before(self):
        text = gradle_text()
        fmt, args = apk_name_formats(text)[0]
        self.assertEqual(render(fmt, args, {"project": "u-tubot", "version": VERSION, "previewTag": "", "arch": ABI}), f"u-tubot_{VERSION}_{ABI}.apk")
        other_fmt, other_args = apk_name_formats(text)[1]
        self.assertEqual(other_args, "project, flavor, version, arch")
        self.assertEqual(render(other_fmt, other_args, {"project": "ElectricEel", "flavor": "stable", "version": VERSION, "arch": ABI}), f"ElectricEel_stable_{VERSION}_{ABI}.apk")

    def test_a_suffix_without_a_leading_dot_is_refused_in_the_gradle_file(self):
        text = gradle_text()
        self.assertIn('throw new GradleException("appIdSuffix must look like .preview")', text)
        pattern = suffix_pattern(text)
        self.assertTrue(pattern.fullmatch(".preview"))
        self.assertTrue(pattern.fullmatch(".pr1.debug"))
        for refused in ("preview", "", ".preview.", "..preview", "pre.view", ".preview-x"):
            self.assertIsNone(pattern.fullmatch(refused), refused)

    def test_the_version_code_override_is_not_defined_twice(self):
        text = gradle_text()
        self.assertEqual(len(re.findall(r'"UTUBOT_VERSION_CODE"', text)), 1)
        self.assertEqual(len(re.findall(r"^def utubotVersionCode\b", text, re.M)), 1)
        self.assertIn("versionCode utubotVersionCode", flavor_block(text, "stutubot"))


if __name__ == "__main__":
    unittest.main()
