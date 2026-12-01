"""The spoken answer, generated on the server: sentences go to an OpenAI-compatible text-to-speech service
(`[research] tts_url`) and the MP3 pieces are joined. See `ai/CONTRACT.md` ("Phone research")."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import httpx

SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")
HTTP_OK = 200
HTTP_BUSY = 429
SPEECH_FORMAT = "mp3"


class SpeechFailed(RuntimeError):
    pass


def split_sentences(text: str, limit: int) -> list[str]:
    """Sentences, each at most `limit` characters (a longer one is cut at spaces)."""
    out: list[str] = []
    for sentence in SENTENCE_RE.split(" ".join(text.split())):
        sentence = sentence.strip()
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit) or limit
            cut = cut if cut > 0 else limit
            out.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            out.append(sentence)
    return out


def read_key(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


async def synthesize(
    text: str,
    *,
    url: str,
    model: str,
    voice: str,
    speed: float,
    key: str | None,
    timeout_s: float,
    sentence_max: int,
    retry_wait_s: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """One MP3 of `text`; a busy service (429) is asked once more after a short wait."""
    parts: list[bytes] = []
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    async with httpx.AsyncClient(timeout=timeout_s, transport=transport, headers=headers) as client:
        for sentence in split_sentences(text, sentence_max):
            body = {
                "model": model,
                "input": sentence,
                "voice": voice,
                "response_format": SPEECH_FORMAT,
                "speed": speed,
            }
            for attempt in range(2):
                try:
                    resp = await client.post(url.rstrip("/") + "/audio/speech", json=body)
                except httpx.HTTPError as exc:
                    raise SpeechFailed(type(exc).__name__) from None
                if resp.status_code == HTTP_BUSY and attempt == 0:
                    await asyncio.sleep(retry_wait_s)
                    continue
                break
            if resp.status_code != HTTP_OK or not resp.content:
                raise SpeechFailed(f"status {resp.status_code}")
            parts.append(resp.content)
    if not parts:
        raise SpeechFailed("nothing to say")
    return b"".join(parts)
