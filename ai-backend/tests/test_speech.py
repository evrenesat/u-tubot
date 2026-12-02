"""Voice prompts: the phone's recording goes to modelgate and only the text comes back."""

from __future__ import annotations

import httpx

from utubot.config import SpeechConfig
from utubot.speech import MSG_BUSY, MSG_EMPTY, MSG_NOT_CONFIGURED, MSG_TOO_LARGE

CFG = SpeechConfig()


def speech_cfg(env):
    env.cfg.speech.alias = "stt"
    env.cfg.speech.per_user_per_min = 10
    env.cfg.speech.max_upload_bytes = 4 * 1024 * 1024
    return env.cfg.speech


async def test_a_recording_becomes_text_through_the_alias(env):
    speech_cfg(env)
    recording = b"\x1aE\xdf\xa3 fake webm bytes"

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", recording, "audio/webm")},
    )

    assert r.status_code == 200, r.text
    assert r.json() == {"text": env.llm.audio_text}
    assert env.llm.audio_calls[-1]["model"] == "stt"


async def test_the_configured_language_rides_along(env):
    speech = speech_cfg(env)
    speech.language = "en"

    r = await env.client.post(
        "/v1/speech", files={"audio": ("clip.m4a", b"aac bytes", "audio/mp4")}
    )

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1] == {"model": "stt", "language": "en"}


async def test_the_file_field_name_is_also_accepted(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"file": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1]["model"] == "stt"


async def test_the_client_language_hint_overrides_the_server_language(env):
    speech = speech_cfg(env)
    speech.language = "tr"  # the server default, sent when the client hints nothing

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"language": "en"},
    )

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1] == {"model": "stt", "language": "en"}


async def test_without_a_hint_the_server_language_still_rides(env):
    speech = speech_cfg(env)
    speech.language = "de"

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1] == {"model": "stt", "language": "de"}


async def test_without_an_alias_it_says_not_configured_and_calls_nothing(env):
    env.cfg.speech.alias = ""

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_NOT_CONFIGURED}
    assert env.llm.audio_calls == []


async def test_an_empty_recording_is_refused_plainly(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"", "audio/webm")})

    assert r.status_code == 400
    assert r.json() == {"error": MSG_EMPTY}
    assert env.llm.audio_calls == []


async def test_an_upload_over_the_speech_cap_is_rejected_before_the_read(env):
    speech = speech_cfg(env)
    speech.max_upload_bytes = 8

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"x" * 9, "audio/webm")})

    assert r.status_code == 413
    assert r.json() == {"error": "request too large"}
    assert env.llm.audio_calls == []


async def test_the_other_routes_keep_the_global_small_cap(env):
    speech_cfg(env)
    env.cfg.security.max_body_bytes = 100

    r = await env.client.post(
        "/v1/assess", json={"videos": [{"video_id": "aaaaaaaaaaa"} for _ in range(40)]}
    )

    assert r.status_code == 413
    assert r.json() == {"error": "request too large"}


async def test_the_per_user_rate_limit_stops_a_retry_loop(env):
    speech = speech_cfg(env)
    speech.per_user_per_min = 1

    first = await env.client.post(
        "/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")}
    )
    second = await env.client.post(
        "/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")}
    )

    assert first.status_code == 200, first.text
    assert second.status_code == 429
    assert second.json() == {"error": "rate limited"}


async def test_a_busy_engine_says_try_again_or_type_it(env):
    speech_cfg(env)
    env.llm.audio_status = 503

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_BUSY}


async def test_an_upstream_refusal_says_try_again_or_type_it(env):
    speech_cfg(env)
    env.llm.audio_status = 400

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 502
    assert r.json()["error"] != MSG_TOO_LARGE


async def test_an_unreachable_modelgate_says_try_again_or_type_it(env):
    speech_cfg(env)
    env.cfg.speech.max_upload_bytes = 4 * 1024 * 1024

    def unreachable(_request):
        raise httpx.ConnectError("modelgate is down")

    failing = httpx.MockTransport(unreachable)
    env.svc.speech._http = httpx.AsyncClient(transport=failing, timeout=1.0)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_BUSY}


async def test_a_bare_filename_gets_the_recording_extension(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("recording", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_filenames[-1] == "recording.webm"


async def test_a_missing_provider_is_reported_as_not_configured(env):
    speech_cfg(env)
    env.cfg.speech.provider = "no-such-provider"

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_NOT_CONFIGURED}
    assert env.llm.audio_calls == []


async def test_the_users_own_voice_backend_is_the_alias_sent(env):
    speech_cfg(env)
    r = await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": "stt-xtx"}}}
    )
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["voice"] == {"speech_alias": "stt-xtx"}

    r = await env.client.post("/v1/speech", files={"audio": ("c.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1]["model"] == "stt-xtx"


async def test_without_a_choice_the_voice_backend_follows_the_server_alias(env):
    speech_cfg(env)
    doc = (await env.client.get("/v1/me/settings")).json()
    assert doc["settings"]["voice"] == {"speech_alias": "stt"}
    assert doc["overrides"] == {}


async def test_a_voice_backend_modelgate_does_not_list_is_refused(env):
    speech_cfg(env)
    r = await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": "fast"}}}
    )
    assert r.status_code == 400
    assert "not a speech alias" in r.text


async def test_resetting_the_voice_backend_returns_to_the_server_alias(env):
    speech_cfg(env)
    await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": "stt-xtx"}}}
    )
    r = await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": None}}}
    )
    assert r.json()["settings"]["voice"] == {"speech_alias": "stt"}


async def test_backends_lists_the_speech_aliases_with_their_engines(env):
    speech_cfg(env)
    r = await env.client.get("/v1/speech/backends")
    body = r.json()
    assert r.status_code == 200 and body["listed"] is True
    assert body["default"] == "stt" and body["current"] == "stt"
    stt = body["backends"][0]
    assert stt["id"] == "stt" and stt["balanced"] is True
    assert [t["engine"] for t in stt["targets"]] == ["mac-omlx", "xtx-stt"]


async def test_backends_falls_back_to_the_alias_in_use_when_modelgate_cannot_list(env):
    speech_cfg(env)
    env.llm.audio_models_status = 404  # an older modelgate without the list
    body = (await env.client.get("/v1/speech/backends")).json()
    assert body["listed"] is False
    assert body["backends"] == [{"id": "stt", "targets": []}]


def _wav(seconds: float, rate: int = 8000, sample: bytes | None = None, channels: int = 1) -> bytes:
    import io
    import math
    import struct
    import wave

    frames = int(seconds * rate)
    if sample is None:
        tone = [round(2000 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(frames)]
        raw = struct.pack("<" + "h" * frames, *tone)
    else:
        raw = sample * frames
    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setnchannels(channels)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        dst.writeframes(b"".join(raw[i : i + 2] * channels for i in range(0, len(raw), 2)))
    return out.getvalue()


def test_a_long_wav_is_cut_into_pieces_that_keep_every_sample():
    import io
    import wave

    from utubot.speech import split_wav

    pieces = split_wav(_wav(100), 45)

    assert len(pieces) == 3
    frames = 0
    for piece in pieces:
        with wave.open(io.BytesIO(piece)) as src:
            assert src.getnframes() <= 45 * 8000
            frames += src.getnframes()
    assert frames == 100 * 8000


def test_a_short_or_unreadable_recording_is_not_cut():
    from utubot.speech import split_wav

    short = _wav(10)
    assert split_wav(short, 45) == [short]
    assert split_wav(b"not a wav", 45) == [b"not a wav"]


async def test_a_long_description_is_transcribed_in_pieces_and_joined(env):
    speech = speech_cfg(env)
    speech.chunk_s = 45

    r = await env.client.post("/v1/speech", files={"audio": ("clip.wav", _wav(100), "audio/wav")})

    assert r.status_code == 200, r.text
    assert len(env.llm.audio_calls) == 3
    assert r.json()["text"] == " ".join([env.llm.audio_text] * 3)


async def test_a_recording_shorter_than_the_minimum_is_no_speech_and_calls_nothing(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.wav", _wav(0.3), "audio/wav")})

    assert r.status_code == 422
    assert r.json() == {"error": "no_speech"}
    assert env.llm.audio_calls == []


async def test_a_silent_recording_is_no_speech_and_calls_nothing(env):
    speech_cfg(env)

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.wav", _wav(2, sample=b"\x02\x00"), "audio/wav")},
    )

    assert r.status_code == 422
    assert r.json() == {"error": "no_speech"}
    assert env.llm.audio_calls == []


async def test_a_transcript_of_filler_is_no_speech(env):
    speech_cfg(env)
    env.llm.audio_text = " Um, a a. "

    r = await env.client.post("/v1/speech", files={"audio": ("clip.wav", _wav(2), "audio/wav")})

    assert r.status_code == 422
    assert r.json() == {"error": "no_speech"}
    assert len(env.llm.audio_calls) == 1


async def test_a_transcript_with_one_letter_is_no_speech(env):
    speech_cfg(env)
    env.llm.audio_text = "?"

    r = await env.client.post("/v1/speech", files={"audio": ("clip.wav", _wav(2), "audio/wav")})

    assert r.status_code == 422
    assert r.json() == {"error": "no_speech"}


async def test_a_compressed_recording_is_not_measured_and_goes_to_the_engine(env):
    speech_cfg(env)

    r = await env.client.post(
        "/v1/speech", files={"audio": ("clip.webm", b"\x1aE\xdf\xa3 bytes", "audio/webm")}
    )

    assert r.status_code == 200, r.text
    assert len(env.llm.audio_calls) == 1


async def test_a_normal_recording_with_words_is_unchanged(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.wav", _wav(2), "audio/wav")})

    assert r.status_code == 200, r.text
    assert r.json() == {"text": env.llm.audio_text}


def _pcm(samples: list[int], rate: int = 8000, channels: int = 1) -> bytes:
    import io
    import struct
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setnchannels(channels)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        dst.writeframes(struct.pack("<" + "h" * len(samples), *samples))
    return out.getvalue()


def _voice(frames: int, amplitude: int, rate: int = 8000) -> list[int]:
    import math

    return [round(amplitude * math.sin(2 * math.pi * 220 * i / rate)) for i in range(frames)]


def test_a_quiet_voice_inside_long_silence_passes():
    from utubot.speech import is_silent_or_short

    # 6 s of recording: 5 s of near silence (the TV's lead-in), then a quiet voice of RMS about 80 for 1 s.
    samples = [0] * (5 * 8000) + _voice(8000, 113)
    assert not is_silent_or_short(_pcm(samples), CFG)


def test_a_voice_at_the_tv_floor_inside_silence_is_judged_per_frame():
    from utubot.speech import is_silent_or_short

    amplitude = round(CFG.active_frame_rms * 2**0.5 * 1.5)
    loud = [0] * (3 * 8000) + _voice(8000, amplitude)
    assert not is_silent_or_short(_pcm(loud), CFG)
    flat = [0] * (3 * 8000) + _voice(8000, round(CFG.active_frame_rms * 2**0.5 * 0.5))
    assert is_silent_or_short(_pcm(flat), CFG)


def test_fewer_than_the_minimum_active_frames_is_no_speech():
    from utubot.speech import is_silent_or_short

    frame = round(0.05 * 8000)
    two = _voice(frame * (CFG.min_active_frames - 1), 2000)
    assert is_silent_or_short(_pcm([0] * 8000 + two), CFG)
    three = _voice(frame * CFG.min_active_frames, 2000)
    assert not is_silent_or_short(_pcm([0] * 8000 + three), CFG)


def test_a_constant_dc_offset_is_refused():
    from utubot.speech import is_silent_or_short

    assert is_silent_or_short(_pcm([3000] * 16000), CFG)
    assert is_silent_or_short(_pcm([-9000] * 16000), CFG)


def test_the_rms_boundary_is_per_frame_not_whole_file():
    from utubot.speech import is_silent_or_short

    just_below = _voice(8000, round(CFG.active_frame_rms * 2**0.5 * 0.9))
    just_above = _voice(8000, round(CFG.active_frame_rms * 2**0.5 * 1.1))
    assert is_silent_or_short(_pcm(just_below), CFG)
    assert not is_silent_or_short(_pcm(just_above), CFG)


def test_a_recording_at_rms_25_passes_and_one_at_rms_5_is_refused():
    from utubot.speech import is_silent_or_short

    loud_enough = round(25 * 2**0.5)
    too_quiet = round(5 * 2**0.5)
    assert not is_silent_or_short(_pcm([0] * 8000 + _voice(8000, loud_enough)), CFG)
    assert is_silent_or_short(_pcm([0] * 8000 + _voice(8000, too_quiet)), CFG)


def test_the_speech_thresholds_come_from_the_config():
    from utubot.speech import is_silent_or_short

    strict = SpeechConfig(active_frame_rms=100.0)
    assert is_silent_or_short(_pcm([0] * 8000 + _voice(8000, round(25 * 2**0.5))), strict)
    lax = SpeechConfig(min_speech_s=0.2)
    assert not is_silent_or_short(_pcm(_voice(int(8000 * 0.3), 2000)), lax)


def test_stereo_length_counts_every_channel():
    from utubot.speech import is_silent_or_short

    stereo = _pcm(_voice(8000, 2000) * 2, channels=2)
    assert not is_silent_or_short(stereo, CFG)
    short_stereo = _pcm(_voice(int(8000 * 0.3), 2000) * 2, channels=2)
    assert is_silent_or_short(short_stereo, CFG)


def test_a_streamed_wav_with_no_data_size_is_not_rejected_as_short():
    from utubot.speech import is_silent_or_short

    raw = bytearray(_pcm(_voice(8000, 2000)))
    at = raw.index(b"data")
    raw[at + 4 : at + 8] = b"\x00\x00\x00\x00"
    assert not is_silent_or_short(bytes(raw), CFG)


async def test_an_odd_length_wav_is_trimmed_not_a_server_error(env):
    speech_cfg(env)
    raw = _wav(2) + b"\x01"
    fixed = bytearray(raw)
    at = fixed.index(b"data")
    size = len(raw) - at - 8
    fixed[at + 4 : at + 8] = size.to_bytes(4, "little")

    r = await env.client.post(
        "/v1/speech", files={"audio": ("clip.wav", bytes(fixed), "audio/wav")}
    )

    assert r.status_code == 200, r.text


def test_a_truncated_or_corrupt_wav_does_not_raise():
    from utubot.speech import has_words, is_silent_or_short, split_wav

    good = _wav(2)
    for raw in (good[:30], good[:-1], good[:44] + b"\x01", b"RIFF\x00\x00\x00\x00WAVEfmt "):
        is_silent_or_short(raw, CFG)
        split_wav(raw, 1)
    assert has_words("who is this")


def test_one_word_questions_still_pass():
    from utubot.speech import has_words

    for q in [
        "who?",
        "why",
        "yes",
        "ok",
        "ne?",
        "hayır",
        "evet",
        "Who?",
        "why?",
        "7?",
        "2+2?",
        "谁?",
        "何?",
        "뭐?",
    ]:
        assert has_words(q), q


def test_filler_and_hesitation_are_no_speech():
    from utubot.speech import has_words

    for text in [
        "Mmm.",
        "Hmmm.",
        "Uhh",
        "hm",
        "huh?",
        "um…",
        "Ahhh",
        "Mhm",
        "Eh…",
        "Erm",
        "uh — um",
        "¿?",
        "—",
    ]:
        assert not has_words(text), text


def test_hallucinated_phrases_are_no_speech():
    from utubot.speech import has_words

    for text in [
        "Thank you.",
        "you",
        "Thanks for watching!",
        "[BLANK_AUDIO]",
        "(silence)",
        "[Music]",
        "♪ la la ♪",
        "Subtitles by the Amara.org community",
        "[BLANK_AUDIO] you",
    ]:
        assert not has_words(text), text


def test_unicode_punctuation_is_not_a_word():
    from utubot.speech import has_words

    assert has_words("Who is this…")
    assert has_words("¿Quién es?")
    assert not has_words("…—¿")


def test_the_silence_and_word_rules_are_plain_functions():
    from utubot.speech import has_words, is_silent_or_short

    assert is_silent_or_short(_wav(0.39), CFG)
    assert not is_silent_or_short(_wav(0.4), CFG)
    assert is_silent_or_short(_wav(1, sample=b"\x00\x00"), CFG)
    assert not is_silent_or_short(b"not a wav", CFG)
    assert has_words("who is this")
    assert has_words("uh, what is it")
    assert not has_words("um a")
    assert not has_words("...")
    assert not has_words("")
