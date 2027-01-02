"""Reading sites of the research pipeline: the additive table, the admin endpoints and the recording
after a successful or refused page read. No network: the research pipeline uses the mock world."""

from __future__ import annotations

import sqlite3

import httpx
import pytest

from tests.conftest import anon_client
from tests.test_research import PAGE_URL, World, ask, finished
from utubot import db
from utubot.research import (
    READING_SITE_OK,
    READING_SITE_SIGN_IN,
    mark_reading_site,
    reading_sites,
    record_reading_site,
)


def test_reading_sites_table_is_created_with_its_columns():
    database = db.Database(":memory:")
    columns = {row["name"]: row for row in database.all("PRAGMA table_info(reading_sites)")}
    assert {"url", "site_name", "visit_count", "last_read_at", "sign_in_status"} <= set(columns)
    assert columns["url"]["pk"] == 1
    database.execute("INSERT INTO reading_sites(url) VALUES('https://news.example/story')")
    row = database.one(
        "SELECT site_name, visit_count, last_read_at, sign_in_status FROM reading_sites"
    )
    assert row["site_name"] == ""
    assert row["visit_count"] == 0
    assert row["last_read_at"] is None
    assert row["sign_in_status"] == "unknown"
    database.close()


def test_an_old_database_gains_reading_sites_additively(tmp_path):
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
    assert "reading_sites" in tables
    database.execute("INSERT INTO reading_sites(url) VALUES('https://news.example/story')")
    assert database.one("SELECT COUNT(*) AS n FROM reading_sites")["n"] == 1
    database.close()


def test_mark_reading_site_updates_count_and_time():
    database = db.Database(":memory:")
    record_reading_site(
        database,
        PAGE_URL,
        "news.example",
        clock=100.0,
        read=True,
    )
    before = reading_sites(database)[0]
    assert before["url"] == PAGE_URL
    assert before["site_name"] == "news.example"
    assert before["visit_count"] == 1
    assert before["last_read_at"] == 100.0
    assert before["sign_in_status"] == READING_SITE_OK
    after = mark_reading_site(database, PAGE_URL, clock=200.0)
    assert after["visit_count"] == 2
    assert after["last_read_at"] == 200.0
    assert after["sign_in_status"] == READING_SITE_OK
    assert mark_reading_site(database, "https://new.example/page", clock=300.0) == {
        "url": "https://new.example/page",
        "site_name": "new.example",
        "visit_count": 1,
        "last_read_at": 300.0,
        "sign_in_status": "unknown",
    }
    database.close()


def test_mark_reading_site_upserts_when_another_request_inserts_the_url(monkeypatch):
    database = db.Database(":memory:")
    real_execute = database.execute
    inserted = []

    def execute(sql, params=()):
        if sql.startswith("INSERT INTO reading_sites") and not inserted:
            inserted.append(True)
            real_execute(
                "INSERT INTO reading_sites(url,site_name,visit_count,last_read_at,sign_in_status)"
                " VALUES(?,?,?,?,?)",
                [params[0], "news.example", 1, 100.0, READING_SITE_OK],
            )
        real_execute(sql, params)

    monkeypatch.setattr(database, "execute", execute)
    site = mark_reading_site(database, PAGE_URL, clock=200.0)
    assert site["visit_count"] == 2
    assert site["last_read_at"] == 200.0
    assert site["site_name"] == "news.example"
    assert site["sign_in_status"] == READING_SITE_OK
    database.close()


def test_a_refused_site_is_marked_as_needing_a_sign_in():
    database = db.Database(":memory:")
    record_reading_site(
        database,
        "https://members.example/a",
        "members.example",
        clock=100.0,
        read=False,
        sign_in_status=READING_SITE_SIGN_IN,
    )
    site = reading_sites(database)[0]
    assert site["sign_in_status"] == READING_SITE_SIGN_IN
    assert site["visit_count"] == 0
    assert site["last_read_at"] is None
    database.close()


@pytest.fixture
def world(env, monkeypatch):
    return World(env, monkeypatch)


async def test_the_admin_endpoints_list_and_mark_reading_sites(env):
    env.svc.db.execute(
        "INSERT INTO reading_sites(url,site_name,visit_count,last_read_at,sign_in_status)"
        " VALUES(?,?,?,?,?)",
        [PAGE_URL, "news.example", 1, 100.0, READING_SITE_OK],
    )
    listed = await env.client.get("/v1/admin/reading-sites")
    assert listed.status_code == 200
    assert listed.json() == {
        "sites": [
            {
                "url": PAGE_URL,
                "site_name": "news.example",
                "visit_count": 1,
                "last_read_at": 100.0,
                "sign_in_status": READING_SITE_OK,
            }
        ]
    }
    alias = await env.client.get("/admin/reading-sites")
    assert alias.status_code == 200 and alias.json() == listed.json()

    marked = await env.client.post(
        "/v1/admin/reading-sites/" + PAGE_URL.replace("/", "%2F") + "/mark-read"
    )
    assert marked.status_code == 200
    body = marked.json()
    assert body["url"] == PAGE_URL
    assert body["visit_count"] == 2
    assert body["last_read_at"] > 100.0
    assert body["sign_in_status"] == READING_SITE_OK
    raw = await env.client.post(f"/admin/reading-sites/{PAGE_URL}/mark-read")
    assert raw.status_code == 200 and raw.json()["visit_count"] == 3

    other = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": "Bearer utb_othertoken"},
    )
    assert (await other.get("/v1/admin/reading-sites")).status_code == 403
    assert (await other.post(f"/v1/admin/reading-sites/{PAGE_URL}/mark-read")).status_code == 403
    await other.aclose()

    anon = anon_client(env)
    assert (await anon.get("/v1/admin/reading-sites")).status_code == 401
    assert (await anon.get("/admin/reading-sites")).status_code == 401
    assert (await anon.post(f"/v1/admin/reading-sites/{PAGE_URL}/mark-read")).status_code == 401
    assert (await anon.post(f"/admin/reading-sites/{PAGE_URL}/mark-read")).status_code == 401
    await anon.aclose()


async def test_the_pipeline_records_a_site_after_a_successful_page_read(env, world):
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    site = env.svc.db.one(
        "SELECT url, site_name, visit_count, last_read_at, sign_in_status"
        " FROM reading_sites WHERE url=?",
        [PAGE_URL],
    )
    assert site is not None
    assert site["site_name"] == "news.example"
    assert site["visit_count"] == 1
    assert site["last_read_at"] is not None
    assert site["sign_in_status"] == READING_SITE_OK


async def test_the_pipeline_records_a_refused_site_as_needing_a_sign_in(env, world):
    world.search_results = [
        {"url": "https://members.example/a", "title": "Members", "content": "x"},
        {"url": PAGE_URL, "title": "Story", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    refused = env.svc.db.one(
        "SELECT site_name, visit_count, last_read_at, sign_in_status"
        " FROM reading_sites WHERE url=?",
        ["https://members.example/a"],
    )
    assert refused is not None
    assert refused["site_name"] == "members.example"
    assert refused["visit_count"] == 0
    assert refused["last_read_at"] is None
    assert refused["sign_in_status"] == READING_SITE_SIGN_IN


def test_the_reading_sites_admin_page_is_linked_and_served():
    from pathlib import Path

    web = Path(__file__).parent.parent / "src" / "utubot" / "web"
    text = (web / "ui" / "js" / "pages" / "admin.js").read_text()
    assert "#/admin/reading-sites" in text and "reading-sites" in text
    page = (web / "ui" / "js" / "pages" / "readingsites.js").read_text()
    assert "/v1/admin/reading-sites" in page and "mark-read" in page
    assert "innerHTML" not in page and "eval(" not in page
