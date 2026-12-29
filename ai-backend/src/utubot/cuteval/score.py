"""The score of a stored cut against labelled scenes: arithmetic on time ranges, no model, no I/O.

A *scene* is one labelled range that should be removed (`Scene`: when it runs, how strong it is, what
kind of material it is). A *skip* is one range the cut removes. Everything here is in milliseconds.

The five numbers `score_cut` returns, in plain words:

- `recall_weighted` — how much of the labelled material the cut removed, counting a severe scene
  (`intensity` 3) more than a mild one (`intensity` 1) by `[cut_eval] intensity_weights`. 1.0 means
  every labelled scene is gone; 0.0 means none of them is. `None` when there is nothing labelled.
- `worst_leak` — the strongest scene the cut left mostly in place: the highest `intensity` of a scene
  of which less than `[cut_eval] caught_frac` (0.8 by default) was removed. 0 when every scene is
  caught. A mean hides one bad leak, so this is reported on its own.
- `precision` — how much of what the cut removed was labelled at all: the removed milliseconds that
  lie inside a scene widened by `[cut_eval] pad_s` on both sides, over all removed milliseconds.
  `None` when the cut removed nothing.
- `collateral_s_per_hour` — the other side of that: the seconds removed *away* from every scene,
  scaled to one hour of video (`duration_ms`), so a long video and a short one can be compared.
- `boundary` — how close the cut's edges are to the labelled ones (`boundary_errors`, then
  `boundary_summary`): per caught scene the signed start and end error of the skip that covers it
  best (negative = the skip starts early), then how many scenes that is (`n`), the median absolute
  edge error in milliseconds (`median_abs_ms`) and the share of the edges within
  `[cut_eval] boundary_ok_s` (`within_ok`).

Zero-length scenes are skipped everywhere, so no number here divides by zero.

Scenes of one category are scored together: the caller filters by category and minimum intensity
before calling (`targets(labels, filter)` of the plan), and `Scene.category` is carried along only
so the caller can tell the groups apart.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from statistics import median

from ..config import CutEvalConfig

Span = tuple[int, int]

MS_PER_HOUR = 3_600_000


@dataclass(frozen=True)
class Scene:
    """One labelled range to remove: `start_ms` to `end_ms`, `intensity` 1 (mild) to 3 (severe),
    `category` the kind of material it is (the plan's label vocabulary)."""

    start_ms: int
    end_ms: int
    intensity: int
    category: str

    @property
    def span(self) -> Span:
        return (self.start_ms, self.end_ms)

    @property
    def length_ms(self) -> int:
        return self.end_ms - self.start_ms


def merge_spans(spans: Iterable[Span]) -> list[Span]:
    """`spans` sorted, empty ones dropped and touching or overlapping ones joined into one."""
    out: list[Span] = []
    for start, end in sorted(spans):
        if end <= start:
            continue
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def overlap_ms(a: Span, spans: Sequence[Span]) -> int:
    """How much of `a` the merged `spans` cover, in milliseconds."""
    start, end = a
    total = 0
    for left, right in merge_spans(spans):
        total += max(0, min(right, end) - max(left, start))
    return total


def removed_share(scene: Scene, skips: Sequence[Span]) -> float:
    """The share of the scene the skips remove, 0.0 to 1.0; a zero-length scene is 0.0."""
    if scene.length_ms <= 0:
        return 0.0
    return overlap_ms(scene.span, skips) / scene.length_ms


def _weight_of(intensity: int, cfg: CutEvalConfig) -> float:
    """The weight of one intensity level (`[cut_eval] intensity_weights`, one per level)."""
    if not 1 <= intensity <= len(cfg.intensity_weights):
        raise ValueError(
            f"scene intensity {intensity} has no weight; use 1 to {len(cfg.intensity_weights)}"
        )
    return float(cfg.intensity_weights[intensity - 1])


def recall_weighted(
    scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig
) -> float | None:
    """Sum of `weight * removed ms` over the scenes, over the sum of `weight * scene ms`: how much
    of the labelled material, weighted by intensity, the cut removed. `None` with no scene to score."""
    scored = 0
    removed = 0.0
    total = 0.0
    for scene in scenes:
        if scene.length_ms <= 0:
            continue
        weight = _weight_of(scene.intensity, cfg)
        scored += 1
        total += weight * scene.length_ms
        removed += weight * overlap_ms(scene.span, skips)
    if not scored or total <= 0:
        return None
    return removed / total


def worst_leak(scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig) -> int:
    """The highest intensity of a scene the skips left below `caught_frac`; 0 when every scene is caught."""
    worst = 0
    for scene in scenes:
        if scene.length_ms <= 0:
            continue
        if removed_share(scene, skips) < cfg.caught_frac:
            worst = max(worst, scene.intensity)
    return worst


def _widened_scenes(scenes: Sequence[Scene], cfg: CutEvalConfig) -> list[Span]:
    """The scenes widened by `pad_s` on both sides, merged: what counts as "on target"."""
    pad_ms = int(cfg.pad_s * 1000)
    return merge_spans(
        (scene.start_ms - pad_ms, scene.end_ms + pad_ms) for scene in scenes if scene.length_ms > 0
    )


def _removed_split(
    scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig
) -> tuple[int, int]:
    """`(all removed ms, removed ms that lie on a widened scene)`; overlapping skips are merged first,
    so no millisecond is counted twice."""
    on_target_spans = _widened_scenes(scenes, cfg)
    total = 0
    on_target = 0
    for start, end in merge_spans(skips):
        total += end - start
        on_target += overlap_ms((start, end), on_target_spans)
    return total, on_target


def precision(scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig) -> float | None:
    """The share of the removed material that lies on a labelled scene (plus `pad_s`); `None` when
    the cut removed nothing."""
    total, on_target = _removed_split(scenes, skips, cfg)
    if total <= 0:
        return None
    return on_target / total


def collateral_s_per_hour(
    scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig, duration_ms: int
) -> float:
    """Seconds removed away from every widened scene, as if the video ran for one hour
    (`duration_ms`); 0.0 when nothing was removed away from the scenes or the length is unknown."""
    total, on_target = _removed_split(scenes, skips, cfg)
    outside_ms = total - on_target
    hours_of_video = duration_ms / MS_PER_HOUR
    if outside_ms <= 0 or hours_of_video <= 0:
        return 0.0
    return outside_ms / 1000.0 / hours_of_video


def boundary_errors(
    scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig
) -> list[tuple[int, int]]:
    """Per caught scene (at least `caught_frac` removed), `(skip start - scene start, skip end -
    scene end)` of the merged skip that overlaps the scene best, in milliseconds; negative means the
    skip starts before the scene. A scene the cut missed has no row here (`worst_leak` reports it)."""
    merged = merge_spans(skips)
    errors: list[tuple[int, int]] = []
    for scene in scenes:
        if scene.length_ms <= 0 or removed_share(scene, skips) < cfg.caught_frac:
            continue
        best = max(merged, key=lambda span: overlap_ms(scene.span, (span,)))
        errors.append((best[0] - scene.start_ms, best[1] - scene.end_ms))
    return errors


def boundary_summary(errors: Sequence[tuple[int, int]], cfg: CutEvalConfig) -> dict:
    """`{"n", "median_abs_ms", "within_ok"}` over the errors: how many scenes, the median absolute
    error of the 2n edges in milliseconds, and the share of those edges within `boundary_ok_s`.
    No error gives `n: 0` and `None` for the two numbers."""
    edges = [abs(value) for start_err, end_err in errors for value in (start_err, end_err)]
    if not edges:
        return {"n": 0, "median_abs_ms": None, "within_ok": None}
    ok_ms = cfg.boundary_ok_s * 1000
    within = sum(1 for edge in edges if edge <= ok_ms)
    return {
        "n": len(errors),
        "median_abs_ms": float(median(edges)),
        "within_ok": within / len(edges),
    }


def score_cut(
    scenes: Sequence[Scene], skips: Sequence[Span], cfg: CutEvalConfig, duration_ms: int
) -> dict:
    """The whole score of one cut against one category's scenes (`duration_ms` is the video's length)."""
    return {
        "recall": recall_weighted(scenes, skips, cfg),
        "worst_leak": worst_leak(scenes, skips, cfg),
        "precision": precision(scenes, skips, cfg),
        "collateral_s_per_hour": collateral_s_per_hour(scenes, skips, cfg, duration_ms),
        "boundary": boundary_summary(boundary_errors(scenes, skips, cfg), cfg),
    }
