#!/usr/bin/env python3
"""Which check steps a set of changed files needs. Standard library only.

The rules for which folder needs which tests are the ones in utubot_ci_changes.py (the GitHub workflow uses them
too); this module adds what each area runs. `steps_for(root, files)` gives the steps in a fixed order; steps of
one group run one after the other, groups run side by side (see check.py).
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_select import select_backend_tests  # noqa: E402
from utubot_ci_changes import classify_or_everything  # noqa: E402

PYTEST_JOBS_ENV = "CHECK_PYTEST_JOBS"
DEFAULT_PYTEST_JOBS = 4
PROCESS_BUDGET_ENV = "CHECK_PROCESS_BUDGET"
DEFAULT_PROCESS_BUDGET = 4
LIST_ARGV_LIMIT = 12


@dataclass(frozen=True)
class Step:
    name: str
    group: str
    cwd: str
    argv: tuple[str, ...]
    heavy: bool = False
    gate: bool = False
    why_not_run: str = ""
    note: str = ""


def pytest_jobs() -> int:
    raw = os.environ.get(PYTEST_JOBS_ENV, "")
    return int(raw) if raw.isdigit() and int(raw) > 0 else DEFAULT_PYTEST_JOBS


def process_budget() -> int:
    """Test processes one gate run may use at once (`CHECK_PROCESS_BUDGET`, default 4): p100 is shared."""
    raw = os.environ.get(PROCESS_BUDGET_ENV, "")
    return int(raw) if raw.isdigit() and int(raw) > 0 else DEFAULT_PROCESS_BUDGET


def split_budget(budget: int, has_heavy: bool) -> tuple[int, int]:
    """(light, heavy) processes: the Gradle steps run beside the light ones, so they share the budget."""
    if not has_heavy:
        return budget, 0
    light = max(1, budget // 2)
    return light, max(1, budget - light)


SCRIPT_STEPS = (
    Step("scripts", "scripts", ".", ("python3", "-m", "unittest", "discover", "-s", "scripts/tests", "-p", "test_*.py")),
)
HAPPY_PATH_STEPS = (
    Step("happy-path-emulator", "scripts", ".", ("bash", "scripts/happy_path/test_emulator_up.sh")),
    Step("happy-path-backend", "scripts", ".", ("bash", "scripts/happy_path/test_backend_up.sh")),
    Step("happy-path-gate", "scripts", ".", ("bash", "scripts/happy_path/test_release_gate.sh")),
)
WATCHDOG_STEP = Step(
    "watchdog", "backend", ".", ("uv", "run", "--project", "ai-backend", "pytest", "-q", "scripts/watchdog/tests")
)
TRAIN_STEP = Step("train", "scripts", ".", ("python3", "-m", "unittest", "discover", "-s", "scripts/train/tests", "-p", "test_*.py"))
EXT_RELEASE_STEP = Step(
    "ext-release", "scripts", ".", ("python3", "-m", "unittest", "discover", "-s", "scripts/ext-release/tests", "-p", "test_*.py")
)
EXTENSION_STEPS = (
    Step("extension-install", "extension", "extension", ("npm", "ci"), gate=True),
    Step("extension-lint", "extension", "extension", ("npm", "run", "lint")),
    Step("extension-tests", "extension", "extension", ("npm", "test")),
    Step(
        "extension-build",
        "extension",
        "extension",
        (
            "sh",
            "-c",
            "npm run build:firefox-unlisted && npm run build:firefox-listed && npm run build:firefox-test"
            " && npm run build:chromium && npm run build:chromium-test"
            " && npx web-ext lint --source-dir dist/firefox-unlisted --self-hosted"
            " && npx web-ext lint --source-dir dist/firefox-listed"
            " && npx web-ext lint --source-dir dist/firefox-test --self-hosted",
        ),
    ),
)
def realtime_steps(jobs: int | None) -> tuple[Step, ...]:
    packages = ("-p", str(jobs)) if jobs else ()
    return (Step("realtime-tests", "realtime", "realtime", ("go", "test", "-race", "-count=1", *packages, "./...")),)


def gradle_workers(workers: int | None) -> tuple[str, ...]:
    return (f"--max-workers={workers}",) if workers else ()


def app_steps(workers: int | None) -> tuple[Step, ...]:
    return (
        Step(
            "app-unit-tests",
            "app",
            ".",
            (
                "./gradlew", "--no-daemon", "--console=plain", *gradle_workers(workers),
                ":common:testStutubotDebugUnitTest", ":smarttubetv:compileStutubotDebugJavaWithJavac",
            ),
            heavy=True,
            why_not_run="needs the Android SDK and Gradle",
        ),
        Step(
            "app-preview-manifest",
            "app",
            ".",
            ("python3", "scripts/check_preview_manifest.py"),
            heavy=True,
            why_not_run="needs the Android SDK and Gradle",
        ),
    )


def phone_steps(workers: int | None) -> tuple[Step, ...]:
    return (
        Step(
            "phone-unit-tests",
            "phone",
            "phone",
            ("./gradlew", "--no-daemon", *gradle_workers(workers), "testDebugUnitTest", "validateDebugScreenshotTest"),
            heavy=True,
            why_not_run="needs the Android SDK and Gradle",
        ),
    )


REALTIME_STEPS = realtime_steps(None)
APP_STEPS = app_steps(None)
PHONE_STEPS = phone_steps(None)


def backend_steps(root: Path, files: list[str] | None, jobs: int | None = None) -> tuple[Step, ...]:
    selected = select_backend_tests(root, files)
    jobs = str(jobs or pytest_jobs())
    tests = ("uv", "run", "pytest", "-q", "--disable-warnings", "--tb=short", "--reruns", "1", "-r", "R", "-n", jobs, "-o", "tmp_path_retention_policy=failed")
    if selected is not None:
        tests = (*tests, *selected)
    note = "" if selected is None else f"runs {len(selected)} of {_test_file_count(root)} test files: the rest cannot see this change"
    steps = [
        Step("backend-sync", "backend", "ai-backend", ("uv", "sync", "--frozen", "--extra", "watched", "--extra", "research"), gate=True),
        Step("backend-lint", "backend", "ai-backend", ("uv", "run", "ruff", "check")),
        Step("backend-format", "backend", "ai-backend", ("uv", "run", "ruff", "format", "--check")),
    ]
    if selected is None or selected:
        steps.append(Step("backend-tests", "backend", "ai-backend", tests, note=note))
    steps.append(Step("backend-js-tests", "backend", "ai-backend", ("sh", "-c", "node --test tests/js/*.test.mjs")))
    return tuple(steps)


def _test_file_count(root: Path) -> int:
    return len(list((root / "ai-backend" / "tests").glob("test_*.py")))


def android_static_step(files: list[str] | None) -> Step:
    argv = ("python3", "scripts/check_android_static.py", *(["--all"] if files is None else files))
    return Step("android-static", "android", ".", argv)


def no_secrets_step(files: list[str]) -> Step:
    """The PR template box about YouTube hosts, hosts, tokens and keys, proven over the changed files only."""
    return Step("no-secrets", "scripts", ".", ("python3", "scripts/check_no_secrets.py", *files), gate=True)


def steps_for(root: Path, files: list[str] | None, budget: int | None = None) -> list[Step]:
    """The steps a change needs; `files` None means everything.

    With a `budget` (the PR gate) the test processes are bounded: the backend tests, the Go packages and the
    Gradle workers share it, see `split_budget`.
    """
    result = classify_or_everything(files)

    def touches(prefix: str) -> bool:
        return files is None or any(name.startswith(prefix) for name in files)

    light = heavy = None
    if budget is not None:
        light, heavy = split_budget(budget, bool(result.app or result.phone))
    steps: list[Step] = []
    if touches("scripts/"):
        steps += SCRIPT_STEPS
    if touches("scripts/happy_path"):
        steps += HAPPY_PATH_STEPS
    if result.backend:
        steps += backend_steps(root, files, light)
    if touches("scripts/train/"):
        steps.append(TRAIN_STEP)
    if touches("scripts/ext-release/"):
        steps.append(EXT_RELEASE_STEP)
    if touches("scripts/watchdog/"):
        steps.append(WATCHDOG_STEP)
    if result.extension:
        steps += EXTENSION_STEPS
    if result.realtime:
        steps += realtime_steps(light) if light else REALTIME_STEPS
    if result.app:
        steps.append(android_static_step(files))
        steps += app_steps(heavy or None)
    if result.phone:
        steps += phone_steps(heavy or None)
    if files:
        steps.append(no_secrets_step(files))
    return steps


GATE_GROUP = "android-gate"


def gate_steps(steps: list[Step]) -> list[Step]:
    """Only the heavy steps, one after the other in a single group; the first failure stops the rest."""
    return [replace(step, group=GATE_GROUP, gate=True) for step in steps if step.heavy]


def pr_gate_steps(steps: list[Step]) -> list[Step]:
    """Every step a pull request needs: the light areas keep their groups (side by side), the Gradle steps share one group."""
    return [replace(step, group=GATE_GROUP, gate=True) if step.heavy else step for step in steps]


def describe(steps: list[Step]) -> list[str]:
    lines = []
    for step in steps:
        suffix = " [heavy, not run without --heavy]" if step.heavy else ""
        argv = step.argv if len(step.argv) <= LIST_ARGV_LIMIT else (*step.argv[:LIST_ARGV_LIMIT], f"... (+{len(step.argv) - LIST_ARGV_LIMIT} more)")
        lines.append(f"{step.name}: ({step.cwd}) {' '.join(argv)}{suffix}")
    return lines
