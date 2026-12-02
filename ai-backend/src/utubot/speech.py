"""Voice prompts: the phone's recording becomes text through modelgate only.

The audio is posted here as multipart, sent on to modelgate's `POST /v1/audio/transcriptions`
with the configured alias (EVR-464), and only the text comes back. Nothing is stored: no file,
no transcript row, no log of the bytes or the words; the log keeps the client, alias, size and
duration.
"""

from __future__ import annotations

import io
import logging
import re
import time
import unicodedata
import wave
from array import array

import httpx

from .config import Config, SpeechConfig

log = logging.getLogger("utubot.speech")

MSG_NOT_CONFIGURED = "Speech is not configured on this server; type the cut instead."
MSG_BUSY = "Speech service is busy, try again or type it."
MSG_FAILED = "Speech could not be transcribed, try again or type it."
MSG_EMPTY = "The recording was empty; try again or type it."
MSG_TOO_LARGE = "The recording is too long or too large; try again or type it."
NO_SPEECH = "no_speech"

# A recording shorter than `[speech] min_speech_s` (16 kHz PCM is 12800 bytes of samples) or without voice is
# not a question; it is not sent to the speech engine. Voice is judged per FRAME_S frame of the recording with
# its mean removed (a DC offset is not voice): a frame whose RMS is above `[speech] active_frame_rms` is active,
# and at least `[speech] min_active_frames` active frames are needed.
FRAME_S = 0.05
# Words a speech engine writes for noise or hesitation; a transcript of only these is no speech.
FILLER_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "uh",
        "um",
        "umm",
        "uhm",
        "er",
        "erm",
        "eh",
        "ah",
        "ahh",
        "hmm",
        "mm",
        "mhm",
        "oh",
    }
)
# Hesitation with repeated letters ("Mmm", "Hmmm", "Uhh", "huh", "ahhh") or a single one.
FILLER_RE = re.compile(r"^(u+h*m*|h?m+|e+h*r*m*|a+h+|o+h+|h+u+h*)$")
# What a speech engine writes for silence or background (the phrases of its training captions).
HALLUCINATIONS = frozenset(
    {
        "you",
        "thank you",
        "thanks",
        "thank you for watching",
        "thanks for watching",
        "bye",
        "bye bye",
        "see you next time",
        "please subscribe",
        "subtitles by the amara org community",
    }
)
# Bracketed annotations ([BLANK_AUDIO], (silence), [Music]) and music notes (♪ la la ♪) are no words.
_ANNOTATION_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)|[♪♫♬♩][^♪♫♬♩]*[♪♫♬♩]|[♪♫♬♩]")
_WORD_BREAK_RE = re.compile(r"[\W_]+")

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
    except (wave.Error, EOFError, ValueError, RuntimeError):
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


def _pcm16_frames(audio: bytes) -> tuple[int, int, bool, array] | None:
    """(sample rate, channels, streamed, samples) of a 16-bit PCM WAV; None for anything else
    (compressed uploads). `streamed` is a header with no data size (0): its length is unknown."""
    try:
        with wave.open(io.BytesIO(audio)) as src:
            rate, channels, width = src.getframerate(), src.getnchannels(), src.getsampwidth()
            if width != _PCM16_WIDTH or rate <= 0 or channels <= 0:
                return None
            streamed = src.getnframes() == 0
            raw = src.readframes(src.getnframes())
    except (wave.Error, EOFError, ValueError, RuntimeError):
        return None
    if streamed:
        at = audio.find(b"data")
        raw = audio[at + 8 :] if at >= 0 else b""
    raw = raw[: len(raw) - len(raw) % (_PCM16_WIDTH * channels)]
    samples = array("h")
    samples.frombytes(raw)
    return rate, channels, streamed, samples


def _active_frames(samples: array, rate: int, channels: int, active_frame_rms: float) -> int:
    """How many FRAME_S frames of the recording are above `active_frame_rms` once its mean is removed."""
    if not samples:
        return 0
    mean = sum(samples) / len(samples)
    size = max(int(FRAME_S * rate), 1) * channels
    limit = active_frame_rms * active_frame_rms
    active = 0
    for start in range(0, len(samples) - size + 1, size):
        frame = samples[start : start + size]
        if sum((v - mean) ** 2 for v in frame) / size > limit:
            active += 1
    return active


def is_silent_or_short(audio: bytes, speech_cfg: SpeechConfig) -> bool:
    """True when a PCM WAV recording is shorter than `speech_cfg.min_speech_s` (its length counted over all
    channels; a streamed header with no size is not measured that way) or has fewer than
    `speech_cfg.min_active_frames` frames with voice in them. Compressed recordings cannot be measured here
    and are never rejected by it."""
    pcm = _pcm16_frames(audio)
    if pcm is None:
        return False
    rate, channels, streamed, samples = pcm
    if not streamed and len(samples) / (rate * channels) < speech_cfg.min_speech_s:
        return True
    return (
        _active_frames(samples, rate, channels, speech_cfg.active_frame_rms)
        < speech_cfg.min_active_frames
    )


def _words(text: str) -> list[str]:
    cleaned = _ANNOTATION_RE.sub(" ", unicodedata.normalize("NFC", text)).casefold()
    return [w for w in _WORD_BREAK_RE.split(cleaned) if w]


_SINGLE_CHAR_SCRIPTS_RE = re.compile(
    r"[\u1100-\u11ff\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]"
)


def _is_single_script_word(ch: str) -> bool:
    """One CJK, kana or hangul character is a word on its own (谁?)."""
    return _SINGLE_CHAR_SCRIPTS_RE.fullmatch(ch) is not None


def has_words(text: str) -> bool:
    """Whether the text holds at least two letters outside the filler words and is not a phrase
    a speech engine writes for silence. Annotations ([Music], (silence)) and punctuation do not count."""
    words = _words(text)
    chars = [ch for w in words for ch in w if ch.isalnum()]
    if len(chars) < 2 and not any(ch.isdigit() or _is_single_script_word(ch) for ch in chars):
        return False
    if " ".join(words) in HALLUCINATIONS:
        return False
    return any(w not in FILLER_WORDS and not FILLER_RE.fullmatch(w) for w in words)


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
        speech = self.cfg.speech
        alias = (alias or "").strip() or speech.alias.strip()

        if not alias:
            raise SpeechError(MSG_NOT_CONFIGURED, status=503)
        if not audio:
            raise SpeechError(MSG_EMPTY, status=400)
        if len(audio) > speech.max_upload_bytes:
            raise SpeechError(MSG_TOO_LARGE, status=413)
        if is_silent_or_short(audio, speech):
            raise SpeechError(NO_SPEECH, status=422)
        pieces = split_wav(audio, speech.chunk_s)
        texts = [
            await self._transcribe_piece(piece, filename, content_type, language, alias)
            for piece in pieces
        ]
        text = " ".join(t for t in texts if t)
        if not has_words(text):
            raise SpeechError(NO_SPEECH, status=422)
        return text

    async def _transcribe_piece(
        self, audio: bytes, filename: str, content_type: str, language: str | None, alias: str
    ) -> str:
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
        data = {"model": alias}
        if hint:
            data["language"] = hint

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
            text = resp.json().get("text")
        except (ValueError, AttributeError) as exc:
            raise SpeechError(MSG_FAILED, status=502) from exc
        if not isinstance(text, str):
            raise SpeechError(MSG_FAILED, status=502)
        return text.strip()
