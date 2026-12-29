"""A stand-in engine claim service for `httpx.MockTransport`."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote

import httpx

OPEN_STATES = ("draining", "active")
PUBLIC_FIELDS = (
    "id",
    "state",
    "expires_at",
    "max_expires_at",
    "ready_by",
    "waiting_for",
    "link",
    "reason",
)


def _rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_rfc3339(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


class MockClaimService:
    """Holds at most one open claim and answers the five endpoints of the contract."""

    def __init__(self, ttl_s: int = 1800, renew_s: int = 600, max_ttl_s: int = 7200):
        self.ttl_s = ttl_s
        self.renew_s = renew_s
        self.max_ttl_s = max_ttl_s
        self.refuse_with: tuple[str, str | None] | None = None
        self.token: str | None = None
        self.unauthorized = False
        self.forbidden = False
        self.requests: list[httpx.Request] = []
        self.claims: dict[str, dict[str, Any]] = {}
        self._open_id: str | None = None
        self._next_id = 1

    def expire(self) -> None:
        """Close the open claim on the service's clock."""
        if self._open_id is not None:
            self.claims[self._open_id]["state"] = "expired"
            self._open_id = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        auth = request.headers.get("Authorization", "")
        if self.unauthorized or not auth.startswith("Bearer "):
            return httpx.Response(401, json={"error": "unauthorized"})
        token = auth[len("Bearer ") :]
        if self.token is not None and token != self.token:
            return httpx.Response(401, json={"error": "unauthorized"})
        if self.forbidden:
            return httpx.Response(403, json={"reason": "forbidden"})

        path = request.url.path.rstrip("/")
        segments = [unquote(segment) for segment in path.split("/") if segment]
        method = request.method.upper()
        if method == "POST":
            if path.endswith("/renew") and len(segments) >= 2:
                return self._renew(segments[-2])
            return self._ask(request)
        if method == "DELETE":
            claim_id = segments[-1] if segments else ""
            return self._release(claim_id)
        if method == "GET":
            if "engine" in request.url.params or "client_ref" in request.url.params:
                return self._lookup(request)
            claim_id = segments[-1] if segments else ""
            return self._get(claim_id)
        return httpx.Response(405)

    def _public(self, claim: dict[str, Any]) -> dict[str, Any]:
        return {field: claim[field] for field in PUBLIC_FIELDS if field in claim}

    def _ask(self, request: httpx.Request) -> httpx.Response:
        if self.refuse_with is not None:
            reason, holder_kind = self.refuse_with
            body: dict[str, Any] = {"reason": reason}
            if holder_kind is not None:
                body["holder_kind"] = holder_kind
            return httpx.Response(409, json=body)
        if self._open_id is not None:
            return httpx.Response(409, json={"reason": "held", "holder_kind": "other"})
        body = json.loads(request.content.decode("utf-8"))
        now = datetime.now(UTC)
        claim_id = f"claim-{self._next_id}"
        self._next_id += 1
        claim = {
            "id": claim_id,
            "state": "active",
            "expires_at": _rfc3339(now + timedelta(seconds=self.ttl_s)),
            "max_expires_at": _rfc3339(now + timedelta(seconds=self.max_ttl_s)),
            "ready_by": _rfc3339(now),
            "engine": body.get("engine"),
            "client_ref": body.get("client_ref"),
            "job_reason": body.get("reason"),
            "ttl_s": body.get("ttl_s"),
        }
        self.claims[claim_id] = claim
        self._open_id = claim_id
        return httpx.Response(201, json=self._public(claim))

    def _lookup(self, request: httpx.Request) -> httpx.Response:
        if self._open_id is None:
            return httpx.Response(404, json={"reason": "not_found"})
        claim = self.claims[self._open_id]
        if claim["state"] not in OPEN_STATES:
            return httpx.Response(404, json={"reason": "not_found"})
        engine = request.url.params.get("engine")
        client_ref = request.url.params.get("client_ref")
        if claim.get("engine") != engine or claim.get("client_ref") != client_ref:
            return httpx.Response(404, json={"reason": "not_found"})
        return httpx.Response(200, json=self._public(claim))

    def _get(self, claim_id: str) -> httpx.Response:
        claim = self.claims.get(claim_id)
        if claim is None:
            return httpx.Response(404, json={"reason": "not_found"})
        return httpx.Response(200, json=self._public(claim))

    def _renew(self, claim_id: str) -> httpx.Response:
        claim = self.claims.get(claim_id)
        if claim is None or claim["state"] not in OPEN_STATES:
            return httpx.Response(409, json={"reason": "gone"})
        expires = _parse_rfc3339(claim["expires_at"])
        maximum = _parse_rfc3339(claim["max_expires_at"])
        if expires >= maximum:
            return httpx.Response(409, json={"reason": "max_reached"})
        new_expires = min(expires + timedelta(seconds=self.renew_s), maximum)
        claim["expires_at"] = _rfc3339(new_expires)
        return httpx.Response(200, json={"expires_at": claim["expires_at"]})

    def _release(self, claim_id: str) -> httpx.Response:
        claim = self.claims.get(claim_id)
        if claim is None:
            return httpx.Response(404, json={"reason": "not_found"})
        if claim["state"] in OPEN_STATES:
            claim["state"] = "released"
        if self._open_id == claim_id:
            self._open_id = None
        return httpx.Response(200, json={"state": claim["state"]})
