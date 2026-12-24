"""Personas: the three ready ones, the form's checks, versions and undo, and the routes."""

from __future__ import annotations

from tests.conftest import OTHER_TOKEN, anon_client
from tests.wa_helpers import cfg, stage  # noqa: F401
from utubot.config import Config
from utubot.watchalong.prompts import TRAIT_WORDS, render_traits

FORM = {
    "name": "Rex",
    "category": "coach",
    "description": "A loud sports coach",
    "system_prompt": "You are Rex, a loud coach.",
    "traits": {"humor": 70, "skepticism": 20, "expertise": ["sport"], "catchphrases": ["Go go go"]},
    "voice_id": "Hugo",
    "research": {"per_hour": 2, "fact_check": True},
    "talkativeness": 80,
    "cooldown_s": 45,
    "language": "en",
    "depth": "listen",
    "strategy": "live",
    "frame_s": 60,
}


async def test_three_ready_personas_exist_for_each_user_from_the_start(env):
    res = await env.client.get("/v1/me/personas")
    items = res.json()["items"]
    assert [p["slug"] for p in items] == ["mira", "gus", "pip"]
    assert all(p["builtin"] and p["version"] == 1 for p in items)
    assert (
        items[1]["research"] == {"per_hour": 6, "fact_check": True}
        and items[2]["talkativeness"] == 20
    )
    assert res.json()["voices"][:2] == ["Bella", "Jasper"]
    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert len((await other.get("/v1/me/personas")).json()["items"]) == 3


async def test_a_new_persona_is_created_found_and_filtered(env):
    made = await env.client.post("/v1/me/personas", json=FORM)
    assert made.status_code == 201
    body = made.json()
    assert (
        body["slug"] == "rex"
        and body["voice_id"] == "Hugo"
        and body["version"] == 1
        and not body["builtin"]
    )
    assert (await env.client.get(f"/v1/me/personas/{body['id']}")).json()["name"] == "Rex"
    assert (await env.client.get("/v1/me/personas/rex")).json()["id"] == body["id"]
    again = await env.client.post("/v1/me/personas", json=FORM)
    assert again.json()["slug"] == "rex-2"
    listed = (await env.client.get("/v1/me/personas", params={"q": "coach"})).json()["items"]
    assert [p["slug"] for p in listed] == ["rex", "rex-2"]
    assert [
        p["slug"]
        for p in (await env.client.get("/v1/me/personas", params={"category": "critic"})).json()[
            "items"
        ]
    ] == ["gus"]


async def test_the_form_is_checked_field_by_field(env):
    bad = [
        ({}, "name is required"),
        ({"name": "x"}, "system_prompt is required"),
        ({**FORM, "name": "x" * 50}, "name is longer"),
        ({**FORM, "traits": {"humor": 101}}, "trait humor"),
        ({**FORM, "traits": {"wit": 5}}, "unknown trait"),
        ({**FORM, "traits": {"expertise": ["a"] * 9}}, "at most 5"),
        ({**FORM, "voice_id": "Nobody"}, "built-in voices"),
        ({**FORM, "talkativeness": 120}, "talkativeness"),
        ({**FORM, "cooldown_s": -1}, "cooldown_s"),
        ({**FORM, "language": "english please"}, "language code"),
        ({**FORM, "depth": "next_to_me"}, "later version"),
        ({**FORM, "depth": "deep"}, "listen or glance"),
        ({**FORM, "strategy": "magic"}, "strategy"),
        ({**FORM, "frame_s": 2}, "frame_s"),
        ({**FORM, "research": {"per_hour": 999}}, "research per_hour"),
        ({**FORM, "roles": {"mouth": "x"}}, "roles are"),
        ({**FORM, "roles": {"talker": "bad alias"}}, "model name"),
        ({**FORM, "colour": "red"}, "unknown field"),
    ]
    for body, text in bad:
        res = await env.client.post("/v1/me/personas", json=body)
        assert res.status_code == 400 and text in res.json()["error"], (body, res.text)
    assert (await env.client.post("/v1/me/personas", content=b"nope")).status_code == 400


async def test_every_change_is_a_version_and_undo_appends_the_earlier_body(env):
    pid = (await env.client.post("/v1/me/personas", json=FORM)).json()["id"]
    edited = await env.client.put(
        f"/v1/me/personas/{pid}", json={"traits": {"humor": 10}, "talkativeness": 30}
    )
    assert edited.json()["version"] == 2 and edited.json()["traits"] == {"humor": 10}
    same = await env.client.put(f"/v1/me/personas/{pid}", json={"talkativeness": 30})
    assert same.json()["version"] == 2  # nothing changed: no new version
    versions = (await env.client.get(f"/v1/me/personas/{pid}/versions")).json()["items"]
    assert [v["version"] for v in versions] == [2, 1] and "traits" in versions[0]["summary"]
    assert versions[1]["body"]["talkativeness"] == 80
    back = await env.client.post(f"/v1/me/personas/{pid}/versions/1/restore")
    assert back.json()["version"] == 3 and back.json()["talkativeness"] == 80
    assert (await env.client.get(f"/v1/me/personas/{pid}/versions")).json()["items"][0][
        "summary"
    ] == "Restored version 1"
    assert (await env.client.post(f"/v1/me/personas/{pid}/versions/9/restore")).status_code == 404


async def test_a_ready_persona_can_be_edited_and_archived_but_not_made_again(env):
    edited = await env.client.put("/v1/me/personas/mira", json={"talkativeness": 10})
    assert edited.json()["talkativeness"] == 10 and edited.json()["builtin"] is True
    assert (await env.client.delete("/v1/me/personas/mira")).status_code == 204
    assert [p["slug"] for p in (await env.client.get("/v1/me/personas")).json()["items"]] == [
        "gus",
        "pip",
    ]
    assert (
        await env.client.put("/v1/me/personas/nobody", json={"talkativeness": 1})
    ).status_code == 404
    assert (await env.client.delete("/v1/me/personas/nobody")).status_code == 404


async def test_personas_belong_to_their_user(env):
    pid = (await env.client.post("/v1/me/personas", json=FORM)).json()["id"]
    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert (await other.get(f"/v1/me/personas/{pid}")).status_code == 404
    assert (await other.put(f"/v1/me/personas/{pid}", json={"talkativeness": 1})).status_code == 404


async def test_the_number_of_personas_is_limited(env):
    env.svc.cfg.watchalong.personas_max = 4
    assert (await env.client.post("/v1/me/personas", json=FORM)).status_code == 201
    assert (await env.client.post("/v1/me/personas", json=FORM)).status_code == 400


def test_traits_become_words_in_the_prompt_by_code():
    text = render_traits(
        {
            "humor": 90,
            "skepticism": 10,
            "warmth": 50,
            "formality": 0,
            "expertise": ["film"],
            "catchphrases": ["well"],
        }
    )
    assert (
        "humor: very funny" in text
        and "skepticism: very trusting" in text
        and "warmth: neutral" in text
    )
    assert "formality: very casual" in text and "you know about film" in text and "well" in text
    assert render_traits({}) == ""
    assert render_traits({"humor": 100}) == "Your manner: humor: very funny."


def test_trait_words_have_five_steps():
    for trait, words in TRAIT_WORDS.items():
        assert len(words) == 5
        for value in (0, 19):
            assert f"{trait}: {words[0]}" in render_traits({trait: value}), (trait, value)
        assert f"{trait}: {words[1]}" in render_traits({trait: 20}), trait
        for value in (99, 100):
            assert f"{trait}: {words[-1]}" in render_traits({trait: value}), (trait, value)


async def test_the_system_text_names_the_persona(env, stage):
    from tests.wa_helpers import VIDEO, captions, talk

    captions(env, VIDEO, talk(0, 40, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    assert "Your name is Mira." in stage.session().system_text()
    await env.client.put("/v1/me/personas/mira", json={"name": "Mira Two"})
    await stage.play(10)
    assert "Your name is Mira Two." in stage.session().system_text()


async def test_a_persona_edit_during_a_session_starts_a_new_epoch_with_the_new_prompt(env, stage):
    from tests.wa_helpers import VIDEO, captions, talk

    captions(env, VIDEO, talk(0, 40, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(20)
    before = stage.session().prefix.epoch
    await env.client.put(
        "/v1/me/personas/mira", json={"system_prompt": "You are Mira, now very brief."}
    )
    await stage.play(30)
    assert (
        stage.session().prefix.epoch == before + 1
        and "now very brief" in stage.session().prefix.system
    )
    assert stage.session().persona_version == 2


def test_the_watch_along_config_has_no_personal_host_and_is_off_by_default():
    wa = Config().watchalong
    assert wa.enabled is False and wa.provider == ""
    assert (
        wa.roles.talker == "watch-talk"
        and wa.roles.watcher == "watch-vision"
        and wa.roles.planner == "watch-plan"
    )
    assert abs(wa.shares.watcher + wa.shares.planner + wa.shares.talker - 1.0) < 1e-9
    dump = wa.model_dump_json()
    assert "192.168" not in dump and "tail" not in dump and "http" not in dump
