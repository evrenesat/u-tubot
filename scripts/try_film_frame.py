#!/usr/bin/env python3
"""Run the film frame grab for a stored screen state and print the reason code and the JPEG size (not run in CI).

    uv run python scripts/try_film_frame.py state.json [--exact]

`state.json` is a screen state as the TV reports it (`{"screen": "film", "film": {...}, "position_s": ...}`). Run it in
`ai-backend` with the same config the server uses (`UTUBOT_CONFIG`). The stream address is never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from utubot.config import load_config
from utubot.screens import FrameUnavailable, ScreenFrames
from utubot.urlguard import system_resolver


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("state", type=Path)
    parser.add_argument("--exact", action="store_true", help="take the exact position (research questions)")
    args = parser.parse_args(argv)
    state = json.loads(args.state.read_text())
    frames = ScreenFrames(load_config(), gate=None, store=None, resolver=system_resolver)
    try:
        jpeg = await frames.frame(state, exact=args.exact)
    except FrameUnavailable as exc:
        print(f"reason: {exc.reason or 'none'}")
        print(f"error: {exc}")
        return 1
    print("reason: none")
    print(f"jpeg bytes: {len(jpeg)}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
