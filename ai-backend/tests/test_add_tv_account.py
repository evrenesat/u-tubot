"""UTB-4014: add an account and its TV for someone else: share chosen film keys without showing them,
give one enrollment link, apply direct or tunnel at redemption, revoke an old pairing, and keep the
secrets revision on the settings counter (never a millisecond clock the TV reads as negative)."""

from __future__ import annotations

import logging
import time

import pytest

from tests.conftest import OTHER_TOKEN, anon_client
from tests.test_secrets import KEY, raw_db_bytes
from tests.test_voice_api import as_device, pair_device
from utubot import cli
from utubot import secretstore as ss

RD_TOKEN = "rd-CANARY-0123456789abcdef-4f2a"
ADDON = "https://addon.example.org/CANARYKEY99/manifest.json"
PROXY = "socks5://home.example:1080"
LOGIN_USER = "rdhome"
LOGIN_PASSWORD = "pw-CANARY-7731"
STREMIO = "st-CANARY-77f1"
PROVIDER_KEY = "pk-CANARY-9981"


@pytest.fixture
def cfg(cfg, monkeypatch):
    cfg.settings_sync.enabled = True
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


async def put(env, name, value):
    return await env.client.put(f"/v1/me/secrets/{name}", json={"value": value})


async def seed_owner_film_keys(env):
    for name, value in (
        ("films_rd_token", RD_TOKEN),
        ("films_addon_url", ADDON),
        ("films_rd_proxy_url", PROXY),
        ("films_rd_proxy_user", LOGIN_USER),
        ("films_rd_proxy_password", LOGIN_PASSWORD),
    ):
        assert (await put(env, name, value)).status_code == 200


async def add_account(env, body):
    return await env.client.post("/v1/admin/tv-accounts", json=body)


async def open_link(env, link: str) -> tuple[str, str]:
    """Open the one-time link as the TV does and return (device token, user)."""
    token = link.rsplit("/", 1)[-1]
    opened = await anon_client(env).get("/enroll/" + token)
    assert opened.status_code == 200, opened.text
    setup = opened.json()
    tv = as_device(env, setup["token"])
    user = (await tv.get("/v1/me")).json()["user"]
    await tv.aclose()
    return setup["token"], user


async def test_add_tv_account_shares_only_chosen_keys_and_gives_one_link(env, caplog):
    caplog.set_level(logging.DEBUG)
    await seed_owner_film_keys(env)
    env.svc.secrets.set("owner", "films_stremio_auth", STREMIO, via="cli")
    env.svc.secrets.set(
        "owner", "provider.api_key", PROVIDER_KEY, via="cli", audit=False, quiet=True
    )
    # The source account has its own settings and film history; none of that moves.
    version = (await env.client.get("/v1/me")).json()["settings_version"]
    await env.client.put(
        "/v1/me/settings", json={"version": version, "settings": {"ai.wait_ms": 2000}}
    )
    env.svc.db.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,position_ms,duration_ms,updated_ms)"
        " VALUES('owner','tt1234567','tt1234567','movie','A Film',10,100,1)"
    )

    made = await add_account(
        env,
        {
            "source": "owner",
            "name": "tv2",
            "keys": ["films_rd_token", "films_addon_url"],
            "device": "Second TV",
            "route": "tunnel",
        },
    )
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["user"] == "tv2" and body["shared"] == ["films_rd_token", "films_addon_url"]
    assert body["route"] == "tunnel" and body["revoked"] is None
    assert body["link"].startswith(env.cfg.server.public_base_url.rstrip("/") + "/enroll/etrk_")
    assert body["expires_in_s"] == env.cfg.security.enrollment_ttl_s
    for value in (RD_TOKEN, ADDON, PROXY, LOGIN_USER, LOGIN_PASSWORD, STREMIO, PROVIDER_KEY):
        assert value not in made.text and value not in caplog.text
    raw = raw_db_bytes(env)
    for value in (RD_TOKEN, ADDON, PROXY, LOGIN_USER, LOGIN_PASSWORD, STREMIO, PROVIDER_KEY):
        assert value.encode() not in raw

    # Only the chosen film keys are on the new account; the tunnel and the other secrets stay separate.
    names = set(env.svc.secrets.names("tv2"))
    assert names == {"films_rd_token", "films_addon_url"}
    assert env.svc.secrets.get("tv2", "films_rd_token") == RD_TOKEN
    assert env.svc.secrets.get("tv2", "films_addon_url") == ADDON
    assert env.svc.secrets.get("tv2", "films_stremio_auth") is None
    assert env.svc.secrets.get("tv2", "provider.api_key") is None
    assert env.svc.secrets.get("tv2", "films_rd_proxy_url") is None

    # History, settings, Stremio and YouTube data are not copied.
    assert env.svc.db.one("SELECT COUNT(*) n FROM film_progress WHERE user='tv2'")["n"] == 0
    override = env.svc.db.one("SELECT json FROM policy_overrides WHERE user='tv2'")
    assert override is not None and "wait_ms" not in override["json"]
    tv_token, user = await open_link(env, body["link"])
    assert user == "tv2"
    tv = as_device(env, tv_token)
    me = (await tv.get("/v1/me")).json()
    assert me["user"] == "tv2" and me["policy"]["hide_topics"] == []
    doc = (await tv.get("/v1/device/settings")).json()
    assert doc["settings"]["ai.wait_ms"]["v"] != 2000
    assert 0 < doc["secrets_rev"] <= ss.MAX_REV
    got = (await tv.get("/v1/device/secrets")).json()
    assert got["rev"] == doc["secrets_rev"]
    assert got["secrets"] == {
        "films_rd_token": RD_TOKEN,
        "films_addon_url": ADDON,
        "films_rd_proxy_required": "0",
    }
    assert got["set"] == ["films_rd_token", "films_addon_url"]

    # The copy records set/cleared only on the new account's history, never a value.
    rows = env.svc.db.all("SELECT key,new_json,via,by_user FROM settings_audit WHERE user='tv2'")
    assert sorted((r["key"], r["new_json"], r["via"], r["by_user"]) for r in rows) == [
        ("secrets.films_addon_url", '"set"', "admin", "owner"),
        ("secrets.films_rd_token", '"set"', "admin", "owner"),
    ]


async def test_route_direct_marks_the_new_tv_and_tunnel_keeps_the_shared_proxy(env):
    await seed_owner_film_keys(env)
    all_keys = [
        "films_rd_token",
        "films_addon_url",
        "films_rd_proxy_url",
        "films_rd_proxy_user",
        "films_rd_proxy_password",
    ]

    direct = await add_account(
        env,
        {
            "source": "owner",
            "name": "tvdirect",
            "keys": all_keys,
            "device": "Direct TV",
            "route": "direct",
        },
    )
    assert direct.status_code == 200, direct.text
    direct_token, direct_user = await open_link(env, direct.json()["link"])
    assert direct_user == "tvdirect"
    tv = as_device(env, direct_token)
    got = (await tv.get("/v1/device/secrets")).json()
    assert got["secrets"] == {
        "films_rd_token": RD_TOKEN,
        "films_addon_url": ADDON,
        "films_rd_proxy_required": "0",
    }
    device_id = next(
        d["id"] for d in env.svc.auth.list_devices("tvdirect") if d["device"] == "Direct TV"
    )
    assert env.svc.secrets.is_direct("tvdirect", device_id)
    assert env.svc.secrets.rd_proxy_route("tvdirect", device_id) == ("direct", "device marker")
    assert 0 < (await tv.get("/v1/device/settings")).json()["secrets_rev"] <= ss.MAX_REV

    tunnel = await add_account(
        env,
        {
            "source": "owner",
            "name": "tvtunnel",
            "keys": all_keys,
            "device": "Tunnel TV",
            "route": "tunnel",
        },
    )
    assert tunnel.status_code == 200, tunnel.text
    tunnel_token, tunnel_user = await open_link(env, tunnel.json()["link"])
    assert tunnel_user == "tvtunnel"
    tunnel_tv = as_device(env, tunnel_token)
    got_tunnel = (await tunnel_tv.get("/v1/device/secrets")).json()
    assert got_tunnel["secrets"]["films_rd_proxy_url"] == PROXY
    assert got_tunnel["secrets"]["films_rd_proxy_user"] == LOGIN_USER
    assert got_tunnel["secrets"]["films_rd_proxy_password"] == LOGIN_PASSWORD
    assert got_tunnel["secrets"]["films_rd_proxy_required"] == "1"
    tunnel_id = next(
        d["id"] for d in env.svc.auth.list_devices("tvtunnel") if d["device"] == "Tunnel TV"
    )
    assert env.svc.secrets.rd_proxy_route("tvtunnel", tunnel_id) == ("proxy", "user value")


async def test_an_old_pairing_is_revoked_with_its_device_values(env):
    await seed_owner_film_keys(env)
    old_id, old_tv = await setup_old_tv(env)
    env.svc.secrets.set_for_device("owner", old_id, "films_rd_proxy_url", PROXY, via="cli")
    assert (await old_tv.get("/v1/device/secrets")).json()["secrets"]["films_rd_proxy_url"] == PROXY
    assert env.svc.secrets.device_names("owner", old_id) == ["films_rd_proxy_url"]

    made = await add_account(
        env,
        {
            "source": "owner",
            "name": "tv2",
            "keys": ["films_rd_token", "films_addon_url"],
            "device": "Second TV",
            "revoke_device_id": old_id,
        },
    )
    assert made.status_code == 200, made.text
    assert made.json()["revoked"] == old_id
    assert env.svc.auth.list_devices(old_id) == []
    assert env.svc.secrets.device_names("owner", old_id) == []
    assert (
        env.svc.db.one("SELECT COUNT(*) n FROM user_secret_deliveries WHERE device_id=?", [old_id])[
            "n"
        ]
        == 0
    )
    for table in ("settings_values", "settings_rev", "device_settings_state"):
        assert (
            env.svc.db.one(f"SELECT COUNT(*) n FROM {table} WHERE device_id=?", [old_id])["n"] == 0
        )


async def test_an_unknown_or_foreign_old_device_is_refused_before_the_account_exists(env):
    await seed_owner_film_keys(env)
    unknown = await add_account(
        env,
        {
            "source": "owner",
            "name": "tvbad",
            "keys": ["films_rd_token"],
            "revoke_device_id": "nope",
        },
    )
    assert unknown.status_code == 404 and env.svc.auth.user_config("tvbad") is None

    partner_id, _ = await pair_device(env, "Partner TV", OTHER_TOKEN)
    foreign = await add_account(
        env,
        {
            "source": "owner",
            "name": "tvbad2",
            "keys": ["films_rd_token"],
            "revoke_device_id": partner_id,
        },
    )
    assert foreign.status_code == 400 and env.svc.auth.user_config("tvbad2") is None


async def setup_old_tv(env, name="Old TV", user_token: str = "utb_testtoken"):
    device_id, token = await pair_device(env, name, user_token)
    return device_id, as_device(env, token)


async def test_missing_keys_and_bad_requests_leave_nothing_behind(env):
    await seed_owner_film_keys(env)
    missing = await add_account(
        env, {"source": "owner", "name": "tvx", "keys": ["films_rd_token", "nope.key"]}
    )
    assert missing.status_code == 400 and env.svc.auth.user_config("tvx") is None
    none = await add_account(env, {"source": "nobody", "name": "tvx", "keys": ["films_rd_token"]})
    assert none.status_code == 404
    duplicate = await add_account(
        env, {"source": "owner", "name": "owner", "keys": ["films_rd_token"]}
    )
    assert duplicate.status_code == 409


async def test_admin_sees_the_shareable_keys_and_only_admins_may_use_the_flow(env):
    await seed_owner_film_keys(env)
    listing = await env.client.get("/v1/admin/users/owner/secrets")
    assert listing.status_code == 200
    doc = listing.json()
    assert doc["available"] is True
    by_key = {s["key"]: s for s in doc["secrets"]}
    assert list(by_key) == list(ss.FILM_SECRETS)
    assert all(s["set"] for s in by_key.values())
    assert by_key["films_rd_token"]["title"] == "Real-Debrid token"
    assert by_key["films_rd_token"]["last4"] == "4f2a"
    for value in (RD_TOKEN, ADDON, PROXY, LOGIN_USER, LOGIN_PASSWORD):
        assert value not in listing.text
    assert (await env.client.get("/v1/admin/users/nobody/secrets")).status_code == 404

    from tests.conftest import OTHER_TOKEN

    other = httpx_client(env, OTHER_TOKEN)
    assert (await other.get("/v1/admin/users/owner/secrets")).status_code == 403
    assert (
        await other.post(
            "/v1/admin/tv-accounts",
            json={"source": "owner", "name": "tvx", "keys": ["films_rd_token"]},
        )
    ).status_code == 403


def httpx_client(env, token: str):
    import httpx

    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {token}"},
    )


async def test_no_master_key_refuses_the_flow_with_its_code(env, monkeypatch):
    monkeypatch.delenv(env.cfg.security.secrets_key_env, raising=False)
    env.cfg.security.secrets_key_env = "UTBOT_ABSENT_KEY"
    store = ss.SecretStore(env.svc.db, None)
    env.svc.secrets = store
    env.svc.device_settings.secrets = store
    made = await add_account(env, {"source": "owner", "name": "tvx", "keys": ["films_rd_token"]})
    assert made.status_code == 503 and made.json()["code"] == "secrets_not_set_up"
    assert env.svc.auth.user_config("tvx") is None
    listing = await env.client.get("/v1/admin/users/owner/secrets")
    assert listing.json()["available"] is False and listing.json()["secrets"] == []


def test_copy_without_the_settings_counter_refuses_or_never_makes_a_clock_revision(env):
    env.svc.secrets.set("owner", "films_rd_token", RD_TOKEN, via="cli")
    key = ss.parse_master_key(KEY)

    # No counter at all: refuse, and leave no key or revision behind.
    no_touch = ss.SecretStore(env.svc.db, key)
    with pytest.raises(ss.SecretsUnavailable):
        no_touch.copy("owner", "partner", ["films_rd_token"], via="admin", by="owner")
    assert env.svc.db.one("SELECT 1 FROM user_secrets WHERE user='partner'") is None
    assert env.svc.db.one("SELECT 1 FROM user_secret_rev WHERE user='partner'") is None

    # A counter that returns a millisecond clock (above 32-bit): refuse before writing.
    clock_touch = ss.SecretStore(env.svc.db, key, touch=lambda user: int(time.time() * 1000))
    with pytest.raises(ss.SecretsUnavailable):
        clock_touch.copy("owner", "partner", ["films_rd_token"], via="admin", by="owner")
    assert env.svc.db.one("SELECT 1 FROM user_secrets WHERE user='partner'") is None
    assert env.svc.db.one("SELECT 1 FROM user_secret_rev WHERE user='partner'") is None

    # With the real settings counter the copied key's revision is the target's small settings version.
    copied = env.svc.secrets.copy("owner", "partner", ["films_rd_token"], via="admin", by="owner")
    assert copied == ["films_rd_token"]
    assert env.svc.auth.settings_version("partner")[0] == 1
    assert env.svc.secrets.rev("partner") == 1 <= ss.MAX_REV
    assert env.svc.secrets.get("partner", "films_rd_token") == RD_TOKEN


async def test_the_tv_of_the_copied_account_reads_a_positive_32bit_revision(env):
    await seed_owner_film_keys(env)
    made = await add_account(
        env, {"source": "owner", "name": "tvrev", "keys": ["films_rd_token", "films_addon_url"]}
    )
    assert made.status_code == 200
    token, _ = await open_link(env, made.json()["link"])
    tv = as_device(env, token)
    doc = (await tv.get("/v1/device/settings")).json()
    rev = doc["secrets_rev"]
    assert isinstance(rev, int) and 0 < rev <= ss.MAX_REV
    got = (await tv.get("/v1/device/secrets", params={"have": rev})).json()
    assert got["unchanged"] is True
    # The full fetch after have=0 returns the values and the same revision, not a negative one.
    full = (await tv.get("/v1/device/secrets", params={"have": 0})).json()
    assert full["rev"] == rev and full["secrets"]["films_rd_token"] == RD_TOKEN


def test_the_cli_adds_the_account_and_prints_one_link_without_a_value(env, monkeypatch, capsys):
    env.svc.secrets.set("owner", "films_rd_token", RD_TOKEN, via="cli")
    env.svc.secrets.set("owner", "films_addon_url", ADDON, via="cli")
    monkeypatch.setattr(cli, "load_config", lambda _path: env.cfg)
    assert (
        cli.main(
            [
                "--config",
                "unused",
                "user",
                "add-tv",
                "owner",
                "tvcli",
                "--key",
                "films_rd_token",
                "--device",
                "CLI TV",
                "--route",
                "direct",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "user: tvcli" in out and "shared: films_rd_token" in out
    assert "device: CLI TV" in out and "route: direct" in out
    assert "/enroll/etrk_" in out
    assert RD_TOKEN not in out and ADDON not in out
    assert env.svc.secrets.get("tvcli", "films_rd_token") == RD_TOKEN
    assert env.svc.secrets.get("tvcli", "films_addon_url") is None
    assert 0 < env.svc.secrets.rev("tvcli") <= ss.MAX_REV


def test_the_cli_without_keys_shares_every_film_key_the_source_has(env, monkeypatch, capsys):
    for name, value in (
        ("films_rd_token", RD_TOKEN),
        ("films_addon_url", ADDON),
        ("films_rd_proxy_url", PROXY),
    ):
        env.svc.secrets.set("owner", name, value, via="cli")
    monkeypatch.setattr(cli, "load_config", lambda _path: env.cfg)
    assert cli.main(["--config", "unused", "user", "add-tv", "owner", "tvall"]) == 0
    out = capsys.readouterr().out
    assert "shared: films_rd_token, films_addon_url, films_rd_proxy_url" in out
    assert set(env.svc.secrets.names("tvall")) == {
        "films_rd_token",
        "films_addon_url",
        "films_rd_proxy_url",
    }
