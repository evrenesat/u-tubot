"""Resolve "skip this scene" (and the chapter kinds) into one playback action.

Rules run in order and every number comes from `[playback]` (or `[llm.playback_boundary]` for the
model): no text, no match, jump, ask (undershoot to the earliest plausible boundary), low confidence,
then the limits (min skip, horizon, end of video), the active cut and the confirmation flag. The
model picks a candidate number; it never writes a time. The explanation is built here from numbers.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..config import Config, PlaybackConfig
from ..cuts import Unit
from ..llm import INTERACTIVE, LLMError
from ..llm_routes import ROUTE_PRESET
from ..transcripts import fmt_ts
from .candidates import Candidate, build_candidates, transcript_window
from .prompts import Answer, build_messages, parse_answer, repair_message

FEATURE = "playback_boundary"
KIND_SCENE = "scene"
KIND_HORIZON = "horizon"
KIND_UNTIL = "until"
KIND_TO = "to"
CHAPTER_KINDS = ("intro", "recap", "credits", "sponsor")
KINDS = (KIND_SCENE, KIND_UNTIL, KIND_TO, *CHAPTER_KINDS)
NOUNS = {
    KIND_SCENE: "scene",
    "intro": "intro",
    "recap": "recap",
    "credits": "credits",
    "sponsor": "sponsor segment",
}

REASON_NO_TEXT = "no_text"
REASON_NO_MATCH = "no_match"
REASON_LOW = "low_confidence"
REASON_UNPARSED = "unparsed"
REASON_MODEL_DOWN = "model_unavailable"
REASON_NOT_SUPPORTED = "not_supported_yet"
REASON_OK = "ok"

TOOL_SEEK = "seek"
TOOL_NEXT_PART = "next_part"


class ChatClient(Protocol):
    async def chat(self, task: Any, messages: list[dict[str, Any]], **kw: Any) -> str: ...


@dataclass(frozen=True)
class Deps:
    cfg: Config
    llm: ChatClient


@dataclass(frozen=True)
class Request:
    text: str
    kind: str
    onset_s: float
    duration_s: float
    hint: str = ""
    active_cut: Sequence[tuple[float, float]] | None = None
    units: Sequence[Unit] = ()
    words: Sequence[tuple[float, str]] = ()
    chapters: Sequence[tuple[float, str]] = ()
    shot_cuts: Sequence[float] = ()
    speaker_turns: Sequence[float] = ()


@dataclass
class Resolution:
    actions: list[dict[str, Any]] = field(default_factory=list)
    explanation: str = ""
    confidence: float = 0.0
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    gave_up: bool = False
    reason_code: str = REASON_OK
    needs_transcript: bool = False
    needs_confirmation: bool = False
    question: str = ""
    show_more_hint: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "actions": self.actions,
            "explanation": self.explanation,
            "confidence": round(self.confidence, 3),
            "alternatives": self.alternatives,
            "evidence": self.evidence,
            "gave_up": self.gave_up,
            "reason_code": self.reason_code,
            "needs_transcript": self.needs_transcript,
            "needs_confirmation": self.needs_confirmation,
            "question": self.question,
            "show_more_hint": self.show_more_hint,
        }


def _seek(to_s: float) -> dict[str, Any]:
    return {"tool": TOOL_SEEK, "args": {"to_s": round(to_s, 2)}}


def _minutes(seconds: float, cfg: PlaybackConfig) -> int:
    return round(seconds / cfg.seconds_per_minute)


def _limit(target: float, req: Request, cfg: PlaybackConfig) -> tuple[float, bool]:
    """Never before onset + min_skip, never beyond the horizon, never past duration - end_margin.

    Returns the target and whether the horizon cut it short (the "still going" case)."""
    target = max(target, req.onset_s + cfg.min_skip_s)
    horizon_end = req.onset_s + cfg.horizon_s
    clipped = target > horizon_end
    target = min(target, horizon_end)
    if req.duration_s > 0:
        target = min(target, req.duration_s - cfg.end_margin_s)
    return target, clipped


def _next_part_at(target: float, ranges: Sequence[tuple[float, float]]) -> tuple[str, float | None]:
    """Map a target into the kept ranges: inside stays; past the part end is next_part; a gap moves to
    the start of the next kept range."""
    for start, end in ranges:
        if start <= target <= end:
            return TOOL_SEEK, target
    if target >= ranges[-1][1]:
        return TOOL_NEXT_PART, None
    for start, _end in ranges:
        if start > target:
            return TOOL_SEEK, start
    return TOOL_NEXT_PART, None


def _ranges(active_cut: Sequence[tuple[float, float]] | None) -> list[tuple[float, float]]:
    if not active_cut:
        return []
    return sorted((float(s), float(e)) for s, e in active_cut if e > s)


def _chapter_after(req: Request, after_s: float) -> float | None:
    for at, _title in sorted(req.chapters, key=lambda c: c[0]):
        if at >= after_s:
            return float(at)
    return None


def _no_text_jump(req: Request, cfg: PlaybackConfig) -> tuple[float, str]:
    chapter = _chapter_after(req, req.onset_s + cfg.min_skip_s)
    if chapter is not None:
        return chapter, f"the next chapter at {fmt_ts(chapter)}"
    return req.onset_s + cfg.no_text_jump_s, f"{cfg.no_text_jump_s:.0f} s ahead"


def _finish(
    req: Request,
    deps: Deps,
    target: float,
    *,
    kind_noun: str,
    confidence: float,
    clipped: bool,
    evidence: list[dict[str, Any]],
    alternatives: list[dict[str, Any]],
    show_more: bool = False,
) -> Resolution:
    cfg = deps.cfg.playback
    res = Resolution(confidence=confidence, evidence=evidence, alternatives=alternatives)
    ranges = _ranges(req.active_cut)
    tool, to_s = TOOL_SEEK, target
    if ranges:
        tool, mapped = _next_part_at(target, ranges)
        to_s = mapped if mapped is not None else target
    if tool == TOOL_NEXT_PART:
        res.actions = [{"tool": TOOL_NEXT_PART, "args": {}}]
        res.explanation = (
            f"Skipped the {kind_noun}: {fmt_ts(req.onset_s)}, to the next part. Say back to undo."
        )
        return res
    res.actions = [_seek(to_s)]
    skip_s = to_s - req.onset_s
    sentence = ""
    if clipped:
        minutes = _minutes(cfg.horizon_s, cfg)
        sentence = f" Still going after {minutes} minutes, skipped {minutes}."
    res.explanation = f"Skipped the {kind_noun}: {fmt_ts(req.onset_s)}, to {fmt_ts(to_s)}.{sentence} Say back to undo."
    if show_more:
        res.show_more_hint = True
        res.explanation = (
            f"Skipped the {kind_noun}: {fmt_ts(req.onset_s)}, to {fmt_ts(to_s)}."
            f"{sentence} Right = more, Back = undo."
        )
    over_frac = req.duration_s > 0 and skip_s > cfg.ask_over_frac * req.duration_s
    if skip_s > cfg.ask_over_s or over_frac:
        res.needs_confirmation = True
        res.question = f"Skip {_minutes(skip_s, cfg)} minutes from {fmt_ts(req.onset_s)}?"
    return res


def _give_up(req: Request, reason: str, text: str) -> Resolution:
    return Resolution(explanation=text, gave_up=True, reason_code=reason)


def _fallback(req: Request, deps: Deps, reason: str, confidence: float) -> Resolution:
    """No text or low confidence: never guess a scene; jump to the next chapter or ahead."""
    cfg = deps.cfg.playback
    target, where = _no_text_jump(req, cfg)
    target, _clipped = _limit(target, req, cfg)
    if reason == REASON_NO_TEXT:
        lead = "There is no transcript for this video yet, so I did not guess."
    else:
        lead = "I was not sure where the scene ends, so I did not guess."
    ranges = _ranges(req.active_cut)
    tool, to_s = TOOL_SEEK, target
    if ranges:
        tool, mapped = _next_part_at(target, ranges)
        to_s = mapped if mapped is not None else target
    if tool == TOOL_NEXT_PART:
        actions = [{"tool": TOOL_NEXT_PART, "args": {}}]
        explanation = f"{lead} Moved to the next part. Say back to undo."
    else:
        actions = [_seek(to_s)]
        explanation = f"{lead} Jumped to {where}, at {fmt_ts(to_s)}. Say back to undo."
    return Resolution(
        actions=actions,
        explanation=explanation,
        confidence=confidence,
        gave_up=False,
        reason_code=reason,
        needs_transcript=reason == REASON_NO_TEXT,
    )


def _landing(cand: Candidate, req: Request, cfg: PlaybackConfig) -> tuple[float, bool]:
    """Where a chosen candidate lands: pre-roll before a boundary; the horizon itself has none."""
    if cand.kind == KIND_HORIZON:
        target, _ = _limit(cand.time_s, req, cfg)
        return target, True
    return _limit(cand.time_s - cfg.pre_roll_s, req, cfg)


def _alternatives(
    candidates: Sequence[Candidate], chosen: Candidate | None, deps: Deps
) -> list[dict[str, Any]]:
    cfg = deps.cfg.playback
    out = []
    for cand in candidates:
        if cand.kind == KIND_HORIZON or (chosen is not None and cand is chosen):
            continue
        if len(out) >= cfg.alternatives_max:
            break
        out.append({"to_s": round(cand.time_s - cfg.pre_roll_s, 2), "why": cand.detail})
    return out


def _evidence(cand: Candidate, why: str) -> list[dict[str, Any]]:
    return [{"kind": cand.kind, "at_s": cand.time_s, "detail": why}]


async def _ask(
    deps: Deps, req: Request, candidates: list[Candidate], window: list[str]
) -> Answer | None:
    """One model call and at most one repair round naming the fault; None when still unparsed."""
    cfg = deps.cfg.playback
    task = deps.cfg.llm.route_task(ROUTE_PRESET, deps.cfg.llm.playback_boundary)
    messages = build_messages(
        text=req.text,
        hint=req.hint,
        onset_s=req.onset_s,
        window=window,
        candidates=candidates,
        text_max_chars=cfg.text_max_chars,
    )
    raw = await deps.llm.chat(
        task,
        messages,
        priority=INTERACTIVE,
        deadline_s=cfg.model_deadline_s,
        feature=FEATURE,
    )
    answer, fault = parse_answer(raw, len(candidates))
    if answer is not None:
        return answer
    convo = [
        *messages,
        {"role": "assistant", "content": raw},
        {"role": "user", "content": repair_message(fault)},
    ]
    raw = await deps.llm.chat(
        task,
        convo,
        priority=INTERACTIVE,
        deadline_s=cfg.model_deadline_s,
        feature=FEATURE,
    )
    answer, _fault = parse_answer(raw, len(candidates))
    return answer


async def _scene(req: Request, deps: Deps) -> Resolution:
    cfg = deps.cfg.playback
    lo = req.onset_s - cfg.window_before_s
    hi = req.onset_s + cfg.horizon_s
    units_near = [u for u in req.units if lo <= u.start <= hi and u.text.strip()]
    if len(units_near) < cfg.min_units:
        return _fallback(req, deps, REASON_NO_TEXT, 0.0)

    candidates = build_candidates(
        req.units,
        words=req.words,
        chapters=req.chapters,
        shot_cuts=req.shot_cuts,
        speaker_turns=req.speaker_turns,
        onset_s=req.onset_s,
        cfg=cfg,
    )
    horizon_end = req.onset_s + cfg.horizon_s
    candidates = [
        *candidates,
        Candidate(
            time_s=horizon_end,
            kind=KIND_HORIZON,
            strength=0.0,
            detail="the horizon: the scene is still going",
        ),
    ]

    window = transcript_window(
        req.units,
        req.onset_s,
        cfg.window_before_s,
        cfg.horizon_s,
        max_chars=cfg.window_max_chars,
    )
    try:
        answer = await _ask(deps, req, candidates, window)
    except LLMError:
        return _give_up(
            req, REASON_MODEL_DOWN, "I could not reach the model, so nothing was skipped."
        )
    if answer is None:
        return _give_up(
            req, REASON_UNPARSED, "I could not tell where that scene ends, so nothing was skipped."
        )

    if answer.index == -1:
        return Resolution(
            explanation=(
                "What you describe does not match what is said there, so I did not skip. "
                "Say it again or describe it differently."
            ),
            confidence=answer.confidence,
            evidence=[{"kind": "model", "at_s": round(req.onset_s, 2), "detail": answer.why}],
            reason_code=REASON_NO_MATCH,
        )

    if answer.confidence >= cfg.jump_conf:
        chosen = candidates[answer.index - 1]
        target, clipped = _landing(chosen, req, cfg)
        return _finish(
            req,
            deps,
            target,
            kind_noun=NOUNS[KIND_SCENE],
            confidence=answer.confidence,
            clipped=clipped,
            evidence=_evidence(chosen, answer.why),
            alternatives=_alternatives(candidates, chosen, deps),
        )

    if answer.confidence >= cfg.ask_conf:
        earliest = next((c for c in candidates if c.time_s >= req.onset_s + cfg.min_skip_s), None)
        if earliest is not None:
            target, clipped = _landing(earliest, req, cfg)
            return _finish(
                req,
                deps,
                target,
                kind_noun=NOUNS[KIND_SCENE],
                confidence=answer.confidence,
                clipped=clipped,
                evidence=_evidence(earliest, answer.why),
                alternatives=_alternatives(candidates, earliest, deps),
                show_more=True,
            )

    return _fallback(req, deps, REASON_LOW, answer.confidence)


async def _chapter_kind(req: Request, deps: Deps) -> Resolution:
    cfg = deps.cfg.playback
    words = {
        "intro": cfg.intro_words,
        "recap": cfg.recap_words,
        "credits": cfg.credits_words,
        "sponsor": cfg.sponsor_words,
    }[req.kind]
    chapters = sorted(req.chapters, key=lambda c: c[0])
    lowered = [w.casefold() for w in words]
    matches = [
        i for i, (_at, title) in enumerate(chapters) if any(w in title.casefold() for w in lowered)
    ]
    current = [i for i in matches if chapters[i][0] <= req.onset_s]
    pick = (
        current[-1] if current else next((i for i in matches if chapters[i][0] > req.onset_s), None)
    )
    if pick is None:
        return Resolution(
            explanation=f"I found no {NOUNS[req.kind]} chapter, so I did not skip.",
            reason_code=REASON_NO_MATCH,
        )
    end = float(chapters[pick + 1][0]) if pick + 1 < len(chapters) else req.duration_s
    if end <= req.onset_s:
        return Resolution(
            explanation=f"I found no {NOUNS[req.kind]} chapter, so I did not skip.",
            reason_code=REASON_NO_MATCH,
        )
    target, clipped = _limit(end, req, cfg)
    evidence = [{"kind": "chapter", "at_s": float(chapters[pick][0]), "detail": chapters[pick][1]}]
    return _finish(
        req,
        deps,
        target,
        kind_noun=NOUNS[req.kind],
        confidence=1.0,
        clipped=clipped,
        evidence=evidence,
        alternatives=[],
    )


async def resolve(request: Request, deps: Deps) -> Resolution:
    if request.kind not in KINDS:
        return Resolution(
            explanation="I do not know that kind of skip.", reason_code=REASON_NO_MATCH
        )
    if request.kind in (KIND_UNTIL, KIND_TO):
        return Resolution(
            explanation="That kind of skip is not supported yet, so nothing was skipped.",
            reason_code=REASON_NOT_SUPPORTED,
        )
    if request.kind in CHAPTER_KINDS:
        return await _chapter_kind(request, deps)
    return await _scene(request, deps)
