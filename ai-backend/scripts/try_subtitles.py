#!/usr/bin/env python3
"""Ask the real subtitles sources for one episode and print every attempt (opt-in; not run in CI).

    cd ai-backend
    uv run python scripts/try_subtitles.py <source_key> <file_name> [--size N] [--duration-ms N] [--lang xx] [--show-all]

`source_key` is `imdb:tt0118480:S1E22` (or `tt0118480:1:22`, the add-on's own form). The sources are the
configured `[films]` ones (`subtitles_urls`, `meta_url`); nothing is read from the user's data. Only the IMDb
id, season, episode and the file name and size leave this machine. The output lists every query made
(source, how, count) and the reason when nothing fits. Nothing is stored.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys

from utubot.config import load_config
from utubot.films import FilmRefused, FilmSubtitles, film_source

SHORT_KEY_RE = re.compile(r"^(tt\d{5,10}):(\d{1,3}):(\d{1,4})$")


def source_key_of(text: str) -> str:
    match = SHORT_KEY_RE.match(text)
    if match:
        return f"imdb:{match.group(1)}:S{int(match.group(2))}E{int(match.group(3))}"
    return text


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source_key")
    parser.add_argument("file_name")
    parser.add_argument("--size", type=int, default=None, help="the stream's size in bytes")
    parser.add_argument("--duration-ms", type=int, default=None, help="the stream's length")
    parser.add_argument("--lang", default=None, help="the viewer's language, two letters")
    parser.add_argument(
        "--show-all", action="store_true", help="list subtitles whose timing does not fit"
    )
    args = parser.parse_args()

    service = FilmSubtitles(load_config().films)
    source = film_source(source_key_of(args.source_key), args.file_name, args.duration_ms)
    listing = await service.listing(
        source,
        file_name=args.file_name,
        size_bytes=args.size,
        preferred_language=args.lang,
        duration_ms=args.duration_ms,
        show_all=args.show_all,
    )
    print(
        json.dumps(
            {
                "attempts": listing.attempts,
                "reason": listing.reason,
                "subtitles": listing.subtitles,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if listing.subtitles else 1


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except (ValueError, FilmRefused) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
