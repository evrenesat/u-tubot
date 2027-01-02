"""Stremio's HTTP, replaced for the happy-path suite: answers shaped like the real ones (stremio-core types, the Cinemeta manifest),
for a made-up account. The ratings service of the films scores (`[films.ratings] url`) is answered here too, from the made-up
`SCORES` table. Nothing here reaches the internet; the backend gets this transport instead of its real one."""
import asyncio
import json
import os
import pathlib

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[2]
CINEMETA = json.loads((ROOT / "ai-backend" / "tests" / "fixtures" / "cinemeta_manifest.json").read_text())
AUTH = "fixture-auth-key"
FILMS_PORT = os.environ.get("HP_FILMS_PORT", "18851")
POSTER = "http://10.0.2.2:%s/img/p-%%s.png" % FILMS_PORT

TITLES = {"tt0000001": "The Long Voyage", "tt0000002": "Night Harbour", "tt0000003": "Paper Moons", "tt0000004": "Glass Orchard",
          "tt0000005": "Low Tide", "tt0000006": "Iron Lantern", "tt0000007": "Quiet Engines", "tt0000008": "Salt and Smoke",
          "tt1000001": "Harbour Lights", "tt1000002": "The Cartel Files", "tt1000003": "Deep Field", "tt1000004": "Moss and Stone"}
MOVIES = [i for i in TITLES if i.startswith("tt0")]
SERIES = [i for i in TITLES if i.startswith("tt1")]
ROW_SIZE = 8


def item(i, kind, name, mtime, offset=0, duration=0):
    return {"_id": i, "name": name, "type": kind, "poster": POSTER % i, "removed": False, "temp": False,
            "_mtime": mtime, "_ctime": "2026-01-01T00:00:00Z",
            "state": {"lastWatched": mtime, "timeOffset": offset, "duration": duration, "timesWatched": 0,
                      "flaggedWatched": 0, "video_id": None, "watched": None}}


LIBRARY = [item("tt0000003", "movie", "Paper Moons", "2026-11-27T20:00:00.000Z", 1_500_000, 7_560_000),
           item("tt0000002", "movie", "Night Harbour", "2026-11-26T20:00:00.000Z", 1_500_000, 6_720_000)]

# The scores of the made-up titles, as the ratings service states them: (imdbRating, critics, audience). The real
# service names the critics' score of Rotten Tomatoes only; the audience one is here to exercise that path too.
RATINGS_HOST = "www.omdbapi.com"
SCORES = {
    "tt0000001": ("8.1", "94%", "88%"), "tt0000002": ("7.4", "81%", "76%"), "tt0000003": ("7.9", "92%", "85%"),
    "tt0000004": ("6.8", "64%", "58%"), "tt0000005": ("7.2", "77%", "71%"), "tt0000006": ("8.4", "96%", "90%"),
    "tt0000007": ("7.6", "85%", "80%"), "tt0000008": ("7.0", "70%", "66%"), "tt1000001": ("8.6", "97%", "93%"),
    "tt1000002": ("8.0", "88%", "84%"), "tt1000003": ("7.7", "79%", "75%"), "tt1000004": ("7.3", "68%", "72%"),
}


def ratings(title_id):
    found = SCORES.get(title_id)

    if not found:
        return {"Response": "False", "Error": "Movie not found!"}

    imdb, critics, audience = found
    return {"Response": "True", "Type": "series" if title_id.startswith("tt1") else "movie",
            "Year": "2026", "Runtime": "126 min", "imdbRating": imdb, "imdbVotes": "123,456",
            "Ratings": [{"Source": "Internet Movie Database", "Value": imdb + "/10"},
                        {"Source": "Rotten Tomatoes", "Value": critics},
                        {"Source": "Rotten Tomatoes audience", "Value": audience}]}


def metas(kind, cid, skip):
    pool = MOVIES if kind == "movie" else SERIES
    offset = sum(map(ord, cid)) % len(pool)
    return [{"id": pool[(offset + n) % len(pool)], "type": kind, "name": TITLES[pool[(offset + n) % len(pool)]],
             "poster": POSTER % pool[(offset + n) % len(pool)], "releaseInfo": "2026"} for n in range(skip, skip + ROW_SIZE)]


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    host = request.headers.get("host", request.url.host).split(":")[0]
    url = "https://%s%s" % (host, path)
    if url == "https://api.strem.io/api/login":
        return httpx.Response(200, json={"result": {"authKey": AUTH, "user": {"_id": "u1", "email": "viewer@example.com"}}})
    if path.endswith("/datastoreGet"):
        return httpx.Response(200, json={"result": LIBRARY})
    if path.endswith("/addonCollectionGet"):
        return httpx.Response(200, json={"result": {"addons": [
            {"manifest": CINEMETA, "transportUrl": "https://v3-cinemeta.strem.io/manifest.json",
             "flags": {"official": True, "protected": True}}], "lastModified": "2026-11-29T10:00:00.000Z"}})
    if url == "https://v3-cinemeta.strem.io/manifest.json":
        return httpx.Response(200, json=CINEMETA)
    if host == RATINGS_HOST:
        return httpx.Response(200, json=ratings(request.url.params.get("i", "")))
    parts = path.strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "catalog":
        kind, cid = parts[1], parts[2].removesuffix(".json")
        extra = parts[3].removesuffix(".json") if len(parts) > 3 else ""
        fields = dict(p.split("=", 1) for p in extra.split("&") if "=" in p)
        if "search" in fields:
            text = fields["search"].lower()
            pool = MOVIES if kind == "movie" else SERIES
            found = [i for i in pool if text.split("%20")[0] in TITLES[i].lower()]
            return httpx.Response(200, json={"metas": [{"id": i, "type": kind, "name": TITLES[i], "poster": POSTER % i,
                                                         "releaseInfo": "2026"} for i in found]})
        return httpx.Response(200, json={"metas": metas(kind, cid, int(fields.get("skip", 0)))})
    return httpx.Response(404, json={"error": "not stubbed"})


TRANSPORT = httpx.MockTransport(handler)


# --------------------------------------------------------------------------------------------- the subtitle sync
#
# The `listener` seam of the sync job (checkpoint a2 of the plan, `ai-backend/src/utubot/subsync_service.py`), replaced for the suite:
# no film audio is read and no speech-to-text engine runs. Each window is answered with the words of the cues of the subtitle the job is
# checking (the add-on's own file, `scripts/emulator_mock_films.py` `subtitle_file`) that fall inside it, placed a fixed 2.4 s off their
# subtitle clock, so the listed subtitle measures as 2.4 s early and the fit answers a shift. One mode of the suite's state directory
# (`$HP_WORK/sync-mode`) picks the answer of a run; `busy` needs no listener at all (its mode file sets `max_jobs` to 0).


MODES = ("shift", "in_sync", "uncertain", "other_language", "film_unreadable", "asr_unavailable", "timeout", "busy")
SHIFT_S = 2.4  # the fixture hears every cue 2.4 s after its subtitle time: the listed subtitle measures 2.4 s early,
#               so the sync moves every cue 2.4 s later (offset_ms +2400, the line of plan section 4)
SYNC_MAX_BYTES = 64 * 1024**3  # above what the mock's film claims to weigh, so its windows are as long as a real film's
WORD_STEP_S = 0.4  # one word every 0.4 s, so an anchor lands exactly on the start of its cue
NOISE = ["the", "quick", "brown", "fox", "jumps", "over", "a", "lazy", "dog", "then", "runs", "away"]


def state_dir():
    """The suite's state directory: `HP_WORK`, else the folder of the backend's config."""
    work = os.environ.get("HP_WORK")
    if work:
        return work
    config = os.environ.get("UTUBOT_CONFIG", "")
    return os.path.dirname(config) if config else "."


def mode_file():
    """The file that picks the answer of one run: one mode name, or its JSON with the sync settings it overrides."""
    return os.path.join(state_dir(), "sync-mode")


def mode_of(path=None):
    """What the mode file says: `{"mode": <one of MODES>, "sync": {...}}`, `shift` with no overrides when there is none."""
    try:
        with open(path or mode_file(), encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        text = ""
    found = {}
    if text.startswith("{"):
        try:
            loaded = json.loads(text)
        except ValueError:
            loaded = {}
        if isinstance(loaded, dict):
            found = loaded
    else:
        found = {"mode": text}
    mode = found.get("mode")
    return {"mode": mode if mode in MODES else "shift", "sync": found.get("sync") or {}}


def seconds(stamp):
    """One SRT time (`00:00:04,000`) in seconds."""
    hours, minutes, rest = stamp.split(":")
    whole, frac = rest.split(",")
    return int(hours) * 3600 + int(minutes) * 60 + int(whole) + int(frac) / 1000.0


def cues_of_srt(body):
    """The cues of an SRT as `(start, end, text)` in seconds; the same shape the sync job keeps."""
    out = []
    for block in body.decode("utf-8", "replace").replace("\r\n", "\n").split("\n\n"):
        lines = [line.strip() for line in block.strip().split("\n") if line.strip()]
        timing = next((line for line in lines if "-->" in line), None)
        if timing is None:
            continue
        start, end = (part.strip() for part in timing.split("-->"))
        text = " ".join(line for line in lines[lines.index(timing) + 1:])
        out.append((seconds(start), seconds(end), text))
    return out


def words_of(cues, window, shadow, noise=False):
    """The words the fixture hears in one window: the cues that fall inside it, `shadow` seconds off their subtitle time."""
    from utubot.captions.types import Word

    words = []
    for start, end, text in cues:
        if start < window.start_s or end > window.start_s + window.length_s:
            continue
        tokens = NOISE if noise else text.split()
        for number, token in enumerate(tokens):
            at = start + shadow + number * WORD_STEP_S
            words.append(Word(at, at + WORD_STEP_S, token))
    return words


def cues_of_job(sync):
    """The cues of the subtitle the running job checks: the add-on's own file, as the server read it.

    Every cue is numbered in its own words, once: the add-on's ten story lines come round again in a five-minute film and
    `subsync.strip_sdh` drops the "(scene N)" they carry, so the gram index of `subsync.text_anchors` would find no cue
    that occurs once, and no anchor at all. The words of a window are placed from these same cues, so what the film says
    and what the file says stay the same text, and the fit, the verdict and the answer stay the real ones.
    """
    for job in list(getattr(sync, "_jobs", {}).values()):
        if job.running and job.cues:
            if not getattr(job, "fixture_numbered", False):
                job.cues = [(start, end, "Line %d: %s" % (number + 1, text))
                            for number, (start, end, text) in enumerate(job.cues)]
                job.fixture_numbered = True
            return list(job.cues)
    return []


def sync_listener(sync, cfg, path=None):
    """The window step of the suite: one answer per mode of the mode file (the failures raise what the real listener raises)."""
    from utubot.captions.asr import ASRError
    from utubot.subsync_service import REASON_STREAM, WindowEvidence, _SyncFailed

    async def listen(proxy, track, window):
        mode = mode_of(path)["mode"]
        if mode == "film_unreadable":
            raise _SyncFailed(REASON_STREAM)  # what the real listener raises when the stream cannot be read
        if mode == "asr_unavailable":
            raise ASRError("the suite's speech to text is down")
        if mode == "timeout":
            await asyncio.sleep(cfg.films.sync.job_timeout_s + 1.0)  # the job's own timeout ends it
        cues = cues_of_job(sync)
        if mode == "uncertain":
            return WindowEvidence(window.start_s, window.length_s, "eng", words_of(cues, window, SHIFT_S, noise=True))
        if mode == "other_language":
            return WindowEvidence(window.start_s, window.length_s, "fra", words_of(cues, window, SHIFT_S, noise=True))
        shadow = 0.0 if mode == "in_sync" else SHIFT_S
        return WindowEvidence(window.start_s, window.length_s, "eng", words_of(cues, window, shadow))

    return listen
