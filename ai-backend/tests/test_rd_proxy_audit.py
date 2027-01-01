"""A fetch added to the server must say whether it can carry a Real-Debrid address.

Real-Debrid bans an account used from more than one IP address, so every place that can read a film leaves through
the home proxy. This test parses the server's source and finds each outgoing HTTP call. A call in a function of
RD_CAPABLE must pass `proxy_url=<...>.rd_proxy_url()`; any other call has to be listed in NOT_REAL_DEBRID with the
reason it never carries a Real-Debrid address. A call in neither table, or a table entry that matches no call
any more, fails the test. It is a source-level net: the behaviour of the three capable callers is proven in
tests/test_rd_proxy_callers.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src" / "utubot"
CLIENT_CALLS = {
    "guarded_get",
    "httpx.AsyncClient",
    "httpx.Client",
    "httpx.get",
    "httpx.post",
    "httpx.put",
    "httpx.delete",
    "httpx.request",
    "httpx.stream",
    "httpx2.AsyncClient",
    "httpx2.Client",
    "urllib.request.urlopen",
    "urlopen",
}
CLIENT_PREFIXES = ("requests.", "aiohttp.")

RD_CAPABLE = {
    ("watch/film.py", "download_film"),
    ("screens.py", "FilmSeekProxy.read_range"),
    ("screens.py", "FilmSeekProxy._forward"),
}

NOT_REAL_DEBRID = {
    (
        "briefing_assets.py",
        "AssetStore._download",
    ): "a briefing picture from the open web, never a film",
    (
        "briefing_resolve.py",
        "CommonsResolver._get",
    ): "Wikimedia Commons picture search, never a film",
    (
        "briefing_resolve.py",
        "WikipediaResolver._get",
    ): "Wikipedia and Wikimedia Commons picture lookup, never a film",
    ("castlist.py", "_get_json"): "the cast services (TMDB, Wikidata and Commons), never a film",
    ("captions/engines.py", "OpenAIEngine._ask"): "speech engine on the model host",
    ("engine_claim.py", "EngineClaimClient.ask"): "the engine claim service",
    ("engine_claim.py", "EngineClaimClient.lookup"): "the engine claim service",
    ("engine_claim.py", "EngineClaimClient.get"): "the engine claim service",
    ("engine_claim.py", "EngineClaimClient.renew"): "the engine claim service",
    ("engine_claim.py", "EngineClaimClient.release"): "the engine claim service",
    ("episode_titles.py", "EpisodeTitles._get"): "episode titles from the meta service",
    ("film_episodes.py", "FilmEpisodes._get"): "episode list from the meta service",
    (
        "film_episodes.py",
        "FilmEpisodes._tvmaze_get",
    ): "TVmaze episode descriptions, scores and guest stars",
    ("film_ratings.py", "FilmRatings._download_imdb"): "IMDb's daily rating and episode files",
    ("films.py", "FilmSubtitles._get"): "subtitle add-on and subtitle files",
    ("forge.py", "new_client"): "the code forge",
    ("llm.py", "LLMClient.__init__"): "model engines",
    ("prompts.py", "PromptStore.fetch"): "a prompt page the owner named",
    ("research.py", "ResearchService._get"): "research page fetch",
    ("research_speech.py", "synthesize_sentences"): "speech engine",
    ("researchmode/fetch.py", "PageFetcher._read"): "research page fetch",
    ("researchmode/fetch.py", "PageFetcher._fetch_robots"): "research page robots.txt",
    ("researchmode/search.py", "SearchService._request"): "search engine",
    ("screens.py", "ScreenFrames._thumbnail.fetch"): "YouTube thumbnail",
    ("services.py", "ServicesStatus.snapshot"): "the health probe of a dependency the config names",
    ("speech.py", "SpeechService.__init__"): "speech engine",
    ("status.py", "UpdatesStatus._fetch"): "the update feed of this project",
    ("taste_meta.py", "TasteMeta._get"): "title facts from the meta service",
    ("transcripts.py", "YoutubeFetcher._download_track"): "YouTube caption track",
    ("tv_waker.py", "TvWaker.wake"): "the TV waker on the owner's host, never a film",
    (
        "urlguard.py",
        "_GuardedGet.__init__",
    ): "the building block: its clients are the direct one and the proxied one",
    (
        "urlguard.py",
        "guarded_request",
    ): "the building block for a request with a body (never a film)",
    ("web_reader.py", "WebReader.__init__"): "the web reader service (pages, not films)",
    ("web_reader.py", "GatewayReader.__init__"): "the web reader gateway (pages, not films)",
    ("youtube_fixtures.py", "_download_track_text"): "YouTube caption fixtures",
}


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _is_client_call(name: str | None) -> bool:
    return bool(name) and (name in CLIENT_CALLS or name.startswith(CLIENT_PREFIXES))


def _calls() -> list[tuple[str, str, int, ast.Call]]:
    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        relative = path.relative_to(SOURCE).as_posix()

        def walk(node: ast.AST, scope: list[str], relative=relative) -> None:
            for child in ast.iter_child_nodes(node):
                inner = scope
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                    inner = [*scope, child.name]
                if isinstance(child, ast.Call) and _is_client_call(_dotted(child.func)):
                    found.append((relative, ".".join(scope), child.lineno, child))
                walk(child, inner)

        walk(ast.parse(path.read_text()), [])
    return found


def _passes_the_proxy(call: ast.Call) -> bool:
    for keyword in call.keywords:
        if keyword.arg == "proxy_url" and isinstance(keyword.value, ast.Call):
            return _dotted(keyword.value.func) is not None and _dotted(keyword.value.func).endswith(
                "rd_proxy_url"
            )
    return False


def test_every_server_fetch_is_classified():
    unknown = [
        f"{file}:{line} in {scope or '<module>'}"
        for file, scope, line, _ in _calls()
        if (file, scope) not in RD_CAPABLE and (file, scope) not in NOT_REAL_DEBRID
    ]
    assert not unknown, (
        "an outgoing HTTP call is not classified; if it can carry a Real-Debrid address it must pass "
        "proxy_url=<config>.rd_proxy_url() and be listed in RD_CAPABLE, else list it in NOT_REAL_DEBRID "
        f"with the reason: {unknown}"
    )


def test_the_real_debrid_capable_fetches_pass_the_proxy():
    capable = [
        (file, scope, line, call)
        for file, scope, line, call in _calls()
        if (file, scope) in RD_CAPABLE
    ]
    assert capable
    missing = [
        f"{file}:{line} in {scope}"
        for file, scope, line, call in capable
        if not _passes_the_proxy(call)
    ]
    assert not missing, f"a film fetch does not pass the Real-Debrid proxy: {missing}"


def test_the_tables_have_no_stale_entries():
    present = {(file, scope) for file, scope, _, _ in _calls()}
    stale = sorted((RD_CAPABLE | set(NOT_REAL_DEBRID)) - present)
    assert not stale, f"table entries that match no call: {stale}"
    assert not RD_CAPABLE & set(NOT_REAL_DEBRID)
