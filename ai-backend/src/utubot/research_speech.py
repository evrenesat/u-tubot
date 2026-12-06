"""The spoken answer, generated on the server: sentences go to an OpenAI-compatible text-to-speech service
(`[research] tts_url`) and the MP3 pieces are joined. See `ai/CONTRACT.md` ("Phone research")."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path

import httpx

log = logging.getLogger("utubot.research.speech")
SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")
HTTP_OK = 200
HTTP_BUSY = 429
SPEECH_FORMAT = "mp3"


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
MPEG1_SAMPLES = 1152
MPEG2_SAMPLES = 576
RATE_STEPS = 3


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
    """One MP3 of `text`; a busy service (429) is asked once more after a short wait.

    Each sentence's synthesis time and audio length are logged (no text): the one line per answer
    that tells a slow service from a slow player.
    """
    parts: list[bytes] = []
    timings: list[tuple[float, float]] = []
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
            started = time.monotonic()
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
            timings.append((time.monotonic() - started, audio_seconds(resp.content)))
            parts.append(resp.content)
    if not parts:
        raise SpeechFailed("nothing to say")
    audio = join_mp3(parts)
    log_timings(timings, audio_seconds(audio))
    return audio


def log_timings(timings: list[tuple[float, float]], total_s: float) -> None:
    """One line per answer: sentence count, synthesis seconds per sentence, audio seconds per sentence."""
    synth = [round(s, 2) for s, _ in timings]
    audio = [round(a, 2) for _, a in timings]
    log.info(
        "spoken answer made: %d sentences, synth_s=%s audio_s=%s total_audio_s=%.2f",
        len(timings),
        synth,
        audio,
        total_s,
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


def audio_seconds(data: bytes) -> float:
    """Play length of MP3 frames from their headers (0 when the bytes are not MP3 frames)."""
    data = data[_id3_length(data) :]
    seconds = 0.0
    while True:
        size = _frame_length(data)
        if not size or size > len(data):
            return seconds
        version = (data[1] >> 3) & 3
        samples = MPEG1_SAMPLES if version == MPEG1 else MPEG2_SAMPLES
        seconds += samples / MP3_RATES[version][(data[2] >> 2) & 3]
        data = data[size:]


def join_mp3(pieces: list[bytes]) -> bytes:
    """One MP3 from several: the pieces' tags and info frames are dropped so the player counts the frames itself."""
    return b"".join(clean_mp3(p) for p in pieces)
