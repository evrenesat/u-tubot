#!/usr/bin/env python3
"""A stand-in for the Stremio catalogue and stream addon of the films screens, for emulator checks (no real service is contacted).

Serves, on one port: /catalog/{type}/{id}.json, /catalog/{type}/top/search={text}.json, /meta/{type}/{id}.json,
/stream/{type}/{id}.json (a mix of formats, including Dolby Vision profile 5), /img/{name}.png (generated posters and backdrops with PIL)
and /media/film.mp4 (the file given with --media, the address every stream points to, with byte ranges;
`/__mock/media?latency=SECONDS` makes every answer of it wait first, like a debrid link that is slow to answer, 0 turns it off).
It also stands in for the Stremio OpenSubtitles add-on: /subtitles/{type}/{id}[/extra].json lists three English subtitle files and
/subs/{name}.srt serves them, generated for a film of --duration-s seconds: one timed for 25 frames per second (it runs past the stream,
so the backend must refuse it), one for the whole film, one that stops halfway. Run the backend with
`[films] subtitles_url = "http://127.0.0.1:18791"` and `download_hosts = ["127.0.0.1"]`.

    python3 scripts/emulator_mock_films.py --port 18791 --media temp/film.mp4 &

    # prefs of the app: films_developer=true, films_catalog_url=http://10.0.2.2:18791, films_addon_url=http://10.0.2.2:18791

It also stands in for YouTube's search of the one search screen (#392): /youtube/search?q=TEXT answers a few rows of videos, short
videos, shorts, playlists and channels made up from the text (generated thumbnails, /img/yt-NAME.png). The word "failyt" in the text
makes it answer HTTP 503 and "nobody" an answer with no row at all (UTB-1250); `/__mock/youtube?delay=SECONDS` delays every later
answer of it (0 turns it off). The app reads it from the developer entry's `search_fixture_url` preference (http://10.0.2.2:18791).
"""
import argparse
import io
import json
import os
import re
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw

MOVIES = [
    ("tt0000001", "The Long Voyage", "2021", "8.1", "148 min", "A ship's cartographer sails past the edge of every map she has drawn."),
    ("tt0000002", "Night Harbour", "2019", "7.4", "112 min", "Two brothers share one last night shift at a harbour that is about to close."),
    ("tt0000003", "Paper Moons", "2023", "7.9", "126 min", "A travelling cinema crosses a desert, one reel short of a finale."),
    ("tt0000004", "Glass Orchard", "2018", "6.8", "98 min", "An orchard keeper hears the trees whisper the price of her land."),
    ("tt0000005", "Low Tide", "2022", "7.2", "104 min", "A diver returns to the wreck she swore she would never open."),
    ("tt0000006", "Iron Lantern", "2020", "8.4", "139 min", "A lighthouse is the last signal in a war that nobody remembers."),
    ("tt0000007", "Quiet Engines", "2024", "7.6", "117 min", "The last train of the year carries a secret and one stowaway."),
    ("tt0000008", "Salt and Smoke", "2017", "7.0", "101 min", "A chef cooks the meal that will decide who inherits the island."),
]
SERIES = [
    ("tt1000001", "Harbour Lights", "2020", "8.6", "45 min", "A small port town and the people who keep its lights on."),
    ("tt1000002", "The Cartel Files", "2022", "8.0", "52 min", "Reporters follow one shipment through five countries."),
    ("tt1000003", "Deep Field", "2023", "7.7", "48 min", "An observatory crew finds a signal that repeats."),
    ("tt1000004", "Moss and Stone", "2019", "7.3", "40 min", "A family inherits a ruined abbey and its debts."),
]
STREAMS = [
    ("Torrentio\n4k DV | HDR", "Movie.2160p.UHD.BluRay.REMUX.HEVC.DV.P5.TrueHD.Atmos-GRP", 58 * 1024 ** 3),
    ("Torrentio\n4k HDR", "Movie.2160p.WEB-DL.DDP5.1.HDR10.HEVC.10bit-GRP", 18 * 1024 ** 3),
    ("Torrentio\n4k DV", "Movie.2160p.WEB-DL.DoVi.Profile.8.HDR10.DDP5.1.Atmos.HEVC-GRP", 22 * 1024 ** 3),
    ("Torrentio\n1080p", "Movie.1080p.BluRay.x264.DTS-HD.5.1-GRP", 11 * 1024 ** 3),
    ("Torrentio\n1080p", "Movie.1080p.WEB-DL.AAC2.0.x264-GRP", 4 * 1024 ** 3),
    ("Torrentio\n720p", "Movie.720p.HDTV.x264.AC3-GRP", 2 * 1024 ** 3),
]
COLOURS = [(47, 111, 176), (176, 80, 47), (60, 140, 90), (140, 60, 150), (180, 150, 40), (40, 130, 150), (150, 50, 70), (90, 90, 160)]


STORY_LINES = [
    "The harbour wakes before the ships do.", "She checks the charts one last time.", "Nobody leaves without the captain's word.",
    "The storm is three days out.", "There is a door in the hull that should not be there.", "Open it, then, if you are so sure.",
    "The sea keeps what it is given.", "Count the lanterns twice.", "We sail at dawn, with or without them.",
    "The map ends here, and the water does not.",
]
SUB_CUE_S = 7.0
SUB_CUE_LENGTH_S = 3.5
FRAME_DRIFT = 25.0 / 23.976


def clock(seconds):
    total = int(seconds)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d},{int((seconds - total) * 1000):03d}"


def subtitle_file(kind, duration_s):
    """SRT cues over a film of duration_s seconds: 'fit' reaches the end, 'drift' is timed for another frame rate, 'half' stops early."""
    last = {"fit": duration_s - 8, "drift": duration_s - 8, "half": duration_s * 0.45}[kind]
    scale = FRAME_DRIFT if kind == "drift" else 1.0
    out = []
    at, i = 4.0, 0
    while at + SUB_CUE_LENGTH_S <= last:
        text = f"{STORY_LINES[i % len(STORY_LINES)]} (scene {i + 1})"  # every line is its own, so two releases can be aligned by their text
        out.append(f"{i + 1}\n{clock(at * scale)} --> {clock((at + SUB_CUE_LENGTH_S) * scale)}\n{text}\n")
        at += SUB_CUE_S
        i += 1
    return "\n".join(out).encode()


def entries(kind):
    return MOVIES if kind == "movie" else SERIES


def meta_of(kind, row, port, full):
    id_, name, year, rating, runtime, plot = row
    meta = {"id": id_, "type": kind, "name": name, "releaseInfo": year, "imdbRating": rating,
            "poster": f"http://10.0.2.2:{port}/img/p-{id_}.png"}
    if full:
        meta.update({"background": f"http://10.0.2.2:{port}/img/b-{id_}.png", "runtime": runtime, "description": plot})
        if kind == "series":
            meta["videos"] = [{"season": s, "episode": e, "title": f"Episode {e}: {t}",
                               "description": f"The {t.lower()} of season {s} episode {e}: what the harbour keeps that night.",
                               "released": f"2020-0{((s + e) % 9) + 1}-1{e % 9}T00:00:00.000Z",
                               "runtime": "45 min", "thumb": f"http://10.0.2.2:{port}/img/e-{id_}-{s}-{e}.png"}
                              for s in (1, 2, 3) for e, t in enumerate(["Arrival", "Low Light", "The Sealed Door", "Signal", "Tide Line", "Afterglow"], 1)]
    return meta


def image(name):
    kind, id_ = name[:-4].split("-", 1)
    rows = MOVIES + SERIES
    index = next((i for i, r in enumerate(rows) if r[0] == id_), 0)
    colour = COLOURS[index % len(COLOURS)]
    width, height = {"p": (400, 600), "b": (1280, 720)}.get(kind, (640, 360))
    picture = Image.new("RGB", (width, height), colour)
    draw = ImageDraw.Draw(picture)
    for y in range(height):
        shade = int(120 * y / height)
        draw.line([(0, y), (width, y)], fill=(max(colour[0] - shade, 0), max(colour[1] - shade, 0), max(colour[2] - shade, 0)))
    draw.ellipse([width * 0.2, height * 0.15, width * 0.8, height * 0.55], outline=(255, 255, 255), width=6)
    draw.text((width * 0.08, height * 0.8), rows[index][1], fill=(255, 255, 255))
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def episode_image(name):
    """A generated still of one episode: the series name and the episode's season and number. None when the name is not
    "e-<series id>-<season>-<number>", so an address that is not a still gets no picture of the wrong shape."""
    parts = name.removeprefix("e-").rsplit("-", 2)
    id_, season, number = parts if len(parts) == 3 else ("", "", "")

    if not season.isdigit() or not number.isdigit():
        return None

    row = next((r for r in SERIES if r[0] == id_), None)
    index = next((i for i, r in enumerate(SERIES) if r[0] == id_), 0)
    colour = COLOURS[index % len(COLOURS)]
    picture = Image.new("RGB", (640, 360), colour)
    draw = ImageDraw.Draw(picture)
    for y in range(360):
        shade = int(120 * y / 360)
        draw.line([(0, y), (640, y)], fill=(max(colour[0] - shade, 0), max(colour[1] - shade, 0), max(colour[2] - shade, 0)))
    draw.text((40, 280), f"{row[1] if row else id_}  S{season}E{number}", fill=(255, 255, 255))
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


YT_COUNTS = {"videos": 12, "short_videos": 3, "shorts": 6, "playlists": 12, "channels": 8}


def yt_thumb(name):
    """A generated thumbnail: 16:9 for videos and playlists, 9:16 for shorts, square for channels."""
    kind = name.split("-")[0]
    width, height = {"shorts": (360, 640), "channels": (400, 400)}.get(kind, (640, 360))
    colour = COLOURS[sum(map(ord, name)) % len(COLOURS)]
    picture = Image.new("RGB", (width, height), colour)
    ImageDraw.Draw(picture).text((width * 0.08, height * 0.8), name, fill=(255, 255, 255))
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def yt_rows(text, port):
    """The rows of a made-up YouTube answer for the words: ids and titles carry them so a screenshot says what was asked."""
    def items(kind, count):
        return [{"id": f"{kind}{i}", "title": f"{text} {kind.replace('_', ' ')} {i + 1}", "author": f"Channel {i % 4 + 1}",
                 "thumb": f"http://10.0.2.2:{port}/img/yt-{kind}-{i}.png"} for i in range(count)]
    return [
        {"kind": "videos", "items": [{**v, "duration_s": 600 + 90 * n} for n, v in enumerate(items("videos", YT_COUNTS["videos"]))]},
        {"kind": "videos", "items": [{**v, "duration_s": 90 + 30 * n} for n, v in enumerate(items("short_videos", YT_COUNTS["short_videos"]))]},
        {"kind": "shorts", "items": items("shorts", YT_COUNTS["shorts"])},
        {"kind": "playlists", "items": items("playlists", YT_COUNTS["playlists"])},
        {"kind": "channels", "items": items("channels", YT_COUNTS["channels"])},
    ]


class Handler(BaseHTTPRequestHandler):
    media = None
    youtube_delay_s = 0.0
    media_latency_s = 0.0
    duration_s = 300.0

    def log_message(self, *args):
        pass

    def send(self, body, kind="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_media(self, head):
        """The film file with byte ranges, the way a debrid link answers; every answer waits `media_latency_s` first."""
        time.sleep(Handler.media_latency_s)
        size = os.path.getsize(self.media)
        start, end = 0, size - 1
        match = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if match:
            if match.group(1):
                start = int(match.group(1))
                end = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
            elif match.group(2):
                start = max(0, size - int(match.group(2)))
        partial = bool(match)
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head:
            return
        try:
            with open(self.media, "rb") as handle:
                handle.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = handle.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self):
        if self.path.split("?")[0].startswith("/media/") and self.media and os.path.exists(self.media):
            return self.send_media(head=True)
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        port = self.server.server_address[1]
        path = urllib.parse.unquote(self.path.split("?")[0])
        parts = path.strip("/").split("/")
        if parts[0] == "__mock" and parts[-1] == "youtube":
            delay = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("delay", ["0"])[0]
            Handler.youtube_delay_s = float(delay)
            return self.send(json.dumps({"delay_s": Handler.youtube_delay_s}).encode())
        if parts[0] == "youtube" and parts[-1] == "search":
            text = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            if "failyt" in text:
                return self.send(b"{}", code=503)
            # An answer with no row at all, what an account whose search is refused gets (UTB-1250)
            if "nobody" in text:
                return self.send(json.dumps({"rows": []}).encode())
            time.sleep(Handler.youtube_delay_s)
            return self.send(json.dumps({"rows": yt_rows(text, port)}).encode())
        if parts[0] == "img" and len(parts) == 2:
            name = parts[1]
            kind = name.split("-", 1)[0] if "-" in name else ""

            if name.startswith("yt-"):
                return self.send(yt_thumb(name.removeprefix("yt-").removesuffix(".png")), "image/png")
            if kind in ("p", "b"):
                return self.send(image(name), "image/png")

            # an episode still, or nothing at all: an address that is not one of the mock's answers 404, never a 500
            picture = episode_image(name.removesuffix(".png")) if kind == "e" else None
            return self.send(picture, "image/png") if picture else self.send(b"{}", code=404)
        if parts[0] == "__mock" and parts[-1] == "media":
            latency = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("latency", ["0"])[0]
            Handler.media_latency_s = float(latency)
            return self.send(json.dumps({"latency_s": Handler.media_latency_s}).encode())
        if parts[0] == "media" and self.media and os.path.exists(self.media):
            return self.send_media(head=False)
        if parts[0] == "catalog" and len(parts) >= 3:
            kind, rest = parts[1], "/".join(parts[2:])
            rows = entries(kind)
            if "search=" in rest:
                text = rest.split("search=")[1].removesuffix(".json").lower()
                rows = [r for r in rows if text in r[1].lower()]
            elif rest.startswith("year"):
                rows = list(reversed(rows))
            return self.send(json.dumps({"metas": [meta_of(kind, r, port, False) for r in rows]}).encode())
        if parts[0] == "meta" and len(parts) == 3:
            kind, id_ = parts[1], parts[2].removesuffix(".json")
            row = next((r for r in entries(kind) if r[0] == id_), None)
            return self.send(json.dumps({"meta": meta_of(kind, row, port, True)}).encode()) if row else self.send(b"{}", code=404)
        if parts[0] == "subtitles" and len(parts) >= 3:
            names = [("drift", "Movie.2160p.UHD.BluRay.REMUX.HEVC.DV.P5.TrueHD.Atmos-GRP.srt"),
                     ("half", "Movie.720p.HDTV.x264.AC3-OTHER.srt"),
                     ("fit", "Movie.1080p.BluRay.x264.DTS-HD.5.1-GRP.srt")]
            items = [{"id": str(i + 1), "url": f"http://127.0.0.1:{port}/subs/{kind}.srt", "SubEncoding": "UTF-8", "lang": "eng",
                      "m": "i", "g": "11", "subtitleFileName": name, "movieReleaseName": "Mock film", "fpsMilli": 23976,
                      "season": 0, "episode": 0} for i, (kind, name) in enumerate(names)]
            return self.send(json.dumps({"subtitles": items}).encode())
        if parts[0] == "subs" and len(parts) == 2:
            return self.send(subtitle_file(parts[1].removesuffix(".srt"), self.duration_s), "application/x-subrip")
        if parts[0] == "stream":
            streams = [{"name": name, "title": title + "\n\U0001F464 12 \U0001F4BE " + str(size >> 30) + " GB",
                        "url": f"http://10.0.2.2:{port}/media/film.mp4?s={i}", "behaviorHints": {"videoSize": size}}
                       for i, (name, title, size) in enumerate(STREAMS)]
            return self.send(json.dumps({"streams": streams}).encode())
        self.send(b"{}", code=404)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18791)
    parser.add_argument("--media")
    parser.add_argument("--duration-s", type=float, default=300.0, help="the length of the media file, for the generated subtitles")
    args = parser.parse_args()
    Handler.media = args.media
    Handler.duration_s = args.duration_s
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
