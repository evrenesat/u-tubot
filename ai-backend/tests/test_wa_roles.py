"""Engine roles: the resolution order, the one-step switch, the local-only rule and the Engines card numbers."""

from __future__ import annotations

from tests.conftest import OTHER_TOKEN
from tests.wa_helpers import HIGH, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.roles import Roles


async def running(env, stage, **body):
    captions(env, VIDEO, talk(0, 120, step=6, length=2))
    await stage.tv(position=0)
    return await stage.start(depth="listen", strategy="live", **body)


async def test_a_role_switch_is_effective_on_the_next_call(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await running(env, stage)
    await stage.play(30)
    assert {c.model for c in stage.script.of("decision")} == {"watch-talk"}
    res = await env.client.put(
        "/v1/me/watch/roles/talker",
        json={"alias": "fast-small", "scope": "session", "confirm": True},
    )
    assert res.status_code == 200
    talker = next(r for r in res.json()["roles"] if r["role"] == "talker")
    assert (
        talker["alias"] == "fast-small"
        and talker["source"] == "session"
        and talker["default"] == "watch-talk"
    )
    await env.client.post("/v1/me/watch/ask", json={"text": "Hey", "source": "text"})
    await stage.wa.settle()
    assert stage.script.of("answer")[-1].model == "fast-small"
    assert stage.script.of("answer")[-1].feature == "watch_talk"
    reset = await env.client.put(
        "/v1/me/watch/roles/talker", json={"alias": "", "scope": "session", "confirm": True}
    )
    assert next(r for r in reset.json()["roles"] if r["role"] == "talker")["alias"] == "watch-talk"


async def test_resolution_order_session_then_persona_then_server_then_config(env, stage):
    await running(env, stage)
    roles = env.svc.watchalong.deps.roles
    session = stage.session()
    assert roles.resolve("watcher").source == "default"
    assert roles.resolve("watcher").alias == "watch-vision"
    await env.client.put(
        "/v1/me/watch/roles/watcher", json={"alias": "srv-eye", "scope": "server", "confirm": True}
    )
    assert (
        roles.resolve("watcher").alias == "srv-eye" and roles.resolve("watcher").source == "server"
    )
    await env.client.put(
        "/v1/me/watch/roles/watcher",
        json={"alias": "persona-eye", "scope": "persona", "confirm": True},
    )
    await stage.wa.tick_all()  # the session picks up the new persona version on its next tick
    assert roles.resolve("watcher", None, session.persona["roles"]).source == "persona"
    await env.client.put(
        "/v1/me/watch/roles/watcher",
        json={"alias": "session-eye", "scope": "session", "confirm": True},
    )
    resolved = roles.resolve("watcher", session.roles, session.persona["roles"])
    assert (resolved.alias, resolved.source) == ("session-eye", "session")
    versions = (await env.client.get(f"/v1/me/personas/{session.persona['id']}/versions")).json()[
        "items"
    ]
    assert versions[0]["summary"].startswith(
        "Changed roles"
    )  # the persona switch is a new version, so it can be undone


async def test_only_an_admin_sets_the_server_default(env, stage):
    other = env.client.__class__(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    res = await other.put(
        "/v1/me/watch/roles/talker", json={"alias": "x", "scope": "server", "confirm": True}
    )
    assert res.status_code == 403


async def test_a_cloud_engine_is_refused_and_so_is_a_bad_name(env, stage, monkeypatch):
    await running(env, stage)
    engine = env.svc.watchalong.deps.engine

    async def classes(alias):
        return "cloud" if alias == "big-cloud" else "local"

    monkeypatch.setattr(engine, "class_of", classes)
    res = await env.client.put(
        "/v1/me/watch/roles/talker",
        json={"alias": "big-cloud", "scope": "session", "confirm": True},
    )
    assert res.status_code == 403 and "local engines only" in res.json()["error"]
    res = await env.client.put(
        "/v1/me/watch/roles/talker",
        json={"alias": "watch-talk:cloud-fallback", "scope": "session", "confirm": True},
    )
    assert res.status_code == 403
    assert (
        await env.client.put(
            "/v1/me/watch/roles/talker",
            json={"alias": "has space", "scope": "session", "confirm": True},
        )
    ).status_code == 400
    assert (
        await env.client.put("/v1/me/watch/roles/mouth", json={"alias": "x"})
    ).status_code == 404
    assert (
        await env.client.put(
            "/v1/me/watch/roles/talker", json={"alias": "x", "scope": "galaxy", "confirm": True}
        )
    ).status_code == 400


async def test_the_engines_card_shows_live_numbers_per_role(env, stage):
    stage.script.replies["decision"] = [HIGH]
    stage.script.cached["watch-talk"] = 10
    stage.script.total_ms = 700
    await running(env, stage)
    await stage.play(60)
    card = (await env.client.get("/v1/me/watch/roles")).json()
    talker = next(r for r in card["roles"] if r["role"] == "talker")
    assert talker["calls"] >= 1 and talker["median_ms"] == 700 and talker["p90_ms"] == 700
    assert talker["ttft_ms"] == 100 and talker["queue_ms"] == 5 and talker["cache_share"] > 0
    assert talker["tokens"] > 0 and talker["engine_s"] > 0 and talker["class"] == "local"
    assert [r["role"] for r in card["roles"]] == ["watcher", "planner", "talker"]
    assert card["tts"]["available"] is True and card["budget"]["limit_s"] == 600


def test_a_provider_of_its_own_gives_watch_along_its_own_gateway_client(env):
    env.svc.cfg.watchalong.provider = "watchalong"
    env.svc.cfg.llm.providers["watchalong"] = env.svc.cfg.llm.providers["default"].model_copy()
    roles = Roles(env.svc.cfg, env.svc.llm.features)
    assert roles.resolve("talker").alias == "watchalong:watch-talk"
    assert roles.qualify("watchalong:other") == "watchalong:other"
    assert roles.qualify("default:x") == "default:x"
