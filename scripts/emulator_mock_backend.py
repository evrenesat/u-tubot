#!/usr/bin/env python3
"""A stand-in for the u-tubot backend, for checking the TV app on an emulator without a server, an LLM or a real YouTube video.

    python3 scripts/emulator_mock_backend.py --port 18790 [--static DIR] [--base http://10.0.2.2:18790]

The emulator reaches the host as 10.0.2.2. Point the app at it with Import setup (`10.0.2.2:18790`) or write the stored settings
(see docs/development.md, "Checking the TV app on an emulator"). It serves `/setup.json`, `POST /v1/pair`, `/v1/me`, `/v1/assess`
(every video "none"), `/v1/prompts`, summaries, insights, transcripts, and `/app/update.json` plus the files of `--static` under `/app/`.
The version history is served by `GET /v1/changelog?kind=app|backend` (default `backend`).

The state of the summaries is changed while it runs:

    GET /__mock/set?mode=ready|needs_transcript|delayed|failed|auto_transcribe|pending&delay=SECONDS[&delayed=N][&message=TEXT]
                   [&estimate=SECONDS][&retry_after=SECONDS][&progress=0.4][&can_transcribe=0|1]

`delay` holds every summary back that many seconds (to see the working indicator), `delayed` is how many answers of mode `delayed`
come before a ready one. After `POST /v1/videos/ID/transcribe` the video reports `transcribing`, 25% more with each
`GET /v1/videos/ID/transcript`, and then its summaries are ready. A video id that ends in 0 gets a summary without a "→ " first line.
`message` is the text of a `needs_transcript` answer or the `error` of a `delayed` one (the caption-limited wording of the real server,
for example), `estimate` is the `estimate_s` of a transcription, `retry_after` the `retry_after_s` of a `delayed` answer,
`can_transcribe` whether a video without captions may be transcribed (0 answers the real server's "No captions are available for
this video." with no action). Mode `auto_transcribe` is the server's automatic policy: the first summary or insight request of a video
starts the transcription itself and answers `pending` + `transcribing` (at `progress`), without the app asking. Mode `pending` is a
summary the backend keeps computing: every request answers a bare `pending` (no transcript state), so a client's poll cap can be walked.
`POST /v1/videos/ID/retry` answers `{"ok": true, "cleared": ...}` like the real server (the client ignores the outcome).

HQ captions have a state of their own, per video, so they can be tried while the video plays:

    GET /__mock/captions?video=ID&state=none|queued|running|ready|failed[&after=SECONDS][&latency=SECONDS]

`state` sets the answer of `GET /v1/videos/ID/captions` at once; with `after` the answer stays `running` for that many seconds and then
becomes `ready` (a job that finishes while the video plays); `latency` holds every captions answer back that many seconds (captions that
come after the player opened its source). `POST /v1/videos/ID/captions` queues a job that is ready after `--captions-delay`
seconds (default 20). A ready answer lists the track `tr` ("Turkish (u·tubot)", `--lang` and `--label` change it) whose
`GET /v1/videos/ID/captions/tr.vtt` serves the file of `--vtt` (default `temp/captions.vtt` in the working directory). `--media DIR` serves
the files of DIR under `/media/` with byte ranges: the local stream the debug build's captions harness plays (docs/development.md).

Voice control (ai/CONTRACT.md "Voice control") is off, like a default server, until switched on:

    GET /__mock/voice?enabled=1|0          features.voice, `device` and `voice` of /v1/me, `realtime_url` of /setup.json
    GET|PUT /v1/me/voice, PUT /v1/me/devices/emulator/voice, POST|GET|DELETE /v1/voice/commands[/ID]
    POST /v1/me/playback/resolve (dry run; execute is 409), GET /v1/me/playback/boundaries (fixed answers, voice on only)
                                           consent (needs consent_version 1 to switch on), retention and the command history

Director's cuts work like the real ones (ai/CONTRACT.md "Director's cuts"): four presets, two modes, requests that build
(Quick ready after `--cuts-delay` seconds, default 8; Watched after `--cuts-watched-delay`, default 20) or wait for the phone, a cut
document whose skips sit at 25-45% and 70-85% of the video:

    POST /v1/videos/ID/cuts                {"preset"} | {"prompt"} | {"await_prompt":true}[, "mode":"quick"|"watched"]
    GET  /v1/videos/ID/cuts                the default mode, the modes and each preset's state per mode
    GET  /v1/cuts/REQUEST?wait_ms=N        the request, long-polled while waiting or building
    GET  /v1/cut-requests                  the queue; PUT/DELETE /v1/cut-requests/REQUEST fill and dismiss
    GET /__mock/cuts?video=ID&state=ready|none|failed[&preset=ID][&duration=MS][&mode=quick|watched]
                                           a ready or failed cut without a request (the TV announces a ready one when the video opens)
                                           `failed&mode=watched` also carries the Quick offer on the preset's Watched state
    GET /__mock/cuts?fail=no_captions|no_picture|busy|none[&delay=S][&watched_delay=S]
                                           the next described/preset builds fail with that plain reason (none clears it)
    GET|PUT|DELETE /v1/cut-channels[/CHANNEL_ID]
                                           per-channel defaults; a request's channel_id resolves through them

Speech-to-text for the TV microphone and the phone sheet (`POST /v1/speech`, multipart `audio`), configured by default:

    GET /__mock/speech?configured=0|1&mode=ok|empty|busy|failed|too_large[&text=TEXT]
                                           the mock's answer to POST /v1/speech and the /v1/me speech features

Films work like the real ones for the checks that need them (ai/CONTRACT.md "Stremio library import", "Scores of a title"
and "Continue watching on the server"): the made-up library of six titles (posters from `--films`,
scripts/emulator_mock_films.py by default), empty states and progress, no Stremio account (so no catalog rows), the
scores of a title from a made-up table — the ratings service is never contacted — and a Continue watching list of one
film in progress and one series on its next episode.

    GET  /v1/films/library                the six titles; PUT /v1/films/states and /v1/films/progress answer "stored"
    GET  /v1/films/continue               the two cards above and the series' episode list, with an ETag (a re-validation answers 304)
    GET  /v1/films/ratings?ids=tt..,tt..  {"enabled","items":[...]} for those titles, an error item for any other id
    GET  /v1/films/episodes/ID/S/E         one series list with the episode's score, source and guest stars (made up)
    GET  /__mock/ratings?on=1|0           the scores on or off; off is what a server without the service's key answers

A failure can be staged for the next answers of one path, so a client's failure lines can be walked without a broken server:

    GET /__mock/status?status=CODE[&retry_after=S][&count=N][&path=PREFIX]
                                           the next N answers (default 1) of PREFIX (default /v1/videos/) get CODE, with a
                                           Retry-After header when retry_after is given; the staging then clears (status=0
                                           clears it at once). Any path can be named, so /v1/pair and /v1/me can be staged too.
"""
import argparse
import hashlib
import json
import re
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

REPO = Path(__file__).resolve().parents[1]
BRIEFING_UI = REPO / "ai-backend" / "src" / "utubot" / "web" / "ui" / "briefing"
BRIEFING_FIXTURE = REPO / "ai-backend" / "fixtures" / "briefing" / "demo.json"
BRIEFING_ASSETS = REPO / "ai-backend" / "fixtures" / "briefing" / "assets"
BRIEFING_UI_TYPES = {".js": "text/javascript", ".css": "text/css", ".json": "application/json",
                     ".png": "image/png", ".jpg": "image/jpeg"}
MOCK_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
DEFAULT_MESSAGE = "No captions. Transcribe the audio in the background?"
DEFAULT_DELAYED_ERROR = "YouTube is slowing us down, trying again shortly"
DEFAULT_ESTIMATE_S = 240
DEFAULT_RETRY_AFTER_S = 4
STATE = {"mode": "ready", "delay": 1.0, "delayed_left": 2, "progress": {}, "transcribing": set(), "message": None,
         "reason": None, "panel_status": None, "can_transcribe": True,
         "estimate": DEFAULT_ESTIMATE_S, "retry_after": DEFAULT_RETRY_AFTER_S, "start_progress": 0.0}
LOCK = threading.Lock()
CAPTIONS = {}
CLIENT_CAPTIONS = {}
CAPTIONS_CONFIG = {"delay": 20.0, "lang": "tr", "label": "Turkish (u\u00b7tubot)", "vtt": Path("temp/captions.vtt"), "latency": 0.0}
CUT_PRESETS = [
    ("cut-no-filler", "No filler"),
    ("cut-answer", "Just the answer"),
    ("cut-demo", "Only the demo"),
    ("cut-highlights-5", "Highlights in 5 min"),
]
CUTS_CONFIG = {"delay": 8.0, "watched_delay": 20.0, "stage": "model", "fail": None}
CUT_FAILURES = {
    "no_captions": "This transcript has no timed speech to cut.",
    "no_picture": "Watched could not describe the video: no picture data. Use Quick instead.",
    "busy": "The model service is busy; try again.",
}
SPEECH_CONFIG = {"configured": True, "mode": "ok", "text": "Keep the interview part and drop the ads."}
SPEECH_ERRORS = {
    "empty": (400, "The recording was empty; try again or type it."),
    "busy": (503, "Speech service is busy, try again or type it."),
    "failed": (502, "Speech could not be transcribed, try again or type it."),
    "too_large": (413, "The recording is too long or too large; try again or type it."),
}
# The films of the emulator checks: the made-up titles of scripts/happy_path/fixtures.py, so a poster and its details are the
# ones the happy-path suite walks. The scores are made up too; the ratings service is never contacted (--films is where the
# posters come from, scripts/emulator_mock_films.py by default). `/__mock/ratings?on=0` turns the scores off, which is what a
# server without the ratings service's key answers.
FILM_TITLES = [
    ("tt0000001", "movie", "The Long Voyage", "2021", "8.1", "94%", "88%"),
    ("tt0000002", "movie", "Night Harbour", "2019", "7.4", "81%", "76%"),
    ("tt0000003", "movie", "Paper Moons", "2023", "7.9", "92%", "85%"),
    ("tt0000004", "movie", "Glass Orchard", "2018", "6.8", "64%", "58%"),
    ("tt1000001", "series", "Harbour Lights", "2020", "8.6", "97%", "93%"),
    ("tt1000002", "series", "The Cartel Files", "2022", "8.0", "88%", "84%"),
]
FILMS_CONFIG = {"base": "http://10.0.2.2:18851", "scores": True}
CUT_MODES = [
    {"id": "quick", "label": "Quick"},
    {"id": "watched", "label": "Watched"},
]
CUT_REQUESTS = {}
CUT_READY = {}
CUT_CHANNEL_MODES = {}
CUT_LOCK = threading.RLock()
REQUESTS = []
REQUEST_LOCK = threading.Lock()
HOLD = {"path": None, "until": 0.0}
HOLD_LOCK = threading.Lock()
# A failure staged for the next answers of one path: /__mock/status?status=CODE&retry_after=S&count=N&path=PREFIX.
STAGED = {"status": None, "retry_after": None, "left": 0, "path": "/v1/videos/"}
STAGED_LOCK = threading.Lock()
ASSESS_CONFIG = {"verdicts": {}, "delay": 0.0, "fail": 0}
DEFAULT_PROMPT_KEY = "builtin/tldr"
IMPORTED_SETS = {}
PROCESSED_CONFIG = {"state": "items"}
INBOX_CONFIG = {"state": "items"}
VOICE_CONSENT_VERSION = 1
VOICE_CONSENT_TEXT = ["Voice control listens only while you hold Talk.", "No audio is stored.",
                      "The text of each command is kept for the retention you choose."]
VOICE = {"enabled": False, "retention_days": 30, "device": {"enabled": False, "listen_mode": "push", "speak": False,
                                                            "consented_at": None}, "commands": [], "next_id": 1}
VOICE_DEVICE = {"id": "emulator", "name": "Emulator TV"}
VOICE_LOCK = threading.Lock()
PORT = None
SETUP_CONFIG = {"backend": None}
PROMPTS = [
    ("glance", "Glance", False, True),
    ("tldr", "TL;DR", True, False),
    ("answer-title", "Answer the title", False, False),
    ("takeaways", "Key takeaways", False, False),
    ("worth-it", "Worth watching?", False, False),
    ("eli-new", "Explain like I'm new", False, False),
]
LONG = "\n\n".join(
    f"Paragraph {i}: the video walks through a topic in detail, with examples, a short digression and a recap "
    "that a viewer on a couch can read without squinting. It keeps going so that the text needs scrolling."
    for i in range(1, 14)
)


def prompt_list():
    prompts = [
        {"id": pid, "key": "builtin/" + pid, "label": label, "default": dflt, "panel_default": pd}
        for pid, label, dflt, pd in PROMPTS
    ]
    sets = [{"id": "builtin", "name": "Built-in", "version": "1", "source_url": None, "prompts": prompts}]
    sets.extend(IMPORTED_SETS.values())
    return {
        "default": DEFAULT_PROMPT_KEY,
        "panel_default": "builtin/glance",
        "sets": sets,
    }


def all_prompt_keys():
    return {prompt["key"] for prompt in prompt_list()["sets"][0]["prompts"]} | {
        prompt["key"] for prompt_set in IMPORTED_SETS.values() for prompt in prompt_set["prompts"]
    }


def import_prompt_set(url):
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]
    set_id = parts[-1] if parts else "imported"
    prompt_set = {
        "id": set_id,
        "name": set_id,
        "version": "1",
        "source_url": url,
        "prompts": [{"id": "main", "key": f"{set_id}/main", "label": set_id, "default": False, "panel_default": False}],
    }
    IMPORTED_SETS[set_id] = prompt_set
    return prompt_set


def verdict(video):
    video_id = video["video_id"]
    custom = ASSESS_CONFIG["verdicts"].get(video_id)
    if custom is None:
        return {"video_id": video_id, "status": "ready", "action": "none", "mark_label": None, "flags": [],
                "title_question": None, "answer_short": None, "insight_ready": False, "captions_ready": False}
    return {"video_id": video_id, "status": custom.get("status", "ready"), "action": custom.get("action", "none"),
            "mark_label": custom.get("label") if custom.get("action") == "mark" else None, "flags": [],
            "title_question": None, "answer_short": custom.get("answer"), "insight_ready": False,
            "captions_ready": False}


def processed_items():
    thumbnail = f"http://127.0.0.1:{PORT}/__mock/thumb/{{}}.png"
    first = {
        "video_id": "dQw4w9WgXcQ", "title": "A processed video", "thumbnail": thumbnail.format("dQw4w9WgXcQ"),
        "duration_s": 633.0,
        "updated_at": 1763900000.0, "summary": True,
        "captions": [{"job_id": "capA", "lang": "tr", "translate_to": "en", "state": "ready", "progress": 1.0,
                      "error": None, "created_at": 1763899900.0, "updated_at": 1763900000.0}],
        "cuts": [{"request_id": "cutA", "state": "ready", "preset_id": "cut-demo", "preset_label": "Only the demo",
                  "prompt": None, "error": None, "created_at": 1763899800.0, "updated_at": 1763899900.0}],
    }
    second = {
        "video_id": "9bZkp7q19f0", "title": "Another processed video", "thumbnail": thumbnail.format("9bZkp7q19f0"),
        "updated_at": 1763890000.0, "summary": False,
        "captions": [{"job_id": "capB", "lang": "en", "translate_to": "en", "state": "processing", "progress": 0.4,
                      "error": None, "created_at": 1763889900.0, "updated_at": 1763890000.0}],
        "cuts": [],
    }
    return {"videos": [first, second]}


def thumb_png(video_id):
    """A small made-up thumbnail PNG for the mock's Inbox and Processed cards (no real service)."""
    width, height = 96, 54
    palette = [(58, 72, 92), (74, 68, 96), (62, 86, 78), (96, 76, 58), (70, 82, 104), (88, 62, 70)]
    color = palette[sum(ord(c) for c in video_id) % len(palette)]
    rows = b"".join(b"\x00" + bytes(color) * width for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def inbox_videos():
    """Made-up grouped Inbox tiles for the emulator checks: deliberate rows first, summary-only rows below."""
    now = time.time()
    base = Handler.base_url or f"http://10.0.2.2:{PORT}"
    thumb = f"{base}/__mock/thumb/{{}}.png"
    next_id = [1]

    def result(video_id, kind, result_id, created, title, length_s, label=None, prompt_key=None, read=False):
        item = {
            "id": next_id[0],
            "video_id": video_id,
            "kind": kind,
            "result_id": result_id,
            "prompt_key": prompt_key,
            "title": title,
            "length_s": length_s,
            "label": label,
            "thumbnail": thumb.format(video_id),
            "created_at": created,
            "read": read,
        }
        next_id[0] += 1
        return item

    def tile(video_id, title, channel, length_s, results, pending):
        return {
            "video_id": video_id,
            "title": title,
            "channel": channel,
            "thumbnail": thumb.format(video_id),
            "length_s": length_s,
            "created_at": max(r["created_at"] for r in results),
            "unread": any(not r["read"] for r in results),
            "results": sorted(results, key=lambda r: (r["kind"] == "summary", -r["created_at"])),
            "pending": pending,
        }

    def pending(kind, state, progress, label=None, mode=None, updated_at=None):
        return {"kind": kind, "state": state, "progress": progress, "label": label, "mode": mode,
                "updated_at": updated_at or now}

    vid_long = "dQw4w9WgXcQ"
    long_results = [
        result(vid_long, "cut", "cut1", now - 600, "The Long Voyage", 720, label="Only the interviews"),
        result(vid_long, "summary", "builtin/tldr", now - 300, "The Long Voyage", 720, label="TL;DR", prompt_key="builtin/tldr"),
    ]
    long_pending = [
        pending("cut", "processing", 0.7, label="Only the interviews", mode="watched", updated_at=now - 30),
        pending("captions", "waiting", 0.0, label="en", updated_at=now - 20),
    ]

    vid_nasa = "abcdefghijk"
    nasa_results = [
        result(vid_nasa, "cut", "cut2", now - 7200, "What NASA Found On Ganymede", 2890, label="Highlights in 5 min"),
        result(vid_nasa, "summary", "builtin/tldr", now - 7100, "What NASA Found On Ganymede", 2890, label="TL;DR", prompt_key="builtin/tldr", read=True),
        result(vid_nasa, "summary", "builtin/takeaways", now - 7000, "What NASA Found On Ganymede", 2890, label="Key takeaways", prompt_key="builtin/takeaways", read=True),
        result(vid_nasa, "summary", "builtin/worth-it", now - 6900, "What NASA Found On Ganymede", 2890, label="Worth watching?", prompt_key="builtin/worth-it", read=True),
        result(vid_nasa, "summary", "builtin/eli-new", now - 6800, "What NASA Found On Ganymede", 2890, label="Explain like I'm new", prompt_key="builtin/eli-new", read=True),
    ]

    vid_gta = "bcdefghijkl"
    gta_results = [
        result(vid_gta, "cut", "cut3", now - 86400 + 100, "I Tested How Good GTA 6 Police", 1050, label="No filler"),
        result(vid_gta, "research", "en", now - 86400 + 200, "I Tested How Good GTA 6 Police", 1050, read=True),
        result(vid_gta, "captions", "de", now - 86400 + 300, "I Tested How Good GTA 6 Police", 1050, label="German (u·tubot)", read=True),
        result(vid_gta, "summary", "builtin/tldr", now - 86400 + 400, "I Tested How Good GTA 6 Police", 1050, label="TL;DR", prompt_key="builtin/tldr", read=True),
        result(vid_gta, "summary", "builtin/takeaways", now - 86400 + 500, "I Tested How Good GTA 6 Police", 1050, label="Key takeaways", prompt_key="builtin/takeaways", read=True),
        result(vid_gta, "summary", "builtin/worth-it", now - 86400 + 600, "I Tested How Good GTA 6 Police", 1050, label="Worth watching?", prompt_key="builtin/worth-it", read=True),
    ]
    gta_pending = [pending("captions", "processing", 0.4, label="tr", updated_at=now - 10)]

    vid_clock = "cdefghijklm"
    clock_results = [
        result(vid_clock, "captions", "tr", now - 2 * 86400, "How a Clock Works", 1330, label="Turkish (u·tubot)", read=True),
    ]
    clock_pending = [pending("transcript", "waiting", 0.0, updated_at=now - 40)]

    vid_glass = "defghijklmn"
    glass_results = [
        result(vid_glass, "cut", "cut4", now - 3 * 86400, "Glass Orchard trailer", 252, label="Trailer", read=True),
    ]

    vid_paper = "efghijklmno"
    paper_results = [
        result(vid_paper, "research", "en", now - 4 * 86400, "Paper Moons ending", 7420, read=True),
    ]

    vid_harbour = "fghijklmnop"
    harbour_results = [
        result(vid_harbour, "cut", "cut5", now - 5 * 86400, "Harbour Lights S1E1", 2700, label="No filler", read=True),
    ]

    vid_camera = "ghijklmnopq"
    camera_results = [
        result(vid_camera, "summary", "builtin/tldr", now - 6 * 86400, "Old Camera Review", 860, label="TL;DR", prompt_key="builtin/tldr", read=True),
        result(vid_camera, "summary", "builtin/takeaways", now - 6 * 86400 + 10, "Old Camera Review", 860, label="Key takeaways", prompt_key="builtin/takeaways", read=True),
    ]

    vid_gta_trailer = "hijklmnopqr"
    trailer_results = [
        result(vid_gta_trailer, "summary", "builtin/tldr", now - 7 * 86400, "GTA 6 Police trailer", 70, label="TL;DR", prompt_key="builtin/tldr", read=True),
    ]

    videos = [
        tile(vid_long, "The Long Voyage", "Night Harbour", 720, long_results, long_pending),
        tile(vid_nasa, "What NASA Found On Ganymede", "Deep Space", 2890, nasa_results, []),
        tile(vid_gta, "I Tested How Good GTA 6 Police", "Game Lab", 1050, gta_results, gta_pending),
        tile(vid_clock, "How a Clock Works", "Maker Films", 1330, clock_results, clock_pending),
        tile(vid_glass, "Glass Orchard trailer", "Film Channel", 252, glass_results, []),
        tile(vid_paper, "Paper Moons ending", "Film Channel", 7420, paper_results, []),
        tile(vid_harbour, "Harbour Lights S1E1", "Series Channel", 2700, harbour_results, []),
    ]
    also = [
        tile(vid_camera, "Old Camera Review", "Retro Tech", 860, camera_results, []),
        tile(vid_gta_trailer, "GTA 6 Police trailer", "Game Lab", 70, trailer_results, []),
    ]
    unread = sum(1 for t in videos if any(not r["read"] and r["kind"] != "summary" for r in t["results"]))
    return {"videos": videos, "also_looked_at": also, "unread": unread}


def summary(video_id, prompt, hints):
    mode = STATE["mode"]
    base = {"video_id": video_id, "prompt": "builtin/glance" if prompt == "panel" else prompt, "source": "youtube_captions", "error": None, "text": None}
    if mode == "pending":
        # A summary the backend keeps computing: a bare pending, the state a client's poll cap is walked against
        return {**base, "status": "pending"}
    uploaded = bool((CLIENT_CAPTIONS.get(video_id) or {}).get("tracks"))
    if mode == "auto_transcribe" and video_id not in STATE["transcribing"] and not uploaded:
        with LOCK:
            STATE["transcribing"].add(video_id)
            STATE["progress"][video_id] = STATE["start_progress"]
    if mode == "needs_transcript" and video_id not in STATE["transcribing"] and not uploaded:
        can = STATE["can_transcribe"]
        return {**base, "status": "needs_transcript", "transcript_status": "none", "can_transcribe": can,
                "message": STATE["message"] or DEFAULT_MESSAGE, "estimate_s": STATE["estimate"] if can else None}
    if mode == "delayed":
        with LOCK:
            if STATE["delayed_left"] > 0:
                STATE["delayed_left"] -= 1
                return {**base, "status": "pending", "transcript_status": "delayed",
                        "error": STATE["message"] or DEFAULT_DELAYED_ERROR,
                        "retry_after_s": STATE["retry_after"]}
    if video_id in STATE["transcribing"]:
        p = STATE["progress"].get(video_id, 0.0)
        if p < 1.0:
            return {**base, "status": "pending", "transcript_status": "transcribing", "progress": round(p, 2), "estimate_s": STATE["estimate"]}
    if mode == "failed":
        answer = {**base, "status": "failed", "error": "the language model request failed, try again later"}
        if STATE["reason"] is not None:
            answer["reason"] = STATE["reason"]
        return answer
    if prompt in ("panel", "builtin/glance"):
        text = "→ Yes, but only since version 3.\nA short gist of the video in a few plain words.\nThe second detail line sits here."
        if video_id.endswith("0"):
            text = "A plain summary without a question lead.\nIt has a second line.\nAnd a third one."
    else:
        text = f"[{prompt}]\n\n" + LONG
    return {**base, "status": "ready", "transcript_status": "ok", "text": text}


def captions_answer(video_id):
    with LOCK:
        job = CAPTIONS.get(video_id)
    if job is None:
        return {"status": "none", "progress": 0, "tracks": []}
    state = job["state"]
    if state in ("queued", "running") and job.get("ready_at") is not None and time.time() >= job["ready_at"]:
        state = "ready"
    if state == "ready":
        lang = CAPTIONS_CONFIG["lang"]
        return {"status": "ready", "progress": 1.0, "tracks": [
            {"lang": lang, "label": CAPTIONS_CONFIG["label"], "url": f"/v1/videos/{video_id}/captions/{lang}.vtt", "speakers": 0}]}
    return {"status": state, "progress": 0.4 if state == "running" else 0.0, "tracks": []}


def start_captions_job(video_id, state="queued", after=None):
    with LOCK:
        CAPTIONS[video_id] = {"state": state, "ready_at": time.time() + (CAPTIONS_CONFIG["delay"] if after is None else after)}


# ---- director's cuts -----------------------------------------------------------------------


WATCHED_STAGES = (("video", 0.05), ("grids", 0.15), ("describing", 0.90), ("model", 1.0))


def cut_mode(request):
    return request.get("mode") or "quick"


def cut_state_now(request):
    """The state of a request at this moment: a build that is past its delay is ready"""
    state = request["state"]
    if state in ("waiting", "building") and request.get("ready_at") is not None and time.time() >= request["ready_at"]:
        return "failed" if request.get("fail") else "ready"
    return state


def watched_stage(request):
    """The stage and progress of a Watched build, by the elapsed share of its delay"""
    started = request.get("started_at") or request["created_at_epoch"]
    delay = max(0.1, CUTS_CONFIG["watched_delay"])
    frac = min(1.0, max(0.0, (time.time() - started) / delay))
    stage = "model"
    for name, edge in WATCHED_STAGES:
        if frac < edge:
            stage = name
            break
    return frac, stage


def cut_document(duration_ms, video_id, label="No filler", preset_id="cut-no-filler", mode="quick"):
    """A cut of a video of duration_ms: keeps 0-25%, 45-70% and 85-100%, skips the rest"""
    part = [
        (0, round(duration_ms * 0.25), "Start"),
        (round(duration_ms * 0.45), round(duration_ms * 0.70), "Middle"),
        (round(duration_ms * 0.85), duration_ms, "End"),
    ]
    skip = [[round(duration_ms * 0.25), round(duration_ms * 0.45)], [round(duration_ms * 0.70), round(duration_ms * 0.85)]]
    doc = {
        "version": 1,
        "video_id": video_id,
        "transcript_hash": "mock",
        "duration_ms": duration_ms,
        "label": label,
        "summary": "A cut of the emulator's test video.",
        "parts": [{"label": l, "start_ms": s, "end_ms": e} for s, e, l in part],
        "skip_ranges_ms": skip,
        "kept_ms": duration_ms - sum(t - f for f, t in skip),
        "source": "youtube_captions",
        "preset_id": preset_id,
        "model": "cutmodel",
        "mode": mode,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if mode == "watched":
        doc["watched"] = {"grids": 24, "model": "visionmodel", "partial": False, "coarse": False}
    return doc


def cut_channel_id(q):
    value = (q.get("channel_id") or [""])[0].strip()
    return value[:64] or None


def resolve_cut_mode(explicit, channel_id):
    """(effective mode, deciding rule, stored channel mode, owner mode, server mode)"""
    channel_mode = CUT_CHANNEL_MODES.get(channel_id, {}).get("mode") if channel_id else None
    user_mode = None
    server_mode = "quick"
    if explicit:
        mode, rule = explicit, "request"
    elif channel_mode:
        mode, rule = channel_mode, "channel"
    elif user_mode:
        mode, rule = user_mode, "user"
    else:
        mode, rule = server_mode, "server"
    return mode, rule, channel_mode, user_mode, server_mode


def cut_channel_rows():
    """The channels the owner cut or gave a mode, by name then id"""
    rows = {cid: dict(row) for cid, row in CUT_CHANNEL_MODES.items()}
    for request in CUT_REQUESTS.values():
        cid = request.get("channel_id")
        if not cid:
            continue
        if cid not in rows:
            rows[cid] = {"channel_id": cid, "channel_name": request.get("channel"), "mode": None,
                         "updated_at": None}
        elif not rows[cid].get("channel_name"):
            rows[cid]["channel_name"] = request.get("channel")
    return sorted(rows.values(), key=lambda row: ((row.get("channel_name") or "").lower(), row["channel_id"]))


def etag_matches(if_none_match, etag):
    """Whether a client's If-None-Match equals this strong ETag: the emulator's stand-in for the
    backend's conditional GET, so the menu's offline-first re-validation can be checked without a server."""
    if if_none_match is None:
        return False
    wanted = {entry.strip() for entry in if_none_match.split(",")}
    return etag in wanted or ("W/" + etag) in wanted


def cuts_list_etag(presets):
    """A strong ETag for the mock's cut list: stable while the preset states and the ready cuts' timing
    tables are unchanged. `built_at` is wall-clock, not cut content, so it is dropped before hashing."""
    def strip(value):
        if isinstance(value, dict):
            return {key: strip(v) for key, v in value.items() if key != "built_at"}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    return '"' + hashlib.sha256(json.dumps(strip(presets), sort_keys=True).encode()).hexdigest()[:32] + '"'


def cut_request_doc(request, wait=False):
    """The request document; with wait=True the answer is held while the request waits or builds (the long poll)"""
    deadline = time.time() + wait / 1000.0 if wait else 0.0
    while True:
        with CUT_LOCK:
            state = cut_state_now(request)
            mode = cut_mode(request)
            doc = {
                "id": request["id"],
                "video_id": request["video_id"],
                "state": state,
                "mode": mode,
                "source": request["source"],
                "mode_rule": request.get("mode_rule", "server"),
                "preset_id": request.get("preset_id"),
                "prompt": request.get("prompt"),
                "error": request.get("error"),
                "created_at": request["created_at"],
                "updated_at": request.get("updated_at", request["created_at"]),
            }
            if request.get("channel_id"):
                doc["channel_id"] = request["channel_id"]
            if request.get("title"):
                doc["title"] = request["title"]
            if request.get("channel"):
                doc["channel"] = request["channel"]
            if request.get("duration_s"):
                doc["duration_s"] = request["duration_s"]
            if state in ("waiting", "building"):
                if state == "building" and mode == "watched":
                    doc["progress"], doc["stage"] = watched_stage(request)
                    doc["eta_s"] = max(1, int(round(CUTS_CONFIG["watched_delay"] * (1 - doc["progress"]))))
                else:
                    doc["stage"] = CUTS_CONFIG["stage"] if state == "building" else "transcript"
                    if state == "building" and doc["stage"] == "in_line":
                        doc["reason"] = "priority"
                        doc["message"] = "Waiting for a priority job."
                        doc["progress"] = {"done": 0, "of": 1}
            if state == "ready":
                doc["cut"] = cut_document(request.get("duration_ms", 240000), request["video_id"],
                                          label=cut_label(request), preset_id=request.get("preset_id"), mode=mode)
            if state == "failed":
                doc["error"] = request.get("error") or "the cut could not be built"
                if mode == "watched":
                    doc["fallback"] = {"mode": "quick", "state": "none"}
        if state in ("waiting", "building") and time.time() < deadline:
            time.sleep(0.05)
            continue
        return doc


def cut_label(request):
    for pid, label in CUT_PRESETS:
        if pid == request.get("preset_id"):
            return label
    return "Your cut"


def preset_state(video_id, preset_id, mode="quick"):
    """The state of a preset for a video and mode: its request's, else the cut the __mock control set"""
    with CUT_LOCK:
        for request in CUT_REQUESTS.values():
            if request["video_id"] == video_id and request.get("preset_id") == preset_id and cut_mode(request) == mode:
                return cut_state_now(request)
        ready = CUT_READY.get(video_id)
        if ready and (ready["preset_id"] is None or ready["preset_id"] == preset_id) and ready.get("mode", "quick") == mode:
            return "failed" if ready.get("failed") else "ready"
    return "none"


def voice_me():
    if not VOICE["enabled"]:
        return {}
    d = VOICE["device"]
    return {"device": dict(VOICE_DEVICE), "voice": {"enabled": d["enabled"], "listen_mode": d["listen_mode"],
                                                    "speak": d["speak"], "retention_days": VOICE["retention_days"]}}


def voice_overview():
    return {"enabled": True, "retention_days": VOICE["retention_days"], "default_retention_days": 30,
            "consent": {"version": VOICE_CONSENT_VERSION, "text": VOICE_CONSENT_TEXT},
            "devices": [{"id": VOICE_DEVICE["id"], "device": VOICE_DEVICE["name"], **VOICE["device"]}]}


PLAYBACK_BOUNDARIES = [
    {"time_s": 12.0, "kind": "sentence_gap", "strength": 0.8, "detail": "pause 1.6 s"},
    {"time_s": 41.5, "kind": "sentence_gap", "strength": 0.7, "detail": "pause 1.3 s"},
    {"time_s": 96.0, "kind": "chapter", "strength": 1.0, "detail": "Budget"},
]


def playback_route(handler, method, path, body, q):
    """The playback routes (ai/CONTRACT.md, "Playback control"): fixed answers, no model. 404 while voice is off."""
    if path not in ("/v1/me/playback/resolve", "/v1/me/playback/boundaries"):
        return False
    if not VOICE["enabled"]:
        handler.send_json({"error": "voice is not enabled on this server"}, 404)
        return True
    if path == "/v1/me/playback/resolve" and method == "POST":
        if body.get("mode") == "execute":
            handler.send_json({"error": "no push channel to the TV exists yet, so only the dry run works. Nothing was skipped.",
                               "code": "no_push_channel"}, 409)
            return True
        if "url" in body or "video_url" in body:
            handler.send_json({"error": "the API takes no URL: name the video by video_id"}, 400)
            return True
        handler.send_json({"mode": "dry_run", "heard": body.get("text", ""), "video_id": body.get("video_id") or "emulator-video",
                           "position_s": 40.0, "actions": [{"tool": "seek", "args": {"to_s": 94.0}}],
                           "explanation": "Skipped the scene: 00:40, to 01:34. Say back to undo.", "confidence": 0.9,
                           "alternatives": [], "evidence": [], "gave_up": False, "reason_code": "ok",
                           "needs_transcript": False, "needs_confirmation": False, "question": "", "show_more_hint": False,
                           "latency_ms": 12})
        return True
    if path == "/v1/me/playback/boundaries" and method == "GET":
        handler.send_json({"video_id": q.get("video_id", [""])[0], "from_s": float(q.get("from_s", ["0"])[0]),
                           "to_s": float(q.get("to_s", ["600"])[0]), "reason_code": "ok", "cached": True,
                           "truncated": False, "candidates": PLAYBACK_BOUNDARIES})
        return True
    handler.send_json({"error": "method not allowed"}, 405)
    return True


def ratings_answer(ids):
    """The scores of the asked titles as the ratings service states them; `enabled` false is what a server without the
    service's key answers (no scores anywhere, and no client asks again)."""
    now = int(time.time() * 1000)

    if not FILMS_CONFIG["scores"]:
        return {"enabled": False, "items": []}

    known = {row[0]: row for row in FILM_TITLES}
    items = []

    for title_id in [part for part in ids.split(",") if part]:
        row = known.get(title_id)

        if row is None:
            items.append({"id": title_id, "type": "", "imdb": None, "imdb_votes": None, "rt_critics": None,
                          "rt_audience": None, "year": "", "runtime": "", "fetched_ms": now, "ok_ms": None,
                          "error": "The ratings service names no score for this title."})
            continue

        _id, kind, _name, year, imdb, critics, audience = row
        items.append({"id": title_id, "type": kind, "imdb": float(imdb), "imdb_votes": 123456,
                      "rt_critics": int(critics.rstrip("%")), "rt_audience": int(audience.rstrip("%")),
                      "year": year, "runtime": "126 min", "fetched_ms": now, "ok_ms": now, "error": ""})

    return {"enabled": True, "items": items}


def film_body(body):
    """The JSON body of a films route as a dict; a body that is not JSON is an empty one."""
    if isinstance(body, dict):
        return body
    try:
        return json.loads(body or b"{}")
    except ValueError:
        return {}


def continue_answer():
    """The Continue watching list of the emulator checks (ai/CONTRACT.md, "Continue watching on the server"): one film
    in progress and one series on its next episode, so the TV's row can be walked with a series in it. The two cards
    are the made-up titles of FILM_TITLES; their fields are fixed, so the ETag is stable and a re-validation answers 304."""
    now = int(time.time() * 1000)

    def card(row, kind, season, episode, episode_title, position_ms, duration_ms, age_ms):
        title_id = row[0]
        return {"title_id": title_id, "type": row[1], "name": row[2],
                "poster": "%s/img/p-%s.png" % (FILMS_CONFIG["base"], title_id), "kind": kind,
                "id": "%s:%d:%d" % (title_id, season, episode) if season else title_id, "season": season,
                "episode": episode, "episode_title": episode_title, "position_ms": position_ms,
                "duration_ms": duration_ms, "updated_ms": now - age_ms, "device": "Emulator", "reason": None}

    episodes = {"%s" % FILM_TITLES[4][0]: [
        {"season": s, "episode": e, "name": "Episode %d: %s" % (e, name), "released_ms": 1583020800000}
        for s in (1, 2, 3) for e, name in enumerate(EPISODE_NAMES, 1)]}

    return {"seq": 2, "generated_ms": now, "more": False, "hidden": [], "episodes": episodes,
            "watched_ids": [],
            "items": [card(FILM_TITLES[0], "resume", 0, 0, "", 1_500_000, 8_900_000, 60_000),
                      card(FILM_TITLES[4], "next", 1, 4, "The Sealed Door", 0, 0, 3_600_000)]}


CONTINUE_ETAG = '"emulator-continue-1"'
EPISODE_GUESTS = [
    {"name": "Mara Holt", "role": "Harbour Master"},
    {"name": "Jonas Reed", "role": "Lighthouse Keeper"},
    {"name": "Elin Varga", "role": "Dockhand"},
    {"name": "Tomas Pike", "role": "Fisherman"},
    {"name": "Nora Vale", "role": "Signal Operator"},
    {"name": "Ivo Marsh", "role": "Night Watch"},
    {"name": "Rhea Calder", "role": "Cartographer"},
]
EPISODE_NAMES = ["Arrival", "Low Light", "The Sealed Door", "Signal", "Tide Line", "Afterglow"]


def episodes_answer(title_id, season, episode):
    """The series list the episode page reads (ai/CONTRACT.md, "Episode lists on the server"): made-up score, source and
    guest stars on every episode, with the catalogue's own names and descriptions; the TVmaze and IMDb services are never
    contacted."""
    now = int(time.time() * 1000)
    episodes = []

    for s in (1, 2, 3):
        for e, name in enumerate(EPISODE_NAMES, 1):
            episodes.append({
                "season": s, "episode": e, "name": "Episode %d: %s" % (e, name), "released_ms": 1583020800000,
                "synopsis": "The %s of season %d episode %d: what the harbour keeps that night." % (name.lower(), s, e),
                "imdb_id": "", "runtime_min": 45,
                "still": "%s/img/e-%s-%d-%d.png" % (FILMS_CONFIG["base"], title_id, s, e),
                "score": 8.4 if (s, e) == (1, 1) else 7.9, "score_source": "IMDb", "votes": 1234,
                "guest_stars": EPISODE_GUESTS if (s, e) == (season, episode) else [],
            })

    return {"title_id": title_id, "fetched_ms": now, "ok_ms": now, "episode_count": len(episodes), "error": "",
            "episodes": episodes, "cast": []}


def films_route(handler, method, path, body, q):
    """Answer a films route and return True; False when the path is not one of them. The Films section of the TV reads the
    library, the states, the progress and the Continue watching list (ai/CONTRACT.md, "Stremio library import" and
    "Continue watching on the server") and the scores of a title (`GET /v1/films/ratings`); there is no Stremio account
    here, so the catalog rows are empty. The Stremio account routes (`/v1/films/stremio/*`) are not films routes: they
    belong to the handlers below, not to this one."""
    if not path.startswith("/v1/films") or path.startswith("/v1/films/stremio"):
        return False

    if path == "/v1/films/library" and method == "GET":
        handler.send_json({"connected": True, "synced_at": int(time.time() * 1000), "watchlist": len(FILM_TITLES),
                           "resume": 0, "watched": 0, "unmapped": 0, "continue": [],
                           "items": [{"id": row[0], "type": row[1], "title_id": row[0], "name": row[2],
                                      "poster": "%s/img/p-%s.png" % (FILMS_CONFIG["base"], row[0]), "season": 0,
                                      "episode": 0, "position_ms": 0, "watched": False, "last_watched_ms": 0}
                                     for row in FILM_TITLES]})
        return True
    if path == "/v1/films/continue" and method == "GET":
        handler.send_json(continue_answer(), etag=CONTINUE_ETAG)
        return True
    if path in ("/v1/films/states", "/v1/films/progress") and method == "GET":
        handler.send_json({"seq": 0, "more": False, "items": []})
        return True
    if path == "/v1/films/states" and method == "PUT":
        handler.send_json({"ok": True, "changed": True, "stale": False, "seq": 1})
        return True
    if path == "/v1/films/progress" and method == "PUT":
        handler.send_json({"ok": True, "stored": len(film_body(body).get("items") or []), "ignored": 0, "seq": 1})
        return True
    if path == "/v1/films/catalogs" and method == "GET":
        handler.send_json({"connected": False, "rows": []})
        return True
    if path == "/v1/films/ratings" and method == "GET":
        handler.send_json(ratings_answer(q.get("ids", [""])[0]))
        return True
    episode = re.match(r"^/v1/films/episodes/([^/]+)/(\d+)/(\d+)$", path)
    if episode and method == "GET":
        handler.send_json(episodes_answer(episode.group(1), int(episode.group(2)), int(episode.group(3))))
        return True

    handler.send_json({"error": "not found"}, 404)
    return True


def voice_route(handler, method, path, body, q):
    """Answer a voice route and return True; False when the path is not one of them. 404 while voice is off."""
    if not (path in ("/v1/me/voice", "/v1/voice/commands") or path.startswith("/v1/voice/commands/") or
            re.match(r"/v1/me/devices/[^/]+/voice$", path)):
        return False
    if not VOICE["enabled"]:
        handler.send_json({"error": "voice is not enabled on this server"}, 404)
        return True
    with VOICE_LOCK:
        d = VOICE["device"]
        if path == "/v1/me/voice" and method == "GET":
            handler.send_json(voice_overview())
        elif path == "/v1/me/voice" and method == "PUT":
            if "retention_days" in body:
                VOICE["retention_days"] = int(body["retention_days"])
                if VOICE["retention_days"] == 0:
                    VOICE["commands"].clear()
            if body.get("all_off"):
                d["enabled"] = False
            handler.send_json(voice_overview())
        elif method == "PUT":
            if body.get("enabled") and not d["enabled"]:
                if body.get("consent_version") != VOICE_CONSENT_VERSION:
                    handler.send_json({"error": "consent_version must be 1: show the consent text first"}, 400)
                    return True
                d["consented_at"] = time.time()
            for key in ("enabled", "listen_mode", "speak"):
                if key in body:
                    d[key] = body[key]
            handler.send_json(dict(d))
        elif path == "/v1/voice/commands" and method == "POST":
            if not d["enabled"]:
                handler.send_json({"error": "voice is not switched on for this device"}, 403)
            elif VOICE["retention_days"] == 0:
                handler.send_json({"stored": False, "id": None})
            else:
                row = {"id": VOICE["next_id"], "at": time.time(), "device_id": VOICE_DEVICE["id"],
                       "device": VOICE_DEVICE["name"], "text": body.get("text", ""), "tool": body.get("tool", ""),
                       "args": body.get("args", {}), "outcome": body.get("outcome", "ok"), "marks": body.get("marks", {})}
                VOICE["next_id"] += 1
                VOICE["commands"].insert(0, row)
                handler.send_json({"stored": True, "id": row["id"]})
        elif path == "/v1/voice/commands" and method == "GET":
            limit = int(q.get("limit", ["50"])[0] or 50)
            handler.send_json({"retention_days": VOICE["retention_days"], "commands": VOICE["commands"][:limit]})
        elif path == "/v1/voice/commands" and method == "DELETE":
            n = len(VOICE["commands"])
            VOICE["commands"].clear()
            handler.send_json({"deleted": n})
        elif method == "DELETE":
            tail = path.rsplit("/", 1)[1]
            cid = int(tail) if tail.isdigit() else -1
            keep = [c for c in VOICE["commands"] if c["id"] != cid]
            if len(keep) == len(VOICE["commands"]):
                handler.send_json({"error": "unknown command"}, 404)
            else:
                VOICE["commands"][:] = keep
                handler.send_json({"ok": True})
        else:
            handler.send_json({"error": "method not allowed"}, 405)
    return True


def multipart_parts(content_type, body):
    """The named parts of a multipart/form-data body, or {} when it is not multipart."""
    m = re.search(r"boundary=([^;]+)", content_type or "")
    if not m:
        return {}
    boundary = m.group(1).strip().strip('"')
    sep = b"--" + boundary.encode()
    parts = {}
    for chunk in body.split(sep)[1:]:
        if chunk.startswith(b"--"):
            break
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        if chunk.endswith(b"\r\n"):
            chunk = chunk[:-2]
        head, sep_head, data = chunk.partition(b"\r\n\r\n")
        if not sep_head:
            continue
        name = re.search(rb'name="([^"]+)"', head)
        if name:
            parts[name.group(1).decode()] = data
    return parts


def speech_route(handler, path, body, content_type):
    """POST /v1/speech: multipart audio, the mock's fixed transcript or a staged speech failure."""
    if path != "/v1/speech":
        return False
    if not SPEECH_CONFIG["configured"]:
        handler.send_json({"error": "Speech is not configured on this server; type the cut instead."}, 503)
        return True
    parts = multipart_parts(content_type, body)
    audio = parts.get("audio") or parts.get("file")
    if not audio:
        handler.send_json({"error": SPEECH_ERRORS["empty"][1]}, SPEECH_ERRORS["empty"][0])
        return True
    mode = SPEECH_CONFIG["mode"]
    if mode == "ok":
        handler.send_json({"text": SPEECH_CONFIG["text"], "language": None})
        return True
    status, message = SPEECH_ERRORS.get(mode, SPEECH_ERRORS["failed"])
    handler.send_json({"error": message}, status)
    return True


def record_request(handler):
    url = urlparse(handler.path)
    if url.path.startswith("/__mock/"):
        return
    with REQUEST_LOCK:
        REQUESTS.append({
            "method": handler.command,
            "path": url.path,
            "query": url.query,
            "authorization": bool(handler.headers.get("Authorization")),
            "cookie": bool(handler.headers.get("Cookie")),
            "origin": bool(handler.headers.get("Origin")),
        })


def hold_request(path):
    with HOLD_LOCK:
        prefix = HOLD["path"]
        until = HOLD["until"]
    while prefix and path.startswith(prefix) and time.time() < until:
        time.sleep(0.02)


def take_staged(path):
    """One staged failure for this path, and one only: `(status, retry_after)` or None when nothing is staged for it."""
    if path.startswith("/__mock/"):
        return None
    with STAGED_LOCK:
        if not STAGED["status"] or STAGED["left"] <= 0 or not path.startswith(STAGED["path"]):
            return None
        STAGED["left"] -= 1
        answer = (STAGED["status"], STAGED["retry_after"])
        if STAGED["left"] <= 0:
            STAGED["status"] = None
            STAGED["retry_after"] = None
        return answer


CHANGELOG_APP_VERSIONS = ("0.3.2", "0.3.1", "0.3.0-dev", "0.2.9", "0.2.8", "0.2.7")
CHANGELOG_APP_TIMES = (
    1798675200,
    1798588800,
    1798502400,
    1798416000,
    1798329600,
    1798243200,
)


class Handler(BaseHTTPRequestHandler):
    server_version = "mock"
    protocol_version = "HTTP/1.1"
    static_dir = None
    media_dir = None
    base_url = ""
    user_name = "emu"

    def log_message(self, fmt, *args):
        print(time.strftime("%H:%M:%S"), self.command, self.path, flush=True)

    def user_class(self):
        token = (self.headers.get("Authorization") or "").strip()
        return "prime" if token == "Bearer utb_emulator_prime" else "normal"

    def send_bytes(self, body, content_type, cache_control="no-cache"):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", cache_control)
        self.send_header("Content-Security-Policy", MOCK_CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj, code=200, etag=None, cache_control=None):
        body = json.dumps(obj).encode()

        if etag is not None:
            if etag_matches(self.headers.get("If-None-Match"), etag):
                # Nothing changed: the client keeps its cached copy. A 304 carries no body.
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if cache_control is not None:
            self.send_header("Cache-Control", cache_control)
        if etag is not None:
            self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        url = urlparse(self.path)
        record_request(self)
        return self.send_json({"error": "method not allowed"}, 405)

    def send_staged(self, path):
        """Answers a failure staged by `/__mock/status` for this path, when one is left; False otherwise."""
        staged = take_staged(path)

        if staged is None:
            return False

        status, retry_after = staged
        body = json.dumps({"error": f"the server staged HTTP {status}"}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def do_POST(self):
        url = urlparse(self.path)
        record_request(self)
        hold_request(url.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        if self.send_staged(url.path):
            return
        if films_route(self, "POST", url.path, body, parse_qs(url.query)):
            return
        if speech_route(self, url.path, body, self.headers.get("Content-Type")):
            return
        m = re.match(r"/v1/device/briefings/([A-Za-z0-9_-]{6,64})/view$", url.path)
        if m:
            if not self.headers.get("Authorization"):
                return self.send_json({"error": "unauthorized"}, 401)
            return self.send_json({"token": "utbv_emulator", "expires_in_s": 60,
                                   "url": f"/b/{m.group(1)}?token=utbv_emulator"})
        if url.path == "/v1/pair":
            return self.send_json({"token": "utb_emulator", "user": self.user_name})
        if url.path == "/v1/assess":
            time.sleep(ASSESS_CONFIG["delay"])
            if ASSESS_CONFIG["fail"]:
                return self.send_json({"error": "the assess request failed"}, ASSESS_CONFIG["fail"])
            vids = json.loads(body or b"{}").get("videos", [])
            return self.send_json({"results": [verdict(v) for v in vids]})
        if voice_route(self, "POST", url.path, json.loads(body or b"{}"), parse_qs(url.query)):
            return
        if playback_route(self, "POST", url.path, json.loads(body or b"{}"), parse_qs(url.query)):
            return
        if url.path in ("/v1/inbox/read", "/v1/inbox/read-all", "/v1/inbox/dismiss"):
            return self.send_json({"ok": True})
        if url.path == "/v1/prompts/import":
            return self.send_json(import_prompt_set(json.loads(body or b"{}").get("url", "")))
        if url.path == "/v1/prompts/refresh":
            return self.send_json({"ok": True})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/captions/client$", url.path)
        if m:
            vid = m.group(1)
            payload = json.loads(body or b"{}")
            tracks = payload.get("tracks") or []
            if payload.get("none") and not tracks:
                with LOCK:
                    existing = bool((CLIENT_CAPTIONS.get(vid) or {}).get("tracks"))
                    if not existing:
                        CLIENT_CAPTIONS[vid] = {"tracks": [], "none": True}
                return self.send_json({"stored": False, "reason": "kept_existing" if existing else "no_captions",
                                       "lang": None, "kind": None, "tracks": 0})
            if not tracks:
                return self.send_json({"error": "no caption tracks"}, 400)
            with LOCK:
                CLIENT_CAPTIONS[vid] = {"tracks": tracks, "none": False}
            first = tracks[0]
            return self.send_json({"stored": True, "reason": "stored", "lang": first.get("lang"),
                                   "kind": first.get("kind"), "tracks": len(tracks)})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/captions$", url.path)
        if m:
            vid = m.group(1)
            if captions_answer(vid)["status"] != "ready":
                start_captions_job(vid)
            return self.send_json({"status": captions_answer(vid)["status"], "job_id": "cap1", "eta_s": None})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/transcribe$", url.path)
        if m:
            vid = m.group(1)
            with LOCK:
                STATE["transcribing"].add(vid)
                STATE["progress"][vid] = 0.0
            return self.send_json({"video_id": vid, "status": "queued", "job_id": "job1", "transcript_status": "transcribing",
                                   "progress": 0.0, "estimate_s": STATE["estimate"]})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/retry$", url.path)
        if m:
            # The real server's retry route (ai/CONTRACT.md): it forgets the video's failures; the client ignores the outcome
            return self.send_json({"ok": True, "cleared": {"fetch": 0, "tasks": 0, "analysis": 0}})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/cuts$", url.path)
        if m:
            return self.post_cut(m.group(1), parse_qs(url.query), json.loads(body or b"{}"))
        return self.send_json({"error": "not found"}, 404)

    def post_cut(self, vid, q, body):
        await_prompt = bool(body.get("await_prompt"))
        preset = body.get("preset")
        prompt = body.get("prompt")
        explicit = body.get("mode") or None
        cid = cut_channel_id(q)
        mode, mode_rule, channel_mode, user_mode, server_mode = resolve_cut_mode(explicit, cid)
        delay = CUTS_CONFIG["watched_delay"] if mode == "watched" else CUTS_CONFIG["delay"]
        with CUT_LOCK:
            for request in CUT_REQUESTS.values():
                if request["video_id"] != vid or cut_state_now(request) in ("ready", "failed", "dismissed"):
                    continue
                if cut_mode(request) != mode:
                    continue
                same = (request.get("await_prompt") and await_prompt) or (not await_prompt and (
                        (preset and request.get("preset_id") == preset) or (prompt and request.get("prompt") == prompt)))
                if same:
                    return self.send_json({"request_id": request["id"], "state": cut_state_now(request)})
            rid = "cut%d" % (len(CUT_REQUESTS) + 1)
            started = time.time()
            request = {
                "id": rid, "video_id": vid, "state": "waiting" if await_prompt else "building",
                "mode": mode, "mode_rule": mode_rule, "channel_id": cid,
                "source": "TV", "preset_id": preset, "prompt": prompt, "await_prompt": await_prompt,
                "title": (q.get("title") or [None])[0], "channel": (q.get("channel") or [None])[0],
                "duration_s": float((q.get("duration_s") or [0])[0] or 0) or None,
                "duration_ms": int(float((q.get("duration_s") or [0])[0] or 240) * 1000),
                "started_at": started,
                "created_at_epoch": started,
                "ready_at": None if await_prompt else started + delay,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
                "fail": CUTS_CONFIG["fail"],
                "error": CUT_FAILURES.get(CUTS_CONFIG["fail"]) if CUTS_CONFIG["fail"] else None,
            }
            CUT_REQUESTS[rid] = request
        return self.send_json({"request_id": rid, "state": request["state"]})

    def send_media(self, f):
        """A local media file with byte ranges, the stream the harness plays in place of a video of YouTube"""
        if not f.is_file():
            return self.send_json({"error": "not found"}, 404)
        size = f.stat().st_size
        start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(size - int(m.group(2)), 0)
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with f.open("rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_PUT(self):
        url = urlparse(self.path)
        record_request(self)
        hold_request(url.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.send_staged(url.path):
            return
        if films_route(self, "PUT", url.path, body, parse_qs(url.query)):
            return
        if voice_route(self, "PUT", url.path, body, parse_qs(url.query)):
            return
        if url.path == "/v1/prompts/default":
            key = (body.get("key") or "").strip()
            if key not in all_prompt_keys():
                return self.send_json({"error": "unknown prompt"}, 404)
            global DEFAULT_PROMPT_KEY
            DEFAULT_PROMPT_KEY = key
            return self.send_json({"default": key})
        m = re.match(r"/v1/cut-requests/([a-z0-9]+)$", url.path)
        if m:
            with CUT_LOCK:
                request = CUT_REQUESTS.get(m.group(1))
                if request is None:
                    return self.send_json({"error": "not found"}, 404)
                if request["state"] != "waiting" or cut_state_now(request) != "waiting":
                    return self.send_json({"error": "the request is not waiting any more"}, 409)
                prompt = (body.get("prompt") or "").strip()
                if not prompt:
                    return self.send_json({"error": "the prompt is empty"}, 400)
                if body.get("mode"):
                    request["mode"] = body["mode"]
                    request["mode_rule"] = "request"
                request["prompt"] = prompt
                request["state"] = "building"
                request["started_at"] = time.time()
                delay = CUTS_CONFIG["watched_delay"] if cut_mode(request) == "watched" else CUTS_CONFIG["delay"]
                request["ready_at"] = request["started_at"] + delay
            return self.send_json(cut_request_doc(request))
        m = re.match(r"/v1/cut-channels/([^/]+)$", url.path)
        if m:
            cid = unquote(m.group(1))[:64]
            mode = body.get("mode")
            if mode not in (None, "quick", "watched"):
                return self.send_json({"error": "mode must be quick or watched"}, 400)
            with CUT_LOCK:
                if mode is None:
                    CUT_CHANNEL_MODES.pop(cid, None)
                    row = {"channel_id": cid, "channel_name": body.get("channel_name"), "mode": None,
                           "updated_at": None}
                else:
                    old = CUT_CHANNEL_MODES.get(cid, {})
                    row = {"channel_id": cid, "channel_name": body.get("channel_name") or old.get("channel_name"),
                           "mode": mode, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                    CUT_CHANNEL_MODES[cid] = row
            return self.send_json(row)
        return self.send_json({"ok": True})

    def do_DELETE(self):
        url = urlparse(self.path)
        record_request(self)
        hold_request(url.path)
        if self.send_staged(url.path):
            return
        if voice_route(self, "DELETE", url.path, {}, parse_qs(url.query)):
            return
        m = re.match(r"/v1/cut-requests/([a-z0-9]+)$", url.path)
        if m:
            with CUT_LOCK:
                request = CUT_REQUESTS.get(m.group(1))
                if request is None:
                    return self.send_json({"error": "not found"}, 404)
                request["state"] = "dismissed"
                request["ready_at"] = None
            return self.send_json(cut_request_doc(request))
        m = re.match(r"/v1/cut-channels/([^/]+)$", url.path)
        if m:
            with CUT_LOCK:
                CUT_CHANNEL_MODES.pop(unquote(m.group(1))[:64], None)
            return self.send_json({"ok": True})
        return self.send_json({"error": "not found"}, 404)

    def changelog_payload(self, kind):
        if kind == "backend":
            entries = [
                {
                    "kind": "backend",
                    "version": "2026.12.30",
                    "at": 1798588800,
                    "commit": "",
                    "changes": [
                        {"group": "fixes", "text": "Fixed: backend deploy 2026.12.30", "pr": None}
                    ],
                },
                {
                    "kind": "backend",
                    "version": "2026.12.29",
                    "at": 1798502400,
                    "commit": "",
                    "changes": [
                        {"group": "fixes", "text": "Fixed: backend deploy 2026.12.29", "pr": None}
                    ],
                },
            ]
            return {"kind": kind, "current": "mock", "entries": entries}

        entries = []
        for version, at in zip(CHANGELOG_APP_VERSIONS, CHANGELOG_APP_TIMES, strict=True):
            changes = [] if version == "0.2.9" else [
                {"group": "features", "text": f"New: {version} features", "pr": None},
                {"group": "fixes", "text": f"Fixed: {version} fixes", "pr": None},
                {"group": "other", "text": f"Changed: {version} changes", "pr": None},
            ]
            entries.append(
                {"kind": "app", "version": version, "at": at, "commit": "", "changes": changes}
            )
        return {"kind": kind, "current": None, "entries": entries}

    def do_GET(self):
        url = urlparse(self.path)
        record_request(self)
        hold_request(url.path)
        q = parse_qs(url.query)
        path = url.path
        if self.send_staged(path):
            return
        if films_route(self, "GET", path, {}, q):
            return
        if path == "/__mock/requests":
            if q.get("clear", ["0"])[0] == "1":
                with REQUEST_LOCK:
                    REQUESTS.clear()
                return self.send_json({"requests": []})
            with REQUEST_LOCK:
                return self.send_json({"requests": list(REQUESTS)})
        if path == "/__mock/hold":
            prefix = q.get("path", [""])[0]
            seconds = float(q.get("seconds", ["0"])[0] or 0)
            with HOLD_LOCK:
                HOLD["path"] = prefix or None
                HOLD["until"] = time.time() + seconds if (prefix and seconds > 0) else 0.0
            return self.send_json({"path": HOLD["path"], "seconds": seconds})
        if path == "/__mock/status":
            with STAGED_LOCK:
                if "status" in q:
                    code = int(q["status"][0] or 0)
                    STAGED["status"] = code or None
                    STAGED["retry_after"] = int(q["retry_after"][0]) if "retry_after" in q else None
                    STAGED["left"] = int(q.get("count", ["1"])[0]) if code else 0
                    STAGED["path"] = q.get("path", ["/v1/videos/"])[0] or "/v1/videos/"
                return self.send_json({"status": STAGED["status"], "retry_after": STAGED["retry_after"],
                                       "left": STAGED["left"], "path": STAGED["path"]})
        if path == "/__mock/assess":
            with REQUEST_LOCK:
                if "delay" in q:
                    ASSESS_CONFIG["delay"] = float(q["delay"][0])
                if "fail" in q:
                    ASSESS_CONFIG["fail"] = int(q["fail"][0])
                if "video" in q:
                    video = q["video"][0]
                    action = q.get("action", ["none"])[0]
                    ASSESS_CONFIG["verdicts"][video] = {
                        "action": action,
                        "status": q.get("status", ["ready"])[0],
                        "label": q.get("label", [None])[0],
                        "answer": q.get("answer", [None])[0],
                    }
                return self.send_json({"delay": ASSESS_CONFIG["delay"], "fail": ASSESS_CONFIG["fail"],
                                       "verdicts": dict(ASSESS_CONFIG["verdicts"])})
        if path == "/__mock/setup":
            setup_q = parse_qs(url.query, keep_blank_values=True)
            if "backend" in setup_q:
                SETUP_CONFIG["backend"] = setup_q["backend"][0] or None
            return self.send_json({"backend": SETUP_CONFIG["backend"] or self.base_url})
        if path == "/__mock/processed":
            PROCESSED_CONFIG["state"] = q.get("state", ["items"])[0]
            return self.send_json(PROCESSED_CONFIG)
        if path == "/__mock/inbox":
            INBOX_CONFIG["state"] = q.get("state", ["items"])[0]
            return self.send_json(INBOX_CONFIG)
        if path.startswith("/__mock/thumb/"):
            body = thumb_png(path[len("/__mock/thumb/"):].replace(".png", ""))
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/__mock/ratings":
            if "on" in q:
                FILMS_CONFIG["scores"] = q["on"][0] != "0"
            return self.send_json({"scores": FILMS_CONFIG["scores"], "titles": len(FILM_TITLES)})
        if path == "/__mock/set":
            with LOCK:
                if "mode" in q:
                    STATE["mode"] = q["mode"][0]
                    STATE["delayed_left"] = int(q.get("delayed", ["2"])[0])
                    STATE["transcribing"].clear()
                    STATE["progress"].clear()
                    CLIENT_CAPTIONS.clear()
                if "delay" in q:
                    STATE["delay"] = float(q["delay"][0])
                STATE["message"] = q["message"][0] if "message" in q else None
                STATE["reason"] = q["reason"][0] if "reason" in q else None
                STATE["can_transcribe"] = q["can_transcribe"][0] != "0" if "can_transcribe" in q else True
                STATE["estimate"] = int(q["estimate"][0]) if "estimate" in q else DEFAULT_ESTIMATE_S
                STATE["retry_after"] = int(q["retry_after"][0]) if "retry_after" in q else DEFAULT_RETRY_AFTER_S
                STATE["start_progress"] = float(q["progress"][0]) if "progress" in q else 0.0
                if "panel" in q:
                    STATE["panel_status"] = None if q["panel"][0] == "ok" else int(q["panel"][0])
            return self.send_json({k: (list(v) if isinstance(v, set) else v) for k, v in STATE.items()})
        if path == "/__mock/client-captions":
            vid = (q.get("video") or [None])[0]
            with LOCK:
                if q.get("clear", ["0"])[0] == "1":
                    CLIENT_CAPTIONS.clear()
                    return self.send_json({"client_captions": {}})
                if vid:
                    return self.send_json({"video": vid, "upload": CLIENT_CAPTIONS.get(vid)})
                return self.send_json({"client_captions": dict(CLIENT_CAPTIONS)})
        if path == "/__mock/captions":
            if "latency" in q:
                CAPTIONS_CONFIG["latency"] = float(q["latency"][0])
            if "video" not in q:
                return self.send_json({"latency": CAPTIONS_CONFIG["latency"]})
            vid = q["video"][0]
            state = q.get("state", ["none"])[0]
            with LOCK:
                if state == "none":
                    CAPTIONS.pop(vid, None)
                else:
                    CAPTIONS[vid] = {"state": state, "ready_at": None}
            if "after" in q:
                start_captions_job(vid, "running", float(q["after"][0]))
            return self.send_json(captions_answer(vid))
        if path == "/__mock/speech":
            if "configured" in q:
                SPEECH_CONFIG["configured"] = q["configured"][0] not in ("0", "false")
            if "mode" in q:
                SPEECH_CONFIG["mode"] = q["mode"][0]
            if "text" in q:
                SPEECH_CONFIG["text"] = q["text"][0]
            return self.send_json(dict(SPEECH_CONFIG))
        if path == "/__mock/cuts":
            if "fail" in q:
                fail = q["fail"][0]
                CUTS_CONFIG["fail"] = None if fail in ("none", "0", "false") else fail
            if "delay" in q:
                CUTS_CONFIG["delay"] = float(q["delay"][0])
            if "watched_delay" in q:
                CUTS_CONFIG["watched_delay"] = float(q["watched_delay"][0])
            if "video" not in q:
                with CUT_LOCK:
                    return self.send_json({"delay": CUTS_CONFIG["delay"], "watched_delay": CUTS_CONFIG["watched_delay"],
                                           "stage": CUTS_CONFIG["stage"], "modes": [m["id"] for m in CUT_MODES],
                                           "fail": CUTS_CONFIG["fail"], "requests": len(CUT_REQUESTS)})
            vid = q["video"][0]
            state = q.get("state", ["none"])[0]
            mode = q.get("mode", ["quick"])[0]
            with CUT_LOCK:
                if state == "none":
                    CUT_READY.pop(vid, None)
                    for rid in [r for r, req in CUT_REQUESTS.items() if req["video_id"] == vid]:
                        del CUT_REQUESTS[rid]
                elif state == "ready":
                    CUT_READY[vid] = {"preset_id": (q.get("preset") or [None])[0], "mode": mode,
                                      "duration_ms": int(q.get("duration", ["240000"])[0])}
                elif state == "failed":
                    CUT_READY[vid] = {"preset_id": (q.get("preset") or [None])[0], "mode": mode, "failed": True}
            return self.send_json({"video": vid, "state": state, "mode": mode})
        if path == "/__mock/voice":
            VOICE["enabled"] = q.get("enabled", ["1"])[0] not in ("0", "false")
            return self.send_json({"ok": True, "enabled": VOICE["enabled"]})
        if playback_route(self, "GET", path, {}, q):
            return
        if voice_route(self, "GET", path, {}, q):
            return
        if path == "/briefing/":
            return self.send_bytes((BRIEFING_UI / "index.html").read_bytes(), "text/html")
        m = re.match(r"/b/([A-Za-z0-9_-]{6,64})$", path)
        if m:
            if not q.get("token"):
                return self.send_json({"error": "invalid or expired view token"}, 401)
            return self.send_bytes((BRIEFING_UI / "index.html").read_bytes(), "text/html")
        if path.startswith("/ui/briefing/"):
            rel = path[len("/ui/briefing/"):]
            root = BRIEFING_UI.resolve()
            target = (BRIEFING_UI / rel).resolve()
            if root not in target.parents or not target.is_file():
                return self.send_json({"error": "not found"}, 404)
            media = BRIEFING_UI_TYPES.get(target.suffix)
            if media is None:
                return self.send_json({"error": "not found"}, 404)
            return self.send_bytes(target.read_bytes(), media)
        m = re.match(r"/v1/me/briefings/([A-Za-z0-9_-]{6,64})/assets/([A-Za-z0-9_-]{1,64})$", path)
        if m:
            if not (self.headers.get("Authorization") or q.get("token")):
                return self.send_json({"error": "unauthorized"}, 401)
            for suffix, media in ((".jpg", "image/jpeg"), (".jpeg", "image/jpeg"), (".png", "image/png")):
                target = BRIEFING_ASSETS / (m.group(2) + suffix)
                if target.is_file():
                    return self.send_bytes(target.read_bytes(), media, cache_control="no-store")
            return self.send_json({"error": "not found"}, 404)
        m = re.match(r"/v1/me/briefings/([A-Za-z0-9_-]{6,64})$", path)
        if m:
            if not (self.headers.get("Authorization") or q.get("token")):
                return self.send_json({"error": "unauthorized"}, 401)
            return self.send_bytes(BRIEFING_FIXTURE.read_bytes(), "application/json", cache_control="no-store")
        if path == "/v1/health":
            return self.send_json({"ok": True, "version": "mock"})
        if path.startswith("/media/") and self.media_dir:
            return self.send_media(Path(self.media_dir) / Path(path[len("/media/"):]).name)
        if path == "/setup.json":
            setup = {"utubot_setup": 1, "name": "Emulator mock",
                     "backend_url": SETUP_CONFIG["backend"] or self.base_url,
                     "update_url": self.base_url + "/app/update.json", "pairing": True,
                     "defaults": {"assess": True, "summary_panel": True}}
            if VOICE["enabled"]:
                setup["realtime_url"] = (SETUP_CONFIG["backend"] or self.base_url) + "/rt"
            return self.send_json(setup)
        if path == "/app/update.json":
            f = Path(self.static_dir or "/nonexistent") / "update.json"
            if self.static_dir and f.exists():
                body = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return self.send_json({"error": "no update"}, 404)
        if path.startswith("/app/") and self.static_dir:
            f = Path(self.static_dir) / path[len("/app/"):]
            if f.is_file():
                size = f.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                with f.open("rb") as fh:
                    while chunk := fh.read(65536):
                        self.wfile.write(chunk)
                return
            return self.send_json({"error": "not found"}, 404)
        if path == "/v1/me":
            klass = self.user_class()
            features = {"assess": True, "insight": True, "captions": True, "cuts": True,
                        "speech": SPEECH_CONFIG["configured"], "speech_max_s": 50, "speech_long_s": 120}
            if VOICE["enabled"]:
                features["voice"] = True
            return self.send_json({"user": self.user_name, "policy": {}, "features": features,
                                   "admin": False, "prime": klass == "prime", "class": klass, **voice_me()})
        if path == "/v1/prompts":
            return self.send_json(prompt_list())
        if path == "/v1/changelog":
            kind_q = parse_qs(url.query, keep_blank_values=True)
            kind = kind_q.get("kind", ["backend"])[0]
            if kind not in ("app", "backend"):
                return self.send_json({"error": "kind must be app or backend"}, 400)
            return self.send_json(self.changelog_payload(kind))
        if path == "/v1/processed":
            limit = int(q.get("limit", ["50"])[0] or 50)
            if limit < 1 or limit > 200:
                return self.send_json({"error": "limit must be 1 to 200"}, 400)
            if PROCESSED_CONFIG["state"] == "fail":
                return self.send_json({"error": "the processed request failed"}, 500)
            if PROCESSED_CONFIG["state"] == "empty":
                return self.send_json({"videos": []})
            return self.send_json(processed_items())
        if path == "/v1/inbox":
            limit = int(q.get("limit", ["50"])[0] or 50)
            if limit < 1 or limit > 200:
                return self.send_json({"error": "limit must be 1 to 200"}, 400)
            if INBOX_CONFIG["state"] == "fail":
                return self.send_json({"error": "the inbox request failed"}, 500)
            if INBOX_CONFIG["state"] == "empty":
                return self.send_json({"items": [], "unread": 0})
            body = inbox_videos()
            items = []
            for tile in body["videos"] + body["also_looked_at"]:
                items.extend(tile["results"])
            items.sort(key=lambda r: -r["created_at"])
            return self.send_json({"items": items[:limit], "unread": sum(1 for r in items if not r["read"])})
        if path == "/v1/inbox/videos":
            limit = int(q.get("limit", ["50"])[0] or 50)
            if limit < 1 or limit > 200:
                return self.send_json({"error": "limit must be 1 to 200"}, 400)
            if INBOX_CONFIG["state"] == "fail":
                return self.send_json({"error": "the inbox request failed"}, 500)
            if INBOX_CONFIG["state"] == "empty":
                return self.send_json({"videos": [], "also_looked_at": [], "unread": 0})
            body = inbox_videos()
            videos = body["videos"][:limit]
            also = body["also_looked_at"][:max(0, limit - len(videos))]
            return self.send_json({"videos": videos, "also_looked_at": also, "unread": body["unread"]})
        if path == "/v1/cut-requests":
            with CUT_LOCK:
                docs = [cut_request_doc(r) for r in reversed(list(CUT_REQUESTS.values()))]
            return self.send_json({"requests": docs[:100]})
        if path == "/v1/cut-channels":
            with CUT_LOCK:
                return self.send_json({"channels": cut_channel_rows()})
        m = re.match(r"/v1/cuts/([a-z0-9]+)$", path)
        if m:
            with CUT_LOCK:
                request = CUT_REQUESTS.get(m.group(1))
            if request is None:
                return self.send_json({"error": "not found"}, 404)
            wait_ms = int((q.get("wait_ms") or ["0"])[0] or 0)
            return self.send_json(cut_request_doc(request, wait=wait_ms))
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/cuts$", path)
        if m:
            vid = m.group(1)
            cid = cut_channel_id(q)
            with CUT_LOCK:
                default_mode, mode_rule, channel_mode, _, _ = resolve_cut_mode(None, cid)

                def preset_entry(pid, label, mode):
                    state = preset_state(vid, pid, mode)
                    entry = {"state": state}
                    ready = CUT_READY.get(vid)
                    if state == "ready":
                        entry["cut"] = cut_document(ready["duration_ms"] if ready else 240000, vid,
                                                    label=label, preset_id=pid, mode=mode)
                    elif state == "failed":
                        entry["error"] = "the cut could not be built"
                    return entry

                presets = []
                for pid, label in CUT_PRESETS:
                    quick = preset_entry(pid, label, "quick")
                    watched = preset_entry(pid, label, "watched")
                    presets.append({"id": pid, "label": label, **quick,
                                    "by_mode": {"quick": quick, "watched": watched}})
            answer = {
                "configured": True,
                "default_mode": default_mode,
                "mode_rule": mode_rule,
                "modes": [
                    {"id": "quick", "label": "Quick", "default": default_mode == "quick", "available": True},
                    {"id": "watched", "label": "Watched", "default": default_mode == "watched", "available": True,
                     "eta_s": int(round(CUTS_CONFIG["watched_delay"] * 3))},
                ],
                "presets": presets,
            }
            if cid:
                answer["channel_id"] = cid
                answer["channel_name"] = (CUT_CHANNEL_MODES.get(cid) or {}).get("channel_name")
                answer["channel_mode"] = channel_mode
            # The list is immutable per cut, so it carries a strong ETag and a long cache lifetime and
            # answers 304 when a re-validation finds nothing changed (offline-first, issue 146).
            return self.send_json(answer, etag=cuts_list_etag(presets), cache_control="max-age=900")
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/summary$", path)
        if m:
            prompt = (q.get("prompt") or ["builtin/tldr"])[0]
            if prompt == "panel" and STATE["panel_status"]:
                return self.send_json({"error": "the panel prompt is refused"}, STATE["panel_status"])
            time.sleep(STATE["delay"])
            return self.send_json(summary(m.group(1), prompt, q))
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/transcript$", path)
        if m:
            vid = m.group(1)
            with LOCK:
                if vid in STATE["transcribing"]:
                    STATE["progress"][vid] = min(1.0, STATE["progress"].get(vid, 0.0) + 0.25)
                    p = STATE["progress"][vid]
                else:
                    p = None
            if p is None:
                return self.send_json({"video_id": vid, "transcript_status": "unknown", "source": None})
            if p >= 1.0:
                return self.send_json({"video_id": vid, "transcript_status": "ok", "source": "asr"})
            return self.send_json({"video_id": vid, "transcript_status": "transcribing", "progress": p, "estimate_s": STATE["estimate"]})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/insight$", path)
        if m:
            time.sleep(STATE["delay"])
            state = summary(m.group(1), "builtin/tldr", q)
            if state["status"] != "ready":
                return self.send_json({k: v for k, v in state.items() if k not in ("prompt", "text")})
            return self.send_json({"video_id": m.group(1), "status": "ready", "transcript_status": "ok", "answer": "Yes.", "summary": LONG,
                                   "key_points": ["a", "b"], "source": "youtube_captions"})
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/captions$", path)
        if m:
            time.sleep(CAPTIONS_CONFIG["latency"])
            return self.send_json(captions_answer(m.group(1)))
        m = re.match(r"/v1/videos/([A-Za-z0-9_-]{11})/captions/([A-Za-z-]+)\.vtt$", path)
        if m:
            vtt = CAPTIONS_CONFIG["vtt"]
            if captions_answer(m.group(1))["status"] != "ready" or not vtt.is_file():
                return self.send_json({"error": "not found"}, 404)
            body = vtt.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/vtt; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        return self.send_json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--host", action="append", help="listen address, repeatable (default 0.0.0.0)")
    ap.add_argument("--user", default="emu", help="the pairing user name (default emu)")
    ap.add_argument("--static", default=None)
    ap.add_argument("--base", default=None)
    ap.add_argument("--media", default=None, help="folder served under /media/ (with byte ranges), for the captions harness of the debug build")
    ap.add_argument("--vtt", default=str(CAPTIONS_CONFIG["vtt"]), help="WebVTT file served as the HQ captions track")
    ap.add_argument("--lang", default=CAPTIONS_CONFIG["lang"])
    ap.add_argument("--label", default=CAPTIONS_CONFIG["label"])
    ap.add_argument("--captions-delay", type=float, default=CAPTIONS_CONFIG["delay"],
                    help="seconds a captions job queued by POST /v1/videos/ID/captions takes")
    ap.add_argument("--cuts-delay", type=float, default=CUTS_CONFIG["delay"],
                    help="seconds a Quick director's cut build takes (default 8)")
    ap.add_argument("--cuts-watched-delay", type=float, default=CUTS_CONFIG["watched_delay"],
                    help="seconds a Watched director's cut build takes (default 20)")
    ap.add_argument("--films", default=FILMS_CONFIG["base"],
                    help="where the films posters come from (scripts/emulator_mock_films.py, default %(default)s)")
    args = ap.parse_args()
    CAPTIONS_CONFIG.update(vtt=Path(args.vtt), lang=args.lang, label=args.label, delay=args.captions_delay)
    CUTS_CONFIG["delay"] = args.cuts_delay
    CUTS_CONFIG["watched_delay"] = args.cuts_watched_delay
    FILMS_CONFIG["base"] = args.films
    Handler.static_dir = args.static
    Handler.media_dir = args.media
    Handler.base_url = args.base or f"http://10.0.2.2:{args.port}"
    Handler.user_name = args.user
    global PORT
    PORT = args.port
    servers = [ThreadingHTTPServer((host, args.port), Handler) for host in (args.host or ["0.0.0.0"])]
    threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in servers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
