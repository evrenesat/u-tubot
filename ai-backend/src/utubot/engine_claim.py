"""The backend's client for the engine claim service (`ai/ENGINE_CLAIM_CONTRACT.md`)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from .config import EngineClaimConfig

log = logging.getLogger(__name__)

STATES = ("draining", "active", "released", "expired", "failed")
OPEN_STATES = ("draining", "active")
NO_SENTENCE = "The engine is not available right now."
HELD_OWNER_SENTENCE = "The engine is in use by the owner right now."

SENTENCES: dict[str, str] = {
    "held": "The engine is in use right now.",
    "other_mode": "The engine is in video mode right now.",
    "engine_down": "The engine is not reachable right now.",
    "actuator_failed": "The engine could not be prepared right now.",
    "runs_busy": "Other work on the engine did not finish in time.",
    "drain_timeout": "The engine did not become free in time.",
    "max_reached": "This claim reached its time limit.",
    "cooldown": "The engine was claimed a short while ago; try again in a few minutes.",
    "budget": "The engine has used its claim time for today.",
}


def sentence(reason: str | None, holder_kind: str | None = None) -> str:
    """The plain sentence a request shows for a reason; unknown reasons get the generic one."""
    if reason == "held" and holder_kind == "owner":
        return HELD_OWNER_SENTENCE
    return SENTENCES.get(reason or "", NO_SENTENCE)


class ClaimError(Exception):
    """The claim service answered with something that is not the contract's object."""


class ClaimRefused(Exception):
    """A claim was refused (409, 401, 403 or a transport error)."""

    def __init__(self, reason: str, holder_kind: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.holder_kind = holder_kind


class ClaimLost(Exception):
    """A claim can no longer be kept: `max_reached` or `gone`."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _parse_time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("time is not a string")
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("time is not aware")
    return moment.astimezone(UTC)


def _optional_str(value: Any) -> str | None:
    return None if value is None else str(value)


@dataclass(frozen=True)
class Claim:
    id: str
    state: str
    expires_at: datetime
    max_expires_at: datetime
    ready_by: datetime
    waiting_for: str | None = None
    link: str | None = None
    reason: str | None = None

    @classmethod
    def parse(cls, data: Any) -> Claim:
        if not isinstance(data, dict):
            raise ClaimError("bad answer")
        for field in ("id", "state", "expires_at", "max_expires_at", "ready_by"):
            if field not in data:
                raise ClaimError("bad answer")
        try:
            expires_at = _parse_time(data["expires_at"])
            max_expires_at = _parse_time(data["max_expires_at"])
            ready_by = _parse_time(data["ready_by"])
        except (TypeError, ValueError):
            raise ClaimError("bad answer") from None
        state = str(data["state"])
        if state not in STATES:
            raise ClaimError("bad answer")
        return cls(
            id=str(data["id"]),
            state=state,
            expires_at=expires_at,
            max_expires_at=max_expires_at,
            ready_by=ready_by,
            waiting_for=_optional_str(data.get("waiting_for")),
            link=_optional_str(data.get("link")),
            reason=_optional_str(data.get("reason")),
        )


class EngineClaimClient:
    """One client for the claim service; every call reads the bearer token from the env."""

    def __init__(
        self,
        cfg: EngineClaimConfig,
        client_ref: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.cfg = cfg
        self.client_ref = client_ref
        self._transport = transport

    def _base_url(self) -> str:
        return self.cfg.url.rstrip("/")

    def _claim_url(self, claim_id: str, suffix: str = "") -> str:
        return f"{self._base_url()}/{quote(claim_id, safe='')}{suffix}"

    def _headers(self, token: str, json_body: bool = False) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {token}"}
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _token(self) -> str:
        return os.environ[self.cfg.token_env]

    @staticmethod
    def _body(resp: httpx.Response) -> dict[str, Any]:
        try:
            data = resp.json()
        except ValueError:
            raise ClaimError("bad answer") from None
        if not isinstance(data, dict):
            raise ClaimError("bad answer")
        return data

    @staticmethod
    def _refusal(data: dict[str, Any]) -> ClaimRefused:
        if "reason" not in data:
            raise ClaimError("bad answer")
        holder = data.get("holder_kind")
        return ClaimRefused(str(data["reason"]), str(holder) if holder is not None else None)

    async def ask(self, job_id: str) -> Claim:
        token = self._token()
        body = {
            "engine": self.cfg.engine,
            "reason": job_id,
            "ttl_s": self.cfg.ttl_s,
            "client_ref": self.client_ref,
        }
        try:
            async with httpx.AsyncClient(transport=self._transport) as client:
                resp = await client.post(
                    self.cfg.url, json=body, headers=self._headers(token, json_body=True)
                )
        except httpx.HTTPError:
            raise ClaimRefused("engine_down") from None
        if resp.status_code == 201:
            return Claim.parse(self._body(resp))
        if resp.status_code == 409:
            raise self._refusal(self._body(resp))
        if resp.status_code == 401:
            raise ClaimRefused("unauthorized")
        if resp.status_code == 403:
            raise ClaimRefused("forbidden")
        raise ClaimError("bad answer")

    async def lookup(self) -> Claim | None:
        token = self._token()
        params = {"engine": self.cfg.engine, "client_ref": self.client_ref}
        try:
            async with httpx.AsyncClient(transport=self._transport) as client:
                resp = await client.get(self.cfg.url, params=params, headers=self._headers(token))
        except httpx.HTTPError:
            raise ClaimRefused("engine_down") from None
        if resp.status_code == 404:
            return None
        if resp.status_code == 200:
            return Claim.parse(self._body(resp))
        if resp.status_code == 401:
            raise ClaimRefused("unauthorized")
        if resp.status_code == 403:
            raise ClaimRefused("forbidden")
        raise ClaimError("bad answer")

    async def get(self, claim_id: str) -> Claim | None:
        token = self._token()
        try:
            async with httpx.AsyncClient(transport=self._transport) as client:
                resp = await client.get(self._claim_url(claim_id), headers=self._headers(token))
        except httpx.HTTPError:
            raise ClaimRefused("engine_down") from None
        if resp.status_code == 404:
            return None
        if resp.status_code == 200:
            return Claim.parse(self._body(resp))
        if resp.status_code == 401:
            raise ClaimRefused("unauthorized")
        if resp.status_code == 403:
            raise ClaimRefused("forbidden")
        raise ClaimError("bad answer")

    async def renew(self, claim_id: str) -> datetime:
        token = self._token()
        try:
            async with httpx.AsyncClient(transport=self._transport) as client:
                resp = await client.post(
                    self._claim_url(claim_id, "/renew"), headers=self._headers(token)
                )
        except httpx.HTTPError:
            raise ClaimRefused("engine_down") from None
        if resp.status_code == 200:
            data = self._body(resp)
            if "expires_at" not in data:
                raise ClaimError("bad answer")
            try:
                return _parse_time(data["expires_at"])
            except (TypeError, ValueError):
                raise ClaimError("bad answer") from None
        if resp.status_code == 409:
            data = self._body(resp)
            if "reason" not in data:
                raise ClaimError("bad answer")
            raise ClaimLost(str(data["reason"]))
        if resp.status_code == 404:
            raise ClaimLost("gone")
        if resp.status_code == 401:
            raise ClaimRefused("unauthorized")
        if resp.status_code == 403:
            raise ClaimRefused("forbidden")
        raise ClaimError("bad answer")

    async def release(self, claim_id: str) -> None:
        token = self._token()
        try:
            async with httpx.AsyncClient(transport=self._transport) as client:
                resp = await client.delete(self._claim_url(claim_id), headers=self._headers(token))
        except httpx.HTTPError as exc:
            log.warning("engine claim release failed: %s", type(exc).__name__)
            return
        if resp.status_code not in (200, 404):
            log.warning("engine claim release answered HTTP %d", resp.status_code)
