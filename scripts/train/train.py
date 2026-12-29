#!/usr/bin/env python3
"""The u-tubot release train, the pure part: facts in, the next action out. No model, no I/O. Standard library only.

A tick of the train (driver.py) collects the facts, asks `next_action` what to do and does exactly that one thing.
`summarize` turns the same facts into the one word Conduktor's deploy step reads: live, wait or red.

The rules in force (owner):
- only a release the happy-path suite signed off reaches a device;
- every device he owns is tried; one that is off or in use waits, it never turns the release red;
- a release is published as a prerelease and promoted after the pass (the in-app updater skips prereleases);
- never two suites at once;
- two independent tracks: (a) the newest signed-off release goes to every device that is on and behind, whatever the suite is doing now; (b) the suite
  runs for the newest release only (the ones in between are skipped) and is never held back by a busy host for more than `PRIORITY_AFTER_MIN` minutes;
- a device that is off or in use is never a fault: it is a `reason`, a machine-readable code and a subject, and Conduktor reads those;
- the suite goes first on the processor (its unit has the highest CPU weight, driver.py), so other work only gets slower and a high load holds it
  back no more; it starts once `MIN_FREE_MB` of memory is free. A failure of a run that still stood waiting for the processor more than
  `MAX_CPU_STALL` of its time, or ended with too little memory, could not run (`OVERLOAD_STEP`): it is no verdict on the version (UTB-2845).
"""
from __future__ import annotations

from dataclasses import dataclass, field

PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"

# The exit codes of scripts/happy_path_release.sh and conduktor-lease that say "the host was not ready", not "the app is wrong":
# 2 tag or helper missing, 5 emulator lock held, 7 Android lock held, 8 the suite refused: a stub, adb or emulator port
# is held by another run's process (UTB-3078), 75 host lease not free.
INFRA_EXITS = (2, 5, 7, 8, 75)
BUILD_FAILED_EXIT = 6
BUILD_STEP = "build"
MAX_INCONCLUSIVE = 3
MAX_FAILED_RUNS = 3
SAME_STEP_FAILS = 2
MAX_INSTALL_FAILURES = 3
PRIORITY_AFTER_MIN = 30

# UTB-2845: 0.3.252 failed twice on 28 Dec with ten Conduktor jobs beside it, load 27 on 12 cores and under 0.5 GB free. The memory free
# (MemAvailable, in MiB; the emulator alone asks for 2048) is waited for. The processor is not: a load limit of 6 was never met while Conduktor
# worked, so no version was tested (29 Dec). The suite's own share of time spent waiting for the processor says whether it was held up.
MAX_CPU_STALL = 0.25
MIN_FREE_MB = 2048
OVERLOAD_STEP = "host overloaded"

# What the suite worker is doing while it holds gate.lock (gate-worker.json `phase`, read by the tick for the status line).
LEASE_PHASE = "waiting"
MACHINE_PHASE = "machine"
RUNNING_PHASE = "running"

# Reasons the status gives for not being done yet. The subject is a device name for the device_* and install_* codes, a version for the others.
DEVICE_OFF = "device_off"
DEVICE_IN_USE = "device_in_use"
INSTALL_PENDING = "install_pending"
INSTALL_FAILING = "install_failing"
GATE_WAITING_HOST = "gate_waiting_host"
GATE_WAITING_MACHINE = "gate_waiting_machine"
GATE_RUNNING = "gate_running"
NOT_PROMOTED = "not_promoted"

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
    phone: str = ""  # the version of the phone build this release carries; empty when it carries none


def newest_phone(releases: tuple[Release, ...]) -> str:
    """The version of the newest phone build any release carries; empty when no release does."""
    return max((release.phone for release in releases if release.phone), key=version_key, default="")


@dataclass(frozen=True)
class HostLoad:
    """What the machine looked like at one moment: the 1-minute load average and the memory free (MemAvailable, in MiB)."""

    load: float = 0.0
    free_mb: int = 0

    def over(self) -> list[str]:
        """Plain words for every limit this reading is over, empty when the machine is free enough for a suite."""
        words = []
        if self.free_mb < MIN_FREE_MB:
            words.append(f"{self.free_mb / 1024:.1f} GB free of {MIN_FREE_MB // 1024} GB")
        return words

    def busy(self) -> bool:
        return bool(self.over())

    def text(self) -> str:
        """Both readings in plain words, for the status line: `load 27.1, 0.4 GB free`."""
        return f"load {self.load:.1f}, {self.free_mb / 1024:.1f} GB free"


@dataclass(frozen=True)
class HostWatch:
    """The machine before one suite run and when it ended (driver.py reads it around the run); None when nothing was read.
    `stalled`: the share of the run in which some process of the suite was ready and waited for the processor."""

    start: HostLoad | None = None
    end: HostLoad | None = None
    stalled: float = 0.0

    def busy(self) -> bool:
        """True when the suite was held up by the machine: a failure then says nothing about the version. With no reading there is
        no proof, so the failure stands."""
        return self.stalled > MAX_CPU_STALL or (self.end is not None and self.end.busy())


@dataclass(frozen=True)
class GateRun:
    outcome: str
    step: str = ""
    load: float = 0.0  # the 1-minute load when the run ended (0 when nothing was read)
    free_mb: int = 0  # the memory free when the run ended, in MiB
    load_start: float = 0.0  # the 1-minute load before the run started
    free_mb_start: int = 0  # the memory free before the run started, in MiB
    stalled: float = 0.0  # the share of the run in which the suite waited for the processor

    @classmethod
    def judged(cls, outcome: str, step: str = "", watch: HostWatch | None = None) -> GateRun:
        """One run with the machine readings it ran under; zeros when nothing was read."""
        start = watch.start if watch and watch.start else HostLoad()
        end = watch.end if watch and watch.end else HostLoad()
        return cls(outcome, step, end.load, end.free_mb, start.load, start.free_mb, watch.stalled if watch else 0.0)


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
    busy_minutes: int = 0  # how long the suite has been held back, by the host lease or by the machine, while it was wanted
    holder: str = ""  # what holds the lease, in a few words
    gate_version: str = ""  # the release the gate worker is for
    gate_phase: str = ""  # `waiting` (the worker waits for the host lease), `machine` (it waits for a free machine) or `running`; empty when no worker
    host: HostLoad | None = None  # the machine as the tick reads it now, for the line that says the suite waits for it


@dataclass(frozen=True)
class Action:
    kind: str
    version: str = ""
    device: str = ""
    why: str = ""
    priority: bool = False  # the suite takes its turn on the host lease now (others give way)


@dataclass(frozen=True)
class Reason:
    code: str
    subject: str = ""
    minutes: int = 0
    holder: str = ""

    def token(self) -> str:
        return f"{self.code}: {self.subject}" if self.subject else self.code

    def as_dict(self) -> dict:
        data = {"code": self.code}
        if self.subject:
            data["subject"] = self.subject
            if self.code.startswith(("device_", "install_")):
                data["device"] = self.subject
        if self.minutes:
            data["minutes"] = self.minutes
        if self.holder:
            data["holder"] = self.holder
        return data


def reason_suffix(reasons: list[Reason] | tuple[Reason, ...]) -> str:
    """The last part of a status line for Conduktor: ` | device_off: tv-tcl, device_off: tv-onn`, empty when there is no reason."""
    return " | " + ", ".join(reason.token() for reason in reasons) if reasons else ""


def published(releases: tuple[Release, ...]) -> list[Release]:
    """Newest first. Drafts never reach this function: the reader drops them."""
    return sorted(releases, key=lambda release: version_key(release.version), reverse=True)


def classify_gate(exit_code: int, passed: bool, failed_step: str, watch: HostWatch | None = None) -> GateRun:
    """What one run of the gate says. `passed`: the pass file for this version says pass. `failed_step`: the first failed step
    of a fail file this run wrote, empty when there is none (the emulator never booted, nothing was judged). `watch`: the machine
    before the run and when it ended; a failure of a run the machine held up could not run, whatever the suite said."""
    def judged(outcome: str, step: str = "") -> GateRun:
        return GateRun.judged(outcome, step, watch)

    if exit_code == 0 and passed:
        return judged(PASS)
    if exit_code in INFRA_EXITS:
        return judged(INCONCLUSIVE, f"exit {exit_code}")
    if watch is not None and watch.busy():
        return judged(INCONCLUSIVE, OVERLOAD_STEP)
    if exit_code == BUILD_FAILED_EXIT:
        return judged(FAIL, BUILD_STEP)
    if failed_step:
        return judged(FAIL, failed_step)
    return judged(INCONCLUSIVE, f"exit {exit_code} without a result file")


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


def next_actions(facts: Facts) -> list[Action]:
    """What to do now, in two independent tracks. Track (b): start the suite for the newest release when the host is free, or, after the host has
    been busy for PRIORITY_AFTER_MIN minutes, with priority (the holder finishes, nobody new starts, the suite goes next). Track (a): promote the
    newest signed-off release and install it on every device that is behind; this never waits for the suite."""
    actions: list[Action] = []
    newest = candidate(facts)
    if newest is not None and newest.version not in facts.passes and not facts.gate_running:
        state, why = gate_verdict(facts.gate_runs.get(newest.version, ()))
        if state == "open":
            if facts.lease_free:
                actions.append(Action(GATE, newest.version, why="no pass yet"))
            elif facts.busy_minutes >= PRIORITY_AFTER_MIN:
                actions.append(Action(GATE, newest.version, why=f"the host was busy for {facts.busy_minutes} min", priority=True))
    target = wanted(facts)
    if target is not None and target.prerelease:
        actions.append(Action(PROMOTE, target.version, why="the suite signed it off"))
    for device in facts.devices:
        if device_state(device, target) == "todo":
            goal = device.wanted or (target.version if target else "")
            actions.append(Action(INSTALL, goal, device.name, "behind the signed-off release" if not device.wanted else "behind the newest build"))
    return actions


def next_action(facts: Facts) -> Action:
    """The first of `next_actions`, or idle (kept for callers that want one thing)."""
    return next(iter(next_actions(facts)), Action(IDLE))


def summarize(facts: Facts) -> tuple[str, str]:
    """(live | wait | red, one plain line). Live: the newest release is signed off, promoted, and every device that is on has it."""
    state, line, _ = assess(facts)
    return state, line


def assess(facts: Facts) -> tuple[str, str, list[Reason]]:
    """(live | wait | red, one plain line, reasons). Every reason is a code and a subject Conduktor can read; a device that is off or in use is a
    reason, never a fault, and does not keep the state from being live."""
    newest = candidate(facts)
    if newest is None:
        return WAIT, "no release yet", []
    target = wanted(facts)
    if newest.version not in facts.passes:
        state, why = gate_verdict(facts.gate_runs.get(newest.version, ()))
        if state == "red":
            return RED, f"{newest.version} failed the happy-path suite: {why}", []
        if state == "stuck":
            return RED, f"{newest.version}: the suite could not run: {why}", []
        reasons: list[Reason] = []
        line = f"{newest.version} waits for the happy-path suite"
        runs = facts.gate_runs.get(newest.version, ())
        note = ""
        if facts.gate_running and facts.gate_phase == MACHINE_PHASE:
            reasons.append(Reason(GATE_WAITING_MACHINE, newest.version))
            note = f" (waiting for a free machine: {facts.host.text()})" if facts.host else " (waiting for a free machine)"
        elif facts.gate_running and facts.gate_phase == LEASE_PHASE:
            reasons.append(Reason(GATE_WAITING_HOST, newest.version, facts.busy_minutes, facts.holder))
            note = f" (host busy for {facts.busy_minutes} min, the suite goes next)"
        elif facts.gate_running:
            version = facts.gate_version or newest.version
            reasons.append(Reason(GATE_RUNNING, version))
            line = f"{newest.version} is in the happy-path suite" if version == newest.version else f"{version} is in the happy-path suite, {newest.version} is next"
        elif not facts.lease_free:
            reasons.append(Reason(GATE_WAITING_HOST, newest.version, facts.busy_minutes, facts.holder))
            note = f" (host busy for {facts.busy_minutes} min)" if facts.busy_minutes else " (host busy)"
        if not note and runs and runs[-1].step == OVERLOAD_STEP:
            note = " (the last run could not run: the machine was too busy)"
        line += note
        return WAIT, line, reasons + device_reasons(facts.devices, target)
    return summarize_devices(newest, target, facts.devices)


def device_reasons(devices: tuple[Device, ...], target: Release | None) -> list[Reason]:
    reasons = []
    for device in devices:
        state = device_state(device, target)
        if state == "done" or (device.stale and state == "wait"):
            continue
        if state == "wait":
            reasons.append(Reason(DEVICE_IN_USE if device.reachable else DEVICE_OFF, device.name))
        elif state == "todo":
            reasons.append(Reason(INSTALL_PENDING, device.name))
        else:
            reasons.append(Reason(INSTALL_FAILING, device.name))
    return reasons


def summarize_devices(newest: Release, target: Release | None, devices: tuple[Device, ...]) -> tuple[str, str, list[Reason]]:
    """Live is: signed off, promoted, no install pending or failing on a device that is on. A device that is off or in use is listed as a reason
    and never blocks; a device that has been off for more than a day (`stale`) is not listed at all."""
    if newest.prerelease:
        return WAIT, f"{newest.version} passed and is not promoted yet", [Reason(NOT_PROMOTED, newest.version)] + device_reasons(devices, target)
    states = {device.name: device_state(device, target) for device in devices}
    reasons = device_reasons(devices, target)
    installed = sorted(name for name, state in states.items() if state == "done")
    waiting = sorted(device.name for device in devices if states[device.name] != "done" and not device.stale)
    tail = f"; waiting for: {', '.join(waiting)}" if waiting else ""
    kinds: dict[str, list[Device]] = {}
    for device in devices:
        kinds.setdefault(device.kind, []).append(device)
    unmet, red = [], []
    for kind, members in kinds.items():
        if any(states[member.name] == "done" for member in members):
            continue
        reachable = [member for member in members if member.reachable]
        if not reachable:
            continue
        if all(states[member.name] == "red" for member in reachable):
            red.append(kind)
        elif any(states[member.name] in ("todo", "red") for member in reachable):
            unmet.append(kind)
    if red:
        return RED, f"{newest.version} could not be installed on any {' or '.join(red)} that is reachable", reasons
    if unmet:
        return WAIT, f"{newest.version} passed; no {' or '.join(unmet)} has it yet{tail}", reasons
    if installed:
        return LIVE, f"{newest.version} is installed on {', '.join(installed)}{tail}", reasons
    if devices and all(member.stale for member in devices):
        return LIVE, f"{newest.version} passed; no device has been reachable for a day, so none is waited for", reasons
    return LIVE, f"{newest.version} passed; no device has it yet{tail}", reasons
