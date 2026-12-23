#!/usr/bin/env python3
"""One check command: run the checks the changed files need and end with `check: pass` or `check: fail`.

    sh scripts/check.sh --base origin/main        # what this branch changed
    sh scripts/check.sh --all                     # everything (nightly, main)
    sh scripts/check.sh --list                    # only list the steps
    sh scripts/check.sh --heavy                   # also the Android Gradle tests (needs the SDK)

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
STEP_TIMEOUT_S = 2700
HEAVY_TIMEOUT_S = 3600
OUTPUT_TAIL_LINES = 40
DEFAULT_JAVA_HOME = "/opt/jdk-25"
DEFAULT_ANDROID_HOME = "/opt/android-sdk"
RERUN_LINE = re.compile(r"^RERUN (\S+)", re.MULTILINE)
RERUN_NAMES_SHOWN = 5
FAILING = ("fail", "timeout", "missing-tool")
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
    started = time.monotonic()
    try:
        done = run(
            list(step.argv),
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=HEAVY_TIMEOUT_S if step.heavy else STEP_TIMEOUT_S,
            env=_env(),
        )
        result["status"] = "pass" if done.returncode == 0 else "fail"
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


def run_steps(root: str, steps, heavy: bool, run=subprocess.run, which=shutil.which, out=print) -> list[dict]:
    """Run every step; one group runs in order, groups run side by side. Results come back in plan order."""
    lock = threading.Lock()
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
            else:
                result = run_step(root, step, heavy, run=run, which=which)
            results.append(result)
            say(f"{result['status']} {result['name']} ({result['seconds']} s)")
            if result["note"] and result["status"] in ("pass", "fail", "timeout"):
                say(f"  {result['name']} {result['note']}")
            if result["status"] not in ("pass", "skipped-heavy") and result["tail"]:
                say("\n".join(f"  | {line}" for line in result["tail"].splitlines()))
            if result["status"] in FAILING and step.gate:
                blocked = True
        return results

    with ThreadPoolExecutor(max_workers=max(1, len(groups))) as pool:
        done = list(pool.map(run_group, groups.values()))
    by_name = {result["name"]: result for group_results in done for result in group_results}
    return [by_name[step.name] for step in steps]


def verdict(results: list[dict]) -> str:
    return "fail" if any(result["status"] in FAILING or result["status"] == "not-run" for result in results) else "pass"


def read_files(path: str) -> list[str]:
    return [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="check.sh", description="Run the checks the changed files need.")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--heavy", action="store_true", help="also run the Android Gradle tests")
    parser.add_argument("--list", action="store_true", help="list the steps and exit")
    parser.add_argument("--all", action="store_true", help="check everything, ignore the diff")
    parser.add_argument("--result", help="write a JSON result file")
    parser.add_argument("--files", help="read the changed file names from this file instead of git")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    if args.all:
        files = None
    elif args.files:
        files = read_files(args.files)
    else:
        files = changed_files(str(root), args.base)
        if files is None:
            print(f"check: cannot read the changes against {args.base}")
            return EXIT_USAGE

    steps = check_plan.steps_for(root, files)
    if args.list:
        print("\n".join(check_plan.describe(steps)))
        return EXIT_PASS
    if not steps:
        print("check: pass (nothing to check)")
        return EXIT_PASS

    started = time.monotonic()
    print(f"check: {'everything' if files is None else f'{len(files)} changed files'}, {len(steps)} steps")
    results = run_steps(str(root), steps, args.heavy)
    result = verdict(results)
    skipped = [r for r in results if r["status"] == "skipped-heavy"]
    for item in skipped:
        print(f"NOT RUN: {item['name']} ({item['tail'] or 'heavy step'}); use --heavy on a host that can")
    for item in results:
        if item["status"] in ("pass",) and item["note"]:
            print(f"PARTIAL: {item['name']} {item['note']}")
    print(f"check: took {round(time.monotonic() - started)} s")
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
    print(f"check: {result}{suffix}")
    return EXIT_PASS if result == "pass" else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
