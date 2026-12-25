"""Rollback safety: the revision before this one must run on the database this one leaves behind.

The backend only ever adds (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN`). A column added to an existing table must be nullable or have a
default, because older code inserts rows without naming it; a NOT NULL column without a default would make every such INSERT fail.
"""

from __future__ import annotations

import pytest

from utubot import db

ADDED_COLUMNS = {
    name: value
    for name, value in vars(db).items()
    if name.endswith("_COLUMNS") and isinstance(value, dict)
}


def test_added_columns_are_found():
    assert {"JOB_COLUMNS", "POLICY_COLUMNS", "TRANSCRIPT_COLUMNS", "CAPTION_COLUMNS"} <= set(
        ADDED_COLUMNS
    )


@pytest.mark.parametrize("group", sorted(ADDED_COLUMNS))
def test_every_added_column_is_nullable_or_has_a_default(group):
    for column, ddl in ADDED_COLUMNS[group].items():
        upper = ddl.upper()
        assert "NOT NULL" not in upper or "DEFAULT" in upper, (
            f"{group}.{column} is NOT NULL without a DEFAULT; an older revision could not insert into the table"
        )


def test_caption_tracks_gain_the_timing_columns_additively():
    assert db.CAPTION_COLUMNS["timing_version"] == "INTEGER"
    assert db.CAPTION_COLUMNS["timing"] == "TEXT"
    database = db.Database(":memory:")
    columns = {row["name"] for row in database.all("PRAGMA table_info(captions)")}
    assert {"job_id", "timing_version", "timing"} <= columns
    # a row written the way the previous revision does it (without the new columns) is accepted
    database.execute(
        "INSERT INTO captions(video_id,lang,label,speakers,vtt,created_at,job_id)"
        " VALUES('v','en','l',0,'WEBVTT',0,NULL)"
    )
    assert database.one("SELECT timing_version FROM captions")["timing_version"] is None
    database.close()


def test_an_old_device_tokens_table_gains_the_extension_version_additively(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE device_tokens(id TEXT PRIMARY KEY, user TEXT NOT NULL,"
        " token_sha256 TEXT NOT NULL UNIQUE, device TEXT NOT NULL, created_at REAL NOT NULL, last_used REAL)"
    )
    conn.execute(
        "INSERT INTO device_tokens(id,user,token_sha256,device,created_at) VALUES('d','u','h','TV',0)"
    )
    conn.commit()
    conn.close()
    database = db.Database(str(path))
    row = database.one("SELECT ext_version, ext_seen_at FROM device_tokens WHERE id='d'")
    assert row["ext_version"] == "" and row["ext_seen_at"] is None
    database.close()


def test_an_old_device_reports_table_gains_the_flavor_additively(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE device_reports(id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL,"
        " device_id TEXT NOT NULL DEFAULT '', device_name TEXT NOT NULL DEFAULT '', received_at REAL NOT NULL,"
        " app_version TEXT NOT NULL DEFAULT '', crashes INTEGER NOT NULL DEFAULT 0, anrs INTEGER NOT NULL DEFAULT 0,"
        " errors INTEGER NOT NULL DEFAULT 0, size INTEGER NOT NULL, body BLOB NOT NULL)"
    )
    conn.execute(
        "INSERT INTO device_reports(user,device_id,device_name,received_at,app_version,size,body)"
        " VALUES('owner','d','Phone',0,'0.3.6',2,'x')"
    )
    conn.commit()
    conn.close()
    database = db.Database(str(path))
    row = database.one("SELECT app_version, app_flavor FROM device_reports WHERE device_id='d'")
    assert row["app_version"] == "0.3.6" and row["app_flavor"] == ""
    database.close()


def test_the_subtitle_sync_tables_are_created_with_their_keys():
    database = db.Database(":memory:")
    evidence = {row["name"]: row for row in database.all("PRAGMA table_info(film_audio_evidence)")}
    assert evidence["file_key"]["pk"] == 1
    assert {"audio_lang", "evidence_json", "updated_ms"} <= set(evidence)
    sync = {row["name"]: row for row in database.all("PRAGMA table_info(film_subtitle_sync)")}
    assert sync["file_key"]["pk"] == 1 and sync["subtitle_sha"]["pk"] == 2
    assert {
        "verdict",
        "offset_ms",
        "scale",
        "confidence",
        "anchors",
        "windows",
        "median_error_ms",
        "updated_ms",
    } <= set(sync)
    database.close()


def test_an_old_database_gains_the_subtitle_sync_tables_additively(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE video_meta(video_id TEXT PRIMARY KEY, json TEXT NOT NULL, fetched_at REAL NOT NULL)"
    )
    conn.commit()
    conn.close()
    database = db.Database(str(path))
    tables = {
        row["name"] for row in database.all("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"film_audio_evidence", "film_subtitle_sync"} <= tables
    database.execute(
        "INSERT INTO film_audio_evidence(file_key, audio_lang, evidence_json, updated_ms)"
        " VALUES('rel:f1:9','','[]',0)"
    )
    database.execute(
        "INSERT INTO film_subtitle_sync(file_key, subtitle_sha, verdict, offset_ms, scale,"
        " confidence, anchors, windows, median_error_ms, updated_ms)"
        " VALUES('rel:f1:9','abc','shift',-2400,1.0,'high',12,2,0,0)"
    )
    row = database.one("SELECT verdict FROM film_subtitle_sync WHERE file_key='rel:f1:9'")
    assert row["verdict"] == "shift"
    database.close()


def test_an_old_cut_requests_table_gains_refetch_additively(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE cut_requests(id TEXT PRIMARY KEY, user TEXT NOT NULL, video_id TEXT NOT NULL,"
        " state TEXT NOT NULL DEFAULT 'building', created_at REAL NOT NULL DEFAULT 0)"
    )
    conn.execute("INSERT INTO cut_requests(id,user,video_id) VALUES('r','u','v')")
    conn.commit()
    conn.close()
    database = db.Database(str(path))
    assert database.one("SELECT refetch FROM cut_requests WHERE id='r'")["refetch"] == 0
    database.close()
