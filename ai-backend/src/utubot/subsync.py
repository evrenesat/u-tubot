"""Subtitle auto-sync, text anchors (checkpoint 1 of the plan, method T).

The ASR words of a few windows of the film are matched to the cues of an internet subtitle by their
words. A cue whose words are found in the film's speech gives an anchor: the cue's start on the
subtitle clock and the film time at which the speech of that cue begins. The delta
`cue start - film time` is how far the subtitle runs ahead of the film; a line that repeats across the
file ("Yes, sir") is kept out by its unique 3-grams, and anchors far from the most common delta of the
window are dropped.

Pure Python, no I/O: `fit_anchors` turns the anchors into one verdict and `retime` moves the cues
of a subtitle file onto the fitted clock (checkpoint 2 of the plan).
"""

from __future__ import annotations

import math
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from .captions.types import Cue, Word
from .config import FilmSyncConfig
from .cutalign import MIN_TEXT_CHARS
from .films import FRAME_RATE_PAIRS, MARKUP_RE

GRAM_TOKENS = 3  # words per index gram
MAX_GRAM_CUES = 2  # a gram seen in more cues of the file is too common to point at one of them
MIN_CUE_TOKENS = 3
CONFIRM_RATIO = 0.7  # difflib ratio of the cue tokens against the film's tokens at the match
DELTA_BIN_S = 0.25  # histogram bin of cue start minus film time
DELTA_KEEP_S = 0.6  # anchors further than this from the window's most common delta are dropped
DEFAULT_WORD_S = 0.3  # median word length when the window has no timed words

TOKEN_RE = re.compile(r"[^\W_]+")
SDH_BRACKET_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")
MUSIC_NOTE_RE = re.compile(r"[\u266a\u266b\u266c\u2669]+")
LEADING_DASH_RE = re.compile(r"^\s*-+\s*")
SPEAKER_RE = re.compile(r"(?:^|(?<=\s))(?:-+\s*)?([^\W_][\w #.']*?)\s*:\s*")


@dataclass(frozen=True)
class TextAnchor:
    cue: int  # index into the cues list
    sub_s: float  # the cue's start on the subtitle clock
    film_s: float  # the film time at which the cue's speech starts
    ratio: float  # difflib ratio of the confirmed match

    @property
    def delta(self) -> float:
        return self.sub_s - self.film_s


def _is_speaker(name: str) -> bool:
    return len(name) >= 2 and any(ch.isalpha() for ch in name) and name.isupper()


def _drop_speaker(match: re.Match[str]) -> str:
    return "" if _is_speaker(match.group(1)) else match.group(0)


def strip_sdh(text: str) -> str:
    """Cue text without markup, sound captions, speaker names, music notes and leading dashes."""
    whole = SDH_BRACKET_RE.sub(" ", MARKUP_RE.sub("", text))
    kept: list[str] = []
    for line in MUSIC_NOTE_RE.sub(" ", whole).splitlines():
        line = LEADING_DASH_RE.sub("", line)
        line = SPEAKER_RE.sub(_drop_speaker, line).strip()
        if line:
            kept.append(line)
    return " ".join(kept)


def normalize(text: str) -> list[str]:
    """Lower-case word tokens without diacritics or punctuation."""
    folded = unicodedata.normalize("NFKD", text.lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return TOKEN_RE.findall(folded)


def cue_tokens(cue: Cue) -> list[str]:
    return normalize(strip_sdh("\n".join(cue.lines)))


def gram_index(per_cue: list[list[str]]) -> dict[tuple[str, ...], list[tuple[int, int]]]:
    """Grams that occur in at most `MAX_GRAM_CUES` cues, as (cue, position in cue) pairs."""
    cues_with: dict[tuple[str, ...], set[int]] = defaultdict(set)
    positions: dict[tuple[str, ...], list[tuple[int, int]]] = defaultdict(list)
    for number, tokens in enumerate(per_cue):
        for j in range(len(tokens) - GRAM_TOKENS + 1):
            gram = tuple(tokens[j : j + GRAM_TOKENS])
            cues_with[gram].add(number)
            positions[gram].append((number, j))
    return {gram: positions[gram] for gram, seen in cues_with.items() if len(seen) <= MAX_GRAM_CUES}


def _film_tokens(words: list[Word]) -> tuple[list[str], list[float], float]:
    tokens: list[str] = []
    starts: list[float] = []
    for word in words:
        for token in normalize(word.text):
            tokens.append(token)
            starts.append(word.start)
    lengths = [w.end - w.start for w in words if w.end > w.start]
    word_s = statistics.median(lengths) if lengths else DEFAULT_WORD_S
    return tokens, starts, word_s


def _confirm(cue: list[str], film: list[str], start: int) -> tuple[float, int, int] | None:
    """Best (ratio, cue index, film index) of the first matching block at a film start, if confirmed."""
    window = film[start : start + len(cue)]
    matcher = SequenceMatcher(None, cue, window, autojunk=False)
    ratio = matcher.ratio()
    if ratio < CONFIRM_RATIO:
        return None
    for block in matcher.get_matching_blocks():
        if block.size:
            return ratio, block.a, start + block.b
    return None


def _cue_anchors(
    cues: list[Cue], per_cue: list[list[str]], film: list[str], starts: list[float], word_s: float
) -> list[TextAnchor]:
    index = gram_index(per_cue)
    candidates: dict[int, set[int]] = defaultdict(set)
    for i in range(len(film) - GRAM_TOKENS + 1):
        for number, j in index.get(tuple(film[i : i + GRAM_TOKENS]), ()):
            if i - j >= 0:
                candidates[number].add(i - j)
    anchors: list[TextAnchor] = []
    for number in sorted(candidates):
        tokens = per_cue[number]
        if len(tokens) < MIN_CUE_TOKENS or len(" ".join(tokens)) < MIN_TEXT_CHARS:
            continue
        best: tuple[float, int, int] | None = None
        for start in sorted(candidates[number]):
            found = _confirm(tokens, film, start)
            if found and (best is None or found[0] > best[0]):
                best = found
        if best is None:
            continue
        ratio, cue_at, film_at = best
        film_s = starts[film_at] - cue_at * word_s
        anchors.append(TextAnchor(number, cues[number].start, film_s, ratio))
    return anchors


def _common_delta(anchors: list[TextAnchor]) -> list[TextAnchor]:
    """Anchors within `DELTA_KEEP_S` of the window's most common delta (its histogram mode)."""
    if not anchors:
        return anchors
    bins = Counter(int(a.delta // DELTA_BIN_S) for a in anchors)
    best_bin = max(sorted(bins), key=lambda b: bins[b])
    centre = (best_bin + 0.5) * DELTA_BIN_S
    return [a for a in anchors if abs(a.delta - centre) <= DELTA_KEEP_S]


def text_anchors(words: list[Word], cues: list[Cue]) -> list[TextAnchor]:
    """Anchors of one window of ASR words against the whole subtitle file."""
    per_cue = [cue_tokens(cue) for cue in cues]
    film, starts, word_s = _film_tokens(words)
    if not film:
        return []
    return _common_delta(_cue_anchors(cues, per_cue, film, starts, word_s))


MS = 1000.0
SHIFT = "shift"
IN_SYNC = "in_sync"
UNCERTAIN = "uncertain"
DIFFERENT_CUT = "different_cut"
CONF_HIGH = "high"
CONF_MEDIUM = "medium"
CONF_LOW = "low"
KNOWN_RATIOS = tuple(
    dict.fromkeys(
        [1.0] + [ratio for fast, slow in FRAME_RATE_PAIRS for ratio in (fast / slow, slow / fast)]
    )
)


@dataclass(frozen=True)
class SyncResult:
    """One verdict for a subtitle file from the anchors of its windows.

    The line is `new cue time = scale * old + offset_ms` (with scale 1 the offset is minus the
    median `delta`).
    """

    verdict: str
    offset_ms: int
    scale: float
    confidence: str
    anchors: int
    windows: int
    median_error_ms: int
    inlier_share: float = 0.0
    p95_error_ms: int = 0

    def message(self) -> str:
        """One plain line for the viewer: the verdict's own reason, nothing technical."""
        if self.verdict == IN_SYNC:
            return "The subtitles already match the film. Nothing was changed."
        if self.verdict == DIFFERENT_CUT:
            return "This subtitle file is a different cut of the film, so it cannot be synced to this stream."
        if self.verdict == UNCERTAIN:
            return "The subtitles could not be checked against the film closely enough. Nothing was changed."
        gap = f"{abs(self.offset_ms) / MS:g} s"
        # a positive offset moves the cues later: they were on the screen before the speech
        side = "too early" if self.offset_ms >= 0 else "too late"
        if self.confidence != CONF_HIGH:  # the TV asks the viewer before it applies this one
            rate = "are timed for another frame rate and " if self.scale != 1.0 else ""
            return f"It looks like the subtitles {rate}come {gap} {side}, but this is not certain."
        if self.scale != 1.0:
            return (
                f"The subtitles are timed for another frame rate and come {gap} {side}; "
                "syncing rescales and shifts them."
            )
        move = "later" if self.offset_ms >= 0 else "earlier"
        return f"The subtitles come {gap} {side}; syncing moves every cue {gap} {move}."


def _residuals(anchors: list[TextAnchor], scale: float, offset_s: float) -> list[float]:
    return [abs(scale * a.sub_s + offset_s - a.film_s) for a in anchors]


def _stats(residuals: list[float], cfg: FilmSyncConfig) -> tuple[float, int, int]:
    if not residuals:
        return 0.0, 0, 0
    share = sum(1 for r in residuals if r <= cfg.tolerance_s) / len(residuals)
    ordered = sorted(r * MS for r in residuals)
    median = int(round(statistics.median(ordered)))
    p95_index = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    p95 = int(round(ordered[p95_index]))
    return share, median, p95


def _free_scale(anchors: list[TextAnchor]) -> float | None:
    """The median slope through the anchors, or None when no pair of anchors gives a slope."""
    pairs = sorted((a.sub_s, a.film_s) for a in anchors)
    step = max(1, len(pairs) // 4)
    slopes = [
        (pairs[i + step][1] - pairs[i][1]) / (pairs[i + step][0] - pairs[i][0])
        for i in range(len(pairs) - step)
        if pairs[i + step][0] > pairs[i][0]
    ]
    return statistics.median(slopes) if slopes else None


def _line_share(anchors: list[TextAnchor], scale: float, cfg: FilmSyncConfig) -> float:
    """The share of the anchors on `new cue time = scale * old + offset` at this scale."""
    offset_s = statistics.median(a.film_s - scale * a.sub_s for a in anchors)
    return sum(1 for r in _residuals(anchors, scale, offset_s) if r <= cfg.tolerance_s) / len(
        anchors
    )


def _fit_line(
    anchors: list[TextAnchor], window_count: int, cfg: FilmSyncConfig
) -> tuple[float, float]:
    """The fitted `(scale, offset_s)` of `new cue time = scale * old + offset` for these anchors."""
    if not anchors:
        return 1.0, 0.0
    offset_s = statistics.median(a.film_s - a.sub_s for a in anchors)
    scale = 1.0
    if window_count >= cfg.scale_min_windows:
        base_share = _line_share(anchors, 1.0, cfg)
        candidates: list[tuple[float, float, float, bool]] = []  # scale, offset, share, known
        for ratio in KNOWN_RATIOS:
            if ratio == 1.0:
                continue
            ratio_offset = statistics.median(a.film_s - ratio * a.sub_s for a in anchors)
            share = _line_share(anchors, ratio, cfg)
            if share > base_share + cfg.scale_gain:
                candidates.append((ratio, ratio_offset, share, True))
        free = _free_scale(anchors)
        if free is not None:
            snapped = min(KNOWN_RATIOS, key=lambda ratio: abs(free - ratio))
            candidate = snapped if abs(free - snapped) <= cfg.scale_snap_tolerance else free
            if not any(abs(candidate - ratio) < 1e-12 for ratio, _, _, _ in candidates):
                candidate_offset = statistics.median(
                    a.film_s - candidate * a.sub_s for a in anchors
                )
                candidate_share = _line_share(anchors, candidate, cfg)
                if (
                    statistics.median(_residuals(anchors, candidate, candidate_offset)) * MS
                    <= cfg.free_scale_median_ms
                    and candidate_share > base_share + cfg.scale_gain
                ):
                    candidates.append((candidate, candidate_offset, candidate_share, False))
        if candidates:
            best = max(
                candidates,
                key=lambda c: (
                    c[2],
                    c[3],
                    -statistics.median(_residuals(anchors, c[0], c[1])),
                ),
            )
            scale, offset_s = best[0], best[1]
    return scale, offset_s


def _another_line_fits(anchors: list[TextAnchor], window_count: int, cfg: FilmSyncConfig) -> bool:
    """Whether a scale 1, frame-rate or free line holds at least `inlier_share` of the anchors."""
    for ratio in KNOWN_RATIOS:
        if ratio != 1.0 and _line_share(anchors, ratio, cfg) >= cfg.inlier_share:
            return True
    if window_count >= cfg.scale_min_windows:
        free = _free_scale(anchors)
        if free is not None:
            snapped = min(KNOWN_RATIOS, key=lambda ratio: abs(free - ratio))
            candidate = snapped if abs(free - snapped) <= cfg.scale_snap_tolerance else free
            return _line_share(anchors, candidate, cfg) >= cfg.inlier_share
    return False


def _heldout_ok(groups: list[list[TextAnchor]], cfg: FilmSyncConfig) -> bool:
    if len(groups) < 3:
        return True
    latest = max(range(len(groups)), key=lambda i: max(a.film_s for a in groups[i]))
    held = groups[latest]
    rest = [group for i, group in enumerate(groups) if i != latest]
    anchors = [anchor for group in rest for anchor in group]
    scale, offset_s = _fit_line(anchors, len(rest), cfg)
    hits = sum(1 for a in held if abs(scale * a.sub_s + offset_s - a.film_s) <= cfg.tolerance_s)
    return hits / len(held) >= cfg.heldout_share


def _confidence(
    cfg: FilmSyncConfig,
    film_duration_s: float | None,
    windows: int,
    anchors: int,
    share: float,
    median_error_ms: int,
    p95_error_ms: int,
    heldout_ok: bool,
) -> str:
    high_windows = (
        cfg.high_windows_short
        if film_duration_s is not None and film_duration_s < cfg.short_film_s
        else cfg.high_windows
    )
    if (
        windows >= high_windows
        and anchors >= cfg.high_anchors
        and share >= cfg.inlier_share
        and median_error_ms <= cfg.max_median_error_ms
        and p95_error_ms <= cfg.high_p95_ms
        and heldout_ok
    ):
        return CONF_HIGH
    if (
        windows >= cfg.min_windows
        and anchors >= cfg.medium_anchors
        and median_error_ms <= cfg.medium_median_ms
    ):
        return CONF_MEDIUM
    return CONF_LOW


def fit_anchors(
    windows: list[list[TextAnchor]], film_duration_s: float | None, cfg: FilmSyncConfig
) -> SyncResult:
    """The verdict for one subtitle file from the anchors of its windows (one list per window)."""
    groups = [window for window in windows if window]
    anchors = [anchor for group in groups for anchor in group]
    windows_count = len(groups)
    anchors_count = len(anchors)
    if not anchors:
        return SyncResult(UNCERTAIN, 0, 1.0, CONF_LOW, 0, 0, 0, 0.0, 0)
    if anchors_count < cfg.min_anchors or windows_count < cfg.min_windows:
        scale, offset_s = _fit_line(anchors, windows_count, cfg)
        residuals = _residuals(anchors, scale, offset_s)
        share, median_error_ms, p95_error_ms = _stats(residuals, cfg)
        return SyncResult(
            UNCERTAIN,
            int(round(offset_s * MS)),
            scale,
            CONF_LOW,
            anchors_count,
            windows_count,
            median_error_ms,
            share,
            p95_error_ms,
        )
    identity_share = sum(1 for a in anchors if abs(a.delta) <= cfg.tolerance_s) / anchors_count
    if identity_share >= cfg.inlier_share:
        residuals = _residuals(anchors, 1.0, 0.0)
        share, median_error_ms, p95_error_ms = _stats(residuals, cfg)
        heldout_ok = _heldout_ok(groups, cfg)
        confidence = _confidence(
            cfg,
            film_duration_s,
            windows_count,
            anchors_count,
            share,
            median_error_ms,
            p95_error_ms,
            heldout_ok,
        )
        verdict = IN_SYNC if confidence != CONF_LOW else UNCERTAIN
        return SyncResult(
            verdict,
            0,
            1.0,
            confidence,
            anchors_count,
            windows_count,
            median_error_ms,
            share,
            p95_error_ms,
        )
    scale1_offset_s = statistics.median(a.film_s - a.sub_s for a in anchors)
    scale1_residuals = _residuals(anchors, 1.0, scale1_offset_s)
    scale1_share, scale1_median_ms, scale1_p95_ms = _stats(scale1_residuals, cfg)
    scale, offset_s = _fit_line(anchors, windows_count, cfg)
    residuals = _residuals(anchors, scale, offset_s)
    share, median_error_ms, p95_error_ms = _stats(residuals, cfg)
    offset_ms = int(round(offset_s * MS))
    if share < cfg.inlier_share:
        medians = [statistics.median(a.film_s - scale * a.sub_s for a in group) for group in groups]
        if (
            not _another_line_fits(anchors, windows_count, cfg)
            and windows_count >= 2
            and max(medians) - min(medians) > cfg.cut_spread_s
        ):
            return SyncResult(
                DIFFERENT_CUT,
                offset_ms,
                scale,
                CONF_LOW,
                anchors_count,
                windows_count,
                median_error_ms,
                share,
                p95_error_ms,
            )
        return SyncResult(
            UNCERTAIN,
            offset_ms,
            scale,
            CONF_LOW,
            anchors_count,
            windows_count,
            median_error_ms,
            share,
            p95_error_ms,
        )
    if abs(offset_s) > cfg.max_offset_s or not cfg.scale_min <= scale <= cfg.scale_max:
        return SyncResult(
            UNCERTAIN,
            offset_ms,
            scale,
            CONF_LOW,
            anchors_count,
            windows_count,
            median_error_ms,
            share,
            p95_error_ms,
        )
    if scale == 1.0 and abs(offset_s) * MS < cfg.dead_band_ms:
        verdict = IN_SYNC
    else:
        verdict = SHIFT
    heldout_ok = _heldout_ok(groups, cfg)
    confidence = _confidence(
        cfg,
        film_duration_s,
        windows_count,
        anchors_count,
        share,
        median_error_ms,
        p95_error_ms,
        heldout_ok,
    )
    if confidence == CONF_LOW:
        verdict = UNCERTAIN
    return SyncResult(
        verdict,
        offset_ms,
        scale,
        confidence,
        anchors_count,
        windows_count,
        median_error_ms,
        share,
        p95_error_ms,
    )


def retime(cues: list[Cue], result: SyncResult) -> list[Cue]:
    """The cues moved onto the fitted clock for a `shift` verdict; other verdicts keep their times."""
    if result.verdict != SHIFT:
        return [replace(cue) for cue in cues]
    offset_s = result.offset_ms / MS
    out: list[Cue] = []
    for cue in cues:
        start = result.scale * cue.start + offset_s
        end = result.scale * cue.end + offset_s
        if end < 0:
            continue
        out.append(replace(cue, start=max(0.0, start), end=max(0.0, end), words=None))
    return out
