"""The command records of the voice remote (UTB-1657): what the live server files for `next_episode`
and `search` — behind the device's consent, with the term it heard — as the History page reads it back."""

from __future__ import annotations

import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_voice_api import as_device, pair_device
from utubot.voice import CONSENT_VERSION


@pytest.fixture
def voice_on(env):
    env.cfg.voice.enabled = True
    return env


async def consent(env, device_id: str) -> None:
    await env.client.put(
        f"/v1/me/devices/{device_id}/voice",
        json={"enabled": True, "consent_version": CONSENT_VERSION},
    )


async def test_the_remote_commands_are_filed_as_they_were_spoken(voice_on):
    env = voice_on
    device_id, token = await pair_device(env, "Living room TV")
    tv = as_device(env, token)
    await consent(env, device_id)

    filed = await tv.post(
        "/v1/voice/commands",
        json={
            "text": "  next episode ",
            "tool": "next_episode",
            "outcome": "ok",
            "marks": {"server_ms": 1.0, "act_ms": 12.5},
        },
    )
    assert filed.status_code == 200 and filed.json()["stored"] is True
    await tv.post(
        "/v1/voice/commands",
        json={
            "text": "search youtube for dexter",
            "tool": "search",
            "args": {"query": "dexter", "source": "youtube"},
            "outcome": "ok",
        },
    )

    listing = (await env.client.get("/v1/voice/commands?limit=10")).json()
    assert [c["tool"] for c in listing["commands"]] == ["search", "next_episode"]
    search, next_episode = listing["commands"]
    assert search["args"] == {"query": "dexter", "source": "youtube"}
    assert search["text"] == "search youtube for dexter" and search["device"] == "Living room TV"
    assert next_episode["args"] == {} and next_episode["text"] == "next episode"
    assert next_episode["marks"] == {"server_ms": 1.0, "act_ms": 12.5}
    assert "audio" not in next_episode

    other = as_device(env, OTHER_TOKEN)
    assert (await other.get("/v1/voice/commands")).json()["commands"] == []


async def test_a_device_without_consent_files_no_remote_command(voice_on):
    env = voice_on
    _, token = await pair_device(env, "Bedroom")
    tv = as_device(env, token)
    for tool, args in (("next_episode", {}), ("search", {"query": "dexter"})):
        assert (
            await tv.post("/v1/voice/commands", json={"text": tool, "tool": tool, "args": args})
        ).status_code == 403
    assert (await env.client.get("/v1/voice/commands")).json()["commands"] == []


async def test_a_command_that_did_not_run_is_kept_as_refused(voice_on):
    """The live server maps its outcomes onto the route's vocabulary; a refusal and an unclear phrase stay readable."""
    env = voice_on
    device_id, token = await pair_device(env, "Den TV")
    tv = as_device(env, token)
    await consent(env, device_id)

    for outcome, text in (
        ("refused", "next episode"),
        ("none", "the weather in Prague"),
        ("failed", "next episode"),
    ):
        assert (
            await tv.post(
                "/v1/voice/commands",
                json={"text": text, "tool": "next_episode", "outcome": outcome},
            )
        ).status_code == 200

    listing = (await env.client.get("/v1/voice/commands?limit=10")).json()
    assert [c["outcome"] for c in listing["commands"]] == ["failed", "none", "refused"]
