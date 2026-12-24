"""The optional parts of the install: which extra each one needs, the plain words of what does not
work without it, and whether the server's config uses it (UTB-1567). `/v1/health` lists the missing
ones as `optional_missing`, the admin page shows them, and the train's deploy check goes red for a
missing part the config uses — a part that is absent is never skipped in silence. The probe is
`importlib.util.find_spec` only: the heavy modules (lingua, trafilatura, PIL, faster_whisper) are
never imported here, so the health answer stays fast."""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .config import ASR_KIND_FASTER_WHISPER, Config

FindSpec = Callable[[str], Any]


@dataclass(frozen=True)
class OptionalPart:
    """One optional extra: the modules that mark it installed, the plain words of what does not work
    without it, and the config question that says whether the server uses the feature."""

    name: str
    modules: tuple[str, ...]
    effect: str
    used_by_config: Callable[[Config], bool]


def _research_used(cfg: Config) -> bool:
    """Research mode reads pages (trafilatura); the phone research pipeline runs with its search
    endpoint set, and lingua then judges the language of the typed question."""
    return bool(cfg.researchmode.enabled) or bool(cfg.research.search_url)


def _watched_used(cfg: Config) -> bool:
    """Watch along and the picture features (watched cuts, the studio's thumbnails) need Pillow."""
    return bool(cfg.watchalong.enabled or cfg.cuts.watched.enabled or cfg.cuts.studio.enabled)


def _asr_used(cfg: Config) -> bool:
    """An engine of the captions chain is the local one (faster-whisper)."""
    return any(engine.kind == ASR_KIND_FASTER_WHISPER for engine in cfg.captions.engines())


PARTS: tuple[OptionalPart, ...] = (
    OptionalPart(
        name="research",
        modules=("lingua", "trafilatura"),
        effect="The language of a typed question is not recognised and research mode reads no web page.",
        used_by_config=_research_used,
    ),
    OptionalPart(
        name="watched",
        modules=("PIL",),
        effect="Watched cuts cannot run, so watch along gets no scene descriptions and the studio keeps no thumbnails.",
        used_by_config=_watched_used,
    ),
    OptionalPart(
        name="asr",
        modules=("faster_whisper",),
        effect="The local speech-to-text engine cannot run, so videos without captions get no transcript.",
        used_by_config=_asr_used,
    ),
)


def installed(part: OptionalPart, find_spec: FindSpec | None = None) -> bool:
    """Whether every module of the part can be found. `find_spec` never imports the module; a probe
    that raises (or names nothing) counts as not installed."""
    probe = find_spec if find_spec is not None else importlib.util.find_spec
    for module in part.modules:
        try:
            if probe(module) is None:
                return False
        except (ImportError, ValueError):
            return False
    return True


def missing(cfg: Config, find_spec: FindSpec | None = None) -> list[OptionalPart]:
    """The parts whose modules are not installed, whether the config uses them or not."""
    return [part for part in PARTS if not installed(part, find_spec)]


def used_and_missing(cfg: Config, find_spec: FindSpec | None = None) -> list[OptionalPart]:
    """The missing parts the server's config uses: these break something the owner asked for."""
    return [part for part in missing(cfg, find_spec) if part.used_by_config(cfg)]


def health_rows(cfg: Config, find_spec: FindSpec | None = None) -> list[dict[str, Any]]:
    """The `optional_missing` field of `/v1/health`: every missing part, used or not, in table order.
    `used` says whether the config uses the part; `effect` the plain words of what does not work."""
    return [
        {"part": part.name, "used": bool(part.used_by_config(cfg)), "effect": part.effect}
        for part in missing(cfg, find_spec)
    ]
