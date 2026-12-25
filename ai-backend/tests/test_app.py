"""The health answer keeps its shape and lists the optional parts that are missing (UTB-1567).

The probes are faked here so the answer does not depend on what happens to be installed in the
test environment: the shape tests assert the keys, the part tests assert the rows.
"""

from __future__ import annotations

import importlib.util

PART_NAMES = {"research", "watched", "asr"}


def fake_find(absent=frozenset()):
    def find(name):
        return None if name in absent else object()

    return find


async def test_health_keeps_its_shape_and_gains_optional_missing(env, monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", fake_find())
    body = (await env.client.get("/v1/health")).json()
    assert body["ok"] is True
    assert body["version"] == env.svc.build.version
    assert body["commit"] == env.svc.build.commit[:7]
    assert "cache_schema" in body
    assert body["optional_missing"] == []


async def test_health_lists_a_missing_part_the_config_uses(env, monkeypatch):
    monkeypatch.setattr(
        importlib.util, "find_spec", fake_find(frozenset({"lingua", "trafilatura"}))
    )
    env.cfg.researchmode.enabled = True
    body = (await env.client.get("/v1/health")).json()
    rows = body["optional_missing"]
    assert [row["part"] for row in rows] == ["research"]
    assert rows[0]["used"] is True
    assert rows[0]["effect"].strip()


async def test_health_lists_a_missing_part_the_config_does_not_use(env, monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", fake_find(frozenset({"PIL"})))
    env.cfg.cuts.watched.enabled = False
    env.cfg.cuts.studio.enabled = False
    body = (await env.client.get("/v1/health")).json()
    rows = body["optional_missing"]
    assert [row["part"] for row in rows] == ["watched"]
    assert rows[0]["used"] is False


async def test_every_row_names_a_known_part(env, monkeypatch):
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        fake_find(frozenset({"lingua", "trafilatura", "PIL", "faster_whisper"})),
    )
    body = (await env.client.get("/v1/health")).json()
    rows = body["optional_missing"]
    assert {row["part"] for row in rows} == PART_NAMES
    for row in rows:
        assert set(row) == {"part", "used", "effect"}
        assert isinstance(row["used"], bool)
        assert row["effect"].strip()
