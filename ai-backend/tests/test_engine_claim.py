"""The engine claim client against a mocked claim service (`ai/ENGINE_CLAIM_CONTRACT.md`)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from tests.mock_claims import MockClaimService
from tests.test_engine_claim_contract import ASK_REASONS
from utubot.config import Config, EngineClaimConfig
from utubot.engine_claim import (
    SENTENCES,
    Claim,
    ClaimError,
    ClaimLost,
    ClaimRefused,
    EngineClaimClient,
    sentence,
)

TOKEN = "claim-token-for-tests"
TOKEN_ENV = "UTUBOT_TEST_CLAIM_TOKEN"


@pytest.fixture(autouse=True)
def claim_token(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, TOKEN)


def claim_config(url: str = "http://claims.test") -> EngineClaimConfig:
    return EngineClaimConfig(url=url, token_env=TOKEN_ENV, engine="vision")


def claim_client(
    service: MockClaimService,
    *,
    client_ref: str = "backend-1",
    cfg: EngineClaimConfig | None = None,
) -> EngineClaimClient:
    return EngineClaimClient(
        cfg or claim_config(),
        client_ref,
        transport=httpx.MockTransport(service.handler),
    )


async def test_ask_returns_a_claim_and_sends_the_contract_body():
    service = MockClaimService()
    client = claim_client(service)
    claim = await client.ask("job-42")
    assert claim.id == "claim-1"
    assert claim.state == "active"
    request = service.requests[0]
    body = json.loads(request.content)
    assert body == {
        "engine": "vision",
        "reason": "job-42",
        "ttl_s": 1800,
        "client_ref": "backend-1",
    }
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert request.headers["Content-Type"] == "application/json"


async def test_a_forced_held_owner_409_refuses_with_its_sentence():
    service = MockClaimService()
    service.refuse_with = ("held", "owner")
    client = claim_client(service)
    with pytest.raises(ClaimRefused) as caught:
        await client.ask("job-1")
    assert caught.value.reason == "held"
    assert caught.value.holder_kind == "owner"
    assert sentence("held", "owner") != sentence("held", "other")
    assert sentence("held", "owner") == "The engine is in use by the owner right now."


def test_every_reason_has_a_non_empty_sentence():
    assert set(SENTENCES) == set(ASK_REASONS)
    for reason in ASK_REASONS:
        assert SENTENCES[reason].strip()
        assert sentence(reason).strip()
    assert sentence("unknown_reason") == "The engine is not available right now."


async def test_renew_extends_the_expiry_and_expiry_loses_the_claim():
    service = MockClaimService()
    client = claim_client(service)
    claim = await client.ask("job-1")
    new_expires = await client.renew(claim.id)
    assert new_expires > claim.expires_at
    service.expire()
    with pytest.raises(ClaimLost) as caught:
        await client.renew(claim.id)
    assert caught.value.reason == "gone"


async def test_release_twice_is_fine_and_lookup_of_another_ref_is_none():
    service = MockClaimService()
    client = claim_client(service)
    claim = await client.ask("job-1")
    await client.release(claim.id)
    await client.release(claim.id)
    other = claim_client(service, client_ref="backend-2")
    assert await other.lookup() is None
    assert await client.lookup() is None


async def test_a_transport_error_is_engine_down_without_the_url():
    def broken(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    cfg = claim_config("http://claims.test/secret-claim-path")
    client = EngineClaimClient(cfg, "backend-1", transport=httpx.MockTransport(broken))
    with pytest.raises(ClaimRefused) as caught:
        await client.ask("job-1")
    assert caught.value.reason == "engine_down"
    assert cfg.url not in str(caught.value)
    assert TOKEN not in str(caught.value)


def test_engine_claim_config_needs_a_url():
    with pytest.raises(ValidationError):
        EngineClaimConfig(token_env=TOKEN_ENV, engine="vision")


def test_config_has_no_engine_claim_by_default():
    assert Config().engine_claim is None


def test_claim_parse_rejects_a_missing_field():
    answer = {
        "id": "c1",
        "state": "active",
        "expires_at": "2026-11-24T20:00:00Z",
        "max_expires_at": "2026-11-24T22:00:00Z",
        "ready_by": "2026-11-24T20:00:00Z",
    }
    claim = Claim.parse(answer)
    assert claim.expires_at.tzinfo is not None
    missing = {key: value for key, value in answer.items() if key != "ready_by"}
    with pytest.raises(ClaimError) as caught:
        Claim.parse(missing)
    assert str(caught.value) == "bad answer"
