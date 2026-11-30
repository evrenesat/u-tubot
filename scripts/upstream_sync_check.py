#!/usr/bin/env python3
"""Trial-merge the Electric Eel base onto a branch cut from main, for the weekly sync check.

    python3 scripts/upstream_sync_check.py --upstream-ref electriceel/master \
        --mirror-ref origin/master --base-ref origin/main

It runs the routine of docs/development.md ("Merging upstream") on scratch local branches and never pushes: the
workflow adds and fetches the `electriceel` remote first, while the helper also works in a test repository with
local refs. A conflict stops the trial and names the files; the branch is left where the merge was attempted, with
the merge aborted, so the build steps never run on a half-merged tree.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

GIT_IDENTITY = (
    "-c",
    "user.name=u·tubot sync check",
    "-c",
    "user.email=sync-check@utubot.invalid",
    "-c",
    "commit.gpgsign=false",
)

GUIDANCE = (
    "Re-apply the hooks listed in ai/APP_INTEGRATION.md (grep Utubot) and run the sync by hand: "
    'docs/development.md, "Merging upstream".'
)


@dataclass(frozen=True)
class MergeTrial:
    ok: bool
    step: str
    conflicts: tuple[str, ...] = ()
    detail: str = ""


class GitError(RuntimeError):
    pass


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *GIT_IDENTITY, *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result


def conflicted_files(repo: Path) -> tuple[str, ...]:
    result = git(repo, "diff", "--name-only", "--diff-filter=U")
    return tuple(sorted(line for line in result.stdout.splitlines() if line.strip()))


def has_tracked_changes(repo: Path) -> bool:
    return bool(git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip())


def merge(repo: Path, ref: str, step: str) -> MergeTrial | None:
    result = git(repo, "merge", "--no-edit", ref, check=False)
    if result.returncode == 0:
        return None
    conflicts = conflicted_files(repo)
    git(repo, "merge", "--abort", check=False)
    output = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
    return MergeTrial(
        ok=False,
        step=step,
        conflicts=conflicts,
        detail=output or f"could not merge {ref}",
    )


def trial_merge(
    repo: Path,
    *,
    upstream_ref: str,
    mirror_ref: str,
    base_ref: str,
    branch: str,
    mirror_branch: str = "master",
) -> MergeTrial:
    """Merge `upstream_ref` into the mirror branch, then that into `base_ref`, on a scratch `branch`."""
    repo = repo.resolve()
    if has_tracked_changes(repo):
        return MergeTrial(
            ok=False,
            step="prepare",
            detail="the work tree has tracked changes; commit or stash them before the trial merge",
        )

    for ref in (upstream_ref, mirror_ref, base_ref):
        exists = git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        if exists.returncode != 0:
            return MergeTrial(
                ok=False,
                step="prepare",
                detail=f"missing ref {ref}; fetch it before the trial merge",
            )

    try:
        git(repo, "checkout", "-B", mirror_branch, mirror_ref)
    except GitError as error:
        return MergeTrial(ok=False, step="prepare", detail=str(error))

    first = merge(repo, upstream_ref, f"merge {upstream_ref} into {mirror_branch}")
    if first is not None:
        return first

    try:
        git(repo, "checkout", "-B", branch, base_ref)
    except GitError as error:
        return MergeTrial(ok=False, step="prepare", detail=str(error))

    second = merge(repo, mirror_branch, f"merge {mirror_branch} into {branch}")
    if second is not None:
        return second

    return MergeTrial(
        ok=True, step="done", detail=f"{branch} is a clean merge of {upstream_ref} into {base_ref}"
    )


def report(trial: MergeTrial) -> int:
    if trial.ok:
        print(f"clean: {trial.detail}")
        return 0
    print(f"error: {trial.step} did not finish", file=sys.stderr)
    if trial.conflicts:
        print("conflicted files:", file=sys.stderr)
        for name in trial.conflicts:
            print(f"  {name}", file=sys.stderr)
    if trial.detail:
        print(trial.detail, file=sys.stderr)
    print(GUIDANCE, file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo", type=Path, default=Path("."), help="repository to run the trial merge in"
    )
    parser.add_argument(
        "--upstream-ref", required=True, help="Electric Eel ref, e.g. electriceel/master"
    )
    parser.add_argument(
        "--mirror-ref", default="origin/master", help="the fetched master that mirrors Electric Eel"
    )
    parser.add_argument(
        "--base-ref", default="origin/main", help="the branch the u·tubot work is cut from"
    )
    parser.add_argument(
        "--mirror-branch", default="master", help="scratch local branch for the mirror"
    )
    parser.add_argument(
        "--branch", default="sync/electriceel-trial", help="scratch branch for the trial merge"
    )
    args = parser.parse_args(argv)

    return report(
        trial_merge(
            args.repo,
            upstream_ref=args.upstream_ref,
            mirror_ref=args.mirror_ref,
            base_ref=args.base_ref,
            branch=args.branch,
            mirror_branch=args.mirror_branch,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
