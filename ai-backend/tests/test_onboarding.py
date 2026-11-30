from __future__ import annotations

import time

import httpx
import pytest_asyncio

from tests.conftest import OTHER_TOKEN, PASSWORD, anon_client
from utubot.app import create_app
from utubot.auth import hash_token
from utubot.captions.asr import make_asr

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@pytest_asyncio.fixture
async def empty_env(cfg, mock_llm, fetcher, clock):
    """A server with no users at all, the state a fresh install is in before the first admin."""
    cfg.users = []
    cfg.declared_users = None
    asr = make_asr(cfg.captions, transport=httpx.ASGITransport(app=mock_llm.app))

    async def fake_download(video_id, out_dir, started=None):
        import subprocess

        path = out_dir / "audio.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2",
                str(path),
            ],
            check=True,
        )
        return path

    app = create_app(
        cfg,
        llm_transport=httpx.ASGITransport(app=mock_llm.app),
        fetcher=fetcher,
        clock=clock,
        asr=asr,
        downloader=fake_download,
        prompt_transport=None,
    )
    async with app.router.lifespan_context(app):
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://utubot")
        yield type(
            "Env",
            (),
            {
                "client": client,
                "app": app,
                "svc": app.state.svc,
                "cfg": cfg,
                "clock": clock,
            },
        )
        await client.aclose()


def client_with(env, token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {token}"},
    )


def token_of(link: str) -> str:
    return link.rsplit("/", 1)[-1]


# ---- first run: the first admin -----------------------------------------------------------


async def test_a_fresh_server_offers_onboarding(empty_env):
    state = (await empty_env.client.get("/v1/bootstrap")).json()
    assert state["onboarding"] is True
    assert state["name"] == empty_env.cfg.setup.name


async def test_bootstrap_creates_the_first_admin_and_signs_them_in(empty_env):
    anon = anon_client(empty_env)
    weak = await anon.post("/v1/bootstrap", json={"name": "owner", "password": "short"})
    assert weak.status_code == 400
    bad_name = await anon.post("/v1/bootstrap", json={"name": "bad name!", "password": PASSWORD})
    assert bad_name.status_code == 400

    created = await anon.post("/v1/bootstrap", json={"name": "owner", "password": PASSWORD})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["user"] == "owner" and body["admin"] is True and body["csrf"]

    users = (await anon.get("/v1/users")).json()["users"]
    assert [u["name"] for u in users] == ["owner"]
    assert users[0]["admin"] is True
    assert (await anon.get("/v1/bootstrap")).json()["onboarding"] is False

    again = await anon.post("/v1/bootstrap", json={"name": "intruder", "password": PASSWORD})
    assert again.status_code == 409

    fresh = anon_client(empty_env)
    login = await fresh.post("/v1/auth/login", json={"username": "owner", "password": PASSWORD})
    assert login.status_code == 200 and login.json()["user"] == "owner"


async def test_bootstrap_is_closed_once_users_exist(env):
    assert (await env.client.get("/v1/bootstrap")).json()["onboarding"] is False
    refused = await anon_client(env).post(
        "/v1/bootstrap", json={"name": "intruder", "password": PASSWORD}
    )
    assert refused.status_code == 409


# ---- one-step enrollment links -----------------------------------------------------------


async def test_enroll_link_applies_the_setup_and_pairs_in_one_step(env):
    made = await env.client.post("/v1/me/devices/enroll", json={"device": "Living room TV"})
    assert made.status_code == 200, made.text
    info = made.json()
    assert info["device"] == "Living room TV"
    assert info["expires_in_s"] == env.cfg.security.enrollment_ttl_s
    assert info["link"].startswith(env.cfg.server.public_base_url.rstrip("/") + "/enroll/etrk_")

    opened = await anon_client(env).get("/enroll/" + token_of(info["link"]))
    assert opened.status_code == 200, opened.text
    assert opened.headers["cache-control"] == "no-store"
    assert opened.headers["referrer-policy"] == "no-referrer"
    setup = opened.json()
    assert setup["utubot_setup"] == 1
    assert setup["backend_url"] == env.cfg.server.public_base_url.rstrip("/")
    assert setup["update_url"] == setup["backend_url"] + "/app/update.json"
    assert setup["pairing"] == env.cfg.setup.pairing
    assert setup["token"].startswith("utb_")

    tv = client_with(env, setup["token"])
    me = (await tv.get("/v1/me")).json()
    assert me["user"] == "owner"
    names = [d["device"] for d in (await tv.get("/v1/me/devices")).json()["devices"]]
    assert names == ["Living room TV"]
    await tv.aclose()

    replay = await anon_client(env).get("/enroll/" + token_of(info["link"]))
    assert replay.status_code == 403


async def test_enroll_link_defaults_the_device_name(env):
    info = (await env.client.post("/v1/me/devices/enroll", json={})).json()
    assert info["device"] == "TV"


async def test_enroll_link_is_for_the_signed_in_user(env):
    partner = client_with(env, OTHER_TOKEN)
    info = (await partner.post("/v1/me/devices/enroll", json={"device": "Den"})).json()
    await partner.aclose()
    setup = (await anon_client(env).get("/enroll/" + token_of(info["link"]))).json()
    tv = client_with(env, setup["token"])
    assert (await tv.get("/v1/me")).json()["user"] == "partner"
    await tv.aclose()


async def test_enroll_link_expires_and_rejects_junk(env):
    assert (await anon_client(env).get("/enroll/etrk_nope")).status_code == 403
    assert (await anon_client(env).get("/enroll/random")).status_code == 403

    info = (await env.client.post("/v1/me/devices/enroll", json={})).json()
    token = token_of(info["link"])
    env.svc.db.execute(
        "UPDATE enrollments SET expires_at=? WHERE token_sha256=?",
        [time.time() - 1, hash_token(token)],
    )
    assert (await anon_client(env).get("/enroll/" + token)).status_code == 403


async def test_a_full_device_list_does_not_burn_the_link(env):
    env.cfg.security.max_devices_per_user = 1
    first = (await env.client.post("/v1/me/devices/enroll", json={})).json()
    assert (await anon_client(env).get("/enroll/" + token_of(first["link"]))).status_code == 200

    second = (await env.client.post("/v1/me/devices/enroll", json={})).json()
    token = token_of(second["link"])
    assert (await anon_client(env).get("/enroll/" + token)).status_code == 409

    env.cfg.security.max_devices_per_user = 5
    assert (await anon_client(env).get("/enroll/" + token)).status_code == 200


# ---- QR rendering ------------------------------------------------------------------------


async def test_qr_renders_a_png_for_an_authenticated_user(env):
    res = await env.client.get("/v1/qr", params={"data": "http://utubot/enroll/etrk_x"})
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert res.headers["cache-control"] == "no-store"
    assert res.content.startswith(PNG_MAGIC)


async def test_qr_requires_auth_and_short_data(env):
    assert (await anon_client(env).get("/v1/qr", params={"data": "x"})).status_code == 401
    assert (await env.client.get("/v1/qr")).status_code == 400
    too_long = "x" * (env.cfg.security.qr_max_chars + 1)
    assert (await env.client.get("/v1/qr", params={"data": too_long})).status_code == 400
