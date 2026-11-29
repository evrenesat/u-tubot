"""The web home's server version is the deployed build's version, the same one /v1/health reports."""

from __future__ import annotations


async def test_status_version_matches_health(env):
    health = (await env.client.get("/v1/health")).json()
    status = (await env.client.get("/v1/status")).json()
    assert status["version"] == health["version"]
