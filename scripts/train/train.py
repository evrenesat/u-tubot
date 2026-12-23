#!/usr/bin/env python3
"""The u-tubot release train, the pure part: facts in, the next action out. No model, no I/O. Standard library only.

A tick of the train (driver.py) collects the facts, asks `next_action` what to do and does exactly that one thing.
`summarize` turns the same facts into the one word Conduktor's deploy step reads: live, wait or red.

The rules in force (owner):
- only a release the happy-path suite signed off reaches a device;
- every device he owns is tried; one that is off or in use waits, it never turns the release red;
- a release is published as a prerelease and promoted after the pass (the in-app updater skips prereleases);
- never two suites at once.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"

# The exit codes of scripts/happy_path_release.sh and conduktor-lease that say "the host was not ready", not "the app is wrong":
# 2 tag or helper missing, 5 emulator lock held, 7 Android lock held, 75 host lease not free.
INFRA_EXITS = (2, 5, 7, 75)
BUILD_FAILED_EXIT = 6
BUILD_STEP = "build"
MAX_INCONCLUSIVE = 3
MAX_FAILED_RUNS = 3
SAME_STEP_FAILS = 2
MAX_INSTALL_FAILURES = 3

GATE = "gate"
PROMOTE = "promote"
INSTALL = "install"
IDLE = "idle"

LIVE = "live"
WAIT = "wait"
RED = "red"

TV = "tv"
PHONE = "phone"


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdigit())


@dataclass(frozen=True)
class Release:
    version: str
    prerelease: bool = False


@dataclass(frozen=True)
class GateRun:
    outcome: str
    step: str = ""


@dataclass(frozen=True)
class Device:
    name: str
    kind: str = TV
    reachable: bool = True
    in_use: bool = False
    installed: str = ""
    failures: int = 0
    last_error: str = ""
    wanted: str = ""
    stale: bool = False


@dataclass(frozen=True)
class Facts:
    releases: tuple[Release, ...] = ()
    passes: frozenset[str] = frozenset()
    gate_runs: dict[str, tuple[GateRun, ...]] = field(default_factory=dict)
    lease_free: bool = True
    gate_running: bool = False
    devices: tuple[Device, ...] = ()


@dataclass(frozen=True)
class Action:
    kind: str
    version: str = ""
    device: str = ""
    why: str = ""


def published(releases: tuple[Release, ...]) -> list[Release]:
    """Newest first. Drafts never reach this function: the reader drops them."""
    return sorted(releases, key=lambda release: version_key(release.version), reverse=True)


def classify_gate(exit_code: int, passed: bool, failed_step: str) -> GateRun:
    """What one run of the gate says. `passed`: the pass file for this version says pass. `failed_step`: the first failed step
    of a fail file this run wrote, empty when there is none (the emulator never booted, nothing was judged)."""
    if exit_code == 0 and passed:
        return GateRun(PASS)
    if exit_code in INFRA_EXITS:
        return GateRun(INCONCLUSIVE, f"exit {exit_code}")
    if exit_code == BUILD_FAILED_EXIT:
        return GateRun(FAIL, BUILD_STEP)
    if failed_step:
        return GateRun(FAIL, failed_step)
    return GateRun(INCONCLUSIVE, f"exit {exit_code} without a result file")


def gate_verdict(runs: tuple[GateRun, ...]) -> tuple[str, str]:
    """(state, why) of one release: `passed`, `red`, `stuck`, or `open` (a run is still allowed)."""
    if any(run.outcome == PASS for run in runs):
        return "passed", ""
    fails = [run for run in runs if run.outcome == FAIL]
    if len(fails) >= SAME_STEP_FAILS and fails[-1].step == fails[-2].step:
        return "red", f"step {fails[-1].step} failed twice"
    if len(fails) >= MAX_FAILED_RUNS:
        return "red", f"{len(fails)} failed runs, last at step {fails[-1].step}"
    streak = 0
    for run in reversed(runs):
        if run.outcome != INCONCLUSIVE:
            break
        streak += 1
    if streak >= MAX_INCONCLUSIVE:
        return "stuck", f"{streak} runs in a row could not judge: {runs[-1].step}"
    return "open", ""


def candidate(facts: Facts) -> Release | None:
    """The release to vet: the newest published one (a prerelease counts; a draft was dropped)."""
    ordered = published(facts.releases)
    return ordered[0] if ordered else None


def wanted(facts: Facts) -> Release | None:
    """The release every device should run: the newest one the suite signed off."""
    return next((release for release in published(facts.releases) if release.version in facts.passes), None)


def device_state(device: Device, target: Release | None) -> str:
    """`done`, `wait` (off or in use), `red` (installs keep failing) or `todo`. A device with its own `wanted` (a phone, which does
    not take the TV release) is compared with that."""
    goal = device.wanted or (target.version if target else "")
    if not goal or device.installed == goal:
        return "done"
    if device.failures >= MAX_INSTALL_FAILURES:
        return "red"
    if not device.reachable or device.in_use:
        return "wait"
    return "todo"


def next_action(facts: Facts) -> Action:
    """The one thing to do now."""
    newest = candidate(facts)
    if newest is not None and newest.version not in facts.passes and not facts.gate_running:
        state, why = gate_verdict(facts.gate_runs.get(newest.version, ()))
        if state == "open" and facts.lease_free:
            return Action(GATE, newest.version, why="no pass yet")
    target = wanted(facts)
    if target is not None and target.prerelease:
        return Action(PROMOTE, target.version, why="the suite signed it off")
    for device in facts.devices:
        if device_state(device, target) == "todo":
            goal = device.wanted or (target.version if target else "")
            return Action(INSTALL, goal, device.name, "behind the signed-off release" if not device.wanted else "behind the newest build")
    return Action(IDLE)


def summarize(facts: Facts) -> tuple[str, str]:
    """(live | wait | red, one plain line). Live: the newest release is signed off and on every device."""
    newest = candidate(facts)
    if newest is None:
        return WAIT, "no release yet"
    target = wanted(facts)
    if newest.version not in facts.passes:
        state, why = gate_verdict(facts.gate_runs.get(newest.version, ()))
        if state == "red":
            return RED, f"{newest.version} failed the happy-path suite: {why}"
        if state == "stuck":
            return RED, f"{newest.version}: the suite could not run: {why}"
        return WAIT, f"{newest.version} waits for the happy-path suite" + ("" if facts.lease_free else " (host busy)")
    return summarize_devices(newest, target, facts.devices)


def summarize_devices(newest: Release, target: Release | None, devices: tuple[Device, ...]) -> tuple[str, str]:
    """Live is: on at least one device of every kind that has a reachable device (or already has the build). Other devices are listed as
    waiting without blocking, and a device that has been off for more than a day (`stale`) is not mentioned at all."""
    if newest.prerelease:
        return WAIT, f"{newest.version} passed and is not promoted yet"
    states = {device.name: device_state(device, target) for device in devices}
    kinds: dict[str, list[Device]] = {}
    for device in devices:
        kinds.setdefault(device.kind, []).append(device)
    installed = sorted(name for name, state in states.items() if state == "done")
    unmet, red = [], []
    for kind, members in kinds.items():
        if any(states[member.name] == "done" for member in members):
            continue
        reachable = [member for member in members if member.reachable]
        if not reachable:
            continue
        if all(states[member.name] == "red" for member in reachable):
            red.append(kind)
        else:
            unmet.append(kind)
    waiting = sorted(member.name for member in devices if states[member.name] != "done" and not member.stale)
    tail = f"; waiting for: {', '.join(waiting)}" if waiting else ""
    if red:
        return RED, f"{newest.version} could not be installed on any {' or '.join(red)} that is reachable"
    if unmet:
        return WAIT, f"{newest.version} passed; no {' or '.join(unmet)} has it yet{tail}"
    if installed:
        return LIVE, f"{newest.version} is installed on {', '.join(installed)}{tail}"
    if all(member.stale for member in devices):
        return LIVE, f"{newest.version} passed; no device has been reachable for a day, so none is waited for"
    return WAIT, f"{newest.version} passed; every device is off{tail}"
