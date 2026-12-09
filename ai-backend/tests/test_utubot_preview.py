"""scripts/utubot-preview: which Android tests a diff runs, slow tests, duplicate names, version and pass-file rules."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "utubot-preview"
loader = importlib.machinery.SourceFileLoader("utubot_preview", str(SCRIPT))
spec = importlib.util.spec_from_loader("utubot_preview", loader)
preview = importlib.util.module_from_spec(spec)
sys.modules["utubot_preview"] = preview
loader.exec_module(preview)

COMMON_TEST = "common/src/test/java/com/x/FooTest.java"
APP_TEST = "smarttubetv/src/test/java/com/x/BarTest.java"
TESTS = {"common": {"FooTest", "Shared"}, "smarttubetv": {"BarTest"}}


def no_references(name: str) -> dict[str, set[str]]:
    return {m: set() for m in preview.MODULES}


def test_changed_test_class_runs_itself():
    plan = preview.impact([COMMON_TEST], TESTS, no_references)
    assert plan.modules == {"common": {"FooTest"}}


def test_main_source_runs_the_tests_that_name_it():
    def referencing(name):
        assert name == "Widget"
        return {"common": {"WidgetParserTest"}, "smarttubetv": {"WidgetViewTest"}}

    plan = preview.impact(["smarttubetv/src/main/java/com/x/Widget.java"], TESTS, referencing)
    assert plan.modules == {"common": {"WidgetParserTest"}, "smarttubetv": {"WidgetViewTest"}}


def test_main_source_falls_back_to_its_own_test_class():
    plan = preview.impact(["smarttubetv/src/main/java/com/x/Bar.java"], TESTS, no_references)
    assert plan.modules == {"smarttubetv": {"BarTest"}}


def test_main_source_without_any_test_runs_the_whole_module():
    plan = preview.impact(["smarttubetv/src/main/java/com/x/Lonely.java"], TESTS, no_references)
    assert plan.modules == {"smarttubetv": preview.Impact.ALL}
    assert "no test names Lonely" in plan.reasons[0]


def test_common_source_selects_the_whole_smarttubetv_suite():
    plan = preview.impact(
        ["common/src/main/java/com/x/Foo.java"],
        {"common": {"FooTest"}, "smarttubetv": set()},
        no_references,
    )
    assert plan.modules["common"] == {"FooTest"}
    assert plan.modules["smarttubetv"] == preview.Impact.ALL


def test_build_input_selects_every_module():
    plan = preview.impact(["gradle.properties"], TESTS, no_references)
    assert plan.modules == {m: preview.Impact.ALL for m in preview.MODULES}


def test_resource_change_selects_the_module_in_full():
    plan = preview.impact(["smarttubetv/src/main/res/layout/x.xml"], TESTS, no_references)
    assert plan.modules == {"smarttubetv": preview.Impact.ALL}


def test_changed_test_helper_selects_its_module_in_full():
    plan = preview.impact(["common/src/test/java/com/x/Helpers.java"], TESTS, no_references)
    assert plan.modules == {"common": preview.Impact.ALL}


def test_docs_only_change_runs_nothing():
    plan = preview.impact(["docs/development.md", "ai/CONTRACT.md"], TESTS, no_references)
    assert plan.empty()


def test_gradle_args_filter_classes_and_keep_full_modules_unfiltered():
    classes = preview.impact([COMMON_TEST], TESTS, no_references).gradle_args()
    assert classes == [":common:testStutubotDebugUnitTest", "--tests", "*.FooTest"]
    full = preview.impact(["gradle.properties"], TESTS, no_references).gradle_args()
    assert full == [":common:testStutubotDebugUnitTest", ":smarttubetv:testStutubotDebugUnitTest"]


def test_duplicate_test_names_across_modules():
    tests = {"common": {"FooTest", "SameTest"}, "smarttubetv": {"BarTest", "SameTest"}}
    assert preview.duplicate_test_names(tests) == ["SameTest"]


def test_duplicate_test_names_empty_when_unique():
    assert preview.duplicate_test_names({"common": {"A"}, "smarttubetv": {"B"}}) == []


def _junit(path: Path, cases: list[tuple[str, str, str]]) -> None:
    body = "".join(f'<testcase classname="{c}" name="{n}" time="{t}"/>' for c, n, t in cases)
    path.write_text(f'<?xml version="1.0"?><testsuite name="s">{body}</testsuite>')


def test_slowest_tests_orders_across_directories_and_caps_the_list(tmp_path):
    first = tmp_path / "common"
    second = tmp_path / "smarttubetv"
    first.mkdir()
    second.mkdir()
    _junit(first / "TEST-a.xml", [("p.A", "slow", "3.5"), ("p.A", "fast", "0.01")])
    _junit(second / "TEST-b.xml", [("p.B", "slowest", "9.0"), ("p.B", "mid", "1.25")])
    ranked = preview.slowest_tests([first, second])
    assert ranked[0] == (9.0, "p.B.slowest")
    assert [name for _, name in ranked] == ["p.B.slowest", "p.A.slow", "p.B.mid", "p.A.fast"]
    assert preview.slowest_tests([first, second], top=2) == ranked[:2]


def test_slowest_tests_skips_broken_xml_and_missing_dirs(tmp_path):
    good = tmp_path / "good"
    good.mkdir()
    _junit(good / "TEST-ok.xml", [("p.C", "one", "2.0")])
    (good / "TEST-bad.xml").write_text("<testsuite><testcase")
    assert preview.slowest_tests([good, tmp_path / "absent"]) == [(2.0, "p.C.one")]


def test_release_patch_takes_the_highest_patch_in_the_series(monkeypatch):
    tags = "utubot-v0.3.4\nutubot-v0.3.12\nutubot-v0.3.9\nutubot-v0.30.1\nutubot-v0.3.12-rc1\nutubot-v0.4.2"
    monkeypatch.setattr(preview, "git", lambda *args, **kwargs: tags)
    assert preview.release_patch("0.3") == 12


def test_release_patch_is_zero_without_tags(monkeypatch):
    monkeypatch.setattr(preview, "git", lambda *args, **kwargs: "")
    assert preview.release_patch("0.3") == 0


def test_preview_version_is_above_release_and_installed_patch():
    assert preview.preview_version("0.3", 12, "pr641") == "0.3.13-pr641"


def test_preview_version_starts_at_patch_one_without_release_or_install():
    assert preview.preview_version("0.3", 0, "sha1234abcd") == "0.3.1-sha1234abcd"


def test_slug_keeps_branches_that_sanitise_alike_apart():
    assert preview.slug("feat/a-b") != preview.slug("feat-a/b")
    assert preview.slug("feat/a-b").startswith("feat-a-b-")
    assert preview.slug("feat/x") == preview.slug("feat/x")


def test_happy_path_pass_needs_this_exact_apk(tmp_path):
    digest = hashlib.sha256(b"apk bytes").hexdigest()
    record = {"result": "pass", "version": "0.3.13-pr641", "apk_sha256": digest}
    (tmp_path / "pass-0.3.13-pr641.json").write_text(json.dumps(record))
    assert preview.happy_path_pass(tmp_path, "0.3.13-pr641", digest)
    assert not preview.happy_path_pass(
        tmp_path, "0.3.13-pr641", hashlib.sha256(b"other").hexdigest()
    )
    assert not preview.happy_path_pass(tmp_path, "0.3.14-pr641", digest)


def test_happy_path_pass_refuses_a_failed_or_missing_record(tmp_path):
    digest = "abc"
    (tmp_path / "pass-0.3.13-pr641.json").write_text(
        json.dumps({"result": "fail", "version": "0.3.13-pr641", "apk_sha256": digest})
    )
    assert not preview.happy_path_pass(tmp_path, "0.3.13-pr641", digest)
    assert not preview.happy_path_pass(tmp_path, "0.3.99-pr1", digest)


def test_version_code_is_explicit_and_above_release_and_installed():
    assert preview.preview_version_code("0.3", 12) == 3013
    assert preview.preview_version_code("1.2", 0) == 1002001


BUILD_GRADLE = Path(__file__).resolve().parents[2] / "smarttubetv" / "build.gradle"


def _gradle_version_regex() -> re.Pattern:
    source = BUILD_GRADLE.read_text()
    literal = re.search(r"name =~ /(\^[^/]+)/", source)
    assert literal, "utubotVersionCodeOf must match the name with a regex literal"
    return re.compile(literal.group(1))


def test_pr_suffix_version_keeps_the_name_parseable_for_build_gradle():
    name = preview.preview_version("0.3", 12, "pr641")
    assert name == "0.3.13-pr641"
    groups = _gradle_version_regex().match(name).groups()
    assert groups == ("0", "3", "13")
    assert int(groups[0]) * 1000000 + int(groups[1]) * 1000 + int(groups[2]) == 3013


def test_preview_apk_name_is_separate_from_the_release_name():
    release, preview_name = preview.apk_names("0.3.13-pr641", "arm64-v8a")
    assert release == "u-tubot_0.3.13-pr641_arm64-v8a.apk"
    assert preview_name == "u-tubot_0.3.13-pr641_preview_arm64-v8a.apk"


def test_preview_apk_name_is_the_one_build_gradle_writes():
    source = BUILD_GRADLE.read_text()
    assert 'previewTag = utubotAppIdSuffix ? "_preview" : ""' in source
    fmt = re.search(r'sprintf\("([^"]+\.apk)", \[project, version, previewTag, arch\]\)', source)
    assert fmt, "the utubot APK name must be built from project, version, previewTag and arch"
    built = fmt.group(1) % ("u-tubot", "0.3.13-pr641", preview.PREVIEW_TAG, "armeabi-v7a")
    assert built == preview.apk_names("0.3.13-pr641", "armeabi-v7a")[1]
    assert preview.PREVIEW_TAG == "_preview"


def test_global_inputs_come_from_the_config_file(tmp_path):
    config = tmp_path / "inputs.txt"
    config.write_text("# comment\n\nbuild\\.gradle$\nnewmodule/\n")
    pattern = preview.global_inputs(config)
    assert pattern.match("newmodule/x.java")
    assert pattern.match("build.gradle")
    assert not pattern.match("docs/build.gradle.txt.md")
    assert not pattern.match("# comment")


def test_global_inputs_file_lists_the_build_inputs():
    assert preview.GLOBAL_INPUTS.match("gradle/libs.versions.toml")
    assert preview.GLOBAL_INPUTS.match("chatkit/src/main/java/A.java")
    assert not preview.GLOBAL_INPUTS.match("ai-backend/app.py")


def test_pull_request_number_is_none_when_gh_is_absent(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("gh")

    monkeypatch.setattr(preview.subprocess, "run", missing)
    assert preview.pull_request_number("feat/x") is None


def test_installed_patch_continues_past_a_timed_out_package(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv[-1])
        if argv[-1] == preview.APP_ID:
            raise subprocess.TimeoutExpired(argv, 30)

        class Out:
            stdout = "    versionName=0.3.7\n"

        return Out()

    monkeypatch.setattr(preview.subprocess, "run", fake_run)
    assert preview.installed_patch("0.3", "adb", ["dev1:5555"]) == 7
    assert preview.PREVIEW_APP_ID in calls


def test_preview_installs_go_through_tv_install_with_the_tested_apk(tmp_path, monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs.get("env", {})))
        return 0

    monkeypatch.setattr(preview, "run", fake_run)
    preview_apk = tmp_path / "u-tubot_0.3.13-pr641_preview_armeabi-v7a.apk"
    tested = tmp_path / "u-tubot_0.3.13-pr641_x86.apk"
    results = tmp_path / "results"
    assert preview._install_preview("tv.example:5555", preview_apk, tested, results)
    argv, env = calls[0]
    assert argv == [
        "tv-install",
        "--preview",
        str(preview_apk),
        "--tested-apk",
        str(tested),
    ]
    assert env["TV"] == "tv.example:5555"
    assert env["PASS_DIR"] == str(results)
