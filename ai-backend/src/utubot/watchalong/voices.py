"""Speech for remarks and answers. The backend talks to a `VoiceEngine`; version 1 has one adapter, the speech
service of `[research] tts_*` (English, built-in voices, no cloning)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol

from ..config import Config
from ..research_speech import synthesize

ENGLISH_ONLY = ("en",)
SPEECH_DIR = "watchalong-speech"
DIR_MODE = 0o700
FILE_MODE = 0o600


class VoiceEngine(Protocol):
    def voices(self) -> list[str]: ...

    def languages(self) -> list[str]: ...

    def available(self) -> bool: ...

    async def speak(self, text: str, voice: str, language: str) -> bytes: ...


class ResearchSpeechEngine:
    """The server speech of phone research (`research_speech.synthesize`), shared lock included."""

    def __init__(self, cfg: Config, research: Any):
        self.cfg, self.research = cfg, research

    def voices(self) -> list[str]:
        return list(self.cfg.watchalong.voices)

    def languages(self) -> list[str]:
        return list(ENGLISH_ONLY)

    def available(self) -> bool:
        rc = self.cfg.research
        return rc.tts_enabled and bool(rc.tts_url.strip())

    async def speak(self, text: str, voice: str, language: str) -> bytes:
        from ..research_speech import read_key

        rc = self.cfg.research
        chosen = voice if voice in self.voices() else rc.tts_voice
        async with self.research.tts_gate:
            return await synthesize(
                text[: rc.tts_max_chars],
                url=rc.tts_url,
                model=rc.tts_model,
                voice=chosen,
                speed=rc.tts_speed,
                key=read_key(rc.tts_key_file),
                timeout_s=rc.tts_timeout_s,
                sentence_max=rc.tts_sentence_max_chars,
                retry_wait_s=rc.tts_retry_wait_s,
                transport=self.research.speech_transport,
            )


class SpeechFiles:
    """The MP3 of each utterance, in a private folder, removed with its row."""

    def __init__(self, cfg: Config):
        self.dir: Path = cfg.data_dir / SPEECH_DIR

    def path(self, utterance_id: int) -> Path:
        return self.dir / f"{utterance_id}.mp3"

    def write(self, utterance_id: int, audio: bytes) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
        os.chmod(self.dir, DIR_MODE)
        target = self.path(utterance_id)
        target.write_bytes(audio)
        os.chmod(target, FILE_MODE)
        return target

    def read(self, utterance_id: int) -> bytes | None:
        try:
            return self.path(utterance_id).read_bytes()
        except OSError:
            return None

    def remove(self, utterance_id: int) -> None:
        self.path(utterance_id).unlink(missing_ok=True)
