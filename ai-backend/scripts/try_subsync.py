#!/usr/bin/env python3
"""Fit one listed subtitle against what the server already heard, and print the verdict (opt-in; not run in CI).

    cd ai-backend
    uv run python scripts/try_subsync.py <file_key> <subtitle.srt> [--shift-ms N] [--scale F] [--db PATH]

`file_key` is the release key of a stored evidence row (`rel:<film id>:<size>`, as `subsync_service.file_key`
builds it). The script reads that row — the words the sync job heard, with their times — shifts the cues of
the subtitle file by `--shift-ms` and `--scale` (a new cue time is `scale * old + shift`), fits them with
`subsync_fit.fit` and prints the verdict, the offset, the scale and the confidence. With the shift the film
needs, the verdict is `in_sync` and the offset is 0; any other shift answers what is left of it.

The database is opened read-only and nothing is stored: no film is read, no address is used, no speech to
text engine runs. Exit 0 for `in_sync`, 1 for any other verdict, 2 when there is no evidence or no cue.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from utubot.captions.types import Cue, Word
from utubot.config import load_config
from utubot.films import decode_subtitle, parse_srt
from utubot.subsync import text_anchors
from utubot.subsync_fit import IN_SYNC, fit

MS = 1000.0


def evidence(db_path: Path, file_key: str) -> tuple[str | None, list[list[Word]]]:
    """The heard language and the words of every stored window of one release, read-only."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT audio_lang, evidence_json FROM film_audio_evidence WHERE file_key=?", [file_key]
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError(f"no stored evidence for {file_key}")
    windows = json.loads(row["evidence_json"])
    return (
        row["audio_lang"] or None,
        [[Word(start, end, text) for start, end, text in w.get("words", [])] for w in windows],
    )


def shifted(path: Path, shift_ms: int, scale: float) -> list[Cue]:
    """The cues of one subtitle file with `scale * old + shift` applied to both of their times."""
    cues = parse_srt(decode_subtitle(path.read_bytes()))
    shift_s = shift_ms / MS
    return [
        Cue(scale * start + shift_s, scale * end + shift_s, [text]) for start, end, text in cues
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file_key", help="the release key of the stored evidence")
    parser.add_argument("subtitle", help="one listed subtitle, as an .srt or .vtt file")
    parser.add_argument("--shift-ms", type=int, default=0, help="the shift to try, in milliseconds")
    parser.add_argument("--scale", type=float, default=1.0, help="the scale to try (frame rate)")
    parser.add_argument(
        "--db", default=None, help="the server's database file (the config's by default)"
    )
    args = parser.parse_args()

    cfg = load_config()
    db_path = Path(args.db) if args.db else cfg.db_path
    heard_lang, heard = evidence(db_path, args.file_key)
    cues = shifted(Path(args.subtitle), args.shift_ms, args.scale)
    if not cues:
        raise ValueError(f"{args.subtitle} has no readable lines")
    result = fit([text_anchors(words, cues) for words in heard], cfg.films.sync)
    print(
        json.dumps(
            {
                "file_key": args.file_key,
                "shift_ms": args.shift_ms,
                "scale_tried": args.scale,
                "heard_lang": heard_lang,
                "windows": len(heard),
                "cues": len(cues),
                "verdict": result.verdict,
                "offset_ms": result.offset_ms,
                "scale": result.scale,
                "confidence": result.confidence,
                "anchors": result.anchors,
                "median_error_ms": result.median_error_ms,
                "message": result.message(),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if result.verdict == IN_SYNC else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
