"""The Real-Debrid proxy can be assigned to one TV by its device id; another TV of the same user stays direct.

The value goes in through the CLI (stdin) or the admin route (body); no route returns it to a browser, and the
status only says whether the TV is told to use it and what the TV reported back.
"""

from __future__ import annotations

import io
import sys

import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_device_settings import setup_tv
from utubot import cli
from utubot import secretstore as ss

PROXY = "socks5://home.example:1080"
LOGIN_USER, LOGIN_PASSWORD = "rdhome", "pw-CANARY-7731"
USER_PROXY = "http://user-level.example:3128"
KEY = ss.new_master_key()


@pytest.fixture
def cfg(cfg, monkeypatch):
    cfg.settings_sync.enabled = True
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


async def assign(env, device_id, name, value):
    return await env.client.put(
        f"/v1/admin/devices/{device_id}/secrets/{name}", json={"value": value}
    )


async def fetch(tv, **params):
    return (await tv.get("/v1/device/secrets", params=params)).json()


async def test_the_proxy_reaches_the_assigned_tv_only_and_marks_it_required(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    _, home_tv = await setup_tv(env, "Home TV")
    for name, value in (
        ("films_rd_proxy_url", PROXY),
        ("films_rd_proxy_user", LOGIN_USER),
        ("films_rd_proxy_password", LOGIN_PASSWORD),
    ):
        answer = await assign(env, her_id, name, value)
        assert answer.status_code == 200 and value not in answer.text
    hers = (await fetch(her_tv))["secrets"]
    assert hers["films_rd_proxy_url"] == PROXY
    assert hers["films_rd_proxy_user"] == LOGIN_USER
    assert hers["films_rd_proxy_password"] == LOGIN_PASSWORD
    assert hers["films_rd_proxy_required"] == "1"
    home = (await fetch(home_tv))["secrets"]
    assert home == {"films_rd_proxy_required": "0"}


async def test_a_device_value_wins_over_the_user_value_on_that_tv_only(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    _, home_tv = await setup_tv(env, "Home TV")
    await env.client.put("/v1/me/secrets/films_rd_proxy_url", json={"value": USER_PROXY})
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    assert (await fetch(her_tv))["secrets"]["films_rd_proxy_url"] == PROXY
    home = (await fetch(home_tv))["secrets"]
    assert home["films_rd_proxy_url"] == USER_PROXY and home["films_rd_proxy_required"] == "1"


async def test_the_unchanged_answer_still_names_the_device_value_as_set(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    rev = (await fetch(her_tv))["rev"]
    again = await fetch(her_tv, have=rev)
    assert again["unchanged"] is True and "films_rd_proxy_url" in again["set"]


async def test_the_assignment_moves_the_revision_so_the_tv_fetches_it(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    before = (await fetch(her_tv))["rev"]
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    assert (await fetch(her_tv, have=before)).get("unchanged") is None
    settings = (await her_tv.get("/v1/device/settings")).json()
    assert settings["secrets_rev"] > before


async def test_clearing_the_assignment_makes_the_tv_direct_again(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    cleared = await env.client.delete(f"/v1/admin/devices/{her_id}/secrets/films_rd_proxy_url")
    assert cleared.status_code == 200
    assert (await fetch(her_tv))["secrets"] == {"films_rd_proxy_required": "0"}


async def test_a_bad_address_is_refused_and_nothing_is_stored(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    assert (await assign(env, her_id, "films_rd_proxy_url", "home.example:1080")).status_code == 400
    assert (await fetch(her_tv))["secrets"] == {"films_rd_proxy_required": "0"}


async def test_only_an_admin_may_assign_and_an_unknown_device_is_404(env):
    her_id, _ = await setup_tv(env, "Her TV")
    from tests.test_voice_api import as_device, pair_device

    _, token = await pair_device(env, "Partner TV", OTHER_TOKEN)
    other = as_device(env, token)
    for client in (other,):
        answer = await client.put(
            f"/v1/admin/devices/{her_id}/secrets/films_rd_proxy_url", json={"value": PROXY}
        )
        assert answer.status_code in (401, 403)
    assert (await assign(env, "nodevice0000", "films_rd_proxy_url", PROXY)).status_code == 404
    assert (await assign(env, her_id, "films_rd_token", "anything-long-1")).status_code == 200


async def test_no_browser_route_returns_the_value(env):
    her_id, _ = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    await assign(env, her_id, "films_rd_proxy_password", LOGIN_PASSWORD)
    listing = (await env.client.get("/v1/me/secrets")).text
    status = (await env.client.get(f"/v1/admin/devices/{her_id}/rd-proxy")).text
    for text in (listing, status):
        assert LOGIN_PASSWORD not in text and "home.example" not in text


async def test_the_status_says_required_and_shows_what_the_tv_reported(env):
    her_id, her_tv = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    status = (await env.client.get(f"/v1/admin/devices/{her_id}/rd-proxy")).json()
    assert status["required"] is True and status["delivered_at"] is None
    assert status["assigned_to_device"] == ["films_rd_proxy_url"]
    await fetch(her_tv)
    await her_tv.post(
        "/v1/device/settings",
        json={
            "schema_version": 3,
            "changes": [],
            "report": {
                "rd_proxy_applied": "yes",
                "rd_proxy_required": "yes",
                "rd_proxy_check": "ok",
            },
        },
    )
    status = (await env.client.get(f"/v1/admin/devices/{her_id}/rd-proxy")).json()
    assert status["delivered_at"] is not None
    assert status["report"]["rd_proxy_check"] == "ok"


async def test_a_revoked_tv_loses_its_own_values(env):
    her_id, _ = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    env.svc.device_settings.forget_device(her_id)
    assert env.svc.secrets.device_names("owner", her_id) == []


def test_the_cli_assigns_from_stdin_and_never_prints_or_takes_the_value(env, monkeypatch, capsys):
    device_id = env.svc.auth.list_devices()[0]["id"] if env.svc.auth.list_devices() else None
    if device_id is None:
        from utubot.auth import hash_token  # noqa: F401

        env.svc.db.execute(
            "INSERT INTO device_tokens(id,user,device,token_sha256,created_at,last_used) VALUES(?,?,?,?,?,?)",
            ["cli0000device", "owner", "CLI TV", "x" * 64, 0, 0],
        )
        device_id = "cli0000device"
    monkeypatch.setattr(cli, "load_config", lambda _path: env.cfg)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PROXY + "\n"))
    args = cli.argparse.Namespace(
        config=None, device_id=device_id, name="films_rd_proxy_url", clear=False
    )
    assert cli.cmd_device_secret_set(args) == 0
    assert PROXY not in capsys.readouterr().out
    assert env.svc.secrets.get("owner", f"films_rd_proxy_url@{device_id}") == PROXY
    assert env.svc.secrets.get("owner", "films_rd_proxy_url") is None
    with pytest.raises(SystemExit):
        cli.main(["device", "secret", "set", device_id, "films_rd_proxy_url", PROXY])
    clear = cli.argparse.Namespace(
        config=None, device_id=device_id, name="films_rd_proxy_url", clear=True
    )
    assert cli.cmd_device_secret_set(clear) == 0
    assert env.svc.secrets.device_names("owner", device_id) == []


async def test_the_admin_status_counts_the_assignments_but_names_none(env, monkeypatch):
    monkeypatch.delenv("UTUBOT_RD_PROXY_URL", raising=False)
    her_id, _ = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    doc = (await env.client.get("/v1/admin/status")).json()
    assert doc["rd_proxy"] == {"state": "off", "tv_assignments": 1}
