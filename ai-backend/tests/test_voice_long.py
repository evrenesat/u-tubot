"""One real long voice question, end to end: a minute of speech is posted to `POST /v1/speech` the
way the phone posts it, and comes back answered.

The route's own size rule is `[speech] max_upload_bytes` (8 MiB by default); the phone's cap is
`[listen] max_record_s` (240 s) and its "That recording was too long; please ask a shorter
question" is what a 413 shows. So the proof a long question works is a recording over the engine's
chunk cap (`[speech] chunk_s`, 45 s) that the server accepts, cuts at a quiet point, transcribes
piece by piece and answers: every second of the minute handed to the engine, never a 413.
"""

from __future__ import annotations

import io
import logging
import re
import wave
from pathlib import Path

from tests.synth_speech import TONE_RATE, make_timeline, tone_wav

SEED = 11
QUESTION_S = 60.0  # a minute of speech: over the 45 s chunk cap, far under the 8 MiB upload cap
PARTS = 2  # a minute over the 45 s chunk cap: one quiet cut, two pieces
ENGINE_LOG = re.compile(r"speech: alias=\S+ bytes=(\d+)")


def question(tmp_path: Path) -> bytes:
    """A real recording of one question: 16 kHz mono PCM16, sound where a phrase of it is."""
    truth = make_timeline(SEED, QUESTION_S, long_pause=False)
    return tone_wav(tmp_path / "question.wav", truth, QUESTION_S).read_bytes()


def part(audio: bytes) -> dict[str, tuple[str, bytes, str]]:
    """The multipart body of the phone's request: one recording in the field `audio`."""
    return {"audio": ("recording.wav", audio, "audio/wav")}


def wav_facts(audio: bytes) -> tuple[int, int, int]:
    """(frames, rate, bytes per sample) of a WAV."""
    with wave.open(io.BytesIO(audio)) as src:
        return src.getnframes(), src.getframerate(), src.getsampwidth()


def wav_header() -> int:
    """The bytes of a WAV header, measured from one the standard library writes."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(TONE_RATE)
    return len(buf.getvalue())


async def test_a_sixty_second_question_is_answered_and_never_refused_with_413(env, tmp_path):
    env.cfg.speech.alias = "stt"
    recording = question(tmp_path)
    frames, rate, _width = wav_facts(recording)
    assert frames / rate == QUESTION_S  # the test really records a minute of speech
    assert len(recording) < env.cfg.speech.max_upload_bytes  # and it fits the server's own cap

    res = await env.client.post("/v1/speech", files=part(recording), data={"language": "en"})

    assert res.status_code == 200, res.text
    assert res.json() == {"text": " ".join([env.llm.audio_text] * PARTS), "language": "en"}
    assert [call["model"] for call in env.llm.audio_calls] == ["stt"] * PARTS


async def test_every_second_of_the_question_reaches_the_engine_under_its_chunk_cap(
    env, tmp_path, caplog
):
    env.cfg.speech.alias = "stt"
    recording = question(tmp_path)
    frames, rate, width = wav_facts(recording)
    chunk_s = env.cfg.speech.chunk_s

    with caplog.at_level(logging.INFO, logger="utubot.speech"):
        res = await env.client.post("/v1/speech", files=part(recording))

    assert res.status_code == 200, res.text
    sent = [int(size) for size in ENGINE_LOG.findall("\n".join(caplog.messages))]
    assert len(sent) == PARTS == len(env.llm.audio_calls)
    assert sum(size - wav_header() for size in sent) == frames * width  # every sample, none dropped
    seconds = [(size - wav_header()) / (rate * width) for size in sent]
    assert all(one <= chunk_s for one in seconds)  # and no piece over the engine's cap
