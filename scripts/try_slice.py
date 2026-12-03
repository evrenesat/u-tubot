#!/usr/bin/env python3
"""Run the picture slice for a stored screen state and print frames, wall time and the top candidates (not run in CI).

    uv run python scripts/try_slice.py state.json [--onset 0] [--horizon 600] [--top 10]

`state.json` is a screen state as the TV reports it (`{"screen": "film", "film": {...}}` or a `player` with `video_id`).
Run it in `ai-backend` with the same config the server uses (`UTUBOT_CONFIG`). Stream addresses are never printed.
The cache is written to the configured database, as the server does; the first run measures a real read.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from utubot.config import load_config
from utubot.db import Database
from utubot.playback import slice as sl
from utubot.urlguard import system_resolver
from utubot.youtube import YoutubeGate


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("state", type=Path)
    parser.add_argument("--onset", type=float, default=0.0, help="seconds into the video or film")
    parser.add_argument(
        "--horizon", type=float, default=None, help="window length (default [playback] horizon_s)"
    )
    parser.add_argument("--top", type=int, default=10, help="candidates to print")
    args = parser.parse_args(argv)
    state = json.loads(args.state.read_text())
    cfg = load_config()
    horizon = cfg.playback.horizon_s if args.horizon is None else args.horizon
    db = Database(cfg.db_path)
    gate = YoutubeGate(cfg.youtube, db)
    video_id = state.get("video_id")
    started = time.monotonic()
    result = await sl.slice_keyframes(
        cfg,
        video_id,
        state,
        float(int(args.onset)),
        horizon,
        gate=gate,
        resolver=system_resolver,
    )
    sampled = time.monotonic() - started
    if result.reason is not None:
        print(f"reason: {result.reason}")
        return 1
    changes = sl.change_scores(result.keyframes)
    candidates = sl.to_candidates(
        changes,
        threshold=cfg.playback.change_threshold,
        dedupe_s=cfg.playback.dedupe_s,
        max_candidates=cfg.playback.max_candidates,
    )
    print(
        f"keyframes: {len(result.keyframes)} in {sampled:.2f} s (window {horizon:.0f} s from {args.onset:.0f} s)"
    )
    print(
        f"changes: {len(changes)}, candidates over {cfg.playback.change_threshold}: {len(candidates)}"
    )
    for cand in sorted(candidates, key=lambda c: -c.strength)[: args.top]:
        print(f"  {cand.time_s:8.1f} s  strength {cand.strength:.2f}  {cand.detail}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
