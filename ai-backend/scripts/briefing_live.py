#!/usr/bin/env python3
"""Make one briefing with the real writer and a real model (plan general-assistant-and-tv-briefing-plan, G3).

Opt-in, never run from tests or CI: it calls the model and reads public pages on the open web through the
research mode's search (`[researchmode] search.url` must be set in the config). The owner runs it by hand.

    cd ai-backend
    uv run python scripts/briefing_live.py --config config.toml --subject "Harbour bridge" --mode quick

The model is the `[llm.briefing]` task of the config (alias `heavy` by default). Nothing is printed but the
briefing's id, its page count and its check result; the document is written with --json when asked.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utubot.briefing import BriefingStore, problems  # noqa: E402
from utubot.briefing_assets import AssetStore  # noqa: E402
from utubot.briefing_resolve import BriefingResolver  # noqa: E402
from utubot.briefing_writer import BriefingFailed, BriefingWriter  # noqa: E402
from utubot.config import load_config  # noqa: E402
from utubot.db import Database  # noqa: E402
from utubot.llm import LLMClient  # noqa: E402
from utubot.researchmode.fetch import PageFetcher  # noqa: E402
from utubot.researchmode.search import SearchService  # noqa: E402
from utubot.researchmode.store import ResearchStore  # noqa: E402

LIVE_USER = "live-check"


async def run(cfg, subject: str, language: str, mode: str) -> dict:
    db = Database(cfg.db_path)
    store = BriefingStore(cfg.briefing, db)
    llm = LLMClient(cfg, db=db)
    research = ResearchStore(db)
    writer = BriefingWriter(
        cfg,
        llm,
        store,
        SearchService(cfg, research),
        PageFetcher(cfg, research),
        pictures=BriefingResolver(cfg.briefing, AssetStore(cfg.briefing, db)),
    )
    try:
        doc = await writer.write(LIVE_USER, subject, language, mode)
    except BriefingFailed as exc:
        return {"ok": False, "reason": str(exc)}
    finally:
        await llm.aclose()
    return {
        "ok": True,
        "id": doc["id"],
        "mode": doc["mode"],
        "page_count": len(doc["pages"]),
        "problems": problems(doc),
        "document": doc,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True, help="the server config.toml")
    parser.add_argument("--subject", required=True, help="what the briefing is about")
    parser.add_argument("--language", default="en", help="the answer language code (default en)")
    parser.add_argument("--mode", default="quick", choices=["quick", "accurate", "deep"])
    parser.add_argument("--json", type=Path, help="also write the whole document here")
    args = parser.parse_args()
    cfg = load_config(args.config)
    result = asyncio.run(run(cfg, args.subject, args.language, args.mode))
    if not result["ok"]:
        print(f"refused: {result['reason']}")
        sys.exit(1)
    print(
        f"id={result['id']} mode={result['mode']} pages={result['page_count']} problems={len(result['problems'])}"
    )
    if args.json:
        args.json.write_text(
            json.dumps(result["document"], ensure_ascii=False, indent=1), encoding="utf-8"
        )
    sys.exit(0 if not result["problems"] else 1)


if __name__ == "__main__":
    main()
