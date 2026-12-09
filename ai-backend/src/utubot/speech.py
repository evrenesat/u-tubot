"""Voice prompts: the phone's recording becomes text through modelgate only.

The audio is posted here as multipart, sent on to modelgate's `POST /v1/audio/transcriptions`
with the configured alias (EVR-464), and only the text comes back. Nothing is stored: no file,
no transcript row, no log of the bytes or the words; the log keeps the client, alias, size and
duration.
"""

from __future__ import annotations

import io
import logging
import time
import wave
from array import array
from dataclasses import dataclass

import httpx

from .captions.asr import normalize_language
from .config import Config

log = logging.getLogger("utubot.speech")

MSG_NOT_CONFIGURED = "Speech is not configured on this server; type the cut instead."
MSG_BUSY = "Speech service is busy, try again or type it."
MSG_FAILED = "Speech could not be transcribed, try again or type it."
MSG_EMPTY = "The recording was empty; try again or type it."
MSG_TOO_LARGE = "The recording is too long or too large; try again or type it."
# the recogniser's prompt (OpenAI-style `prompt`) is the context it should expect: a short list of names and words
PROMPT_MAX_CHARS = 600
MAX_WORDS = 400
MAX_WORD_CHARS = 60

# OpenAI-compatible STT servers often pick the decoder from the filename extension. The phone
# sends `recording.webm`/`recording.m4a`, but a client that sends a bare name gets one here.
_EXT_BY_CONTENT_TYPE = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
}


def filename_for(filename: str, content_type: str) -> str:
    """The forwarded filename, with the recording's extension when the client sent none."""
    name = (filename or "").strip() or "recording"
    if "." in name.rsplit("/", 1)[-1]:
        return name
    ext = _EXT_BY_CONTENT_TYPE.get((content_type or "").split(";")[0].strip().lower())
    return name + ext if ext else name


# The cut point is the quietest window of this length within the last stretch of a piece.
_QUIET_WINDOW_S = 0.1
_QUIET_SEARCH_S = 5.0
_PCM16_WIDTH = 2


def _quietest_frame(frames: bytes, start: int, end: int, window: int, width: int) -> int:
    """The frame index in [start, end) where a window of `window` frames is quietest."""
    samples = array("h")
    samples.frombytes(frames[start * width : end * width])
    best, best_energy = end, None
    for offset in range(0, max(len(samples) - window, 1), window):
        energy = sum(abs(v) for v in samples[offset : offset + window])
        if best_energy is None or energy < best_energy:
            best, best_energy = start + offset + window // 2, energy
    return best


def split_wav(audio: bytes, chunk_s: int) -> list[bytes]:
    """The WAV cut into pieces of about `chunk_s` seconds at quiet points; [audio] when it is
    short enough, not a 16-bit PCM WAV, or `chunk_s` is not positive."""
    if chunk_s <= 0:
        return [audio]
    try:
        with wave.open(io.BytesIO(audio)) as src:
            rate, channels, width = src.getframerate(), src.getnchannels(), src.getsampwidth()
            frames = src.readframes(src.getnframes())
    except (wave.Error, EOFError):
        return [audio]
    if width != _PCM16_WIDTH or rate <= 0 or channels <= 0:
        return [audio]
    total = len(frames) // (width * channels)
    piece = chunk_s * rate
    if total <= piece:
        return [audio]
    frame_bytes = width * channels
    window = max(int(_QUIET_WINDOW_S * rate), 1)
    search = int(_QUIET_SEARCH_S * rate)
    pieces, start = [], 0
    while total - start > piece:
        end = start + piece
        if channels == 1:
            end = _quietest_frame(frames, max(end - search, start + 1), end, window, width)
        out = io.BytesIO()
        with wave.open(out, "wb") as dst:
            dst.setnchannels(channels)
            dst.setsampwidth(width)
            dst.setframerate(rate)
            dst.writeframes(frames[start * frame_bytes : end * frame_bytes])
        pieces.append(out.getvalue())
        start = end
    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setnchannels(channels)
        dst.setsampwidth(width)
        dst.setframerate(rate)
        dst.writeframes(frames[start * frame_bytes :])
    pieces.append(out.getvalue())
    return pieces


@dataclass(frozen=True)
class Heard:
    """One piece of a recording as the recogniser heard it. `words` are `(word, confidence)` pairs when the backend
    returns word confidences (`verbose_json`), else empty: the alternatives it did not pick are not in the reply."""

    text: str
    language: str | None
    words: tuple[tuple[str, float | None], ...] = ()


def _words_of(body: dict) -> tuple[tuple[str, float | None], ...]:
    """The words of a `verbose_json` reply with a confidence when the backend gives one (`probability` or `confidence`)."""
    out: list[tuple[str, float | None]] = []
    for raw in body.get("words") if isinstance(body.get("words"), list) else []:
        word = raw.get("word") if isinstance(raw, dict) else None
        if not isinstance(word, str) or not word.strip():
            continue
        conf = raw.get("probability", raw.get("confidence"))
        if isinstance(conf, bool) or not isinstance(conf, int | float):
            conf = None
        out.append((word.strip()[:MAX_WORD_CHARS], float(conf) if conf is not None else None))
    return tuple(out[:MAX_WORDS])


class SpeechError(RuntimeError):
    """Speech failed; `message` is the plain reason shown to the owner."""

    def __init__(self, message: str, *, status: int = 503):
        super().__init__(message)
        self.message = message
        self.status = status


BACKENDS_TTL_S = 30.0
BACKENDS_TIMEOUT_S = 5.0


class SpeechService:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self._http = httpx.AsyncClient(timeout=cfg.speech.timeout_s, transport=transport)
        self._backends: tuple[float, list[dict]] | None = None

    def _provider(self):
        speech = self.cfg.speech
        name = speech.provider or self.cfg.llm.default_provider
        return name, self.cfg.llm.providers.get(name)

    async def backends(self) -> list[dict] | None:
        """modelgate's speech aliases (`GET /audio/models`), or None when it cannot be asked.

        Kept for `BACKENDS_TTL_S` so the settings page and a save do not hit modelgate each time.
        """
        now = time.monotonic()
        if self._backends is not None and now - self._backends[0] < BACKENDS_TTL_S:
            return self._backends[1]
        name, provider = self._provider()
        if provider is None:
            return None
        headers = {}
        key = self.cfg.api_key(name)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        try:
            resp = await self._http.get(
                provider.base_url.rstrip("/") + "/audio/models",
                headers=headers,
                timeout=BACKENDS_TIMEOUT_S,
            )
            resp.raise_for_status()
            data = resp.json()["data"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            log.warning("speech backends: modelgate did not list its speech aliases")
            return None
        out = [
            {
                "id": a["id"],
                "class": a.get("class", "local"),
                "balanced": bool(a.get("balanced")),
                "targets": [
                    {"engine": t.get("engine", ""), "role": t.get("role", "")}
                    for t in a.get("targets", [])
                ],
            }
            for a in data
            if isinstance(a, dict) and isinstance(a.get("id"), str)
        ]
        self._backends = (now, out)
        return out

    async def backend_choices(self, chosen: str | None) -> dict:
        """What the Voice backend picker shows: the server default, the user's choice, the list."""
        default = self.cfg.speech.alias.strip()
        current = (chosen or "").strip() or default
        listed = await self.backends()
        backends = (
            listed if listed is not None else ([{"id": current, "targets": []}] if current else [])
        )
        return {
            "listed": listed is not None,
            "default": default,
            "current": current,
            "backends": backends,
        }

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def configured(self) -> bool:
        return bool(self.cfg.speech.alias.strip())

    def limit_bytes(self) -> int:
        return self.cfg.speech.max_upload_bytes

    async def transcribe(
        self,
        audio: bytes,
        filename: str = "recording",
        content_type: str = "application/octet-stream",
        language: str | None = None,
        alias: str | None = None,
    ) -> str:
        """The text of one recording; a plain error when modelgate cannot answer.

        `alias` is the user's own voice backend; unset it follows `[speech] alias`.

        `language` is the caller's hint (the TV's UI language); when set it overrides the
        server's `[speech] language`, so the same build serves any client's language.
        """
        text, _language = await self.transcribe_detected(
            audio, filename, content_type, language, alias
        )
        return text

    async def transcribe_detected(
        self,
        audio: bytes,
        filename: str = "recording",
        content_type: str = "application/octet-stream",
        language: str | None = None,
        alias: str | None = None,
        prompt: str | None = None,
    ) -> tuple[str, str | None]:
        """The text of one recording and the language the recogniser heard it in (None when it did not say).

        `prompt` is the context the recogniser is biased toward (the title, the cast, the names said near the
        position); it is sent as the OpenAI-style `prompt` and cut to `PROMPT_MAX_CHARS`."""
        heard = await self.transcribe_heard(audio, filename, content_type, language, alias, prompt)
        text = " ".join(piece.text for piece in heard if piece.text)
        langs = [piece.language for piece in heard if piece.text and piece.language]
        return text, (max(set(langs), key=langs.count) if langs else None)

    async def transcribe_heard(
        self,
        audio: bytes,
        filename: str = "recording",
        content_type: str = "application/octet-stream",
        language: str | None = None,
        alias: str | None = None,
        prompt: str | None = None,
    ) -> list[Heard]:
        """Each piece of the recording as the recogniser heard it: its text, language and the words it kept
        (`verbose_json` words with their confidence, when the backend returns them)."""
        speech = self.cfg.speech
        alias = (alias or "").strip() or speech.alias.strip()

        if not alias:
            raise SpeechError(MSG_NOT_CONFIGURED, status=503)
        if not audio:
            raise SpeechError(MSG_EMPTY, status=400)
        if len(audio) > speech.max_upload_bytes:
            raise SpeechError(MSG_TOO_LARGE, status=413)
        context = (prompt or "").strip()[:PROMPT_MAX_CHARS] or None
        pieces = split_wav(audio, speech.chunk_s)
        return [
            await self._transcribe_piece(piece, filename, content_type, language, alias, context)
            for piece in pieces
        ]

    async def _transcribe_piece(
        self,
        audio: bytes,
        filename: str,
        content_type: str,
        language: str | None,
        alias: str,
        prompt: str | None = None,
    ) -> Heard:
        speech = self.cfg.speech
        hint = (language or "").strip() or speech.language
        provider = speech.provider or self.cfg.llm.default_provider
        provider_cfg = self.cfg.llm.providers.get(provider)
        if provider_cfg is None:
            raise SpeechError(MSG_NOT_CONFIGURED, status=503)

        url = provider_cfg.base_url.rstrip("/") + "/audio/transcriptions"
        headers = {}
        key = self.cfg.api_key(provider)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        data = {"model": alias, "response_format": "verbose_json"}
        if hint:
            data["language"] = hint
        if prompt:
            data["prompt"] = prompt

        started = time.monotonic()
        try:
            resp = await self._http.post(
                url,
                headers=headers,
                data=data,
                files={"file": (filename_for(filename, content_type), audio, content_type)},
            )
        except httpx.TimeoutException as exc:
            log.warning("speech timed out: alias=%s bytes=%s", alias, len(audio))
            raise SpeechError(MSG_BUSY, status=503) from exc
        except httpx.HTTPError as exc:
            # Unreachable modelgate is "busy" to the owner: retrying is the right next move.
            log.warning(
                "speech transport error: alias=%s bytes=%s error=%s",
                alias,
                len(audio),
                type(exc).__name__,
            )
            raise SpeechError(MSG_BUSY, status=503) from exc
        finally:
            log.info(
                "speech: alias=%s bytes=%s duration=%.2fs",
                alias,
                len(audio),
                time.monotonic() - started,
            )

        if resp.status_code in (429, 503, 504):
            raise SpeechError(MSG_BUSY, status=503)
        if resp.status_code == 413:
            raise SpeechError(MSG_TOO_LARGE, status=413)
        if resp.status_code >= 400:
            raise SpeechError(MSG_FAILED, status=502)

        try:
            body = resp.json()
            text = body.get("text")
            heard = body.get("language")
            words = _words_of(body)
        except (ValueError, AttributeError) as exc:
            raise SpeechError(MSG_FAILED, status=502) from exc
        if not isinstance(text, str):
            raise SpeechError(MSG_FAILED, status=502)
        return Heard(
            text.strip(),
            normalize_language(heard) if isinstance(heard, str) else None,
            words,
        )
