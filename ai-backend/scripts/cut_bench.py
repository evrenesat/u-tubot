#!/usr/bin/env python3
"""Score director's-cut models offline against the hand-marked test set.

The set lives in `utubot.cutbench`: six hand-written transcripts and 19 requests, with
must-keep and must-skip spans marked by hand. Each request runs the real engine pieces
(units -> the model -> parse -> validate -> finalize) and is marked on how much of the
must-keep time survived and how much must-skip time leaked into the cut.

No YouTube, no app database: the model is reached directly, one OpenAI-compatible
chat-completions call per request (the same shape the backend sends):

    cd ai-backend
    uv run python scripts/cut_bench.py --list --base-url http://gateway:8787/v1 --api-key-env KEY_ENV
    uv run python scripts/cut_bench.py --model light --model heavy --base-url ... --api-key-env ...
    uv run python scripts/cut_bench.py --model light --json temp/cuts-scores.json

The key is read from the named environment variable and never logged. Results print per
request; pass --json to also write the full result document.

Local engines only: every answer must carry the gateway's engine header (default `x-gateway-engine`,
`LOCAL_ENGINES`, extended with --local-engine) naming a local engine, or the run stops. A cloud alias,
or a local alias that fell back to a cloud engine, therefore never produces a score by accident; pass
--allow-cloud to score a cloud model on purpose. Your gateway may name that header differently; pass
it with --engine-header NAME.

Real transcripts (no hand marks, so only length, parts, failures and time are meaningful) come
from a read-only copy of the server database:

    uv run python scripts/cut_bench.py --model utubot-local --real-db temp/server.sqlite \\
        --real VIDEO_ID:cut-highlights-5,cut-answer
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utubot.cutbench import (  # noqa: E402
    LONG_TRANSCRIPT,
    TRANSCRIPTS,
    BenchRequest,
    BenchTranscript,
    RequestResult,
    preset_instruction,
    summarize,
)

# engine names that run on the owner's own machines (the gateway's engine header).
LOCAL_ENGINES = frozenset({"xtx-strata", "mac-omlx", "mac-ds4"})
DEFAULT_MAX_TOKENS = 2500  # `[llm.cuts] max_tokens`
DEFAULT_EFFORT = "none"  # `[llm.cuts] reasoning_effort`
ENGINE_HEADER = "x-gateway-engine"


class CloudEngineError(RuntimeError):
    """An answer came from an engine that is not on the local list."""


def _client_model_fn(
    client: httpx.Client,
    model: str,
    timeout_s: float,
    *,
    max_tokens: int | None = DEFAULT_MAX_TOKENS,
    effort: str | None = DEFAULT_EFFORT,
    local_engines: frozenset[str] | None = LOCAL_ENGINES,
    engines: Counter | None = None,
    engine_header: str = ENGINE_HEADER,
):
    """The model call the scorer uses: messages in, `(text, usage)` out.

    `local_engines` None lets any engine answer; otherwise an answer from another engine (or
    one with no engine header) raises `CloudEngineError` and ends the run."""

    def call(messages: list[dict[str, str]]) -> tuple[str, dict]:
        body: dict = {"model": model, "messages": messages}
        if max_tokens:
            body["max_tokens"] = max_tokens
        if effort:
            body["reasoning_effort"] = effort
        response = client.post("/chat/completions", json=body, timeout=timeout_s)
        response.raise_for_status()
        engine = response.headers.get(engine_header, "")
        if engines is not None:
            engines[engine or "unknown"] += 1
        if local_engines is not None and engine not in local_engines:
            raise CloudEngineError(
                f"{model} was answered by engine {engine or 'unknown'!r}, which is not a local"
                " engine; use --allow-cloud to score a cloud model on purpose"
            )
        data = response.json()
        text = data["choices"][0]["message"]["content"] or ""
        usage = data.get("usage") or {}
        return text, usage

    return call


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8787/v1", help="OpenAI-compatible base URL"
    )
    parser.add_argument(
        "--api-key-env", default=None, help="env var holding the bearer token (never logged)"
    )
    parser.add_argument(
        "--model",
        action="append",
        default=[],
        help="model/alias to score (repeatable; default: every alias of /models)",
    )
    parser.add_argument(
        "--list", action="store_true", help="list the models the endpoint serves and exit"
    )
    parser.add_argument(
        "--long",
        action="store_true",
        help="also score the three-hour case, which runs by map/reduce (many model calls)",
    )
    parser.add_argument("--timeout-s", type=float, default=900.0, help="per-request timeout")
    parser.add_argument(
        "--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="answer cap (0 sends none)"
    )
    parser.add_argument(
        "--reasoning-effort", default=DEFAULT_EFFORT, help="reasoning_effort sent ('' sends none)"
    )
    parser.add_argument(
        "--allow-cloud", action="store_true", help="accept answers from non-local engines"
    )
    parser.add_argument(
        "--local-engine",
        action="append",
        default=[],
        help="one more engine name that counts as local (the gateway's engine header)",
    )
    parser.add_argument(
        "--engine-header",
        default=ENGINE_HEADER,
        metavar="NAME",
        help="the gateway's header naming the answering engine (default: %(default)s)",
    )
    parser.add_argument("--real-db", default=None, help="read-only copy of the server database")
    parser.add_argument(
        "--real",
        action="append",
        default=[],
        metavar="VIDEO_ID:PRESET[,PRESET]",
        help="a real transcript from --real-db, cut with these presets (repeatable)",
    )
    parser.add_argument(
        "--json", dest="json_path", default=None, help="write the full results document here"
    )
    args = parser.parse_args()

    key = os.environ.get(args.api_key_env, "") if args.api_key_env else ""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    with httpx.Client(base_url=args.base_url, headers=headers, timeout=args.timeout_s) as client:
        if args.list:
            response = client.get("/models")
            response.raise_for_status()
            for model in response.json().get("data", []):
                print(model.get("id"))
            return 0
        models = args.model
        if not models:
            response = client.get("/models")
            response.raise_for_status()
            models = [m.get("id") for m in response.json().get("data", []) if m.get("id")]
            print(f"no --model given; scoring every alias the endpoint serves: {', '.join(models)}")

        started = time.monotonic()
        documents: list[dict] = []
        summaries: list[dict] = []
        real = real_transcripts(args.real_db, args.real) if args.real else []
        local = None if args.allow_cloud else LOCAL_ENGINES | frozenset(args.local_engine)
        for model in models:
            print(f"\n=== {model} ===")
            results: list[RequestResult] = []
            real_results: list[RequestResult] = []
            engines: Counter = Counter()
            model_fn = _client_model_fn(
                client,
                model,
                args.timeout_s,
                max_tokens=args.max_tokens or None,
                effort=args.reasoning_effort or None,
                local_engines=local,
                engines=engines,
                engine_header=args.engine_header,
            )
            marked = [*TRANSCRIPTS, *([LONG_TRANSCRIPT] if args.long else [])]
            for transcript in [*marked, *real]:
                t0 = time.monotonic()
                got = score_all_for_model(model_fn, model, [transcript])
                (real_results if transcript in real else results).extend(got)
                for row in got:
                    print("  " + row.row() + f" {row.wall_s:.1f}s kept {row.kept_s}")
                print(f"  ({transcript.id} scored in {time.monotonic() - t0:.0f}s)")
            summary = summarize(results)
            summary["engine_seconds"] = round(sum(r.wall_s for r in [*results, *real_results]), 1)
            summary["engines"] = dict(engines)
            if real_results:
                summary["real"] = summarize(real_results)
            summaries.append(summary)
            documents.append(
                {
                    "model": model,
                    "summary": summary,
                    "results": [vars(r) for r in results],
                    "real_results": [vars(r) for r in real_results],
                }
            )
            print(
                f"--- {model}: keep {summary['mean_keep']:.2f} skip {summary['mean_skip']:.2f}"
                f" excess {summary['mean_excess']:.2f} score {summary['mean_score']:+.2f}"
                f" refused {summary['refused']}"
                f" format {summary['format_errors']} wall {summary['mean_wall_s']}s/req"
            )

    print(f"\n{time.monotonic() - started:.0f}s total")
    for summary in sorted(summaries, key=lambda s: s["mean_score"], reverse=True):
        print(
            f"{summary['model']:<24} score {summary['mean_score']:+.3f}"
            f" (keep {summary['mean_keep']:.3f} skip {summary['mean_skip']:.3f}"
            f" excess {summary['mean_excess']:.3f})"
            f" refused {summary['refused']} format {summary['format_errors']}"
            f" repairs {summary['repairs']} {summary['mean_wall_s']}s/req"
        )
    if args.json_path:
        path = Path(args.json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"set": "cutbench v1", "runs": documents}, indent=2) + "\n")
        print(f"results written to {path}")
    return 0


def real_transcripts(db_path: str | None, specs: list[str]) -> list[BenchTranscript]:
    """Transcripts of the server's database as bench inputs with empty marks."""
    if not db_path:
        raise SystemExit("--real needs --real-db")
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    out: list[BenchTranscript] = []
    for spec in specs:
        video_id, _, presets = spec.partition(":")
        row = db.execute("SELECT segments FROM transcripts WHERE video_id=?", [video_id]).fetchone()
        meta = db.execute("SELECT json FROM video_meta WHERE video_id=?", [video_id]).fetchone()
        if row is None or not row[0] or meta is None:
            raise SystemExit(f"no timed transcript and facts for {video_id} in {db_path}")
        facts = json.loads(meta[0])
        requests = [
            BenchRequest(
                name=preset,
                instruction=preset_instruction(preset),
                preset_id=preset,
                keep=[],
                skip=[],
            )
            for preset in presets.split(",")
            if preset
        ]
        out.append(
            BenchTranscript(
                id=f"real-{video_id}",
                title=facts.get("title", ""),
                channel=facts.get("channel", ""),
                duration_s=float(facts["duration_s"]),
                description=facts.get("description") or "",
                segments=[(float(a), float(b), text) for a, b, text in json.loads(row[0])],
                requests=requests,
            )
        )
    return out


def score_all_for_model(model_fn, model: str, transcripts) -> list[RequestResult]:
    from utubot.cutbench import score_transcript

    results: list[RequestResult] = []
    for transcript in transcripts:
        results.extend(score_transcript(transcript, model_fn, model))
    return results


if __name__ == "__main__":
    raise SystemExit(main())
