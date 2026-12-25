"""Shared caption tracks proofread and translate on the server's own models, never on a user's upstream."""

from __future__ import annotations

import pytest

from tests.test_caption_source import CAPTION_SEGMENTS, queue_captions, stored_captions
from tests.test_job_report import wait_state
from tests.test_proofread import respond_with_cues
from utubot.userproviders import (
    UserProvider,
    bind_call,
    current_user,
    current_user_provider,
    server_default_calls,
    unbind_call,
)

VID = "abcdefghijk"


async def test_a_captions_job_of_an_own_upstream_user_proofreads_on_the_server_models(env):
    env.svc.user_providers.set("owner", "https://models.example.com/v1", "pk-owner")
    env.fetcher.text = "[00:00] hello there my friend [00:04] how are you doing today"
    env.fetcher.segments = list(CAPTION_SEGMENTS)
    respond_with_cues(env.llm, ["Hello there, my friend.", "How are you doing today?"])
    await queue_captions(env)
    vtt = stored_captions(env)
    assert "Hello there, my friend." in vtt and "How are you doing today?" in vtt
    proofread_requests = [r for r in env.llm.requests if r.get("auth") != "Bearer pk-owner"]
    assert len(proofread_requests) >= 1
    for req in env.llm.requests:
        assert req["auth"] != "Bearer pk-owner", f"request used the user's upstream key: {req}"


async def test_a_translation_job_of_an_own_upstream_user_translates_on_the_server_models(env):
    env.svc.user_providers.set("owner", "https://models.example.com/v1", "pk-owner")
    env.fetcher.text = "[00:00] hello there my friend [00:04] how are you doing today"
    env.fetcher.segments = list(CAPTION_SEGMENTS)
    queued = (
        await env.client.post(f"/v1/videos/{VID}/captions", json={"translate_to": "de"})
    ).json()
    doc = await wait_state(env.client, queued["job_id"])
    assert doc["state"] == "ready", doc["events"]
    for req in env.llm.requests:
        assert req["auth"] != "Bearer pk-owner", (
            f"translation request used the user's upstream key: {req}"
        )


async def test_the_block_restores_the_own_upstream_and_keeps_the_user():
    provider = UserProvider("https://models.example.com/v1", "pk-test")
    tokens = bind_call("owner", provider)
    try:
        assert current_user() == "owner"
        assert current_user_provider() is provider
        with server_default_calls():
            assert current_user_provider() is None
            assert current_user() == "owner"
        assert current_user_provider() is provider
        assert current_user() == "owner"
    finally:
        unbind_call(tokens)


async def test_the_block_restores_the_own_upstream_after_an_exception():
    provider = UserProvider("https://models.example.com/v1", "pk-test")
    tokens = bind_call("owner", provider)
    try:
        with pytest.raises(RuntimeError):
            with server_default_calls():
                assert current_user_provider() is None
                raise RuntimeError("boom")
        assert current_user_provider() is provider
        assert current_user() == "owner"
    finally:
        unbind_call(tokens)
