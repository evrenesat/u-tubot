"""The decision of the extension release, pure: the facts go in, what to do next comes out. Standard library only.

driver.py collects the facts and does the steps; nothing here touches the network, the disk or the clock.
"""
from __future__ import annotations

import dataclasses
import re

PART = r"(?:0|[1-9][0-9]*)"
VERSION_PATTERN = re.compile(rf"{PART}\.{PART}\.{PART}")
FORBIDDEN_VERSIONS = ((0, 1, 0),)
GATE_CONTEXT = "conduktor/gate"
GATE_PASSED = "success"
SIGN_TRIES_PER_DAY = 3
DAY_S = 24 * 3600
RETRY_AFTER_S = 30 * 60
REPORT_AGAIN_AFTER_S = 6 * 3600

STEPS = ("checkout", "build", "sign", "live_check", "tag", "publish", "verify")


class Kind:
    IDLE = "idle"
    WAIT = "wait"
    REFUSE = "refuse"
    RUN = "run"


@dataclasses.dataclass(frozen=True)
class Facts:
    now: float
    main_sha: str | None
    main_version: str | None
    gate: str | None
    served_version: str | None
    hold: bool = False
    signed_version: str | None = None
    tagged_version: str | None = None
    sign_blocked: bool = False
    sign_tries: tuple[float, ...] = ()
    last_failure_at: float | None = None
    last_failure_version: str | None = None


@dataclasses.dataclass(frozen=True)
class Decision:
    kind: str
    line: str


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def tries_today(facts: Facts) -> int:
    return sum(1 for at in facts.sign_tries if facts.now - at < DAY_S)


def next_action(facts: Facts) -> Decision:
    """What the next tick does. `run` walks the steps from the first one that is not done for the version; the signed file of a
    version, once it exists, is reused by every later run of that version."""
    if facts.hold:
        return Decision(Kind.WAIT, "held: the hold file exists")
    if facts.main_sha is None or facts.main_version is None:
        return Decision(Kind.WAIT, "the version on main could not be read")
    if facts.served_version is None:
        return Decision(Kind.WAIT, "the served updates.json could not be read")
    version = facts.main_version
    if not VERSION_PATTERN.fullmatch(version):
        return Decision(Kind.REFUSE, f"extension/version on main is not a plain X.Y.Z version: {version!r}")
    if version_key(version) in FORBIDDEN_VERSIONS:
        return Decision(Kind.REFUSE, f"{version} is never signed")
    if version_key(version) <= version_key(facts.served_version):
        if facts.tagged_version != version and facts.signed_version == version:
            return Decision(Kind.RUN, f"{version} is published but its tag does not point at {facts.main_sha[:8]}: move the tag")
        return Decision(Kind.IDLE, f"main has {version}, the server serves {facts.served_version}: nothing to do")
    if facts.gate != GATE_PASSED:
        state = facts.gate or "no result"
        return Decision(Kind.WAIT, f"{version} is on main at {facts.main_sha[:8]} but {GATE_CONTEXT} is {state}")
    if (
        facts.last_failure_at is not None
        and facts.last_failure_version == version
        and facts.now - facts.last_failure_at < RETRY_AFTER_S
    ):
        minutes = int((RETRY_AFTER_S - (facts.now - facts.last_failure_at)) // 60) + 1
        return Decision(Kind.WAIT, f"{version} failed a step; the next try is in {minutes} min")
    if facts.signed_version == version:
        return Decision(Kind.RUN, f"{version} is signed; go on from the live check")
    if facts.sign_blocked:
        return Decision(
            Kind.REFUSE,
            f"{version} was sent to Mozilla before and no signed package is kept: a person must look at Mozilla, then run `allow-resign {version}`",
        )
    if tries_today(facts) >= SIGN_TRIES_PER_DAY:
        return Decision(Kind.WAIT, f"{SIGN_TRIES_PER_DAY} signing tries at Mozilla in the last 24 h; no more today")
    return Decision(Kind.RUN, f"{version} at {facts.main_sha[:8]} passed {GATE_CONTEXT}: build, sign, check, publish")


def should_report(step: str, last_step: str | None, last_at: float | None, now: float) -> bool:
    """One swarm line per failing step; the same step is reported again only after REPORT_AGAIN_AFTER_S."""
    if last_step != step or last_at is None:
        return True
    return now - last_at >= REPORT_AGAIN_AFTER_S


def pick_video(rows: list[tuple[str, int]], wanted: str | None) -> str | None:
    """rows: (video id, summaries cached) of the videos that also have a stored transcript. The wanted id when it is among them,
    else the video with the most cached summaries (ties: the first)."""
    ids = [video for video, _ in rows]
    if wanted and wanted in ids:
        return wanted
    if not rows:
        return None
    return max(rows, key=lambda row: row[1])[0]
