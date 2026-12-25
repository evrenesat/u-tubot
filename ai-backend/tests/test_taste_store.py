"""The taste store: ``TasteService`` reads the user's own records, stores the profile and keeps the switch."""

from __future__ import annotations

import json
import sqlite3

import pytest

from tests.test_taste_profile import MOVIE_A, NOW, fixture_inputs
from utubot.app import create_app
from utubot.auth import hash_token
from utubot.config import Config, UserConfig, UserPolicy
from utubot.db import Database
from utubot.taste_profile import TasteService

TOKEN = "utb_testtoken"


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


def service(db, now=NOW / 1000) -> TasteService:
    return TasteService(Config(), db, None, clock=lambda: now)


def seed(db, user="alice") -> None:
    """Real rows through the stores the server writes, so the compute reads what production reads."""
    from utubot.film_progress import FilmProgress, clean_item
    from utubot.film_states import FilmStates

    items = [clean_item(dict(raw), NOW + 1000) for raw in fixture_inputs().progress]
    FilmProgress(db).put_many(user, items, NOW + 1000)
    db.execute(
        "INSERT INTO films_library(user, json, synced_at) VALUES(?,?,?)",
        [user, json.dumps({"items": fixture_inputs().stremio}), NOW / 1000],
    )
    states = FilmStates(db)
    for entry in fixture_inputs().states:
        states.set(
            user,
            entry["title_id"],
            entry["state"],
            bool(entry["value"]),
            at_ms=entry["changed_ms"],
            now_ms=NOW + 1000,
        )


class TestTasteStore:
    def test_recompute_stores_profile_and_brief(self, db):
        svc = service(db)
        seed(db)
        stored = svc.recompute("alice")
        assert stored["version"] == 1
        assert 0 < len(stored["brief"]) <= svc.tcfg.brief_max_chars
        rows = db.one(
            "SELECT COUNT(*) AS n FROM film_progress WHERE user=? AND removed=0", ["alice"]
        )
        assert stored["source_counts"]["progress"] == rows["n"] > 0
        assert svc.stored("alice") == stored

    def test_exclusions_are_kept_per_user(self, db):
        svc = service(db)
        svc.set_exclusions("alice", "title", [MOVIE_A, MOVIE_A])
        svc.set_exclusions("alice", "channel", ["UC123"])
        assert svc.exclusions("alice") == {"title": [MOVIE_A], "channel": ["UC123"]}
        assert svc.exclusions("bob") == {"title": [], "channel": []}

    def test_an_excluded_title_leaves_the_stored_profile(self, db):
        svc = service(db)
        seed(db)
        svc.set_exclusions("alice", "title", [MOVIE_A])
        stored = svc.recompute("alice")
        liked = [row["title_id"] for row in stored["profile"]["liked"]]
        assert MOVIE_A not in liked

    def test_clear_forgets_the_profile(self, db):
        svc = service(db)
        seed(db)
        svc.recompute("alice")
        svc.clear("alice")
        assert svc.stored("alice") is None

    def test_the_switch_off_gives_no_brief(self, db):
        svc = service(db)
        seed(db)
        svc.recompute("alice")
        svc.set_enabled("alice", False)
        assert svc.enabled("alice") is False
        assert svc.stored("alice") is not None

    def test_a_user_with_no_switch_row_has_it_on(self, db):
        svc = service(db)
        assert svc.enabled("alice") is True

    def test_the_profile_is_never_logged_in_full(self, db, caplog):
        svc = service(db)
        seed(db)
        with caplog.at_level("INFO"):
            svc.recompute("alice")
        text = " ".join(record.getMessage() for record in caplog.records)
        assert "taste profile recomputed" in text
        assert "Action One" not in text
        assert "Series One" not in text

    def test_a_user_with_no_data_gets_an_empty_stored_profile(self, db):
        svc = service(db)
        stored = svc.recompute("nobody")
        assert stored is not None
        assert svc.stored("nobody") == stored
        assert sum(stored["source_counts"].values()) == 0

    def test_due_is_true_with_no_profile_and_after_max_age_only(self, db):
        svc = service(db)
        seed(db)
        assert svc.due("alice") is True
        svc.recompute("alice")
        assert svc.due("alice", NOW / 1000) is False
        later = NOW / 1000 + svc.tcfg.max_age_s + 1
        assert svc.due("alice", later) is True

    def test_recompute_due_recomputes_only_due_users(self, db):
        svc = service(db)
        seed(db)
        assert svc.recompute_due(NOW / 1000) == 1
        assert svc.recompute_due(NOW / 1000) == 0
        later = NOW / 1000 + svc.tcfg.max_age_s + 1
        assert svc.recompute_due(later) == 1

    def test_an_old_database_gets_the_taste_tables_and_columns(self, tmp_path):
        path = tmp_path / "old.db"
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE taste_title_meta(title_id TEXT PRIMARY KEY,"
            " genres TEXT NOT NULL DEFAULT '[]', year INTEGER, runtime_min INTEGER,"
            " updated_ms INTEGER NOT NULL DEFAULT 0)"
        )
        conn.commit()
        conn.close()
        database = Database(path)
        try:
            columns = {row["name"] for row in database.all("PRAGMA table_info(taste_title_meta)")}
            assert {"languages", "cast_names", "type"} <= columns
            tables = {
                row["name"]
                for row in database.all("SELECT name FROM sqlite_master WHERE type='table'")
            }
            assert {
                "taste_profiles",
                "taste_exclusions",
                "taste_prefs",
                "taste_meta_state",
            } <= tables
            database.execute(
                "INSERT INTO taste_profiles(user,computed_at,version,source_counts,profile,brief)"
                " VALUES('u',0,1,'{}','{}','')"
            )
            assert database.one("SELECT user FROM taste_profiles WHERE user='u'")["user"] == "u"
        finally:
            database.close()

    def test_the_services_object_has_a_taste_service(self, tmp_path):
        cfg = Config()
        cfg.youtube.offline = True
        cfg.server.data_dir = str(tmp_path / "data")
        cfg.security.scrypt_n = 2**10
        cfg.users = [
            UserConfig(
                name="owner", token_sha256=hash_token(TOKEN), admin=True, policy=UserPolicy()
            )
        ]
        app = create_app(cfg)
        assert isinstance(app.state.svc.taste, TasteService)
        app.state.svc.db.close()
