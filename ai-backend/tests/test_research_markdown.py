"""Research entries as Markdown (`GET /v1/me/research/{id}.md`, `GET /v1/me/research/sessions/{id}.md`): the auth and
user scoping, the content of every block type (spoilers included), and that no secret or frame bytes leave the server.
Uses the research fixtures of `test_research.py`; no network."""

from __future__ import annotations

import json

from tests.conftest import OTHER_TOKEN, anon_client
from tests.test_research import (  # noqa: F401  (world is a fixture)
    DOC,
    GOOD,
    IMG_URL,
    PAGE_URL,
    VIDEO_A,
    ask,
    finished,
    with_tv,
    world,
)
from utubot.research import HERO_FRAME, proxied
from utubot.research_markdown import about_line, entry_markdown, session_markdown

MD = "text/markdown"
SPOILER = {"type": "spoiler", "warning": "The ending", "markdown": "The keeper is the father."}
DIRECT = {
    "spoken": "It is a bridge.",
    "blocks": [
        {"type": "text", "markdown": "Plain **text** [1]."},
        {"type": "heading", "text": "Facts"},
        {"type": "image", "url": IMG_URL, "caption": "The span", "source_url": PAGE_URL},
        {
            "type": "card",
            "title": "Harbour Bridge",
            "subtitle": "Sydney",
            "image": IMG_URL,
            "facts": [["Opened", "1932"]],
            "url": PAGE_URL,
        },
        {"type": "timeline", "items": [{"t": "1932", "label": "Opened"}]},
        {"type": "quote", "text": "A bridge.\nSecond line.", "source_url": PAGE_URL},
        {"type": "table", "columns": ["Fact", "Value"], "rows": [["Span", "503 m"]]},
        {"type": "video", "youtube_id": "aaaaaaaaaaa", "start_s": 12, "title": "Clip"},
        SPOILER,
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL, "site": "news.example"}]},
    ],
}
ENTRY = {
    "id": 1,
    "parent_id": None,
    "question": "Who built [this]?",
    "mode": "quick",
    "status": "done",
    "error": None,
    "created_at": 1_700_000_000.0,
    "answer": DIRECT,
    "about": {"text": 'Video "A"', "kind": "stale"},
}


def test_the_about_line_follows_the_page_wording():
    assert about_line({"text": "X", "kind": None}) == "About: X"
    assert about_line({"text": "X", "kind": "latest"}) == "About: X (latest the TV reported)"
    assert about_line({"text": "X", "kind": "stale"}).endswith("had not reported for a while)")
    assert about_line(None) == "" and about_line({"text": " "}) == ""


def test_every_block_type_is_rendered_as_markdown():
    md = entry_markdown(ENTRY)
    assert md.startswith("# Who built [this]?\n")
    assert "**Question:** Who built [this]?" in md
    assert "**Mode:** quick" in md and "**Time:** 2023-11-14 22:13 UTC" in md
    assert 'About: Video "A" (the TV had not reported for a while)' in md
    assert "Plain **text** [1]." in md
    assert "## Facts" in md
    assert f"[Picture: The span]({IMG_URL}) ([source]({PAGE_URL}))" in md
    assert "## Harbour Bridge" in md and "- **Opened:** 1932" in md
    assert f"[Open]({PAGE_URL})" in md
    assert "- **1932** Opened" in md
    assert "> A bridge.\n> Second line." in md
    assert "| Fact | Value |\n| --- | --- |\n| Span | 503 m |" in md
    assert "[Clip](https://www.youtube.com/watch?v=aaaaaaaaaaa&t=12s)" in md
    assert "**Spoiler:** The ending" in md and "> The keeper is the father." in md
    assert "## Sources\n1. [Story](" + PAGE_URL + ") (news.example)" in md


def test_a_spoiler_block_is_marked_and_quoted():
    md = entry_markdown({**ENTRY, "answer": {"blocks": [SPOILER]}})
    assert "**Spoiler:** The ending" in md
    assert "\n\n> The keeper is the father." in md
    assert "<details" not in md and "summary" not in md
    no_warning = entry_markdown(
        {**ENTRY, "answer": {"blocks": [{"type": "spoiler", "markdown": "Hidden."}]}}
    )
    assert "**Spoiler:**" in no_warning and "> Hidden." in no_warning


def test_a_document_is_the_article_with_its_hero_pictures_and_sources():
    answer = {**GOOD, "document": {**DOC, "hero_image": HERO_FRAME, "subtitle": "Short"}}
    entry = {**ENTRY, "answer": answer, "question": "q", "about": None}
    md = entry_markdown(entry)
    assert md.startswith("# The harbour bridge\n")
    assert "*Short*" in md
    assert f"[Picture](/v1/me/research/{entry['id']}/frame)" in md
    assert f"[Picture: The bridge]({IMG_URL})" in md
    assert "The bridge opened in 1932 [1]." in md
    assert "## Key facts" in md and "## Why it matters" in md
    assert "**Question:** q" in md and "About:" not in md
    assert "## Sources" in md


def test_a_failed_or_unfinished_entry_says_so_and_has_no_answer():
    failed = entry_markdown({**ENTRY, "status": "failed", "error": "boom", "answer": None})
    assert "**Failed:** boom" in failed and "Plain" not in failed
    working = entry_markdown({**ENTRY, "status": "working", "answer": None})
    assert "**Status:** working" in working


def test_markup_in_questions_is_escaped_where_it_is_a_link_label():
    md = entry_markdown(
        {
            **ENTRY,
            "answer": {
                "blocks": [
                    {"type": "links", "items": [{"title": "A]b", "url": PAGE_URL, "site": ""}]}
                ]
            },
        }
    )
    assert "[A\\]b](" in md


def test_a_session_lists_its_entries_in_order_with_follow_ups_nested():
    root = {**ENTRY, "id": 1, "question": "root", "parent_id": None}
    child = {
        **ENTRY,
        "id": 2,
        "question": "child",
        "parent_id": 1,
        "answer": None,
        "status": "failed",
        "error": "x",
    }
    other = {
        **ENTRY,
        "id": 3,
        "question": "later",
        "parent_id": None,
        "answer": None,
        "status": "queued",
    }
    md = session_markdown(
        {
            "title": "Video A",
            "subject_kind": "video",
            "subject_id": "aaaaaaaaaaa",
            "updated_at": 1_700_000_000.0,
        },
        [root, child, other],
    )
    assert md.startswith("# Video A\n")
    assert "**Video:** https://www.youtube.com/watch?v=aaaaaaaaaaa" in md
    assert "**Entries:** 3" in md
    assert md.index("# root") < md.index("## child") < md.index("# later")


def test_a_session_of_other_subjects_has_no_video_line():
    md = session_markdown(
        {"title": "Other", "subject_kind": "other", "subject_id": None, "updated_at": 0}, []
    )
    assert "**Video:**" not in md and "**Entries:** 0" in md


def test_an_unknown_block_type_is_skipped():
    md = entry_markdown(
        {
            **ENTRY,
            "answer": {
                "blocks": [
                    {"type": "text", "markdown": "Kept."},
                    {"type": "holofilm"},
                    {"type": "image"},
                ]
            },
        }
    )
    assert "Kept." in md and "holofilm" not in md


async def test_an_entry_is_exported_as_markdown_with_the_real_picture_addresses(env, world):
    await with_tv(env, VIDEO_A)
    task = await ask(env, "accurate: who built it?")
    await finished(env, task["id"])
    res = await env.client.get(f"/v1/me/research/{task['id']}.md")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith(MD)
    assert res.headers["cache-control"] == "no-store"
    body = res.text
    assert "The bridge opened in 1932 [1]." in body
    assert f"[Picture: The bridge]({IMG_URL})" in body
    assert proxied(IMG_URL) not in body
    assert "**Question:** accurate: who built it?" in body and "**Time:**" in body
    assert "About: " in body and "Sources" in body
    assert "stream_url" not in body and "secret" not in body.lower()
    assert "Bearer" not in body and "utb_" not in body


async def test_the_frame_is_a_link_and_its_bytes_are_never_in_the_export(env, world):
    await with_tv(env, VIDEO_A)
    world.replies = [json.dumps({**GOOD, "document": {**DOC, "hero_image": "frame"}})]
    task = await ask(env, "accurate: who is this?")
    await finished(env, task["id"])
    body = (await env.client.get(f"/v1/me/research/{task['id']}.md")).text
    assert f"/v1/me/research/{task['id']}/frame" in body
    assert "\x89PNG" not in body and "JPEG" not in body


async def test_a_session_is_exported_whole_in_order(env, world):
    await with_tv(env, VIDEO_A)
    root = await ask(env, "root question")
    await finished(env, root["id"])
    child = await ask(env, "branch question", parent_id=int(root["id"]))
    await finished(env, child["id"])
    res = await env.client.get(f"/v1/me/research/sessions/{root['session_id']}.md")
    assert res.status_code == 200 and res.headers["content-type"].startswith(MD)
    body = res.text
    assert body.startswith("# Video A\n")
    assert "**Entries:** 2" in body
    assert body.index("root question") < body.index("branch question")
    assert "https://www.youtube.com/watch?v=aaaaaaaaaaa" in body


async def test_markdown_routes_are_scoped_to_the_user_and_need_a_login(env, world):
    await with_tv(env, VIDEO_A)
    task = await ask(env, "quick: private")
    await finished(env, task["id"])
    session_id = (await env.client.get(f"/v1/me/research/{task['id']}")).json()["session_id"]
    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert (await other.get(f"/v1/me/research/{task['id']}.md")).status_code == 404
    assert (await other.get(f"/v1/me/research/sessions/{session_id}.md")).status_code == 404
    anon = anon_client(env)
    assert (await anon.get(f"/v1/me/research/{task['id']}.md")).status_code == 401
    assert (await anon.get(f"/v1/me/research/sessions/{session_id}.md")).status_code == 401


async def test_unknown_or_malformed_markdown_ids_are_404(env, world):
    assert (await env.client.get("/v1/me/research/99999.md")).status_code == 404
    assert (await env.client.get("/v1/me/research/abc.md")).status_code == 404
    assert (await env.client.get("/v1/me/research/sessions/99999.md")).status_code == 404
    assert (await env.client.get("/v1/me/research/sessions/x.md")).status_code == 404


async def test_the_md_suffix_is_text_and_the_plain_id_is_still_json(env, world):
    await with_tv(env, VIDEO_A)
    task = await ask(env, "quick: who?")
    await finished(env, task["id"])
    md = await env.client.get(f"/v1/me/research/{task['id']}.md")
    js = await env.client.get(f"/v1/me/research/{task['id']}")
    assert md.status_code == 200 and md.headers["content-type"].startswith(MD)
    assert js.status_code == 200 and js.headers["content-type"].startswith("application/json")
