"""Which yt-dlp failures a refused (HTTP 403) call classifies into, and which of those the gate's
player-client retry walks on (tests/test_gate_player_retry.py drives the walk itself)."""

from __future__ import annotations

import yt_dlp

from utubot.youtube import (
    REASON_RATE_LIMITED,
    YoutubeBlocked,
    _retryable_via_player,
    classify_failure,
    is_forbidden_error,
)


def forbidden() -> yt_dlp.utils.YoutubeDLError:
    return yt_dlp.utils.YoutubeDLError("HTTP Error 403: Forbidden")


def network() -> yt_dlp.utils.YoutubeDLError:
    return yt_dlp.utils.YoutubeDLError("unable to download: connection refused")


def test_only_a_forbidden_error_is_retryable() -> None:
    assert is_forbidden_error(forbidden())
    assert not is_forbidden_error(network())
    assert not is_forbidden_error(ValueError("this video is private"))


def test_a_client_specific_refusal_is_a_forbidden_error():
    for text in (
        "ERROR: [youtube] abc: Requested format is not available. Use --list-formats",
        "ERROR: [youtube] abc: Video unavailable. This content isn't available, try again later.",
    ):
        assert is_forbidden_error(yt_dlp.utils.DownloadError(text))


def test_a_removed_or_private_video_is_never_retried():
    for text in (
        "ERROR: Private video. Sign in if you've been granted access",
        "ERROR: Video unavailable. This video has been removed by the uploader",
        "ERROR: This video is no longer available, try again later is not offered",
    ):
        assert not is_forbidden_error(yt_dlp.utils.DownloadError(text))


def test_refusals_of_a_download_classify_as_a_refusal_and_gone_ones_as_unavailable():
    from utubot.youtube import (
        REASON_FORBIDDEN_MEDIA,
        REASON_NO_AUDIO_FORMAT,
        REASON_UNAVAILABLE,
        classify_failure,
    )

    refused = classify_failure(
        yt_dlp.utils.DownloadError("ERROR: try again later"), 60.0, media=True
    )
    assert refused.reason == REASON_FORBIDDEN_MEDIA and refused.can_transcribe
    no_format = classify_failure(
        yt_dlp.utils.DownloadError("Requested format is not available"), 60.0, media=True
    )
    assert no_format.reason == REASON_NO_AUDIO_FORMAT and not no_format.can_transcribe
    gone = classify_failure(
        yt_dlp.utils.DownloadError("Video unavailable. This video has been removed"),
        60.0,
        media=True,
    )
    assert gone.reason == REASON_UNAVAILABLE


def test_the_classified_refusals_are_the_retryable_ones():
    """What the gate walks the player clients on: the two client-specific refusal texts, and nothing
    else. A removed or private video is about the video, so it is never retried."""
    from utubot.youtube import REASON_FORBIDDEN_MEDIA, REASON_NO_AUDIO_FORMAT

    refused = classify_failure(
        yt_dlp.utils.DownloadError(
            "ERROR: [youtube] abc: This content isn't available, try again later."
        ),
        60.0,
        media=True,
    )
    no_format = classify_failure(
        yt_dlp.utils.DownloadError(
            "ERROR: [youtube] abc: Requested format is not available. Use --list-formats"
        ),
        60.0,
        media=True,
    )
    assert refused.reason == REASON_FORBIDDEN_MEDIA and _retryable_via_player(refused)
    assert no_format.reason == REASON_NO_AUDIO_FORMAT and _retryable_via_player(no_format)
    for said in (
        "ERROR: Private video. Sign in if you've been granted access",
        "ERROR: Video unavailable. This video has been removed by the uploader",
        "ERROR: HTTP Error 429: Too Many Requests",
    ):
        problem = classify_failure(yt_dlp.utils.DownloadError(said), 60.0, media=True)
        assert not _retryable_via_player(problem), said
    assert not _retryable_via_player(YoutubeBlocked(REASON_RATE_LIMITED, 30.0))
