"""The kind of caller a route can branch on, and which callers are device-originated."""

from __future__ import annotations

from tests.conftest import PASSWORD, anon_client
from tests.test_voice_api import pair_device
from utubot.auth import (
    CONFIG_TOKEN_ID,
    KIND_CONFIG,
    KIND_DEVICE,
    KIND_SESSION,
    SESSION_TOKEN_ID,
    VIA_DEVICE_TOKEN,
    VIA_PASSWORD,
    VIA_TAILSCALE,
    VIA_TOKEN,
    VIA_USER_TOKEN,
    VIA_WEB_LOGIN,
    Principal,
)


async def test_every_caller_has_one_kind_and_one_device_originated_flag(env):
    """The table a route reads: no principal, a config token, a session of every way it can be made,
    and a real paired TV. A paired TV's token and every device-originated session (web-login, a
    pasted device token, the old token value) are device-originated; a user token's session is not."""
    _, token = await pair_device(env, "Kind TV")
    user = env.svc.auth.user_config("owner")
    cases = [
        ("no principal", None, None, False),
        ("config token", Principal(user, CONFIG_TOKEN_ID), KIND_CONFIG, False),
        ("password session", Principal(user, SESSION_TOKEN_ID, VIA_PASSWORD), KIND_SESSION, False),
        ("token session", Principal(user, SESSION_TOKEN_ID, VIA_TOKEN), KIND_SESSION, True),
        (
            "device-token session",
            Principal(user, SESSION_TOKEN_ID, VIA_DEVICE_TOKEN),
            KIND_SESSION,
            True,
        ),
        (
            "user-token session",
            Principal(user, SESSION_TOKEN_ID, VIA_USER_TOKEN),
            KIND_SESSION,
            False,
        ),
        (
            "tailscale session",
            Principal(user, SESSION_TOKEN_ID, VIA_TAILSCALE),
            KIND_SESSION,
            False,
        ),
        ("session without a way", Principal(user, SESSION_TOKEN_ID), KIND_SESSION, False),
        ("web-login session", Principal(user, SESSION_TOKEN_ID, VIA_WEB_LOGIN), KIND_SESSION, True),
        ("paired TV", env.svc.auth.resolve(token), KIND_DEVICE, True),
    ]
    for label, principal, kind, device_originated in cases:
        assert env.svc.auth.principal_kind(principal) == kind, label
        assert env.svc.auth.is_device_originated(principal) == device_originated, label


async def test_a_session_records_the_way_it_was_made(env):
    """A password sign-in and a one-time web-login link both leave a session, and the session keeps
    how it was made: that is what tells a browser from a device in a browser."""
    env.svc.webauth.set_password("owner", PASSWORD)
    browser = anon_client(env)
    signed_in = await browser.post(
        "/v1/auth/login", json={"username": "owner", "password": PASSWORD}
    )
    assert signed_in.status_code == 200
    cookie = browser.cookies.get(env.cfg.security.session_cookie)
    assert env.svc.webauth.resolve_session(cookie).via == VIA_PASSWORD

    link = (await env.client.post("/v1/web-login")).json()["token"]
    opened = anon_client(env)
    assert (await opened.get("/web-login/" + link)).status_code == 302
    cookie = opened.cookies.get(env.cfg.security.session_cookie)
    assert env.svc.webauth.resolve_session(cookie).via == VIA_WEB_LOGIN
