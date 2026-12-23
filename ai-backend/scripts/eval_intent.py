#!/usr/bin/env python3
"""Score the intent gate on the labelled fixture (`tests/fixtures/intent_cases.json`) through the real fast tier.

Opt-in, not run in CI: it calls a model. Each phrase goes through the same rules and the same judgement the server
uses (`utubot.intentgate`). Precision and recall are for the "clear" label (a question worth answering); a phrase
the gate holds that is labelled clear is a false hold.

    cd ai-backend
    uv run python scripts/eval_intent.py --base-url http://gateway:8787/v1 --api-key-env KEY_ENV --model fast

The key is read from the named environment variable and never printed. Pass --json to also write the rows.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utubot.config import IntentConfig  # noqa: E402
from utubot.intentgate import JUDGE_SYSTEM, rules  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "intent_cases.json"


async def judge_one(
    client: httpx.AsyncClient, model: str, text: str, timeout_s: float
) -> bool | None:
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 200,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": JUDGE_SYSTEM},
            {
                "role": "user",
                "content": json.dumps(
                    {"text": text, "screen": "player", "title": ""}, ensure_ascii=False
                ),
            },
        ],
    }
    try:
        res = await client.post("/chat/completions", json=body, timeout=timeout_s)
        res.raise_for_status()
        content = res.json()["choices"][0]["message"]["content"]
        data = json.loads(content[content.index("{") : content.rindex("}") + 1])
        value = data.get("clear")
        return value if isinstance(value, bool) else None
    except Exception:
        return None


async def run(args) -> list[dict]:
    conf = IntentConfig(judge_timeout_s=args.timeout)
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))
    key = os.environ.get(args.api_key_env, "") if args.api_key_env else ""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    rows = []
    async with httpx.AsyncClient(base_url=args.base_url, headers=headers) as client:
        for case in cases:
            verdict = rules(case["text"], conf)
            source = "rules"
            if verdict is None:
                source = "judge"
                answer = await judge_one(client, args.model, case["text"], args.timeout)
                clear = True if answer is None else answer
                if answer is None:
                    source = "judge-failed-clear"
            else:
                clear = verdict.clear
            rows.append(
                {"text": case["text"], "label": case["label"], "clear": clear, "source": source}
            )
    return rows


def score(rows: list[dict]) -> dict:
    tp = sum(1 for r in rows if r["clear"] and r["label"] == "clear")
    fp = sum(1 for r in rows if r["clear"] and r["label"] == "unclear")
    fn = sum(1 for r in rows if not r["clear"] and r["label"] == "clear")
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "cases": len(rows),
        "judged": sum(1 for r in rows if r["source"] != "rules"),
        "judge_failed": sum(1 for r in rows if r["source"] == "judge-failed-clear"),
        "precision": round(precision, 3),
        "recall": round(recall, 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--base-url", required=True, help="OpenAI-compatible base url, e.g. http://gateway:8787/v1"
    )
    parser.add_argument(
        "--api-key-env", default="", help="name of the environment variable holding the key"
    )
    parser.add_argument("--model", default="fast", help="the fast tier alias (default: fast)")
    parser.add_argument(
        "--timeout", type=float, default=3.0, help="judge timeout in seconds (default: 3)"
    )
    parser.add_argument("--json", type=Path, help="also write the rows and the score here")
    args = parser.parse_args()
    rows = asyncio.run(run(args))
    result = score(rows)
    for row in rows:
        mark = "clear" if row["clear"] else "held"
        print(f"{row['label']:>7} {mark:>5} {row['source']:<18} {row['text']}")
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.write_text(
            json.dumps({"score": result, "rows": rows}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
