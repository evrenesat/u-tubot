"""Boundary candidates for voice playback control ("skip this scene").

Pure functions, no model and no network. The transcript is the one required signal: a sentence gap
is a pause between two units (or after sentence punctuation) that the viewer would hear as the end of
a thought. Chapters (`cuts.parse_chapters`) are extra evidence; shot cuts and speaker turns only snap a
candidate onto a nearby cut or add strength. Word times carry no word end, so a pause measured from
word times runs from the word start to the next word start.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..config import PlaybackConfig
from ..cuts import Unit, _ends_sentence
from ..transcripts import fmt_ts

KIND_SENTENCE_GAP = "sentence_gap"
KIND_CHAPTER = "chapter"

TAG_SHOT_CUT = "shot_cut"
TAG_SPEAKER_TURN = "speaker_turn"
CHAPTER_STRENGTH = 1.0
GAP_STRENGTH_CAP = 0.9
SHOT_CUT_BONUS = 0.1
SPEAKER_TURN_BONUS = 0.05
STRENGTH_MAX = 1.0


@dataclass(frozen=True)
class Candidate:
    time_s: float
    kind: str
    strength: float
    detail: str


@dataclass(frozen=True)
class _Span:
    start: float
    end: float
    text: str


def _spans_from_units(units: Sequence[Unit]) -> list[_Span]:
    return [_Span(float(u.start), float(u.end), u.text) for u in units if u.text.strip()]


def _spans_from_words(words: Sequence[tuple[float, str]]) -> list[_Span]:
    """Word starts only: a word's end is its own start, so a pause runs start to next start."""
    ordered = sorted(
        ((float(start), text) for start, text in words if text.strip()), key=lambda w: w[0]
    )
    return [_Span(start, start, text) for start, text in ordered]


def _gap_candidates(
    spans: Sequence[_Span], *, gap_min_s: float, sentence_pause_s: float
) -> list[Candidate]:
    out: list[Candidate] = []
    for prev, nxt in zip(spans, spans[1:], strict=False):
        pause = nxt.start - prev.end
        sentence = _ends_sentence(prev.text)
        if pause >= gap_min_s or (sentence and pause >= sentence_pause_s):
            strength = min(GAP_STRENGTH_CAP, pause / (2 * gap_min_s))
            out.append(
                Candidate(
                    time_s=round(prev.end, 3),
                    kind=KIND_SENTENCE_GAP,
                    strength=round(strength, 3),
                    detail=f"pause {pause:.1f} s",
                )
            )
    return out


def _chapter_candidates(chapters: Sequence[tuple[float, str]]) -> list[Candidate]:
    return [
        Candidate(
            time_s=float(at),
            kind=KIND_CHAPTER,
            strength=CHAPTER_STRENGTH,
            detail=title,
        )
        for at, title in chapters
    ]


def _nearest(times: Sequence[float], at: float) -> float | None:
    best: float | None = None
    for t in times:
        if best is None or abs(t - at) < abs(best - at):
            best = t
    return best


def _apply_evidence(
    candidate: Candidate,
    shot_cuts: Sequence[float],
    speaker_turns: Sequence[float],
    snap_s: float,
) -> Candidate:
    time_s = candidate.time_s
    strength = candidate.strength
    detail = candidate.detail
    cut = _nearest(shot_cuts, time_s)
    if cut is not None and abs(cut - time_s) <= snap_s:
        time_s = round(cut, 3)
        strength = min(STRENGTH_MAX, strength + SHOT_CUT_BONUS)
        detail = f"{detail}; {TAG_SHOT_CUT}"
    turn = _nearest(speaker_turns, time_s)
    if turn is not None and abs(turn - time_s) <= snap_s:
        strength = min(STRENGTH_MAX, strength + SPEAKER_TURN_BONUS)
        detail = f"{detail}; {TAG_SPEAKER_TURN}"
    return Candidate(time_s=time_s, kind=candidate.kind, strength=round(strength, 3), detail=detail)


def _priority(candidate: Candidate) -> tuple[int, float, float]:
    """Chapters win ties; then the stronger candidate; then the earlier one."""
    return (1 if candidate.kind == KIND_CHAPTER else 0, candidate.strength, -candidate.time_s)


def build_candidates(
    units: Sequence[Unit] | None,
    *,
    words: Sequence[tuple[float, str]] | None = None,
    chapters: Sequence[tuple[float, str]] | None = None,
    shot_cuts: Sequence[float] | None = None,
    speaker_turns: Sequence[float] | None = None,
    onset_s: float,
    cfg: PlaybackConfig | None = None,
    horizon_s: float | None = None,
    snap_s: float | None = None,
) -> list[Candidate]:
    """Boundary candidates after `onset_s` and within the horizon, sorted by time.

    `units` (`cuts.build_units`) are the transcript; `words` (word starts) stand in when there are no
    units. `chapters` are `(seconds, title)` from `cuts.parse_chapters`. Shot cuts and speaker turns
    never make a candidate; they snap one within `snap_s` and add strength. Candidates closer than
    `dedupe_s` are one boundary (a chapter beats a gap, then the stronger one stays). The result is
    capped at `max_candidates` by priority, then sorted by time.
    """
    cfg = cfg or PlaybackConfig()
    horizon = cfg.horizon_s if horizon_s is None else horizon_s
    snap = cfg.snap_s if snap_s is None else snap_s
    if units:
        spans = _spans_from_units(units)
    elif words:
        spans = _spans_from_words(words)
    else:
        spans = []
    candidates = _gap_candidates(
        spans, gap_min_s=cfg.gap_min_s, sentence_pause_s=cfg.sentence_pause_s
    )
    candidates.extend(_chapter_candidates(chapters or []))
    cuts = list(shot_cuts or [])
    turns = list(speaker_turns or [])
    snapped = [_apply_evidence(c, cuts, turns, snap) for c in candidates]
    end_s = onset_s + horizon
    inside = [c for c in snapped if onset_s < c.time_s <= end_s]

    kept: list[Candidate] = []
    for cand in sorted(inside, key=_priority, reverse=True):
        if any(abs(cand.time_s - k.time_s) < cfg.dedupe_s for k in kept):
            continue
        kept.append(cand)
    kept = sorted(kept, key=_priority, reverse=True)[: cfg.max_candidates]
    return sorted(kept, key=lambda c: (c.time_s, c.kind))


def transcript_window(
    units: Sequence[Unit],
    onset_s: float,
    before_s: float,
    after_s: float,
    *,
    max_chars: int | None = None,
) -> list[str]:
    """`mm:ss text` lines from `before_s` before the onset to `after_s` after it, in time order.

    Lines are taken whole until the next one would pass `max_chars` (default `[playback]
    window_max_chars`, counting the newlines between lines), so the cut is always at a line boundary.
    """
    limit = PlaybackConfig().window_max_chars if max_chars is None else max_chars
    lo = onset_s - before_s
    hi = onset_s + after_s
    lines: list[str] = []
    used = 0
    for unit in sorted(units, key=lambda u: u.start):
        if not lo <= unit.start <= hi or not unit.text.strip():
            continue
        line = f"{fmt_ts(unit.start)} {unit.text.strip()}"
        grow = len(line) + (1 if lines else 0)
        if used + grow > limit:
            break
        lines.append(line)
        used += grow
    return lines
