"""Demo and screenshot data for the cut studio: one 14 minute video with four cuts (two read the
transcript, one watched the picture, one is still describing at 62 %). Rows are written straight into
the database through the studio's own functions; nothing here calls a model or YouTube."""

from __future__ import annotations

import io
import json
import uuid
from types import SimpleNamespace
from typing import Any

from PIL import Image, ImageDraw

from utubot.cuts import CUT_JSON_RULES, CUT_SYSTEM, Part, cut_document
from utubot.watch.describe import SYSTEM_PROMPT as DESCRIBE_SYSTEM

VIDEO = "Hq3xK9aLm2Z"
SHA = "5d41402abc4b2a76b9719d911017c592e5f8a7c3d1f0b6a4c2e8d9f01a3b7c65"
DURATION_S = 862
THUMB_T_MS = 306_000  # the unboxing scene
SCENE_S = 60
EDITOR, VISION = "editor-large", "vision-local"
TITLE = "I rebuilt my home server from scratch (and what I'd do differently)"
CHANNEL = "Rackworks"

# (kind, description, on-screen text, colours of the picture)
SCENES: list[tuple[str, str, str, tuple[str, str]]] = [
    (
        "talking_head",
        "The presenter sits in front of a shelf of network gear and greets the audience.",
        "",
        ("#2b3a55", "#1c2438"),
    ),
    (
        "title_card",
        "A title card: 'Home server rebuild, 2026 edition' over a dim photo of a rack.",
        "Home server rebuild",
        ("#3a2b55", "#241c38"),
    ),
    (
        "broll",
        "Slow shots of the old server: dust on the fans, tangled cables, a failed drive tray.",
        "",
        ("#45403a", "#26231f"),
    ),
    (
        "talking_head",
        "The presenter explains why the old machine kept running out of memory.",
        "",
        ("#2b3a55", "#1c2438"),
    ),
    (
        "sponsor_card",
        "A sponsor card for a VPN service with a discount code on screen.",
        "Use code RACK for 30% off",
        ("#553a2b", "#38241c"),
    ),
    (
        "demo",
        "A new 2U case is unboxed on a workbench; the motherboard, a CPU and four memory sticks are laid out.",
        "",
        ("#24473b", "#17302a"),
    ),
    (
        "demo",
        "Close-up of the CPU going into the socket, then the cooler being fastened with four screws.",
        "",
        ("#24473b", "#17302a"),
    ),
    (
        "demo",
        "Drives are slid into the hot-swap bays; the presenter points at the labels on each tray.",
        "ZFS pool: 4 x 8 TB",
        ("#26524a", "#173530"),
    ),
    (
        "screen",
        "A terminal shows the installer; the presenter types the pool layout and confirms.",
        "zpool create tank raidz1 sda sdb sdc sdd",
        ("#12202b", "#0a141c"),
    ),
    (
        "screen",
        "A dashboard with CPU, memory and network graphs; the memory graph stays flat.",
        "Memory 41%",
        ("#12202b", "#0a141c"),
    ),
    (
        "talking_head",
        "The presenter compares power use before and after, holding a small wattmeter.",
        "62 W idle",
        ("#2b3a55", "#1c2438"),
    ),
    (
        "slide",
        "A slide with three bullet points: ECC memory, a UPS, off-site backups.",
        "What I would do differently",
        ("#3b3b4a", "#252530"),
    ),
    (
        "broll",
        "The finished rack in a closet, status lights blinking green.",
        "",
        ("#45403a", "#26231f"),
    ),
    (
        "talking_head",
        "The presenter thanks the viewers and asks them to subscribe and join the newsletter.",
        "",
        ("#2b3a55", "#1c2438"),
    ),
    (
        "title_card",
        "An end card with two suggested videos and a subscribe button.",
        "",
        ("#3a2b55", "#241c38"),
    ),
]

# kept parts (ms) of each cut
NO_FILLER = [
    [24_000, 118_000],
    [150_000, 262_000],
    [305_000, 640_000],
    [665_000, 768_000],
    [790_000, 826_000],
]
HARDWARE = [[148_000, 322_000], [330_000, 452_000], [515_000, 585_000]]
HIGHLIGHTS = [
    [160_000, 205_000],
    [255_000, 300_000],
    [350_000, 395_000],
    [545_000, 590_000],
    [650_000, 695_000],
    [720_000, 745_000],
]


def _scene_grid(index: int, kind: str, text: str, colours: tuple[str, str]) -> bytes:
    cell_w, cell_h = 480, 270
    grid = Image.new("RGB", (cell_w * 2, cell_h * 2))
    for n in range(4):
        cell = Image.new("RGB", (cell_w, cell_h), colours[0])
        draw = ImageDraw.Draw(cell)
        for y in range(cell_h):
            mix = y / cell_h
            top, bottom = (
                Image.new("RGB", (1, 1), colours[0]).getpixel((0, 0)),
                Image.new("RGB", (1, 1), colours[1]).getpixel((0, 0)),
            )
            draw.line(
                [(0, y), (cell_w, y)],
                fill=tuple(int(top[i] * (1 - mix) + bottom[i] * mix) for i in range(3)),
            )
        shift = n * 26
        if kind in ("talking_head", "slide"):
            draw.ellipse([150 + shift // 2, 60, 250 + shift // 2, 160], fill="#d9b99b")
            draw.rectangle([120 + shift // 2, 160, 280 + shift // 2, 270], fill="#35507a")
            draw.rectangle([330, 40, 450, 230], outline="#8a93a8", width=3)
        elif kind == "screen":
            draw.rectangle([30, 30, 450, 240], fill="#0b0f14", outline="#3d5266", width=3)
            for row in range(7):
                draw.line(
                    [(50, 55 + row * 26), (120 + ((row * 53 + n * 40) % 280), 55 + row * 26)],
                    fill="#6bd18c",
                    width=4,
                )
        elif kind in ("demo", "broll"):
            draw.rectangle(
                [40 + shift, 120, 240 + shift, 220], fill="#5b6475", outline="#aab3c5", width=3
            )
            draw.ellipse([300 - shift // 2, 70, 400 - shift // 2, 170], fill="#c9a24a")
        else:
            draw.rectangle([40, 90, 440, 190], fill="#ffffff22", outline="#ffffff66", width=2)
            draw.text((60, 125), text or kind, fill="#ffffff")
        draw.text((10, 8), f"{index + 1}.{n + 1}", fill="#ffffffaa")
        grid.paste(cell, ((n % 2) * cell_w, (n // 2) * cell_h))
    out = io.BytesIO()
    grid.save(out, "JPEG", quality=70)
    return out.getvalue()


def _tdt(count: int) -> dict[str, Any]:
    segments = []
    for i, (kind, description, text, _colours) in enumerate(SCENES[:count]):
        start = i * SCENE_S
        segments.append(
            {
                "segment_id": f"S{i + 1}",
                "grid_filename": f"scene{i}_chunk1_{start}_0s_to_{start + SCENE_S}_0s.jpg",
                "start": float(start),
                "end": float(min(DURATION_S, start + SCENE_S)),
                "timestamps": [start + 6.0, start + 20.0, start + 34.0, start + 50.0],
                "visual_summary": description,
                "labels": {"kind": kind, "on_screen_text": text, "same_as_previous": False},
                "unit_ids": [],
                "analysis_provenance": {
                    "model": VISION,
                    "prompt_version": "demo",
                    "retry_count": 0,
                    "seen": True,
                },
            }
        )
    return {
        "format": "tdt",
        "format_version": 1,
        "video_sha256": SHA,
        "model": VISION,
        "segments": segments,
    }


def _units_text(parts: list[list[int]]) -> str:
    lines = [
        f"[{i + 1}] {m // 60000}:{(m // 1000) % 60:02d} Fragment of speech number {i + 1}, about the server build."
        for i, m in enumerate(range(0, 300_000, 4000))
    ]
    return "\n".join(lines)


def _user_message(task: str, target: str | None) -> str:
    lines = [f"Title: {TITLE}", f"Channel: {CHANNEL}", "Duration: 14:22 (862 s)", f"Task: {task}"]
    if target:
        lines.append(target)
    lines.append("Units:")
    lines.append(_units_text([]))
    lines.append("Answer with the JSON object the system message describes.")
    return "\n".join(lines)


def seed_studio(svc: Any, now: float, thumb_base: str | None = None) -> dict[str, str]:
    """Write the demo video and its cuts. Returns the request ids by name."""
    db, studio = svc.db, svc.cuts.studio
    ago = lambda minutes: now - minutes * 60  # noqa: E731
    meta: dict[str, Any] = {"title": TITLE, "channel": CHANNEL, "duration_s": DURATION_S}
    if thumb_base:
        meta["thumbnail"] = f"{thumb_base}/v1/studio/frames/{VIDEO}/{SHA}/{THUMB_T_MS}.jpg"
    db.execute(
        "INSERT OR REPLACE INTO video_meta(video_id,json,fetched_at) VALUES(?,?,?)",
        [VIDEO, json.dumps(meta), now],
    )

    # the scene descriptions (complete, and a partial copy for the cut still describing) and the frames
    full, partial = _tdt(len(SCENES)), _tdt(9)
    for key, tdt in (("desc-full", full), ("desc-partial", partial)):
        db.execute(
            "INSERT OR REPLACE INTO scene_descriptions(cache_key,video_id,video_sha256,settings_key,model,"
            "prompt_hash,transcript_hash,json,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            [key, VIDEO, SHA, "balanced", VISION, "demo", "t1", json.dumps(tdt), ago(30)],
        )
    for i, seg in enumerate(full["segments"]):
        row = SimpleNamespace(
            grid_filename=seg["grid_filename"], selected_timestamps=seg["timestamps"]
        )
        kind, _d, text, colours = SCENES[i]
        studio.save_grid(VIDEO, SHA, row, _scene_grid(i, kind, text, colours))

    def request(
        name: str,
        *,
        preset: str | None,
        prompt: str | None,
        state: str,
        mode: str,
        minutes: int,
        parts=None,
        label: str = "",
        summary: str = "",
        progress: float | None = None,
        stage: str | None = None,
    ) -> str:
        rid = uuid.uuid4().hex[:12]
        job = uuid.uuid4().hex[:12]
        cut_key = uuid.uuid4().hex
        db.execute(
            "INSERT INTO jobs(id,user,video_id,lang,status,progress,created_at,updated_at,kind,title) VALUES(?,?,?,?,?,?,?,?,?,?)",
            [
                job,
                "owner",
                VIDEO,
                "auto",
                "ready" if state == "ready" else "running",
                1.0 if state == "ready" else 0.5,
                ago(minutes),
                ago(minutes),
                "cuts",
                TITLE,
            ],
        )
        if stage:
            svc.jobs.events.record(job, stage, "running", {}, ts=ago(1))
        db.execute(
            "INSERT INTO cut_requests(id,user,video_id,source,preset_id,prompt,state,cut_key,job_id,created_at,updated_at,finished_at,mode,progress)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                rid,
                "owner",
                VIDEO,
                "tv",
                preset,
                prompt,
                state,
                cut_key if parts else None,
                job,
                ago(minutes),
                ago(max(0, minutes - 3)),
                ago(max(0, minutes - 3)) if state == "ready" else None,
                mode,
                progress,
            ],
        )
        if parts:
            doc = cut_document(
                video_id=VIDEO,
                thash="t1",
                model=EDITOR,
                parts=[Part(f"Part {i + 1}", a, b) for i, (a, b) in enumerate(parts)],
                summary=summary,
                label=label,
                duration_s=DURATION_S,
                source="preset" if preset else "prompt",
                preset_id=preset,
                target_s=300 if preset == "cut-highlights-5" else None,
            )
            doc["mode"] = mode
            if mode == "watched":
                doc["watched"] = {
                    "grids": len(SCENES),
                    "model": VISION,
                    "partial": False,
                    "coarse": False,
                }
            db.execute(
                "INSERT INTO cuts(cache_key,video_id,version,preset_id,prompt,model,transcript_hash,json,duration_s,kept_s,created_at,mode)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    cut_key,
                    VIDEO,
                    "v",
                    preset,
                    prompt,
                    EDITOR,
                    "t1",
                    json.dumps(doc),
                    DURATION_S,
                    doc["kept_s"],
                    ago(minutes),
                    mode,
                ],
            )
        db.execute(
            "INSERT INTO studio_runs(request_id,user,video_id,desc_key,sha,cut_key,created_at) VALUES(?,?,?,?,?,?,?)",
            [
                rid,
                "owner",
                VIDEO,
                None,
                SHA if mode == "watched" else None,
                cut_key if parts else None,
                ago(minutes),
            ],
        )
        return rid

    def call(
        rid: str,
        seq: int,
        step: str,
        alias: str,
        messages: list[dict[str, Any]],
        answer: Any,
        *,
        reasoning: str = "",
        tokens=(0, 0),
        seconds: float = 2.0,
        effort: str | None = None,
        error: str | None = None,
    ) -> None:
        studio.add_call(
            rid,
            seq,
            step,
            alias,
            alias + "-q4",
            effort,
            messages,
            reasoning,
            json.dumps(answer, ensure_ascii=False) if not isinstance(answer, str) else answer,
            tokens[0],
            tokens[1],
            int(seconds * 1000),
            error,
        )

    def editor_messages(
        task: str, target: str | None, extra: str | None = None
    ) -> list[dict[str, Any]]:
        out = [
            {"role": "system", "content": CUT_SYSTEM},
            {"role": "user", "content": _user_message(task, target)},
        ]
        if extra:
            out.append({"role": "user", "content": extra})
        return out

    def describe_calls(rid: str, count: int) -> None:
        for i in range(count):
            kind, description, text, _c = SCENES[i]
            start = i * SCENE_S
            clock_a, clock_b = (
                f"{start // 60}:{start % 60:02d}",
                f"{(start + SCENE_S) // 60}:{(start + SCENE_S) % 60:02d}",
            )
            user = [
                {
                    "type": "text",
                    "text": f"Describe this scene grid as one chronological moment.\nScene timing: {clock_a} to {clock_b}.\nTranscript spoken inside this scene:\n(speech about the server build)\n\nRecent exact transcript lines from the last few scenes:\n...\n\nCarry-forward state from earlier successful scene descriptions:\n{SCENES[i - 1][1] if i else '(none yet)'}",
                },
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/jpeg;base64," + "A" * 60000},
                },
            ]
            call(
                rid,
                i + 1,
                f"Describe {clock_a} to {clock_b}",
                VISION,
                [{"role": "system", "content": DESCRIBE_SYSTEM}, {"role": "user", "content": user}],
                {
                    "visual_summary": description,
                    "kind": kind,
                    "on_screen_text": text,
                    "same_as_previous": False,
                },
                tokens=(1480 + i * 11, 74),
                seconds=3.1 + (i % 4) * 0.4,
            )

    target5 = "Target length: 300 s kept in total. Keep a little more than that, about 330 s of unit time, and give every part a rank (1 = most important)."
    # 1. no filler, quick preset
    a = request(
        "nofiller",
        preset="cut-no-filler",
        prompt=None,
        state="ready",
        mode="quick",
        minutes=140,
        parts=NO_FILLER,
        label="No filler",
        summary="Intro, the sponsor read and the outro are gone; the build stays whole.",
    )
    call(
        a,
        1,
        "Choose the parts",
        EDITOR,
        editor_messages(
            "Remove everything that is not the actual content: intros, outros, sponsor reads, repetition.",
            None,
        ),
        {
            "parts": [
                {"from": 6, "to": 31, "label": "Why the old server failed", "rank": 1},
                {"from": 38, "to": 160, "label": "The build", "rank": 1},
            ],
            "summary": "Intro, the sponsor read and the outro are gone; the build stays whole.",
            "removed": [{"kind": "sponsor", "from": 33, "to": 37}],
        },
        reasoning="The sponsor card and the VPN read sit in units 33 to 37, so they are dropped. The opening greeting (units 1 to 5) is small talk. Everything from the old machine's memory problems to the final checklist is content.",
        tokens=(9840, 412),
        seconds=14.6,
        effort="medium",
    )
    # 2. own prompt, quick, with one repair round
    b = request(
        "hardware",
        preset=None,
        prompt="Only the hardware build, no sponsor or giveaway",
        state="ready",
        mode="quick",
        minutes=95,
        parts=HARDWARE,
        label="Only the hardware build, no sponsor or giveaway",
        summary="Unboxing, CPU and drives; the software and the opinions are cut.",
    )
    task = "Only the hardware build, no sponsor or giveaway"
    call(
        b,
        1,
        "Choose the parts",
        EDITOR,
        editor_messages(task, None),
        {"parts": [{"from": 41, "to": 200}], "summary": "Hardware."},
        reasoning="Units 41 to 200 cover the unboxing and the assembly.",
        tokens=(9810, 233),
        seconds=9.2,
        effort="medium",
        error=None,
    )
    call(
        b,
        2,
        "Choose the parts (retry)",
        EDITOR,
        editor_messages(
            task, None, "Your previous answer was rejected: part 1 has no label. " + CUT_JSON_RULES
        ),
        {
            "parts": [
                {"from": 41, "to": 92, "label": "Unboxing", "rank": 1},
                {"from": 95, "to": 130, "label": "CPU and cooler", "rank": 1},
                {"from": 160, "to": 185, "label": "Drives", "rank": 2},
            ],
            "summary": "Unboxing, CPU and drives; the software and the opinions are cut.",
        },
        reasoning="Same ranges as before, now with a label on every part.",
        tokens=(9990, 301),
        seconds=10.8,
        effort="medium",
    )
    # 3. highlights, watched
    c = request(
        "highlights",
        preset="cut-highlights-5",
        prompt=None,
        state="ready",
        mode="watched",
        minutes=60,
        parts=HIGHLIGHTS,
        label="Highlights, 5 minutes",
        summary="Six moments: the failed drive, the CPU, the pool, the flat memory graph, the wattmeter and the rack.",
    )
    db.execute("UPDATE studio_runs SET desc_key='desc-full' WHERE request_id=?", [c])
    describe_calls(c, len(SCENES))
    call(
        c,
        len(SCENES) + 1,
        "Choose the parts (watched)",
        EDITOR,
        editor_messages("The five best minutes of this video.", target5),
        {
            "parts": [
                {"from": 12, "to": 24, "label": "The failed drive", "rank": 2},
                {"from": 70, "to": 82, "label": "CPU goes in", "rank": 3},
                {"from": 92, "to": 104, "label": "Creating the pool", "rank": 1},
                {"from": 112, "to": 124, "label": "Memory stays flat", "rank": 1},
                {"from": 160, "to": 172, "label": "62 W idle", "rank": 2},
                {"from": 176, "to": 182, "label": "The finished rack", "rank": 3},
            ],
            "summary": "Six moments: the failed drive, the CPU, the pool, the flat memory graph, the wattmeter and the rack.",
        },
        reasoning="The picture notes show the drive tray (scene 3), the terminal with the pool command (scene 9) and the flat memory graph (scene 10), which the speech alone does not make clear. I keep these plus the wattmeter result.",
        tokens=(11300, 560),
        seconds=21.4,
        effort="high",
    )
    # 4. a watched cut still describing, 9 of 15 scenes
    d = request(
        "building",
        preset=None,
        prompt="Skip the talking, keep what is shown on screen",
        state="building",
        mode="watched",
        minutes=6,
        progress=0.62,
        stage="describing",
    )
    db.execute("UPDATE studio_runs SET desc_key='desc-partial' WHERE request_id=?", [d])
    describe_calls(d, 9)
    studio.index_video(VIDEO)
    return {"nofiller": a, "hardware": b, "highlights": c, "building": d}
