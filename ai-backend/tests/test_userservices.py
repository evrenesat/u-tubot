from __future__ import annotations

import httpx
import pytest

from tests.conftest import OTHER_TOKEN, anon_client
from utubot.db import Database
from utubot.userservices import (
    ADDON_URL_KEY,
    REALDEBRID_TOKEN_KEY,
    ServiceCipher,
    ServiceSecretsError,
    UserServices,
    derive_key,
)


def _cipher():
    return ServiceCipher("service-rest-key")


# --- the store -----------------------------------------------------------------------------


def test_set_describe_get_and_remove_roundtrip():
    db = Database(":memory:")
    svc = UserServices(db, _cipher())
    assert svc.describe("owner") == {} and svc.get_all("owner") == {}
    svc.set("owner", REALDEBRID_TOKEN_KEY, "sk-RealDebrid-token")
    # describe shows that it is set and the last characters, never the value
    doc = svc.describe("owner")
    assert doc[REALDEBRID_TOKEN_KEY]["set"] is True
    assert doc[REALDEBRID_TOKEN_KEY]["trailer"] == "oken"
    assert doc[REALDEBRID_TOKEN_KEY]["updated_at"] is not None
    # get_all gives back the plaintext, for the TV to use
    assert svc.get_all("owner") == {REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token"}
    # a second set replaces the first
    svc.set("owner", REALDEBRID_TOKEN_KEY, "sk-RealDebrid-token-two")
    assert svc.get("owner", REALDEBRID_TOKEN_KEY) == "sk-RealDebrid-token-two"
    assert svc.remove("owner", REALDEBRID_TOKEN_KEY) is True
    assert svc.remove("owner", REALDEBRID_TOKEN_KEY) is False
    assert svc.describe("owner") == {}


def test_set_and_clear_with_null_or_empty_value():
    db = Database(":memory:")
    svc = UserServices(db, _cipher())
    svc.set("owner", ADDON_URL_KEY, "https://torrentio.example/stream")
    assert svc.get("owner", ADDON_URL_KEY) is not None
    svc.set("owner", ADDON_URL_KEY, None)  # null clears
    assert svc.get("owner", ADDON_URL_KEY) is None
    svc.set("owner", ADDON_URL_KEY, "  ")  # blank clears
    assert svc.get("owner", ADDON_URL_KEY) is None
    svc.set("owner", ADDON_URL_KEY, "https://other.example/stream")
    assert svc.get("owner", ADDON_URL_KEY) == "https://other.example/stream"


def test_describe_never_returns_the_value():
    db = Database(":memory:")
    svc = UserServices(db, _cipher())
    svc.set("owner", REALDEBRID_TOKEN_KEY, "super-secret-realdebrid-value")
    doc = svc.describe("owner")
    assert "super-secret-realdebrid-value" not in str(doc)
    assert doc[REALDEBRID_TOKEN_KEY]["set"] is True
    assert doc[REALDEBRID_TOKEN_KEY]["trailer"] == "alue"


def test_another_user_never_sees_a_stored_value():
    db = Database(":memory:")
    svc = UserServices(db, _cipher())
    svc.set("owner", REALDEBRID_TOKEN_KEY, "owner-only-secret")
    # owner's secret is invisible to another user, in both the masked and the plaintext views
    assert svc.get_all("partner") == {}
    assert svc.describe("partner") == {}
    assert svc.get("partner", REALDEBRID_TOKEN_KEY) is None


def test_unknown_key_is_refused_and_blank_value_clears():
    db = Database(":memory:")
    svc = UserServices(db, _cipher())
    with pytest.raises(ServiceSecretsError):
        svc.set("owner", "imdb_token", "abc")  # not yet a known key
    # a blank value is not a value: it clears, leaving nothing stored
    svc.set("owner", REALDEBRID_TOKEN_KEY, "sk-RealDebrid-token")
    svc.set("owner", REALDEBRID_TOKEN_KEY, "   ")
    assert svc.describe("owner") == {}


def test_list_reports_which_users_have_secrets():
    db = Database(":memory:")
    svc = UserServices(db, _cipher())
    svc.set("owner", REALDEBRID_TOKEN_KEY, "k")
    svc.set("partner", ADDON_URL_KEY, "u")
    assert sorted(svc.list()) == ["owner", "partner"]
    svc.remove("partner", ADDON_URL_KEY)
    assert svc.list() == ["owner"]


def test_the_cipher_roundtrips_and_derives_from_the_env_secret():
    cipher = ServiceCipher("some-rest-secret")
    token = cipher.encrypt("sk-value")
    assert token != "sk-value"  # encrypted at rest, not the plaintext
    assert cipher.decrypt(token) == "sk-value"
    # the same secret always derives the same key, so a restart can still decrypt
    assert derive_key("some-rest-secret") == derive_key("some-rest-secret")
    assert derive_key("some-rest-secret") != derive_key("a-different-secret")


# --- routes --------------------------------------------------------------------------------


async def test_get_services_reports_configured_without_values(env):
    assert (await env.client.get("/v1/me/services")).json() == {"services": {}, "updated_at": None}
    await env.client.put(
        "/v1/me/services",
        json={REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token", ADDON_URL_KEY: None},
    )
    services = (await env.client.get("/v1/me/services")).json()["services"]
    assert services[REALDEBRID_TOKEN_KEY]["set"] is True
    assert services[REALDEBRID_TOKEN_KEY]["trailer"] == "oken"
    assert "sk-RealDebrid-token" not in str(services)


async def test_put_services_stores_and_masks_the_values(env):
    r = await env.client.put(
        "/v1/me/services",
        json={
            REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token",
            ADDON_URL_KEY: "https://comet.example/stream",
        },
    )
    assert r.status_code == 200
    services = r.json()["services"]
    assert set(services) == {REALDEBRID_TOKEN_KEY, ADDON_URL_KEY}
    assert services[REALDEBRID_TOKEN_KEY]["set"] is True
    assert services[ADDON_URL_KEY]["set"] is True
    assert "sk-RealDebrid-token" not in str(services)
    assert (
        services[ADDON_URL_KEY]["trailer"] == "ream"
    )  # last four characters, not the whole address
    # the plaintext is delivered only to the raw endpoint, for the TV
    assert (await env.client.get("/v1/me/services/raw")).json() == {
        REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token",
        ADDON_URL_KEY: "https://comet.example/stream",
    }


async def test_clearing_a_service_removes_it(env):
    await env.client.put("/v1/me/services", json={REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token"})
    assert (await env.client.get("/v1/me/services")).json()["services"][REALDEBRID_TOKEN_KEY]["set"]
    await env.client.put("/v1/me/services", json={REALDEBRID_TOKEN_KEY: None})
    assert (await env.client.get("/v1/me/services")).json()["services"] == {}
    assert (await env.client.get("/v1/me/services/raw")).json() == {}


async def test_anonymous_cannot_touch_the_services_route(env):
    r = await anon_client(env).get("/v1/me/services")
    assert r.status_code == 401
    r = await anon_client(env).put(
        "/v1/me/services", json={REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token"}
    )
    assert r.status_code == 401


async def test_another_user_cannot_read_a_stored_secret(env):
    await env.client.put("/v1/me/services", json={REALDEBRID_TOKEN_KEY: "owner-only-secret"})
    partner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    try:
        # the masked view shows nothing; the raw endpoint returns no plaintext
        assert (await partner.get("/v1/me/services")).json()["services"] == {}
        assert (await partner.get("/v1/me/services/raw")).json() == {}
    finally:
        await partner.aclose()


async def test_unknown_key_is_refused(env):
    r = await env.client.put("/v1/me/services", json={"unknown_key": "value"})
    assert r.status_code == 400
    assert (await env.client.get("/v1/me/services")).json()["services"] == {}


async def test_no_secret_leaves_the_response_or_the_log(env, caplog):
    with caplog.at_level("INFO"):
        await env.client.put(
            "/v1/me/services",
            json={REALDEBRID_TOKEN_KEY: "sk-RealDebrid-token"},
        )
        services = (await env.client.get("/v1/me/services")).json()["services"]
    assert "sk-RealDebrid-token" not in str(services)
    assert "sk-RealDebrid-token" not in caplog.text
