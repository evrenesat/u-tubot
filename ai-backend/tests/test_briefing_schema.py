"""Briefings (G1): the document schema, the validator's error paths, the store with its TTL, and the routes."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.conftest import OTHER_TOKEN, anon_client
from utubot.briefing import Briefing, BriefingInvalid, BriefingStore, check, problems
from utubot.cli import main
from utubot.config import BriefingConfig
from utubot.db import Database

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "briefing" / "demo.json"
QUICK_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "briefing" / "quick.json"
DAY = 86400.0
T0 = 1_800_000_000.0
SLOT = {
    "query": "lighthouse",
    "origin": "web",
    "credit": "Synthetic credit",
    "alt": "A lighthouse",
}
PAGE_FIELDS = {
    "cover": {"title": "Cover"},
    "text": {"body": "A short paragraph of synthetic text."},
    "quote": {"quote": "A synthetic quote.", "attribution": "Synthetic person"},
    "image": {"caption": "Caption", "slots": [SLOT]},
    "gallery": {"slots": [SLOT, SLOT]},
    "numbers": {"title": "Numbers", "items": [{"value": "3", "label": "things"}]},
    "timeline": {
        "title": "Years",
        "items": [{"when": "1900", "text": "First"}, {"when": "1950", "text": "Second"}],
    },
    "video": {
        "title": "Clip",
        "youtube_id": "SYNTHETIC01",
        "slots": [{**SLOT, "origin": "youtube"}],
    },
    "related": {"title": "Related", "items": [{"kind": "film", "title": "A film"}]},
    "sources": {"title": "Sources"},
}


def fixture_doc() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def doc_with(pages: list[dict], mode: str = "quick", **extra) -> dict:
    doc = {
        "id": "briefing-test",
        "title": "Synthetic briefing",
        "subject": "Synthetic subject",
        "language": "en",
        "mode": mode,
        "created_at": T0,
        "sources": [{"title": "Source", "url": "https://example.com/a"}],
        "pages": pages,
        **extra,
    }
    return doc


def page(kind: str, **over) -> dict:
    return {"type": kind, "animation": "fade", **PAGE_FIELDS[kind], **over}


def five_pages() -> list[dict]:
    return [page("cover"), page("text"), page("numbers"), page("timeline"), page("sources")]


def test_every_page_type_is_valid_in_a_document():
    pages = [page(kind) for kind in PAGE_FIELDS]
    assert problems(doc_with(pages, mode="accurate")) == []
    assert check(doc_with(pages, mode="accurate"))["pages"][0]["type"] == "cover"


@pytest.mark.parametrize("kind", list(PAGE_FIELDS))
def test_each_page_type_refuses_a_missing_required_field(kind):
    required = {
        "cover": "title",
        "text": "body",
        "quote": "quote",
        "image": "caption",
        "gallery": "slots",
        "numbers": "items",
        "timeline": "items",
        "video": "youtube_id",
        "related": "items",
        "sources": "title",
    }[kind]
    bad = page(kind)
    del bad[required]
    found = problems(doc_with([bad] + five_pages()[1:]))
    assert any(f"pages.0.{kind}.{required}" in f or f"pages.0.{required}" in f for f in found), (
        found
    )


def test_a_page_type_outside_the_closed_list_is_refused_with_its_path():
    found = problems(doc_with([{"type": "poster", "animation": "fade"}] + five_pages()[1:]))
    assert found and found[0].startswith("pages.0")


def test_unknown_field_on_a_page_is_refused():
    found = problems(doc_with([page("text", extra="x")] + five_pages()[1:]))
    assert any("pages.0.extra" in f for f in found), found


def test_animation_outside_the_closed_list_is_refused():
    found = problems(doc_with([page("cover", animation="spin")] + five_pages()[1:]))
    assert any(f.startswith("pages.0.animation") for f in found), found


@pytest.mark.parametrize(
    "animation", ["ken-burns", "parallax", "count-up", "timeline-reveal", "fade", "none"]
)
def test_every_listed_animation_is_accepted(animation):
    assert problems(doc_with([page("cover", animation=animation)] + five_pages()[1:])) == []


def test_text_budget_is_checked_in_characters():
    limit = 700
    ok = page("text", body="x" * limit)
    assert problems(doc_with([ok] + five_pages()[1:])) == []
    too_long = page("text", body="x" * (limit + 1))
    found = problems(doc_with([too_long] + five_pages()[1:]))
    assert any(f.startswith("pages.0.body") and "700" in f for f in found), found


def test_each_budget_has_its_own_limit():
    limits = {
        "cover": ("title", 80),
        "quote": ("quote", 300),
        "numbers": None,
        "sources": ("title", 120),
    }
    for kind, spec in limits.items():
        if spec is None:
            continue
        field, limit = spec
        over = page(kind, **{field: "x" * (limit + 1)})
        found = problems(doc_with([over] + five_pages()[1:]))
        assert any(f.startswith(f"pages.0.{field}") for f in found), (kind, found)


def test_voice_text_is_optional_and_budgeted():
    assert problems(doc_with([page("cover", voice_text="Hello.")] + five_pages()[1:])) == []
    found = problems(doc_with([page("cover", voice_text="x" * 601)] + five_pages()[1:]))
    assert any(f.startswith("pages.0.voice_text") for f in found), found


@pytest.mark.parametrize(
    "mode,count,ok",
    [
        ("quick", 5, True),
        ("quick", 4, False),
        ("quick", 6, False),
        ("accurate", 10, True),
        ("accurate", 9, False),
        ("deep", 20, True),
        ("deep", 19, False),
        ("deep", 21, False),
    ],
)
def test_page_count_follows_the_mode(mode, count, ok):
    pages = [page("text") for _ in range(count)]
    found = problems(doc_with(pages, mode=mode))
    assert (found == []) is ok, found
    if not ok:
        assert any(f.startswith("pages") for f in found), found


def test_unknown_asset_id_is_refused_with_its_path():
    pages = five_pages()
    pages[2] = page("image", caption="Caption", slots=[{**SLOT, "asset_id": "missing-one"}])
    found = problems(doc_with(pages, assets=["known-one"]))
    assert found == ["pages.2.slots.0.asset_id: 'missing-one' is not in assets"], found


def test_a_known_asset_id_is_accepted():
    pages = five_pages()
    pages[2] = page("image", caption="Caption", slots=[{**SLOT, "asset_id": "known-one"}])
    assert problems(doc_with(pages, assets=["known-one"])) == []


def test_duplicate_asset_ids_are_refused():
    found = problems(doc_with(five_pages(), assets=["same", "same"]))
    assert any(f.startswith("assets:") for f in found), found


def test_a_media_slot_needs_its_fields_and_a_listed_origin():
    pages = five_pages()
    pages[2] = page("image", caption="C", slots=[{"query": "q", "origin": "stock", "credit": "c"}])
    found = problems(doc_with(pages))
    assert any(f.startswith("pages.2.slots.0.origin") for f in found), found
    assert any(f.startswith("pages.2.slots.0.alt") for f in found), found


def test_a_bad_slot_on_the_second_page_names_pages_1_slots_0_field():
    raw = fixture_doc()
    raw["pages"][1] = {
        "type": "image",
        "animation": "fade",
        "caption": "Caption",
        "slots": [{"query": "q", "origin": "web", "credit": "c"}],
    }
    found = problems(raw)
    assert any(problem.startswith("pages.1.slots.0.alt:") for problem in found), found


def test_a_video_slot_must_come_from_youtube():
    pages = five_pages()
    pages[2] = page("video", title="Clip", youtube_id="SYNTHETIC01", slots=[SLOT])
    found = problems(doc_with(pages))
    assert "pages.2.slots.0.origin: a video page's slot must be youtube" in found, found


def test_a_youtube_id_must_have_eleven_characters():
    pages = five_pages()
    pages[2] = page(
        "video", title="Clip", youtube_id="short", slots=[{**SLOT, "origin": "youtube"}]
    )
    found = problems(doc_with(pages))
    assert any(f.startswith("pages.2.youtube_id") for f in found), found


def test_a_related_video_needs_an_id_and_a_film_does_not():
    pages = five_pages()
    pages[4] = page("related", title="Related", items=[{"kind": "video", "title": "Missing id"}])
    found = problems(doc_with(pages))
    assert any("pages.4.items.0.youtube_id" in f for f in found), found
    pages[4] = page("related", title="Related", items=[{"kind": "film", "title": "A film"}])
    assert problems(doc_with(pages)) == []


def test_a_sources_page_needs_sources():
    doc = doc_with(five_pages(), sources=[])
    found = problems(doc)
    assert any(f.startswith("pages.4") and "sources" in f for f in found), found


def test_html_in_text_is_refused():
    found = problems(doc_with([page("text", body="Hello <script>x</script>")] + five_pages()[1:]))
    assert any(f.startswith("pages.0.body") and "HTML" in f for f in found), found


def test_markup_in_text_is_refused_even_without_a_closing_tag():
    for markup in ("<script", "</a>", "<b>x</b>"):
        found = problems(doc_with([page("text", body=markup)] + five_pages()[1:]))
        assert any(
            f.startswith("pages.0.body:") and "must not contain HTML or markup" in f for f in found
        ), found


def test_markup_in_a_source_url_is_refused():
    for url in (
        "https://example.org/<b>x</b>",
        "https://example.org/<script",
        "https://example.org/</a>",
    ):
        raw = fixture_doc()
        raw["sources"][0]["url"] = url
        found = problems(raw)
        assert any(
            problem.startswith("sources.0.url:") and "must not contain HTML or markup" in problem
            for problem in found
        ), found
        with pytest.raises(BriefingInvalid):
            check(raw)


def test_markup_in_a_title_is_refused():
    raw = fixture_doc()
    raw["title"] = "The <b>Glass</b> Tide"
    found = problems(raw)
    assert any(
        problem.startswith("title:") and "must not contain HTML or markup" in problem
        for problem in found
    ), found

    raw = fixture_doc()
    raw["pages"][1]["title"] = "What <script"
    found = problems(raw)
    assert any(
        problem.startswith("pages.1.title:") and "must not contain HTML or markup" in problem
        for problem in found
    ), found


def test_text_fields_are_stripped():
    raw = doc_with(five_pages())
    raw["title"] = "  Synthetic briefing  "
    assert check(raw)["title"] == "Synthetic briefing"


def test_a_generated_slot_credit_must_start_with_generated():
    pages = five_pages()
    pages[2] = page(
        "image",
        caption="Caption",
        slots=[{**SLOT, "origin": "generated", "credit": "An illustration"}],
    )
    found = problems(doc_with(pages))
    assert (
        "pages.2.slots.0.credit: a generated slot's credit must start with 'Generated'" in found
    ), found

    pages[2]["slots"][0]["credit"] = "Generated illustration"
    assert problems(doc_with(pages)) == []


def test_every_cross_check_refuses_an_edited_fixture():
    cases = [
        (
            "mode page count",
            lambda raw: raw.__setitem__("mode", "quick"),
            "pages: a quick briefing has 5 pages, not 10",
        ),
        (
            "unique assets",
            lambda raw: raw["assets"].append(raw["assets"][0]),
            "assets: asset ids must be unique",
        ),
        (
            "slot asset id in assets",
            lambda raw: raw["pages"][3]["slots"][0].__setitem__("asset_id", "missing-one"),
            "pages.3.slots.0.asset_id: 'missing-one' is not in assets",
        ),
        (
            "video slot origin",
            lambda raw: raw["pages"][7]["slots"][0].__setitem__("origin", "web"),
            "pages.7.slots.0.origin: a video page's slot must be youtube",
        ),
        (
            "generated credit",
            lambda raw: raw["pages"][3]["slots"][0].update(
                origin="generated", credit="An illustration"
            ),
            "pages.3.slots.0.credit: a generated slot's credit must start with 'Generated'",
        ),
        (
            "related video id",
            lambda raw: raw["pages"][8]["items"][0].__setitem__("youtube_id", None),
            "pages.8.items.0.youtube_id: a video item needs youtube_id",
        ),
        (
            "sources page sources",
            lambda raw: raw.__setitem__("sources", []),
            "pages.9: a sources page needs sources",
        ),
    ]
    for name, edit, expected in cases:
        raw = fixture_doc()
        edit(raw)
        found = problems(raw)
        assert expected in found, (name, found)


def test_a_source_url_must_be_web():
    doc = doc_with(five_pages(), sources=[{"title": "Local", "url": "file:///etc/passwd"}])
    found = problems(doc)
    assert any(f.startswith("sources.0.url") for f in found), found


def test_unknown_top_level_field_is_refused():
    found = problems(doc_with(five_pages(), stray=True))
    assert any(f.startswith("stray") for f in found), found


def test_the_root_error_path_is_the_document():
    found = problems(None)
    assert found
    assert found[0].startswith("(document):")


def test_check_returns_the_document_and_raises_with_every_problem():
    assert check(doc_with(five_pages()))["id"] == "briefing-test"
    with pytest.raises(BriefingInvalid) as caught:
        check(doc_with([page("cover", animation="spin")] + five_pages()[1:], mode="deep"))
    assert caught.value.problems == [
        "pages.0.animation: Input should be 'ken-burns', 'parallax', 'count-up', 'timeline-reveal', 'fade' or 'none'"
    ]


def test_fixture_validates_and_has_every_page_type():
    doc = fixture_doc()
    assert problems(doc) == []
    assert {p["type"] for p in doc["pages"]} == set(PAGE_FIELDS)


def test_quick_fixture_validates():
    doc = json.loads(QUICK_FIXTURE.read_text(encoding="utf-8"))
    assert problems(doc) == []
    assert check(doc)["mode"] == "quick"


def test_fixture_media_is_stored_under_fixtures():
    doc = fixture_doc()
    root = FIXTURE.parent
    for asset in doc["assets"]:
        assert (root / "assets" / f"{asset}.jpg").is_file(), asset


def test_briefing_check_cli_exit_codes(tmp_path, capsys):
    assert main(["briefing-check", str(FIXTURE)]) == 0
    assert "valid, 10 pages" in capsys.readouterr().out

    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(doc_with([page("cover", animation="spin")] + five_pages()[1:])), encoding="utf-8"
    )
    assert main(["briefing-check", str(bad)]) == 1
    assert "pages.0.animation" in capsys.readouterr().out

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert main(["briefing-check", str(broken)]) == 2


def make_store(env, now: float) -> BriefingStore:
    return BriefingStore(BriefingConfig(keep_days=30), env.svc.db, clock=lambda: now)


def test_ttl_keeps_a_briefing_for_30_days_and_prunes_at_31(env):
    store = make_store(env, T0)
    store.save("owner", doc_with(five_pages(), id="ttl-briefing"))

    assert make_store(env, T0 + 29 * DAY).get("owner", "ttl-briefing") is not None
    assert make_store(env, T0 + 31 * DAY).get("owner", "ttl-briefing") is None


def test_prune_removes_only_the_old_rows(env):
    make_store(env, T0).save("owner", doc_with(five_pages(), id="old-briefing"))
    later = make_store(env, T0 + 31 * DAY)
    later.save("owner", doc_with(five_pages(), id="new-briefing"))

    assert [b["id"] for b in later.list("owner")] == ["new-briefing"]
    assert later.get("owner", "old-briefing") is None


def test_store_is_per_user(env):
    store = make_store(env, T0)
    store.save("owner", doc_with(five_pages(), id="owner-briefing"))
    assert store.get("partner", "owner-briefing") is None


async def test_get_returns_the_document_for_its_owner(env):
    env.svc.briefings.save("owner", doc_with(five_pages(), id="route-briefing"))
    got = await env.client.get("/v1/me/briefings/route-briefing")
    assert got.status_code == 200, got.text
    assert got.json()["id"] == "route-briefing"
    assert got.json()["pages"][0]["type"] == "cover"


async def test_another_user_gets_404_for_a_briefing(env):
    env.svc.briefings.save("owner", doc_with(five_pages(), id="private-briefing"))
    other = await env.client.get(
        "/v1/me/briefings/private-briefing", headers={"Authorization": f"Bearer {OTHER_TOKEN}"}
    )
    assert other.status_code == 404


async def test_list_shows_only_the_users_briefings(env):
    env.svc.briefings.save("owner", doc_with(five_pages(), id="mine-briefing"))
    env.svc.briefings.save("partner", doc_with(five_pages(), id="theirs-briefing"))

    listed = await env.client.get("/v1/me/briefings")
    assert listed.status_code == 200, listed.text
    ids = [b["id"] for b in listed.json()["briefings"]]
    assert ids == ["mine-briefing"]
    assert listed.json()["briefings"][0]["page_count"] == 5


async def test_a_missing_briefing_is_404(env):
    got = await env.client.get("/v1/me/briefings/does-not-exist")
    assert got.status_code == 404


def test_briefing_table_has_user_key_and_created_column(tmp_path):
    db = Database(tmp_path / "briefing.db")
    cols = {row["name"] for row in db.all("PRAGMA table_info(briefings)")}
    assert {"user", "id", "json", "created_at"} <= cols
    db.close()


def test_stored_document_is_the_checked_one(env):
    store = make_store(env, T0)
    raw = copy.deepcopy(doc_with(five_pages(), id="stored-briefing"))
    saved = store.save("owner", raw)
    assert store.get("owner", "stored-briefing") == saved


def test_the_published_json_schema_is_the_code():
    schema = Path(__file__).resolve().parents[2] / "ai" / "briefing.schema.json"
    assert json.loads(schema.read_text(encoding="utf-8")) == Briefing.model_json_schema()


async def test_the_asset_route_serves_the_cached_picture_bytes_for_its_owner(env):
    jpeg = b"\xff\xd8\xff" + b"\x00" * 40
    env.svc.briefings.save("owner", doc_with(five_pages(), id="asset-route", assets=["asset-one"]))
    env.svc.db.execute(
        "INSERT INTO briefing_assets(id,mime,width,height,bytes,origin,credit,license,page_url,data,"
        "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        [
            "asset-one",
            "image/jpeg",
            800,
            600,
            len(jpeg),
            "commons",
            "Jane",
            "CC0",
            "",
            jpeg,
            env.svc.briefing_assets.clock(),
        ],
    )
    got = await env.client.get("/v1/me/briefings/asset-route/assets/asset-one")
    assert got.status_code == 200, got.text
    assert got.content == jpeg
    assert got.headers["content-type"] == "image/jpeg"


async def test_the_asset_route_refuses_an_asset_not_listed_in_the_briefing(env):
    jpeg = b"\xff\xd8\xff" + b"\x00" * 40
    env.svc.briefings.save("owner", doc_with(five_pages(), id="asset-route"))
    env.svc.db.execute(
        "INSERT INTO briefing_assets(id,mime,width,height,bytes,origin,credit,license,page_url,data,"
        "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        [
            "asset-one",
            "image/jpeg",
            800,
            600,
            len(jpeg),
            "commons",
            "Jane",
            "CC0",
            "",
            jpeg,
            env.svc.briefing_assets.clock(),
        ],
    )
    got = await env.client.get("/v1/me/briefings/asset-route/assets/asset-one")
    assert got.status_code == 404


async def test_the_asset_route_is_per_user_and_refuses_a_missing_briefing(env):
    jpeg = b"\xff\xd8\xff" + b"\x00" * 40
    env.svc.briefings.save("owner", doc_with(five_pages(), id="asset-route", assets=["asset-one"]))
    env.svc.db.execute(
        "INSERT INTO briefing_assets(id,mime,width,height,bytes,origin,credit,license,page_url,data,"
        "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        [
            "asset-one",
            "image/jpeg",
            800,
            600,
            len(jpeg),
            "commons",
            "Jane",
            "CC0",
            "",
            jpeg,
            env.svc.briefing_assets.clock(),
        ],
    )
    other = await env.client.get(
        "/v1/me/briefings/asset-route/assets/asset-one",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert other.status_code == 404
    missing = await env.client.get("/v1/me/briefings/no-briefing/assets/asset-one")
    assert missing.status_code == 404
    invalid = await env.client.get("/v1/me/briefings/asset-route/assets/bad!id")
    assert invalid.status_code == 400
    anon = await anon_client(env).get("/v1/me/briefings/asset-route/assets/asset-one")
    assert anon.status_code in (401, 403)
