"""Server settings: `[research]` read and changed without editing config.toml; admin only; audited; the file stays the base.

See `ai/CONTRACT.md` ("Server settings") and `ai/settings/server_schema.json`.
"""

from __future__ import annotations

import json

import pytest

from tests.conftest import OTHER_TOKEN, TOKEN
from utubot import server_settings as ss
from utubot.config import Config, ResearchConfig
from utubot.db import Database
from utubot.server_settings import ServerSettings, ServerSettingsError


def schema_fields() -> set[str]:
    return {s["field"] for s in ss.default_schema()["settings"]}


def test_every_research_field_has_a_schema_entry_or_is_a_secret_pointer():
    excluded = {"tts_key_file", "browser_token_env", "tmdb_key_env"}
    assert set(ResearchConfig.model_fields) - schema_fields() == excluded


def test_no_schema_entry_names_a_field_that_does_not_exist():
    assert schema_fields() <= set(ResearchConfig.model_fields)


def test_no_schema_entry_is_a_secret_or_a_path():
    for s in ss.default_schema()["settings"]:
        assert s["field"] not in {"tts_key_file", "browser_token_env", "tmdb_key_env"}
        assert "key" not in s["field"].split("_")
        assert s["type"] != "secret"


def test_every_default_is_the_code_default():
    defaults = ResearchConfig()
    for s in ss.default_schema()["settings"]:
        assert getattr(defaults, s["field"]) == s["default"], s["key"]


def test_every_schema_entry_has_help_text_and_a_group():
    doc = ss.default_schema()
    groups = {g["id"] for g in doc["groups"]}
    for s in doc["settings"]:
        assert 10 <= len(s["description"]) <= 200, s["key"]
        assert s["group"] in groups, s["key"]
        assert s["apply"] in ("live", "restart"), s["key"]


def test_restart_keys_are_the_ones_bound_at_construction_or_unused_by_the_server():
    restart = {s["field"] for s in ss.default_schema()["settings"] if s["apply"] == "restart"}
    assert restart == {"workers", "image_cache_mb", "browser_mcp_url", "browser_gateway_url"}


def test_the_schema_checks_its_own_types():
    base = {
        "key": "research.search_results",
        "section": "research",
        "field": "search_results",
        "group": "research_search",
        "type": "int",
        "default": 1,
        "min": 1,
        "max": 5,
        "apply": "live",
        "title": "T",
        "description": "Some help text here for the key.",
    }
    doc = {
        "schema_version": 1,
        "groups": [{"id": "research_search", "title": "x", "order": 1}],
        "settings": [base],
    }
    ss.validate(doc)
    bad = dict(base, default=9)
    with pytest.raises(ServerSettingsError, match="default"):
        ss.validate({**doc, "settings": [bad]})
    with pytest.raises(ServerSettingsError, match="not a \\[research\\] field"):
        ss.validate(
            {**doc, "settings": [dict(base, field="tts_key_file", key="research.tts_key_file")]}
        )


@pytest.mark.parametrize(
    "setting, value, ok",
    [
        ({"type": "int", "min": 1, "max": 5}, 3, True),
        ({"type": "int", "min": 1, "max": 5}, 0, False),
        ({"type": "int", "min": 1, "max": 5}, 2.5, False),
        ({"type": "int", "min": 1, "max": 5}, True, False),
        ({"type": "bool"}, "yes", False),
        ({"type": "string", "max_len": 5}, "abcdef", False),
        ({"type": "list", "max_items": 2, "max_len": 4}, ["a", "b", "c"], False),
        ({"type": "list_float", "min": -1, "max": 1, "max_items": 3}, [0.5, 2], False),
        ({"type": "map", "max_items": 2, "max_len": 5}, {"en": 1}, False),
    ],
)
def test_bad_values_are_refused(setting, value, ok):
    setting = dict(setting)
    if ok:
        ss.check(setting, value)
    else:
        with pytest.raises(ServerSettingsError):
            ss.check(setting, value)


@pytest.fixture
def overlay(cfg, tmp_path):
    db = Database(str(tmp_path / "ss.sqlite"))
    svc = ServerSettings(cfg, db, clock=lambda: 1000.0)
    yield svc
    db.close()


def test_the_file_value_is_the_base_until_an_overlay_is_set(cfg, tmp_path):
    cfg.research.search_results = 3
    svc = ServerSettings(cfg, Database(str(tmp_path / "base.sqlite")))
    svc.apply()
    assert cfg.research.search_results == 3


def test_overlay_wins_over_the_file_after_a_restart(cfg, tmp_path):
    db = Database(str(tmp_path / "ss.sqlite"))
    ServerSettings(cfg, db).change({"research.search_results": 9}, by="owner", token_id="t")
    fresh = Config()
    fresh.research.search_results = 3
    ServerSettings(fresh, db).apply()
    assert fresh.research.search_results == 9
    db.close()


def test_a_live_change_replaces_the_config_object(cfg, overlay):
    before = cfg.research
    overlay.change({"research.read_pages": 1}, by="owner", token_id="t")
    assert cfg.research is not before
    assert cfg.research.read_pages == 1
    assert before.read_pages == 3


def test_a_restart_key_is_saved_and_marked_not_applied(cfg, overlay):
    doc = overlay.change({"research.workers": 5}, by="owner", token_id="t")
    item = next(i for i in doc["settings"] if i["key"] == "research.workers")
    assert item["value"] == 5
    assert item["restart_needed"] is True
    assert doc["restart_needed"] is True


def test_a_live_key_never_needs_a_restart(cfg, overlay):
    doc = overlay.change({"research.read_pages": 1}, by="owner", token_id="t")
    assert doc["restart_needed"] is False


def test_a_value_out_of_range_is_refused_and_nothing_is_written(cfg, overlay):
    with pytest.raises(ServerSettingsError, match="read_pages"):
        overlay.change({"research.read_pages": -2}, by="owner", token_id="t")
    assert overlay.overlay() == {}
    assert cfg.research.read_pages == 3


def test_an_unknown_key_is_refused(cfg, overlay):
    with pytest.raises(ServerSettingsError, match="unknown setting"):
        overlay.change({"research.tts_key_file": "/x"}, by="owner", token_id="t")
    with pytest.raises(ServerSettingsError, match="unknown setting"):
        overlay.change({"llm.providers": 1}, by="owner", token_id="t")


def test_a_batch_is_all_or_nothing(cfg, overlay):
    with pytest.raises(ServerSettingsError):
        overlay.change(
            {"research.read_pages": 2, "research.read_concurrency": 0}, by="owner", token_id="t"
        )
    assert overlay.overlay() == {}
    assert cfg.research.read_pages == 3


def test_the_change_is_audited_with_the_token_id(cfg, overlay):
    overlay.change({"research.read_pages": 2}, by="owner", token_id="tok-1")
    row = overlay.db.one("SELECT * FROM server_settings_audit")
    assert row["key"] == "research.read_pages"
    assert json.loads(row["old_json"]) == 3
    assert json.loads(row["new_json"]) == 2
    assert row["by_user"] == "owner"
    assert row["token_id"] == "tok-1"
    assert row["at"] == 1000.0


def test_the_audit_keeps_the_raw_token_out_of_the_store(cfg, overlay):
    overlay.change({"research.read_pages": 2}, by="owner", token_id="tok-1")
    rows = overlay.db.all("SELECT * FROM server_settings_audit")
    assert all("utb_" not in str(dict(r)) for r in rows)


def test_history_is_newest_first(cfg, overlay):
    overlay.change({"research.read_pages": 2}, by="owner", token_id="t")
    overlay.change({"research.read_pages": 4}, by="owner", token_id="t")
    history = overlay.history()
    assert [h["new"] for h in history] == [4, 2]


def test_a_stored_value_that_no_longer_fits_is_skipped_and_named_not_applied(cfg, tmp_path):
    db = Database(str(tmp_path / "ss.sqlite"))
    db.execute(
        "INSERT INTO server_settings(key,json,changed_at,changed_by) VALUES(?,?,?,?)",
        ("research.read_pages", json.dumps(-7), 1.0, "owner"),
    )
    db.execute(
        "INSERT INTO server_settings(key,json,changed_at,changed_by) VALUES(?,?,?,?)",
        ("research.search_results", json.dumps(9), 1.0, "owner"),
    )
    svc = ServerSettings(cfg, db)
    svc.apply()
    assert cfg.research.read_pages == 3
    assert cfg.research.search_results == 9
    by = {i["key"]: i for i in svc.document()["settings"]}
    assert by["research.read_pages"]["from"] == "config"
    assert by["research.read_pages"]["note"]
    assert by["research.search_results"]["note"] is None
    db.close()


def test_a_bad_stored_row_does_not_stop_the_backend_booting(cfg, tmp_path):
    db = Database(str(tmp_path / "boot.sqlite"))
    db.execute(
        "INSERT INTO server_settings(key,json,changed_at,changed_by) VALUES(?,?,?,?)",
        ("research.read_concurrency", json.dumps("many"), 1.0, "owner"),
    )
    ServerSettings(cfg, db).apply()
    assert cfg.research.read_concurrency == 3
    db.close()


def test_the_document_names_every_key_and_its_source(cfg, overlay):
    overlay.change({"research.read_pages": 2}, by="owner", token_id="t")
    doc = overlay.document()
    assert len(doc["settings"]) == len(ss.default_schema()["settings"])
    by = {i["key"]: i for i in doc["settings"]}
    assert by["research.read_pages"]["from"] == "overlay"
    assert by["research.search_results"]["from"] == "config"
    assert all("secret" not in i["key"] for i in doc["settings"])


def test_the_secret_fields_are_not_in_the_document(cfg, overlay):
    doc = json.dumps(overlay.document())
    assert "tts_key_file" not in doc
    assert "browser_token_env" not in doc


def test_the_server_tables_are_additive(tmp_path):
    db = Database(str(tmp_path / "t.sqlite"))
    columns = {r["name"] for r in db.all("PRAGMA table_info(server_settings_audit)")}
    assert {"key", "old_json", "new_json", "by_user", "token_id", "at"} <= columns
    db.close()


@pytest.fixture
def admin_env(env):
    return env


async def test_the_admin_route_returns_the_document(admin_env):
    r = await admin_env.client.get("/v1/admin/server-settings")
    assert r.status_code == 200
    body = r.json()
    assert any(i["key"] == "research.read_pages" for i in body["settings"])
    assert body["restart_needed"] is False


async def test_a_non_admin_is_refused_read_and_write(admin_env):
    headers = {"Authorization": f"Bearer {OTHER_TOKEN}"}
    r = await admin_env.client.get("/v1/admin/server-settings", headers=headers)
    assert r.status_code == 403
    r = await admin_env.client.put(
        "/v1/admin/server-settings", json={"settings": {"research.read_pages": 1}}, headers=headers
    )
    assert r.status_code == 403
    assert admin_env.svc.server_settings.overlay() == {}
    assert admin_env.cfg.research.read_pages == 3


async def test_an_admin_change_is_live_and_audited(admin_env):
    headers = {"Authorization": f"Bearer {TOKEN}"}
    r = await admin_env.client.put(
        "/v1/admin/server-settings", json={"settings": {"research.read_pages": 1}}, headers=headers
    )
    assert r.status_code == 200
    assert r.json()["restart_needed"] is False
    assert admin_env.svc.research.cfg.research.read_pages == 1
    row = admin_env.svc.db.one("SELECT * FROM server_settings_audit")
    assert row["by_user"] == "owner"
    assert row["token_id"] != TOKEN


async def test_a_bad_value_is_a_400_with_the_key_named(admin_env):
    r = await admin_env.client.put(
        "/v1/admin/server-settings", json={"settings": {"research.read_pages": -1}}
    )
    assert r.status_code == 400
    assert "research.read_pages" in r.json()["error"]


async def test_the_history_route_is_admin_only(admin_env):
    r = await admin_env.client.get(
        "/v1/admin/server-settings/history", headers={"Authorization": f"Bearer {OTHER_TOKEN}"}
    )
    assert r.status_code == 403
    r = await admin_env.client.get("/v1/admin/server-settings/history")
    assert r.status_code == 200


def test_null_removes_the_overlay_and_the_file_value_applies_again(cfg, tmp_path):
    cfg.research.search_results = 3
    svc = ServerSettings(cfg, Database(str(tmp_path / "reset.sqlite")), clock=lambda: 1.0)
    svc.apply()
    svc.change({"research.search_results": 9}, by="owner", token_id="t")
    assert cfg.research.search_results == 9
    svc.change({"research.search_results": None}, by="owner", token_id="t")
    assert cfg.research.search_results == 3
    assert svc.overlay() == {}
    assert svc.document()["settings"][0]["key"] == "research.search_url"
    rows = svc.db.all("SELECT new_json FROM server_settings_audit ORDER BY id")
    assert [json.loads(r["new_json"]) for r in rows] == [9, None]


def test_a_batch_is_validated_as_one_configuration(cfg, overlay):
    overlay.change({"research.read_pages": 2}, by="owner", token_id="t")
    doc = overlay.change(
        {"research.read_concurrency": 1, "research.read_pages": 4}, by="owner", token_id="t"
    )
    assert {i["key"]: i["value"] for i in doc["settings"]}["research.read_pages"] == 4
    assert cfg.research.read_pages == 4


def test_a_restart_key_reset_clears_the_restart_flag(cfg, overlay):
    overlay.change({"research.workers": 5}, by="owner", token_id="t")
    doc = overlay.change({"research.workers": None}, by="owner", token_id="t")
    assert doc["restart_needed"] is False


def test_a_restart_key_stored_before_boot_is_not_flagged_after_a_restart(cfg, tmp_path):
    db = Database(str(tmp_path / "restart.sqlite"))
    ServerSettings(cfg, db).change({"research.workers": 5}, by="owner", token_id="t")
    fresh = Config()
    svc = ServerSettings(fresh, db)
    svc.apply()
    assert fresh.research.workers == 5
    assert svc.document()["restart_needed"] is False
    db.close()


def test_a_failing_transaction_leaves_the_config_and_the_overlay_unchanged(
    cfg, overlay, monkeypatch
):
    from contextlib import contextmanager

    @contextmanager
    def failing():
        raise RuntimeError("disk full")
        yield

    monkeypatch.setattr(overlay.db, "transaction", failing)
    with pytest.raises(RuntimeError, match="disk full"):
        overlay.change({"research.read_pages": 1}, by="owner", token_id="t")
    assert cfg.research.read_pages == 3
    assert overlay.active == {}
    assert overlay.overlay() == {}


def test_min_len_is_enforced_for_strings(cfg, overlay):
    with pytest.raises(ServerSettingsError, match="too short"):
        overlay.change({"research.answer_default_lang": "e"}, by="owner", token_id="t")
    assert cfg.research.answer_default_lang == "en"
