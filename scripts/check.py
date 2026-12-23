#!/usr/bin/env python3
"""One check command: run the checks the changed files need and end with `check: pass` or `check: fail`.

    sh scripts/check.sh --base origin/main        # what this branch changed
    sh scripts/check.sh --all                     # everything (nightly, main)
    sh scripts/check.sh --list                    # only list the steps
    sh scripts/check.sh --base origin/main --heavy   # the Android gate: only the Gradle tests, under the host lease
    sh scripts/check.sh --base origin/main --gate    # the pull request gate: the light steps and the Gradle steps in one call

`--heavy` is the gate Conduktor runs on the worker for a change that touches the app: it runs only the Gradle steps
the changed files need (and ends `check: pass (no heavy step needed)` at once when none), one after the other, each
holding the `android-build` host lease. Exit 75 means the lease was not free in time: no verdict, run it again.

`--root DIR` checks that checkout instead of the one the script lives in, so Conduktor can run main's copy of this script on any
branch (see "One check command" in docs/development.md).

`--gate` is what Conduktor runs on the worker for a pull request (no CI runs on pull requests): every step the change
needs. The light areas run side by side without the lease, the Gradle steps run one after the other under the lease
beside them, all at `nice 10` and inside a budget of `CHECK_PROCESS_BUDGET` (4) test processes. A light failure stops
the Gradle steps that have not started. A failure beats "no verdict": exit 75 only when nothing failed and a lease was busy.

Steps of one area run one after the other, areas run side by side. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_plan  # noqa: E402

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_SETUP = 3
EXIT_LEASE_BUSY = 75
STEP_TIMEOUT_S = 2700
HEAVY_TIMEOUT_S = 3600
OUTPUT_TAIL_LINES = 40
DEFAULT_JAVA_HOME = "/opt/jdk-25"
DEFAULT_ANDROID_HOME = "/opt/android-sdk"
LEASE_PROGRAM = "conduktor-lease"
LEASE_NAME = "android-build"
LEASE_WAIT_ENV = "CHECK_LEASE_WAIT_S"
DEFAULT_LEASE_WAIT_S = 300
SIBLING_REPOS = ("SharedModules", "MediaServiceCore")
RERUN_LINE = re.compile(r"^RERUN (\S+)", re.MULTILINE)
RERUN_NAMES_SHOWN = 5
NICE_LEVEL = 10
FAILING = ("fail", "timeout", "missing-tool", "lease-busy")
PRODUCT_FAILING = ("fail", "timeout", "missing-tool")
NOT_RUN = ("skipped-heavy", "not-run")


def changed_files(root: str, base: str, run=subprocess.run) -> list[str] | None:
    """Files changed since the merge base with `base`, plus uncommitted and new files; None when `base` is unknown."""
    committed = run(["git", "-C", root, "diff", "--name-only", "--no-renames", f"{base}...HEAD"], capture_output=True, text=True)
    if committed.returncode != 0:
        return None
    names = set(committed.stdout.splitlines())
    for argv in (
        ["git", "-C", root, "diff", "--name-only", "--no-renames", "HEAD"],
        ["git", "-C", root, "ls-files", "--others", "--exclude-standard"],
    ):
        extra = run(argv, capture_output=True, text=True)
        if extra.returncode == 0:
            names.update(extra.stdout.splitlines())
    return sorted(name for name in names if name)


def _env() -> dict[str, str]:
    env = dict(os.environ)
    for key, default in (("JAVA_HOME", DEFAULT_JAVA_HOME), ("ANDROID_HOME", DEFAULT_ANDROID_HOME)):
        if key not in env and Path(default).exists():
            env[key] = default
    return env


def lower_priority(nice=os.nice) -> None:
    """The gate runs on a shared host: it and every process it starts run at `nice 10`."""
    try:
        nice(NICE_LEVEL)
    except OSError:
        pass


def lease_wait_seconds() -> int:
    raw = os.environ.get(LEASE_WAIT_ENV, "")
    return int(raw) if raw.isdigit() else DEFAULT_LEASE_WAIT_S


def leased_argv(argv: tuple[str, ...], which=shutil.which) -> list[str]:
    """`argv` run while holding the android-build lease; unchanged on a host that has no lease program."""
    if which(LEASE_PROGRAM) is None:
        return list(argv)
    return [LEASE_PROGRAM, "--wait", str(lease_wait_seconds()), LEASE_NAME, "--", *argv]


def missing_siblings(root: str) -> list[str]:
    """The repositories settings.gradle reads next to this one that are not there."""
    return [name for name in SIBLING_REPOS if not (Path(root).resolve().parent / name).exists()]


def run_step(root: str, step, heavy: bool, run=subprocess.run, which=shutil.which) -> dict:
    result = {"name": step.name, "group": step.group, "status": "", "seconds": 0.0, "tail": "", "note": step.note}
    cwd = Path(root) / step.cwd
    tool = step.argv[0]
    if step.heavy and not heavy:
        result["status"] = "skipped-heavy"
        result["tail"] = step.why_not_run
        return result
    if tool.startswith("./"):
        missing = not (cwd / tool).exists()
    else:
        missing = which(tool) is None
    if missing:
        result["status"] = "missing-tool"
        result["tail"] = f"{tool} is not installed here"
        return result
    argv = leased_argv(step.argv, which) if step.heavy else list(step.argv)
    started = time.monotonic()
    try:
        done = run(
            argv,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=HEAVY_TIMEOUT_S if step.heavy else STEP_TIMEOUT_S,
            env=_env(),
        )
        leased = argv[0] == LEASE_PROGRAM
        result["status"] = "pass" if done.returncode == 0 else "lease-busy" if leased and done.returncode == EXIT_LEASE_BUSY else "fail"
        output = done.stdout or ""
    except subprocess.TimeoutExpired as exc:
        result["status"] = "timeout"
        output = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
    result["seconds"] = round(time.monotonic() - started, 1)
    flaky = sorted(set(RERUN_LINE.findall(output))) if result["status"] == "pass" else []
    if flaky:
        shown = ", ".join(flaky[:RERUN_NAMES_SHOWN]) + (" ..." if len(flaky) > RERUN_NAMES_SHOWN else "")
        result["note"] = f"{len(flaky)} flaky tests failed once and passed on the second try: {shown}"
    if result["status"] != "pass":
        result["tail"] = "\n".join(output.splitlines()[-OUTPUT_TAIL_LINES:])
    return result


def run_steps(
    root: str, steps, heavy: bool, run=subprocess.run, which=shutil.which, out=print, fail_fast_heavy: bool = False
) -> list[dict]:
    """Run every step; one group runs in order, groups run side by side. Results come back in plan order.

    With `fail_fast_heavy` a failed step stops the heavy steps that have not started: a build is not worth its
    minutes when the change already fails.
    """
    lock = threading.Lock()
    failed = threading.Event()
    groups: dict[str, list] = {}
    for step in steps:
        groups.setdefault(step.group, []).append(step)

    def say(text: str) -> None:
        with lock:
            out(text)

    def run_group(group_steps: list) -> list[dict]:
        results = []
        blocked = False
        for step in group_steps:
            if blocked and not (step.heavy and not heavy):
                result = {"name": step.name, "group": step.group, "status": "not-run", "seconds": 0.0, "note": step.note,
                          "tail": "an earlier step of this area failed"}
            elif fail_fast_heavy and step.heavy and failed.is_set():
                result = {"name": step.name, "group": step.group, "status": "not-run", "seconds": 0.0, "note": step.note,
                          "tail": "another step failed first, so this build was not started"}
            else:
                result = run_step(root, step, heavy, run=run, which=which)
            results.append(result)
            say(f"{result['status']} {result['name']} ({result['seconds']} s)")
            if result["note"] and result["status"] in ("pass", "fail", "timeout"):
                say(f"  {result['name']} {result['note']}")
            if result["status"] not in ("pass", "skipped-heavy") and result["tail"]:
                say("\n".join(f"  | {line}" for line in result["tail"].splitlines()))
            if result["status"] in PRODUCT_FAILING:
                failed.set()
            if result["status"] in FAILING and step.gate:
                blocked = True
        return results

    with ThreadPoolExecutor(max_workers=max(1, len(groups))) as pool:
        done = list(pool.map(run_group, groups.values()))
    by_name = {result["name"]: result for group_results in done for result in group_results}
    return [by_name[step.name] for step in steps]


def verdict(results: list[dict]) -> str:
    return "fail" if any(result["status"] in FAILING or result["status"] == "not-run" for result in results) else "pass"


def outcome(results: list[dict]) -> str:
    """pass, fail, or no-verdict: a busy lease decides nothing while no step failed on its own."""
    if any(result["status"] in PRODUCT_FAILING for result in results):
        return "fail"
    if any(result["status"] == "lease-busy" for result in results):
        return "no-verdict"
    return verdict(results)


def failure_summary(results: list[dict]) -> list[str]:
    """The failed steps again, last: the end of the output is what a fix round reads."""
    lines: list[str] = []
    for item in results:
        if item["status"] in PRODUCT_FAILING:
            lines.append(f"FAILED: {item['name']} ({item['status']})")
            lines.extend(f"  | {line}" for line in (item["tail"] or "").splitlines())
    return lines


def read_files(path: str) -> list[str]:
    return [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="check.sh", description="Run the checks the changed files need.")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--heavy", action="store_true", help="the Android gate: only the Gradle tests the change needs, under the host lease")
    parser.add_argument("--gate", action="store_true", help="the pull request gate: the light steps and the Gradle steps, niced and bounded")
    parser.add_argument("--list", action="store_true", help="list the steps and exit")
    parser.add_argument("--all", action="store_true", help="check everything, ignore the diff")
    parser.add_argument("--result", help="write a JSON result file")
    parser.add_argument("--files", help="read the changed file names from this file instead of git")
    parser.add_argument("--root", help="the checkout to check (default: the one this script is in); lets a run use main's script on a branch")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if args.all:
        files = None
    elif args.files:
        files = read_files(args.files)
    else:
        files = changed_files(str(root), args.base)
        if files is None:
            print(f"check: cannot read the changes against {args.base}")
            return EXIT_USAGE

    if args.gate and args.heavy:
        print("check: --gate already includes --heavy")
        return EXIT_USAGE
    budget = check_plan.process_budget() if args.gate else None
    steps = check_plan.steps_for(root, files, budget)
    if args.gate:
        steps = check_plan.pr_gate_steps(steps)
    if args.heavy:
        steps = check_plan.gate_steps(steps)
        if not steps and not args.list:
            print("check: pass (no heavy step needed)")
            return EXIT_PASS
    if args.list:
        print("\n".join(check_plan.describe(steps)))
        return EXIT_PASS
    wants_gradle = any(step.heavy for step in steps)
    if (args.heavy or args.gate) and wants_gradle:
        missing = missing_siblings(str(root))
        if missing:
            print(f"check: fail (settings.gradle needs {', '.join(missing)} next to {root}; nothing was built)")
            return EXIT_SETUP
    if not steps:
        print("check: pass (nothing to check)")
        return EXIT_PASS

    if args.gate or args.heavy:
        lower_priority()
    started = time.monotonic()
    print(f"check: {'everything' if files is None else f'{len(files)} changed files'}, {len(steps)} steps")
    results = run_steps(str(root), steps, args.heavy or args.gate, fail_fast_heavy=args.gate)
    result = outcome(results)
    skipped = [r for r in results if r["status"] == "skipped-heavy"]
    for item in skipped:
        print(f"NOT RUN: {item['name']} ({item['tail'] or 'heavy step'}); use --heavy on a host that can")
    for item in results:
        if item["status"] in ("pass",) and item["note"]:
            print(f"PARTIAL: {item['name']} {item['note']}")
    print(f"check: took {round(time.monotonic() - started)} s")
    for line in failure_summary(results):
        print(line)
    if args.result:
        Path(args.result).write_text(
            json.dumps(
                {"verdict": result, "base": args.base, "heavy": args.heavy,
                 "files": None if files is None else len(files), "steps": results},
                indent=2,
            ),
            encoding="utf-8",
        )
    suffix = f" ({len(skipped)} heavy steps skipped)" if skipped and result == "pass" else ""
    if result == "no-verdict":
        print(f"check: no verdict, the {LEASE_NAME} lease was not free in {lease_wait_seconds()} s; run it again")
        return EXIT_LEASE_BUSY
    print(f"check: {result}{suffix}")
    return EXIT_PASS if result == "pass" else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
