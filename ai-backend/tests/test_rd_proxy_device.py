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
        config=None, device_id=device_id, name="films_rd_proxy_url", clear=False, direct=False
    )
    assert cli.cmd_device_secret_set(args) == 0
    assert PROXY not in capsys.readouterr().out
    assert env.svc.secrets.get("owner", f"films_rd_proxy_url@{device_id}") == PROXY
    assert env.svc.secrets.get("owner", "films_rd_proxy_url") is None
    with pytest.raises(SystemExit):
        cli.main(["device", "secret", "set", device_id, "films_rd_proxy_url", PROXY])
    clear = cli.argparse.Namespace(
        config=None, device_id=device_id, name="films_rd_proxy_url", clear=True, direct=False
    )
    assert cli.cmd_device_secret_set(clear) == 0
    assert env.svc.secrets.device_names("owner", device_id) == []


async def test_the_admin_status_counts_the_assignments_but_names_none(env, monkeypatch):
    monkeypatch.delenv("UTUBOT_RD_PROXY_URL", raising=False)
    her_id, _ = await setup_tv(env, "Her TV")
    await assign(env, her_id, "films_rd_proxy_url", PROXY)
    doc = (await env.client.get("/v1/admin/status")).json()
    assert doc["rd_proxy"]["state"] == "off" and doc["rd_proxy"]["tv_assignments"] == 1


HOME_PROXY_LOGIN = ("films_rd_proxy_user", "films_rd_proxy_password")


async def set_user_proxy(env):
    for name, value in (
        ("films_rd_proxy_url", USER_PROXY),
        ("films_rd_proxy_user", LOGIN_USER),
        ("films_rd_proxy_password", LOGIN_PASSWORD),
    ):
        assert (
            await env.client.put(f"/v1/me/secrets/{name}", json={"value": value})
        ).status_code == 200


async def test_a_user_value_covers_every_tv_including_one_paired_later(env):
    _, first = await setup_tv(env, "Old TV")
    await set_user_proxy(env)
    again_id, again = await setup_tv(env, "Old TV, paired again")
    for tv in (first, again):
        got = (await fetch(tv))["secrets"]
        assert got["films_rd_proxy_url"] == USER_PROXY and got["films_rd_proxy_required"] == "1"
        assert got["films_rd_proxy_user"] == LOGIN_USER
    route = env.svc.secrets.rd_proxy_route("owner", again_id)
    assert route == ("proxy", "user value")


async def test_a_direct_marker_makes_one_tv_direct_and_the_other_stay_proxied(env):
    home_id, home_tv = await setup_tv(env, "Home TV")
    _, her_tv = await setup_tv(env, "Her TV")
    await set_user_proxy(env)
    marked = await assign(env, home_id, "films_rd_proxy_url", "direct")
    assert marked.status_code == 200
    home = (await fetch(home_tv))["secrets"]
    assert home == {"films_rd_proxy_required": "0"}
    assert (await fetch(her_tv))["secrets"]["films_rd_proxy_required"] == "1"
    again = await fetch(home_tv, have=(await fetch(home_tv))["rev"])
    assert "films_rd_proxy_url" not in again["set"] and "films_rd_proxy_user" not in again["set"]


async def test_clearing_the_marker_returns_the_tv_to_the_user_proxy(env):
    home_id, home_tv = await setup_tv(env, "Home TV")
    await set_user_proxy(env)
    await assign(env, home_id, "films_rd_proxy_url", "direct")
    before = (await fetch(home_tv))["rev"]
    cleared = await env.client.delete(f"/v1/admin/devices/{home_id}/secrets/films_rd_proxy_url")
    assert cleared.status_code == 200
    answer = await fetch(home_tv, have=before)
    assert answer["secrets"]["films_rd_proxy_url"] == USER_PROXY
    assert answer["secrets"]["films_rd_proxy_required"] == "1"


async def test_a_user_level_direct_is_refused_everywhere(env):
    _, tv = await setup_tv(env, "Home TV")
    web = await env.client.put("/v1/me/secrets/films_rd_proxy_url", json={"value": "direct"})
    assert web.status_code == 400
    from_tv = await tv.put("/v1/device/secrets/films_rd_proxy_url", json={"value": "direct"})
    assert from_tv.status_code in (400, 403, 404)
    assert env.svc.secrets.get("owner", "films_rd_proxy_url") is None
    with pytest.raises(ss.InvalidSecret):
        env.svc.secrets.set("owner", "films_rd_proxy_url", "direct", via="cli")


async def test_the_device_value_wins_and_the_marker_is_not_an_address(env):
    home_id, _ = await setup_tv(env, "Home TV")
    await assign(env, home_id, "films_rd_proxy_url", "direct")
    assert env.svc.secrets.rd_proxy_required("owner", home_id) is False
    assert env.svc.secrets.rd_proxy_assignments() == 0
    await assign(env, home_id, "films_rd_proxy_url", PROXY)
    assert env.svc.secrets.rd_proxy_route("owner", home_id) == ("proxy", "device value")


async def test_forgetting_a_device_removes_its_marker(env):
    home_id, _ = await setup_tv(env, "Home TV")
    await set_user_proxy(env)
    await assign(env, home_id, "films_rd_proxy_url", "direct")
    env.svc.device_settings.forget_device(home_id)
    assert env.svc.secrets.device_names("owner", home_id) == []
    assert env.svc.secrets.rd_proxy_route("owner", home_id) == ("proxy", "user value")


async def test_the_admin_status_lists_every_tv_as_proxy_or_direct_without_a_value(env):
    home_id, home_tv = await setup_tv(env, "Home TV")
    her_id, her_tv = await setup_tv(env, "Her TV")
    await set_user_proxy(env)
    await assign(env, home_id, "films_rd_proxy_url", "direct")
    await her_tv.post(
        "/v1/device/settings",
        json={"schema_version": 3, "changes": [], "report": {"rd_proxy_required": "yes"}},
    )
    text = (await env.client.get("/v1/admin/status")).text
    for secret in (USER_PROXY, "user-level.example", LOGIN_USER, LOGIN_PASSWORD):
        assert secret not in text
    rows = {
        r["id"]: r for r in (await env.client.get("/v1/admin/status")).json()["rd_proxy"]["devices"]
    }
    assert rows[home_id]["route"] == "direct" and rows[home_id]["why"] == "device marker"
    assert rows[home_id]["name"] == "Home TV" and rows[home_id]["reported_support"] is False
    assert rows[her_id]["route"] == "proxy" and rows[her_id]["why"] == "user value"
    assert rows[her_id]["reported_support"] is True
    one = (await env.client.get(f"/v1/admin/devices/{home_id}/rd-proxy")).json()
    assert one["route"] == "direct" and one["required"] is False


def test_the_cli_marks_a_tv_direct_and_clears_the_marker(env, monkeypatch, capsys):
    env.svc.db.execute(
        "INSERT INTO device_tokens(id,user,device,token_sha256,created_at,last_used) VALUES(?,?,?,?,?,?)",
        ["cli1111device", "owner", "CLI TV", "y" * 64, 0, 0],
    )
    monkeypatch.setattr(cli, "load_config", lambda _path: env.cfg)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    mark = cli.argparse.Namespace(
        config=None, device_id="cli1111device", name="films_rd_proxy_url", clear=False, direct=True
    )
    assert cli.cmd_device_secret_set(mark) == 0
    assert env.svc.secrets.is_direct("owner", "cli1111device")
    bad = cli.argparse.Namespace(
        config=None, device_id="cli1111device", name="films_rd_proxy_user", clear=False, direct=True
    )
    assert cli.cmd_device_secret_set(bad) == 1
    clear = cli.argparse.Namespace(
        config=None, device_id="cli1111device", name="films_rd_proxy_url", clear=True, direct=False
    )
    assert cli.cmd_device_secret_set(clear) == 0
    assert not env.svc.secrets.is_direct("owner", "cli1111device")


async def test_own_server_errors_carry_a_code_a_gateway_page_does_not(env):
    _, tv = await setup_tv(env, "Home TV")
    env.cfg.settings_sync.enabled = False
    off = await tv.get("/v1/device/secrets")
    assert off.status_code == 404 and off.json()["code"] == "settings_off"
    env.cfg.settings_sync.enabled = True
    store = env.svc.device_settings.secrets
    aes = store._aes
    store._aes = None
    unset = await tv.get("/v1/device/secrets")
    assert unset.status_code == 503 and unset.json()["code"] == "secrets_not_set_up"
    store._aes = aes
    store.set("owner", "films_rd_token", "rd-token-1234", via="cli")
    env.svc.db.execute(
        "UPDATE user_secrets SET ciphertext=? WHERE user='owner' AND key='films_rd_token'",
        [b"\x00" * 12],
    )
    unreadable = await tv.get("/v1/device/secrets")
    assert unreadable.status_code == 503 and unreadable.json()["code"] == "secrets_unreadable"


async def test_the_history_names_the_tv_a_key_kept_for_one_tv_belongs_to(env):
    home_id, _ = await setup_tv(env, "Her TV")
    await assign(env, home_id, "films_rd_proxy_url", "direct")
    entries = (await env.client.get("/v1/me/settings/history")).json()["entries"]
    assert entries[0]["key"] == f"secrets.films_rd_proxy_url@{home_id}"
    assert entries[0]["title"] == "Real-Debrid proxy address (Her TV)"
    assert "direct" not in str(entries[0])


async def test_a_config_token_is_told_whether_its_user_has_a_proxy(env):
    for path in ("/v1/device/settings", "/v1/device/secrets"):
        answer = await env.client.get(path)
        assert answer.status_code == 400 and answer.json()["code"] == "no_device"
    env.svc.device_settings.secrets.set("owner", "films_rd_proxy_url", USER_PROXY, via="cli")
    for path in ("/v1/device/settings", "/v1/device/secrets"):
        answer = await env.client.get(path)
        assert answer.status_code == 400 and answer.json()["code"] == "no_device_proxy"
        assert "user-level" not in answer.text


async def test_a_proxy_kept_for_one_tv_counts_for_a_config_token_and_a_direct_marker_does_not(env):
    tv_id, _ = await setup_tv(env, "Her TV")

    async def code():
        return (await env.client.get("/v1/device/settings")).json()["code"]

    await assign(env, tv_id, "films_rd_proxy_url", "direct")
    assert await code() == "no_device"
    await assign(env, tv_id, "films_rd_proxy_url", PROXY)
    assert await code() == "no_device_proxy"
    env.svc.device_settings.secrets.delete_for_device(
        "owner", tv_id, "films_rd_proxy_url", via="cli"
    )
    assert await code() == "no_device"
