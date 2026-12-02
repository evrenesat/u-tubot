"""Serve the app on loopback with watch along on, a scripted model and a fake TV, for screenshots and manual poking.

    uv run python tests/watchalong_demo.py [DATA_DIR] [PORT]   # defaults temp/watchalong-demo and 8793

Nothing here reaches the network: the model, the speech service, the TV and the picture grab are scripted
(`tests/wa_helpers.py`). Demo-only routes: `POST /demo/play?to=SECONDS[&paused=1]` moves the fake TV forward the way a
player would and ticks the session; `POST /demo/reset` forgets the session and the stored notes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.conftest import FakeFetcher, block_youtube  # noqa: E402
from tests.wa_helpers import JPEG, FakeVoice, Script, WaClock  # noqa: E402
from utubot.app import create_app  # noqa: E402
from utubot.auth import hash_token  # noqa: E402
from utubot.config import Config, UserConfig  # noqa: E402
from utubot.research import ResearchRefused  # noqa: E402
from utubot.secretstore import new_master_key  # noqa: E402

APP_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8793
OWNER_TOKEN = "utb_demo_owner"
OWNER_PASSWORD = "demo-password-123"
VIDEO = "abcdefghijk"
TITLE = "How a suspension bridge is built"
SENTENCES = [
    "Welcome back. Today we follow a suspension bridge from the first sketch to opening day.",
    "It starts with two towers, one on each shore, standing on foundations dug deep into the riverbed.",
    "Between the towers hang the main cables, and each one is made of thousands of thin steel wires.",
    "Crews spin those wires one strand at a time, back and forth across the river, for months.",
    "Then the vertical hangers go down, and the deck is lifted in sections from barges below.",
    "The tricky part is wind. A deck that moves too much will twist, so engineers test models in a tunnel.",
    "In nineteen forty a famous bridge shook itself apart in a moderate breeze, and every design changed after that.",
    "Modern decks are shaped like an aeroplane wing, so the wind slides over instead of pushing.",
    "Inside the towers there are lifts and ladders, and the view from the top is something else.",
    "The whole bridge breathes: steel grows in summer and shrinks in winter, so the joints have to move.",
    "We spoke to the lead engineer, who says the hardest day was the day the first cable crossed the river.",
    "After that it is a long list of small jobs: paint, lights, railings, and a great many inspections.",
]
LINE_STEP_S = 6
LINE_LEN_S = 3
LINES = 100
DECISIONS = [
    {
        "interest": 0.3,
        "say": "Hm, cables again.",
        "note": "minor",
        "research": None,
        "fact_check": None,
    },
    {
        "interest": 0.9,
        "say": "Each of those main cables holds thousands of wires, every one thinner than a pencil.",
        "note": "fun fact",
        "research": None,
        "fact_check": None,
    },
    {
        "interest": 0.96,
        "say": "Ha, a bridge shaking itself apart in a breeze. I would have wanted to see the test tunnel for that one.",
        "note": "joke",
        "research": None,
        "fact_check": None,
    },
    {"interest": 0.2, "say": "Nice shot.", "note": "meh", "research": None, "fact_check": None},
]
ANSWER = {
    "say": "So far he has talked about the towers, the cables and the wind problem. The deck goes up next, I would guess.",
    "research": None,
}
FRAMES = [
    "A presenter stands in front of a model bridge on a desk.",
    "An aerial shot of two tall towers over a wide river.",
    "Close-up of steel cables being spun, with a worker on a gantry.",
    "A diagram of wind flowing over a bridge deck, with the title Aerodynamics.",
]


class NoResearch:
    """Research is not part of the demo: nothing may reach a search engine."""

    def submit(self, *args, **kwargs):
        raise ResearchRefused(429, "demo")


def build(data: Path):
    cfg = Config()
    cfg.server.data_dir = str(data)
    cfg.server.app_dir = str(data / "app")
    cfg.watchalong.enabled = True
    cfg.watchalong.tick_s = 3600
    cfg.watchalong.decision_interval_s = 12
    cfg.watchalong.decision_min_new_chars = 40
    cfg.watchalong.speech_wait_s = 8
    cfg.security.scrypt_n = 2**12
    os.environ.setdefault(cfg.security.secrets_key_env, new_master_key())
    cfg.users = [UserConfig(name="owner", token_sha256=hash_token(OWNER_TOKEN), admin=True)]
    fetcher = FakeFetcher()

    async def never_downloads(video_id, out_dir, started=None):
        raise RuntimeError("no downloads in the demo")

    app = create_app(cfg, fetcher=fetcher, downloader=never_downloads)
    svc = app.state.svc
    wa = svc.watchalong
    clock = WaClock()
    wa.set_clock(clock)
    svc.screens.clock = clock
    script = Script()
    script.replies["decision"] = [json.dumps(d) for d in DECISIONS]
    script.replies["answer"] = json.dumps(ANSWER)
    frames = iter(FRAMES * 50)
    script.replies["frame"] = lambda call: next(frames)
    script.cached["watch-talk"] = 1400
    script.ttft["watch-talk"] = 260
    script.ttft["watch-vision"] = 700
    script.total_ms = 900
    svc.llm.stream_complete = script.complete
    wa.deps.voice = FakeVoice()
    wa.deps.research = NoResearch()

    async def grab(state):
        return JPEG

    svc.screen_frames.frame = grab

    async def classes():
        return {"watch-talk": "local", "watch-vision": "local", "watch-plan": "local"}

    wa.deps.engine._model_classes = classes
    state = {"device": None, "position": 0.0}
    lines = [
        (i * LINE_STEP_S, i * LINE_STEP_S + LINE_LEN_S, SENTENCES[i % len(SENTENCES)])
        for i in range(LINES)
    ]

    @app.post("/demo/play")
    async def play(to: float, paused: bool = False):
        if state["device"] is None:
            row = svc.db.one("SELECT id FROM device_tokens WHERE user='owner' LIMIT 1")
            if row is None:
                return {"error": "pair a TV first"}
            state["device"] = row["id"]
            svc.transcripts.store_client_captions(
                VIDEO, " ".join(t for _, _, t in lines), "en", "auto", segments=lines
            )
        step = 5.0
        position = state["position"]
        while position < to:
            position = min(to, position + step)
            clock.advance(step)
            svc.screens.save(
                "owner",
                state["device"],
                {
                    "screen": "player",
                    "video_id": VIDEO,
                    "title": TITLE,
                    "position_s": position,
                    "duration_s": 600.0,
                    "paused": paused,
                },
            )
            await wa.tick_all()
            await wa.settle()
        state["position"] = position
        return {"position": position}

    @app.post("/demo/reset")
    async def reset():
        wa.stop_session("owner")
        svc.db.execute("DELETE FROM context_items")
        svc.db.execute("DELETE FROM utterances")
        svc.db.execute("DELETE FROM role_calls")
        svc.db.execute("DELETE FROM prewatch_jobs")
        script.replies["decision"] = [json.dumps(d) for d in DECISIONS]
        state["position"] = 0.0
        return {"ok": True}

    return cfg, app, svc


def main() -> None:
    block_youtube()
    data = Path(sys.argv[1] if len(sys.argv) > 1 else "temp/watchalong-demo")
    cfg, app, svc = build(data)
    svc.webauth.set_password("owner", OWNER_PASSWORD)
    print(
        f"http://127.0.0.1:{APP_PORT}/phone/  owner / {OWNER_PASSWORD}  (token {OWNER_TOKEN})",
        flush=True,
    )
    uvicorn.run(app, host="127.0.0.1", port=APP_PORT, log_level="warning")


if __name__ == "__main__":
    main()
