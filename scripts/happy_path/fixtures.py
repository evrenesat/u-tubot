"""Stremio's HTTP, replaced for the happy-path suite: answers shaped like the real ones (stremio-core types, the Cinemeta manifest),
for a made-up account. The ratings service of the films scores (`[films.ratings] url`) is answered here too, from the made-up
`SCORES` table. Nothing here reaches the internet; the backend gets this transport instead of its real one."""
import json
import pathlib

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[2]
CINEMETA = json.loads((ROOT / "ai-backend" / "tests" / "fixtures" / "cinemeta_manifest.json").read_text())
AUTH = "fixture-auth-key"
POSTER = "http://10.0.2.2:18851/img/p-%s.png"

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


LIBRARY = [item("tt0000003", "movie", "Paper Moons", "2026-11-27T20:00:00.000Z", 1_500_000, 7_560_000)]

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
