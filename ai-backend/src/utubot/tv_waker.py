"""The host's TV waker (`GET /state?tv=`, `POST /wake?tv=`): before a briefing is sent to an idle TV the backend asks the
waker to wake its screen. The waker address and the device-name map come from `[voice]`; the bearer token is read only from
the environment variable named by `[voice] tv_waker_token_env` (the vault item `tv-waker-token` supplies it through
`vault-run`). No token or address is logged; an unreachable or unset waker leaves the caller to send the command anyway."""

from __future__ import annotations

import logging

import httpx

from .config import Config

log = logging.getLogger(__name__)


class TvWaker:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self.transport = transport

    def short_name(self, device_name: str) -> str | None:
        names = self.cfg.voice.tv_waker_names
        if device_name in names:
            return names[device_name] or None
        folded = device_name.strip().casefold()
        for name, short in names.items():
            if name.strip().casefold() == folded:
                return short or None
        return None

    def configured(self) -> bool:
        return bool(self.cfg.voice.tv_waker_url.strip()) and bool(self.cfg.tv_waker_token())

    async def wake(self, device_name: str) -> bool:
        """Wake the named paired TV; False when the waker is unset, the device is unmapped or the call fails."""
        url = self.cfg.voice.tv_waker_url.strip().rstrip("/")
        token = self.cfg.tv_waker_token()
        short = self.short_name(device_name)
        if not url or not token or not short:
            return False
        path = self.cfg.voice.tv_waker_wake_path
        target = f"{url}/{path.lstrip('/')}"
        try:
            async with httpx.AsyncClient(
                timeout=self.cfg.voice.tv_waker_timeout_s, transport=self.transport
            ) as client:
                response = await client.post(
                    target,
                    params={"tv": short},
                    headers={"Authorization": f"Bearer {token}"},
                )
            if response.is_success:
                return True
            log.warning("the TV waker answered %s", response.status_code)
            return False
        except httpx.HTTPError as exc:
            log.warning("the TV waker did not answer: %s", type(exc).__name__)
            return False
