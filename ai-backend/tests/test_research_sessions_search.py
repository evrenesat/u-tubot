"""Research sessions search: the `q` parameter of GET /v1/me/research/sessions filters by question text."""

from __future__ import annotations

import pytest

from tests.conftest import anon_client


@pytest.fixture
async def sessions_with_questions(env):
    """Create sessions with various questions for testing search."""
    db = env.svc.db

    session1 = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','video','abc123','video:abc123','Video A',NULL,1700000000.0,1700000000.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','How was the bridge built?','accurate','done','{}','k1',1700000000.0,1700000000.0,?)",
        [session1],
    )

    session2 = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','video','def456','video:def456','Video B',NULL,1700000100.0,1700000100.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','Who built the tunnel?','accurate','done','{}','k2',1700000100.0,1700000100.0,?)",
        [session2],
    )

    session3 = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','film','xyz789','film:xyz789','Film C',NULL,1700000200.0,1700000200.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','Tell me about the bridge scene','accurate','done','{}','k3',1700000200.0,1700000200.0,?)",
        [session3],
    )

    session4 = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','other',NULL,'other:2025-12-01','Other questions',NULL,1700000300.0,1700000300.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','What is 50% of something?','accurate','done','{}','k4',1700000300.0,1700000300.0,?)",
        [session4],
    )

    return {
        "bridge_video": session1,
        "tunnel_video": session2,
        "bridge_film": session3,
        "percent_other": session4,
    }


async def test_search_returns_only_matching_sessions(env, sessions_with_questions):
    """A search for 'bridge' returns only sessions with questions containing 'bridge'."""
    result = await env.client.get("/v1/me/research/sessions?q=bridge")
    assert result.status_code == 200
    items = result.json()["items"]

    assert len(items) == 2
    titles = {item["title"] for item in items}
    assert titles == {"Video A", "Film C"}


async def test_the_wildcards_are_literal(env, sessions_with_questions):
    """A search for '50%' matches only questions containing the literal string '50%', not all questions."""
    result = await env.client.get("/v1/me/research/sessions?q=50%25")
    assert result.status_code == 200
    items = result.json()["items"]

    assert len(items) == 1
    assert items[0]["title"] == "Other questions"


async def test_search_is_case_insensitive(env, sessions_with_questions):
    """A search for 'BRIDGE' matches questions with 'bridge' in any case."""
    result = await env.client.get("/v1/me/research/sessions?q=BRIDGE")
    assert result.status_code == 200
    items = result.json()["items"]

    assert len(items) == 2
    titles = {item["title"] for item in items}
    assert titles == {"Video A", "Film C"}


async def test_blank_query_means_no_filter(env, sessions_with_questions):
    """A blank or whitespace-only query returns all sessions."""
    result_blank = await env.client.get("/v1/me/research/sessions?q=")
    assert result_blank.status_code == 200
    assert len(result_blank.json()["items"]) == 4

    result_whitespace = await env.client.get("/v1/me/research/sessions?q=%20%20%20")
    assert result_whitespace.status_code == 200
    assert len(result_whitespace.json()["items"]) == 4


async def test_search_with_pagination(env, sessions_with_questions):
    """Search works with the before cursor for pagination."""
    page1 = await env.client.get("/v1/me/research/sessions?q=bridge&limit=1")
    assert page1.status_code == 200
    items1 = page1.json()["items"]
    assert len(items1) == 1

    next_cursor = page1.json()["next"]
    assert next_cursor is not None

    page2 = await env.client.get(f"/v1/me/research/sessions?q=bridge&limit=1&before={next_cursor}")
    assert page2.status_code == 200
    items2 = page2.json()["items"]
    assert len(items2) == 1

    all_titles = {items1[0]["title"], items2[0]["title"]}
    assert all_titles == {"Video A", "Film C"}


async def test_a_padded_query_is_stripped(env):
    """A query with surrounding whitespace finds the same sessions as the trimmed term."""
    db = env.svc.db

    session = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','video','pad1','video:pad1','Padded',NULL,1700000000.0,1700000000.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','Bridge construction overview','accurate','done','{}','kp',1700000000.0,1700000000.0,?)",
        [session],
    )

    for query in ("bridge", "%20bridge%20"):
        result = await env.client.get(f"/v1/me/research/sessions?q={query}")
        assert result.status_code == 200
        assert [item["title"] for item in result.json()["items"]] == ["Padded"]


async def test_search_is_user_scoped(env, sessions_with_questions):
    """A search only returns the current user's sessions; anonymous requests are rejected."""
    db = env.svc.db
    partner_session = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('partner','video','p1','video:p1','Partner video',NULL,1700000400.0,1700000400.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('partner','How was the bridge built?','accurate','done','{}','k5',1700000400.0,1700000400.0,?)",
        [partner_session],
    )

    result = await env.client.get("/v1/me/research/sessions?q=bridge")
    assert result.status_code == 200
    titles = {item["title"] for item in result.json()["items"]}
    assert titles == {"Video A", "Film C"}

    other_client = anon_client(env)

    result = await other_client.get("/v1/me/research/sessions?q=bridge")
    assert result.status_code == 401

    await other_client.aclose()


async def test_too_long_search_is_400(env):
    """A query over SEARCH_MAX_CHARS is rejected with 400 (the app's validation handler returns 400, not 422)."""
    long_query = "x" * 201
    result = await env.client.get(f"/v1/me/research/sessions?q={long_query}")
    assert result.status_code == 400


async def test_search_preserves_ordering(env, sessions_with_questions):
    """Search results are ordered by updated_at descending, same as without search."""
    result = await env.client.get("/v1/me/research/sessions")
    assert result.status_code == 200
    all_items = result.json()["items"]

    result_filtered = await env.client.get("/v1/me/research/sessions?q=bridge")
    assert result_filtered.status_code == 200
    filtered_items = result_filtered.json()["items"]

    all_ids = [item["id"] for item in all_items]
    filtered_ids = [item["id"] for item in filtered_items]

    filtered_positions = [all_ids.index(id) for id in filtered_ids]
    assert filtered_positions == sorted(filtered_positions)


async def test_search_with_underscore_is_literal(env):
    """A search for 'test_case' matches only questions with literal 'test_case', not 'testXcase'."""
    db = env.svc.db

    session1 = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','video','v1','video:v1','Video 1',NULL,1700000000.0,1700000000.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','What is test_case?','accurate','done','{}','k1',1700000000.0,1700000000.0,?)",
        [session1],
    )

    session2 = db.execute_id(
        "INSERT INTO research_sessions(user,subject_kind,subject_id,subject_key,title,thumbnail,created_at,updated_at)"
        " VALUES('owner','video','v2','video:v2','Video 2',NULL,1700000100.0,1700000100.0)"
    )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at,session_id)"
        " VALUES('owner','What is testXcase?','accurate','done','{}','k2',1700000100.0,1700000100.0,?)",
        [session2],
    )

    result = await env.client.get("/v1/me/research/sessions?q=test_case")
    assert result.status_code == 200
    items = result.json()["items"]

    assert len(items) == 1
    assert items[0]["title"] == "Video 1"
