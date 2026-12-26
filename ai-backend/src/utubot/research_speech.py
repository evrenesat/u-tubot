"""The spoken answer, generated on the server: sentences go to an OpenAI-compatible text-to-speech service
(`[research] tts_url`) and the MP3 pieces are joined. See `ai/CONTRACT.md` ("Phone research")."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")
HTTP_OK = 200
HTTP_BUSY = 429
SPEECH_FORMAT = "mp3"
# The first sentence is cut at a clause this long, so the voice starts after a few words and not after the whole
# sentence; the marks are the ones that end a breath in the answers. Assumptions carried over from the first
# measurement of the wait (UTB-671), not tuned on the owner's service.
FIRST_SEGMENT_MAX_CHARS = 120
CLAUSE_MARKS = (",", ";", ":")


MP3_BITRATES = {
    True: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    False: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
MP3_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
ID3_HEADER = 10
ID3_FOOTER = 10
XING_SEARCH = 64
SYNC_MASK = 0xE0
MPEG1 = 3
LAYER3 = 1
BITRATE_STEPS = 15
RATE_STEPS = 3


class SpeechFailed(RuntimeError):
    pass


def first_clause(sentence: str, limit: int) -> list[str]:
    """A first sentence longer than `limit` cut after its last comma, semicolon or colon within `limit`, so the
    voice starts after a few words; with no such mark the sentence stays whole."""
    if len(sentence) <= limit:
        return [sentence]
    cut = max(sentence.rfind(mark, 0, limit) for mark in CLAUSE_MARKS)
    if cut <= 0:
        return [sentence]
    return [part for part in (sentence[: cut + 1].strip(), sentence[cut + 1 :].strip()) if part]


def split_sentences(text: str, limit: int, first: int | None = None) -> list[str]:
    """Sentences, each at most `limit` characters (a longer one is cut at spaces); `first` cuts a long first
    sentence at a clause, so the first sound comes sooner."""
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
    if first is not None and out:
        out[:1] = first_clause(out[0], first)
    return out


def read_key(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


async def _say(client: httpx.AsyncClient, url: str, body: dict, retry_wait_s: float) -> bytes:
    """One sentence's MP3; a busy service (429) is asked once more after a short wait."""
    for attempt in range(2):
        try:
            resp = await client.post(url, json=body)
        except httpx.HTTPError as exc:
            raise SpeechFailed(type(exc).__name__) from None
        if resp.status_code == HTTP_BUSY and attempt == 0:
            await asyncio.sleep(retry_wait_s)
            continue
        break
    if resp.status_code != HTTP_OK or not resp.content:
        raise SpeechFailed(f"status {resp.status_code}")
    return resp.content


async def synthesize_sentences(
    sentences: list[str],
    *,
    url: str,
    model: str,
    voice: str,
    speed: float,
    key: str | None,
    timeout_s: float,
    retry_wait_s: float,
    on_segment: Callable[[int, bytes], Awaitable[None]] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """The MP3 of every sentence, asked for one after another (the caller holds the service's lock). `on_segment(index,
    mp3)` runs as each sentence comes back, so a caller can store and play the first one before the rest are made."""
    if not sentences:
        raise SpeechFailed("nothing to say")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    endpoint = url.rstrip("/") + "/audio/speech"
    parts: list[bytes] = []
    async with httpx.AsyncClient(timeout=timeout_s, transport=transport, headers=headers) as client:
        for index, sentence in enumerate(sentences):
            body = {
                "model": model,
                "input": sentence,
                "voice": voice,
                "response_format": SPEECH_FORMAT,
                "speed": speed,
            }
            piece = await _say(client, endpoint, body, retry_wait_s)
            parts.append(piece)
            if on_segment is not None:
                await on_segment(index, piece)
    return join_mp3(parts)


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
    """One MP3 of `text`, sentence by sentence; a busy service (429) is asked once more after a short wait."""
    return await synthesize_sentences(
        split_sentences(text, sentence_max),
        url=url,
        model=model,
        voice=voice,
        speed=speed,
        key=key,
        timeout_s=timeout_s,
        retry_wait_s=retry_wait_s,
        transport=transport,
    )


def _id3_length(data: bytes) -> int:
    """Bytes of a leading ID3v2 tag (header, body, optional footer), 0 when there is none."""
    if len(data) < ID3_HEADER or data[:3] != b"ID3":
        return 0
    size = 0
    for byte in data[6:10]:
        size = (size << 7) | (byte & 0x7F)
    footer = ID3_FOOTER if data[5] & 0x10 else 0
    return min(len(data), ID3_HEADER + size + footer)


def _frame_length(data: bytes) -> int | None:
    """Length of the MPEG Layer III frame that starts `data`, None when it does not start with one."""
    if len(data) < 4 or data[0] != 0xFF or data[1] & SYNC_MASK != SYNC_MASK:
        return None
    version, layer = (data[1] >> 3) & 3, (data[1] >> 1) & 3
    bitrate, rate = data[2] >> 4, (data[2] >> 2) & 3
    if layer != LAYER3 or version == 1 or bitrate in (0, BITRATE_STEPS) or rate == RATE_STEPS:
        return None
    mpeg1 = version == MPEG1
    kbps = MP3_BITRATES[mpeg1][bitrate]
    hz = MP3_RATES[version][rate]
    return (144 if mpeg1 else 72) * kbps * 1000 // hz + ((data[2] >> 1) & 1)


def clean_mp3(piece: bytes) -> bytes:
    """The audio frames of one MP3: no ID3v2 tag and no Xing/Info frame (their length would describe this piece only)."""
    data = piece[_id3_length(piece) :]
    size = _frame_length(data)
    if size and (b"Xing" in data[:XING_SEARCH] or b"Info" in data[:XING_SEARCH]):
        data = data[size:]
    return data


def join_mp3(pieces: list[bytes]) -> bytes:
    """One MP3 from several: the pieces' tags and info frames are dropped so the player counts the frames itself."""
    return b"".join(clean_mp3(p) for p in pieces)
