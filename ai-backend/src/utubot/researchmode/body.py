"""Reading a response body under a byte cap (the plan's size cut, 2.4): the cap is checked while the
body streams, so a large answer cannot exhaust memory."""

from __future__ import annotations

from collections.abc import AsyncIterator

from ..urlguard import RequestTooLarge

READ_CHUNK_BYTES = 64 * 1024


async def read_capped(chunks: AsyncIterator[bytes], limit: int) -> bytes:
    body = bytearray()
    async for chunk in chunks:
        body.extend(chunk)
        if len(body) > limit:
            raise RequestTooLarge("response was too large")
    return bytes(body)
