"""The optional parts table (UTB-1567): the probe, the config use and the health rows.

Every probe here is a fake `find_spec`: the table must never import the heavy modules, so the
tests stand in for lingua, trafilatura, PIL and faster_whisper being installed or not.
"""

from __future__ import annotations

from utubot import optional_parts
from utubot.config import ASR_KIND_FASTER_WHISPER, AsrEngineConfig, Config

PART = {part.name: part for part in optional_parts.PARTS}


def fake_find(absent: frozenset[str] = frozenset()):
    """A `find_spec` stand-in: the modules named in `absent` are not installed, the rest are."""

    def find(name: str):
        return None if name in absent else object()

    return find


class TestProbe:
    def test_every_part_is_missing_when_its_modules_are_gone(self):
        rows = optional_parts.missing(
            Config(),
            find_spec=fake_find(frozenset({"lingua", "trafilatura", "PIL", "faster_whisper"})),
        )
        assert {row.name for row in rows} == {"research", "watched", "asr"}

    def test_a_part_is_present_when_all_its_modules_are_found(self):
        assert optional_parts.missing(Config(), find_spec=fake_find()) == []

    def test_a_part_needs_every_one_of_its_modules(self):
        assert optional_parts.installed(PART["research"], fake_find(frozenset({"lingua"}))) is False
        assert (
            optional_parts.installed(PART["research"], fake_find(frozenset({"trafilatura"})))
            is False
        )

    def test_the_probe_only_asks_for_the_module_names(self):
        asked: list[str] = []

        def find(name: str):
            asked.append(name)
            return object()

        optional_parts.installed(PART["research"], find)
        assert asked == ["lingua", "trafilatura"]

    def test_a_probe_that_raises_counts_as_not_installed(self):
        def boom(name: str):
            raise ModuleNotFoundError(name)

        assert optional_parts.installed(PART["asr"], boom) is False


class TestUsed:
    def test_research_is_used_when_research_mode_is_on_or_a_search_endpoint_is_set(self):
        cfg = Config()
        assert optional_parts.used_and_missing(cfg, fake_find(frozenset({"lingua"}))) == []
        cfg.researchmode.enabled = True
        rows = optional_parts.used_and_missing(cfg, fake_find(frozenset({"lingua"})))
        assert [row.name for row in rows] == ["research"]
        other = Config()
        other.research.search_url = "http://searxng.example.com"
        rows = optional_parts.used_and_missing(other, fake_find(frozenset({"trafilatura"})))
        assert [row.name for row in rows] == ["research"]

    def test_watched_is_used_when_watch_along_or_a_picture_feature_is_on(self):
        cfg = Config()
        cfg.cuts.watched.enabled = False
        cfg.cuts.studio.enabled = False
        assert optional_parts.used_and_missing(cfg, fake_find(frozenset({"PIL"}))) == []
        cfg.watchalong.enabled = True
        rows = optional_parts.used_and_missing(cfg, fake_find(frozenset({"PIL"})))
        assert [row.name for row in rows] == ["watched"]
        defaults = Config()
        rows = optional_parts.used_and_missing(defaults, fake_find(frozenset({"PIL"})))
        assert [row.name for row in rows] == ["watched"]

    def test_asr_is_used_when_an_engine_of_the_chain_is_the_local_one(self):
        cfg = Config()
        assert optional_parts.used_and_missing(cfg, fake_find(frozenset({"faster_whisper"}))) == []
        cfg.captions.asr_backend = ASR_KIND_FASTER_WHISPER
        rows = optional_parts.used_and_missing(cfg, fake_find(frozenset({"faster_whisper"})))
        assert [row.name for row in rows] == ["asr"]
        chain = Config()
        chain.captions.asr_engines = [AsrEngineConfig(name="local", kind=ASR_KIND_FASTER_WHISPER)]
        rows = optional_parts.used_and_missing(chain, fake_find(frozenset({"faster_whisper"})))
        assert [row.name for row in rows] == ["asr"]


class TestHealthRows:
    def test_health_rows_carry_part_used_and_effect(self):
        cfg = Config()
        cfg.researchmode.enabled = True
        rows = optional_parts.health_rows(cfg, find_spec=fake_find(frozenset({"lingua"})))
        assert rows == [{"part": "research", "used": True, "effect": PART["research"].effect}]

    def test_a_missing_part_the_config_does_not_use_is_listed_with_used_false(self):
        cfg = Config()
        cfg.cuts.watched.enabled = False
        cfg.cuts.studio.enabled = False
        rows = optional_parts.health_rows(cfg, find_spec=fake_find(frozenset({"PIL"})))
        assert rows == [{"part": "watched", "used": False, "effect": PART["watched"].effect}]

    def test_every_row_names_a_plain_effect_and_an_installable_part(self):
        for part in optional_parts.PARTS:
            assert part.effect.strip()
            assert part.name in {"research", "watched", "asr"}
            assert part.modules
