"""The taste profile: compute, trends, abandoned titles, the brief, the relevance gate, scheduling, routing and exclusions."""

from __future__ import annotations

import asyncio
import json

import pytest

from utubot.config import Config, TasteConfig
from utubot.db import Database
from utubot.film_states import LIKED
from utubot.taste_profile import (
    DEVICE_PHONE,
    DEVICE_STREMIO,
    DEVICE_TV,
    DISLIKED,
    Inputs,
    TasteService,
    brief,
    compute,
    device_of,
    part_of,
    wants_taste,
)

DAY_MS = 24 * 3600 * 1000
NOW = 1_800_000_000_000
CFG = TasteConfig()
MOVIE_A = "tt1000001"
MOVIE_B = "tt1000002"
MOVIE_C = "tt1000003"
SHOW_A = "tt2000001"
SHOW_B = "tt2000002"
STREMIO_ONLY = "tt3000001"
STREMIO_STATED = "tt3000002"


def progress(
    title,
    *,
    age_days,
    position,
    duration,
    kind="movie",
    name=None,
    device="tv-living",
    season=None,
    episode=None,
):
    return {
        "id": title if kind == "movie" else f"{title}:{season}:{episode}",
        "title_id": title,
        "type": kind,
        "name": name or title,
        "season": season,
        "episode": episode,
        "position_ms": position,
        "duration_ms": duration,
        "updated_ms": NOW - int(age_days * DAY_MS),
        "device": device,
        "removed": 0,
    }


def fixture_inputs() -> Inputs:
    """40 progress rows over 90 days: two movies finished, one abandoned, a series in progress and one stopped early."""
    rows = []
    for index in range(31):
        age = 2 + index * (88 / 31)
        title = MOVIE_A if index % 2 == 0 else MOVIE_B
        rows.append(
            progress(
                title,
                age_days=age,
                position=100 * 60_000,
                duration=100 * 60_000,
                name="Action One" if title == MOVIE_A else "Action Two",
                device="tv-living" if index % 4 else "phone-web",
            )
        )
    rows.append(
        progress(
            MOVIE_C, age_days=40, position=12 * 60_000, duration=110 * 60_000, name="Stalled Drama"
        )
    )
    for episode in range(1, 6):
        rows.append(
            progress(
                SHOW_A,
                age_days=5 - episode * 0.5,
                position=45 * 60_000,
                duration=45 * 60_000,
                kind="series",
                season=1,
                episode=episode,
                name="Series One",
            )
        )
    rows.append(
        progress(
            SHOW_A,
            age_days=0.2,
            position=20 * 60_000,
            duration=45 * 60_000,
            kind="series",
            season=1,
            episode=6,
            name="Series One",
        )
    )
    rows.append(
        progress(
            SHOW_B,
            age_days=60,
            position=5 * 60_000,
            duration=45 * 60_000,
            kind="series",
            season=2,
            episode=1,
            name="Series Two",
        )
    )
    rows.append(
        progress(
            SHOW_B,
            age_days=3,
            position=2 * 60_000,
            duration=45 * 60_000,
            kind="series",
            season=2,
            episode=2,
            name="Series Two",
        )
    )
    while len(rows) < 40:
        rows.append(
            progress(
                MOVIE_A,
                age_days=80,
                position=100 * 60_000,
                duration=100 * 60_000,
                name="Action One",
            )
        )
    states = [
        {
            "title_id": STREMIO_STATED,
            "video_id": "",
            "state": LIKED,
            "value": 0,
            "changed_ms": NOW - 2 * DAY_MS,
        },
        {
            "title_id": MOVIE_A,
            "video_id": "",
            "state": LIKED,
            "value": 1,
            "changed_ms": NOW - 3 * DAY_MS,
        },
        {
            "title_id": MOVIE_B,
            "video_id": "",
            "state": LIKED,
            "value": 1,
            "changed_ms": NOW - 4 * DAY_MS,
        },
    ]
    stremio = [
        {
            "id": STREMIO_ONLY,
            "title_id": STREMIO_ONLY,
            "type": "movie",
            "name": "Imported Film",
            "watched": True,
            "last_watched_ms": NOW - 6 * DAY_MS,
        },
        {
            "id": MOVIE_A,
            "title_id": MOVIE_A,
            "type": "movie",
            "name": "Action One",
            "watched": True,
            "last_watched_ms": NOW - 1 * DAY_MS,
        },
        {
            "id": STREMIO_STATED,
            "title_id": STREMIO_STATED,
            "type": "movie",
            "name": "Stated Film",
            "watched": True,
            "last_watched_ms": NOW - 2 * DAY_MS,
        },
    ]
    genres = {
        MOVIE_A: ["Action"],
        MOVIE_B: ["Action", "Thriller"],
        MOVIE_C: ["Drama"],
        SHOW_A: ["Sci-Fi"],
        SHOW_B: ["Comedy"],
        STREMIO_ONLY: ["Thriller"],
        STREMIO_STATED: ["Drama"],
    }
    return Inputs(progress=rows, states=states, titles={}, genres=genres, stremio=stremio)


@pytest.fixture
def fixture():
    return fixture_inputs()


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


class FakeLLM:
    """A gateway whose engine list is `classes` (provider -> model -> class); a provider in `broken` fails."""

    def __init__(self, classes, broken=()):
        self.classes = classes
        self.broken = set(broken)
        self.calls = 0

    async def list_model_classes(self, provider, timeout_s):
        from utubot.llm import LLMError

        self.calls += 1
        if provider in self.broken:
            raise LLMError("down")
        return dict(self.classes.get(provider, {}))


class TestCompute:
    def test_genres_follow_recency_and_the_server_wins(self, fixture):
        profile = compute(fixture, CFG, NOW)
        names = [row["name"] for row in profile["genres"]]
        assert names[0] in ("Action", "Thriller", "Sci-Fi")
        assert "Action" in names and "Thriller" in names
        assert profile["source_counts"]["progress"] == 40
        assert profile["source_counts"]["stremio"] == 1

    def test_stremio_import_fills_only_titles_the_server_lacks(self, fixture):
        profile = compute(fixture, CFG, NOW)
        assert profile["source_counts"]["stremio"] == 1
        finished_ids = [row["title_id"] for row in profile["finished_recent"]]
        assert STREMIO_ONLY in finished_ids
        assert STREMIO_STATED not in finished_ids

    def test_series_in_progress_shows_how_far(self, fixture):
        profile = compute(fixture, CFG, NOW)
        series = {row["title_id"]: row for row in profile["series_in_progress"]}
        assert SHOW_A in series
        assert series[SHOW_A]["episode"] == 6
        assert series[SHOW_A]["share"] == pytest.approx(0.44, abs=0.01)
        assert SHOW_B in series

    def test_abandoned_are_stopped_early_and_not_resumed(self, fixture):
        profile = compute(fixture, CFG, NOW)
        ids = [row["title_id"] for row in profile["abandoned"]]
        assert MOVIE_C in ids
        assert SHOW_A not in ids
        assert SHOW_B not in ids

    def test_liked_titles_and_what_they_share(self, fixture):
        profile = compute(fixture, CFG, NOW)
        liked = [row["title_id"] for row in profile["liked"]]
        assert MOVIE_A in liked and MOVIE_B in liked
        assert profile["liked_shares"]["kind"] == ["movie"]
        assert profile["liked_shares"]["genre"] == ["Action"]

    def test_device_and_time_of_day(self, fixture):
        profile = compute(fixture, CFG, NOW)
        assert profile["viewing"]["device"] == "tv"
        assert profile["viewing"]["part"] in ("night", "morning", "afternoon", "evening")

    def test_trends_show_what_rose_and_fell(self, fixture):
        profile = compute(fixture, CFG, NOW)
        assert profile["trends"]["rose"] == [
            {"name": "Action", "change": 2},
            {"name": "Thriller", "change": 2},
            {"name": "movie", "change": 2},
        ]
        assert profile["trends"]["fell"] == [{"name": "Drama", "change": -1}]

    def test_a_series_is_in_one_list_only(self, fixture):
        profile = compute(fixture, CFG, NOW)
        listed = {row["title_id"] for row in profile["series_in_progress"]}
        abandoned = {row["title_id"] for row in profile["abandoned"]}
        assert listed == {SHOW_A, SHOW_B}
        assert not listed & abandoned

    def test_compute_does_not_mutate_the_inputs(self, fixture):
        import copy

        before = copy.deepcopy(fixture)
        compute(fixture, CFG, NOW)
        assert fixture.titles == before.titles
        assert fixture.genres == before.genres
        assert fixture.stremio == before.stremio

    def test_disliked_titles_share_their_traits(self):
        inputs = fixture_inputs()
        inputs.states = [
            {"title_id": MOVIE_A, "video_id": "", "state": DISLIKED, "value": 1, "changed_ms": NOW},
            {"title_id": MOVIE_B, "video_id": "", "state": DISLIKED, "value": 1, "changed_ms": NOW},
        ]
        inputs.genres = {MOVIE_A: ["Horror"], MOVIE_B: ["Horror", "Thriller"]}
        profile = compute(inputs, CFG, NOW)
        assert profile["disliked_shares"]["genre"] == ["Horror"]
        assert profile["disliked_shares"]["kind"] == ["movie"]

    def test_languages_come_from_the_title_facts(self, fixture):
        fixture.languages = {MOVIE_A: ["Turkish"], MOVIE_B: ["Turkish"], SHOW_A: ["English"]}
        profile = compute(fixture, CFG, NOW)
        assert profile["languages"][0]["name"] == "Turkish"
        assert profile["languages"][0]["share"] > profile["languages"][1]["share"]
        assert profile["liked_shares"]["language"] == ["Turkish"]
        assert "languages Turkish" in brief(profile, CFG)

    def test_a_removed_row_does_not_count(self, fixture):
        before = compute(fixture, CFG, NOW)["source_counts"]["progress"]
        target = next(row for row in fixture.progress if row["title_id"] == MOVIE_C)
        target["removed"] = 1
        assert compute(fixture, CFG, NOW)["source_counts"]["progress"] == before - 1

    def test_excluded_titles_are_left_out(self, fixture):
        fixture.excluded_titles = {MOVIE_A}
        profile = compute(fixture, CFG, NOW)
        liked = [row["title_id"] for row in profile["liked"]]
        assert MOVIE_A not in liked
        assert all(row["title_id"] != MOVIE_A for row in profile["finished_recent"])

    def test_the_same_inputs_give_the_same_profile(self, fixture):
        assert compute(fixture, CFG, NOW) == compute(fixture, CFG, NOW)

    def test_half_life_changes_the_weights(self, fixture):
        short = compute(fixture, TasteConfig(half_life_days=1.0), NOW)
        long = compute(fixture, TasteConfig(half_life_days=365.0), NOW)
        assert short["genres"][0]["share"] != long["genres"][0]["share"]


class TestBrief:
    def test_brief_fits_the_limit_and_is_plain_sentences(self, fixture):
        profile = compute(fixture, CFG, NOW)
        text = brief(profile, CFG)
        assert 0 < len(text) <= CFG.brief_max_chars
        assert text.endswith(".")
        assert "{" not in text and "}" not in text

    def test_brief_is_cut_on_a_sentence_boundary(self, fixture):
        profile = compute(fixture, CFG, NOW)
        text = brief(profile, TasteConfig(brief_max_chars=120))
        assert len(text) <= 120
        assert text.endswith(".")

    def test_an_empty_profile_gives_an_empty_brief(self):
        assert brief(compute(Inputs(), CFG, NOW), CFG) == ""


class TestHelpers:
    @pytest.mark.parametrize(
        ("device", "expected"),
        [
            ("tv-living", DEVICE_TV),
            ("phone-web", DEVICE_PHONE),
            ("Stremio", DEVICE_STREMIO),
            ("", DEVICE_TV),
        ],
    )
    def test_device_classes(self, device, expected):
        assert device_of(device) == expected

    def test_part_of_day_uses_the_viewer_offset(self):
        assert part_of(20 * 3600 * 1000, 0) == "evening"
        assert part_of(20 * 3600 * 1000, 300) == "night"


class TestRelevanceGate:
    @pytest.mark.parametrize(
        "question",
        [
            "what should I watch tonight?",
            "Wat zal ik kijken vanavond?",
            "Empfiehl mir einen Film",
            "something like Dune",
            "is this for me?",
            "will I like this series",
            "which one should I pick, A or B",
            "what's new for me",
        ],
    )
    def test_taste_questions_use_the_brief(self, question):
        assert wants_taste(question, CFG)

    @pytest.mark.parametrize(
        "question",
        [
            "who is the actor in this scene?",
            "what does the sign say",
            "what year was this film released",
            "explain the ending",
        ],
    )
    def test_factual_questions_never_use_it(self, question):
        assert not wants_taste(question, CFG, question_class="scene")
        assert not wants_taste(question, CFG, question_class="factual")

    def test_a_cue_matches_whole_words_only(self):
        assert not wants_taste(
            "wanna know what is up", TasteConfig(cue_words=["wann"], factual_cues=[])
        )
        assert wants_taste("wann kommt das", TasteConfig(cue_words=["wann"], factual_cues=[]))

    def test_a_recommendation_wins_over_a_factual_cue(self):
        assert wants_taste("recommend me a film, who is the lead?", CFG)
        assert wants_taste("what should I watch, who plays the lead?", CFG)

    def test_a_factual_cue_alone_is_not_taste(self):
        assert not wants_taste("who is the lead in this film?", CFG)

    def test_a_preset_question_counts(self):
        assert wants_taste("a preset", CFG, preset=True)

    def test_the_switch_turns_the_gate_off(self):
        assert not wants_taste("what should I watch?", TasteConfig(enabled=False))


class TestService:
    LOCAL = {"default": {"utubot-haiku": "local", "utubot-fallback": "local"}}
    CLOUD = {"default": {"utubot-haiku": "local", "utubot-cloud": "cloud"}}

    def service(self, db, classes=None, broken=(), now=NOW / 1000):
        cfg = Config()
        llm = FakeLLM(classes if classes is not None else self.LOCAL, broken)
        service = TasteService(cfg, db, llm, clock=lambda: now)
        asyncio.run(service.refresh_classes())
        return service, llm

    def seed(self, db, user="alice"):
        """Real rows through the stores the server writes, so the compute reads what production reads."""
        from utubot.film_progress import FilmProgress, clean_item
        from utubot.film_states import FilmStates

        items = [clean_item(dict(raw), NOW + 1000) for raw in fixture_inputs().progress]
        FilmProgress(db).put_many(user, items, NOW + 1000)
        db.execute(
            "INSERT INTO films_library(user, json, synced_at) VALUES(?,?,?)",
            [user, json.dumps({"items": fixture_inputs().stremio}), NOW / 1000],
        )
        states = FilmStates(db)
        for entry in fixture_inputs().states:
            states.set(
                user,
                entry["title_id"],
                entry["state"],
                bool(entry["value"]),
                at_ms=entry["changed_ms"],
                now_ms=NOW + 1000,
            )

    def test_recompute_stores_profile_and_brief(self, db):
        service, _ = self.service(db)
        self.seed(db)
        stored = service.recompute("alice")
        assert stored["version"] == 1
        assert 0 < len(stored["brief"]) <= CFG.brief_max_chars
        stored_rows = db.one(
            "SELECT COUNT(*) AS n FROM film_progress WHERE user=? AND removed=0", ["alice"]
        )
        assert stored["source_counts"]["progress"] == stored_rows["n"] > 0

    def test_request_path_reads_only_the_stored_brief(self, db):
        service, llm = self.service(db)
        self.seed(db)
        service.recompute("alice")
        calls = llm.calls
        text = service.brief_for(
            "alice", "what should I watch?", targets=[("default", "utubot-haiku")]
        )
        assert text
        assert llm.calls == calls

    def test_a_cloud_writer_gets_no_brief(self, db):
        service, _ = self.service(db, classes=self.CLOUD)
        self.seed(db)
        service.recompute("alice")
        assert (
            service.brief_for(
                "alice", "what should I watch?", targets=[("default", "utubot-cloud")]
            )
            == ""
        )

    def test_an_unknown_writer_gets_no_brief(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.recompute("alice")
        assert (
            service.brief_for(
                "alice", "what should I watch?", targets=[("default", "utubot-unlisted")]
            )
            == ""
        )

    def test_one_cloud_fallback_in_the_chain_withholds_the_brief(self, db):
        service, _ = self.service(db, classes=self.CLOUD)
        self.seed(db)
        service.recompute("alice")
        targets = [("default", "utubot-haiku"), ("default", "utubot-cloud")]
        assert service.brief_for("alice", "what should I watch?", targets=targets) == ""

    def test_a_per_user_upstream_never_gets_the_brief(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.recompute("alice")
        assert service.brief_for("alice", "what should I watch?", targets=[("self", "x")]) == ""

    def test_an_empty_chain_gets_no_brief(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.recompute("alice")
        assert service.brief_for("alice", "what should I watch?", targets=[]) == ""

    def test_a_question_that_is_factual_gets_no_brief(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.recompute("alice")
        text = service.brief_for(
            "alice",
            "who plays the sheriff, is it better than the book?",
            targets=[("default", "utubot-haiku")],
            question_class="scene",
        )
        assert text == ""

    def test_the_switch_off_gives_no_brief(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.recompute("alice")
        service.set_enabled("alice", False)
        assert (
            service.brief_for(
                "alice", "what should I watch?", targets=[("default", "utubot-haiku")]
            )
            == ""
        )

    def test_exclusions_are_kept_per_user(self, db):
        service, _ = self.service(db)
        service.set_exclusions("alice", "title", [MOVIE_A, MOVIE_A])
        service.set_exclusions("alice", "channel", ["UC123"])
        assert service.exclusions("alice") == {"title": [MOVIE_A], "channel": ["UC123"]}
        assert service.exclusions("bob") == {"title": [], "channel": []}

    def test_an_excluded_title_leaves_the_stored_profile(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.set_exclusions("alice", "title", [MOVIE_A])
        stored = service.recompute("alice")
        liked = [row["title_id"] for row in stored["profile"]["liked"]]
        assert MOVIE_A not in liked

    def test_clear_forgets_the_profile(self, db):
        service, _ = self.service(db)
        self.seed(db)
        service.recompute("alice")
        service.clear("alice")
        assert service.stored("alice") is None

    def test_a_failed_class_read_keeps_the_last_good_map(self, db):
        service, llm = self.service(db)
        llm.broken = {"default"}
        asyncio.run(service.refresh_classes())
        assert service.is_local("default", "utubot-haiku") is True

    def test_a_provider_never_inherits_another_providers_classes(self, db):
        classes = {"default": {"shared": "local"}, "other": {}}
        service, _ = self.service(db, classes=classes)
        assert service.is_local("default", "shared") is True
        assert service.is_local("other", "shared") is False

    def test_daily_pass_recomputes_only_due_profiles(self, db):
        service, _ = self.service(db)
        self.seed(db)
        assert service.recompute_due(NOW / 1000) == 1
        assert service.recompute_due(NOW / 1000) == 0
        later = NOW / 1000 + CFG.max_age_s + 1
        assert service.recompute_due(later) == 1

    def test_a_significant_event_schedules_one_debounced_recompute(self, db):
        service, _ = self.service(db)
        service.tcfg.debounce_s = 0.0
        self.seed(db)

        async def scenario():
            service.bind(asyncio.get_running_loop())
            assert service.mark("alice") is True
            assert service.mark("alice") is True
            await service.drain()

        asyncio.run(scenario())
        assert service.stored("alice") is not None

    def test_mark_is_safe_from_a_worker_thread(self, db):
        import threading

        service, _ = self.service(db)
        service.tcfg.debounce_s = 0.0
        self.seed(db)
        scheduled = []

        async def scenario():
            service.bind(asyncio.get_running_loop())
            worker = threading.Thread(target=lambda: scheduled.append(service.mark("alice")))
            worker.start()
            await asyncio.to_thread(worker.join)
            await asyncio.sleep(0.05)
            await service.drain()

        asyncio.run(scenario())
        assert scheduled == [True]
        assert service.stored("alice") is not None

    def test_mark_before_the_loop_is_bound_says_so(self, db):
        service, _ = self.service(db)
        assert service.mark("alice") is False

    def test_an_event_during_a_run_reschedules_it(self, db):
        service, _ = self.service(db)
        service.tcfg.debounce_s = 0.0
        self.seed(db)
        runs = []
        original = service.recompute

        def counting(user):
            runs.append(user)
            return original(user)

        started = []

        def slow(user):
            started.append(user)
            if len(started) == 1:
                import time as clock_time

                clock_time.sleep(0.2)
            return counting(user)

        service.recompute = slow

        async def scenario():
            service.bind(asyncio.get_running_loop())
            assert service.mark("alice") is True
            await asyncio.sleep(0.05)
            assert service.mark("alice") is True
            await service.drain()

        asyncio.run(scenario())
        assert len(runs) == 2

    def test_no_schedule_when_the_feature_is_off(self, db):
        cfg = Config()
        cfg.taste.enabled = False
        service = TasteService(cfg, db, FakeLLM({}), clock=lambda: NOW / 1000)

        async def scenario():
            assert service.mark("alice") is False

        asyncio.run(scenario())

    def test_the_profile_is_never_logged_in_full(self, db, caplog):
        service, _ = self.service(db)
        self.seed(db)
        with caplog.at_level("INFO"):
            service.recompute("alice")
        text = " ".join(record.getMessage() for record in caplog.records)
        assert "taste profile recomputed" in text
        assert "Action One" not in text
        assert "Series One" not in text
