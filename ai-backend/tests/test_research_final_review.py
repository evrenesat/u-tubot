"""UTB-1238 final review: the plot machinery is for a film or an episode only, a give-up is read from the spoken
line, a quick or watch-along question does not pay for the resolver it does not need, and a redacted spoiler leak
never survives across a sentence boundary. The UTB-1243 follow-ups of that review: a give-up and a spoiler pointer
are read in Turkish too, the lines a repair puts in are in the answer language, and the leak exemption reads the
viewer's own words and not the resolver's rewrite. The PR 725 review round: the Turkish give-up regex reads the
common give-ups and no good answer, a spelled-out "Season N, Episode N" subject keeps the episode name short, a
video gets no plot/wiki/guide wider queries, the give-up round searches the film only for a question about it and
searches new queries each round, the spoiler pointer covers the Turkish shapes it missed, and the leak exemption
reads the viewer's words of the whole thread. The PR 744 follow-up (UTB-1294): the Turkish give-up regex takes no
bare "ad", "bu" or "konu" as a subject and reads the asked verbs in their request forms only, the shapes it missed
are read and the facts of a good answer are not, the episode name drops every position shape and only the quotes
around it, a related episode named with a plot word no longer hides the code of the episode on screen, a hidden
episode is no spoiler pointer, and the lines a repair puts in are informal in every answer language. Offline fakes
only."""

from __future__ import annotations

import json

import pytest

from tests.test_research import GOOD, PAGE_URL, World, ask, finished, with_tv  # noqa: F401
from tests.test_research_resolve import (
    GIVEUP_ANSWER,
    PLOT_URL,
    RESOLVED,
    SG1,
    SG_ANSWER,
    ResolveWorld,
    searched,
)
from tests.test_research_spoiler_repair import LEAK, SPOILER, _found
from tests.test_research_spoiler_repair import QUESTION as SG_QUESTION
from utubot import research
from utubot.research import (
    SPOILER_SPOKEN_DEFAULT,
    Found,
    ResearchConfig,
    Source,
    consistency_problems,
    is_giveup,
    spoiler_leaks,
    validate_answer,
)


@pytest.fixture
def rworld(env, monkeypatch):
    return ResolveWorld(env, monkeypatch)


# the formal address of the answer languages the repair lines exist in: none of them may carry it (UTB-1294)
FORMAL_PRONOUNS = ("votre", "vous", "ihre", "ihnen", "usted", "leur", "senhor", "senhora")


VIDEO = {"screen": "player", "video_id": "aaaaaaaaaaa", "title": "A video", "position_s": 5}
VIDEO_SUBJECT = json.dumps(
    {
        "about_screen": True,
        "question": "Who is the man in A video?",
        "subject": "A video",
        "related": [],
    }
)


async def test_a_youtube_video_gets_no_plot_queries_and_keeps_the_planner_query(env, rworld):
    rworld.resolve_reply = VIDEO_SUBJECT
    await with_tv(env, VIDEO)
    rworld.queries = ["A video presenter name"]
    rworld.replies = [json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "who is this guy", mode="quick"))["id"])
    assert view["status"] == "done"
    queries = searched(rworld)
    assert "A video presenter name" in queries
    assert not any("plot" in q for q in queries)


async def test_an_accurate_video_question_runs_no_evidence_round(env, rworld):
    rworld.resolve_reply = VIDEO_SUBJECT
    await with_tv(env, VIDEO)
    rworld.queries = ["A video presenter name"]
    rworld.replies = [json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "who is this guy", mode="accurate"))["id"])
    texts = [s["text"] for s in view["steps"]]
    assert research.EVIDENCE_STEP not in texts and research.GIVEUP_STEP not in texts


async def test_a_film_keeps_one_planner_query_beside_the_plot_queries(env, rworld):
    rworld.resolve_reply = json.dumps(
        {
            "about_screen": True,
            "question": "Who plays Carter in Stargate SG-1 S05E10 2001?",
            "subject": "Stargate SG-1 S05E10 2001",
            "related": [
                "S04E16 2010",
                "S03E01 Within the Serpent's Grasp",
                "S02E01 The Serpent's Lair",
            ],
        }
    )
    await with_tv(env, SG1)
    rworld.queries = ["Stargate SG-1 Carter actress"]
    rworld.replies = [json.dumps(SG_ANSWER)]
    await finished(env, (await ask(env, "who plays her", mode="accurate"))["id"])
    queries = searched(rworld)
    first_round = queries[: env.cfg.research.accurate_queries]
    assert any(q.startswith("Stargate SG-1 Carter actress") for q in first_round)


def test_a_good_answer_that_says_a_source_cannot_tell_is_not_a_give_up():
    answer = {
        "spoken": "It was built in 1889 for the World's Fair.",
        "blocks": [
            {
                "type": "text",
                "markdown": "Historians cannot determine who drew the first sketch [1].",
            }
        ],
        "document": {"markdown": "Not enough evidence survives about the first sketch."},
    }
    assert not is_giveup(answer)
    assert is_giveup({**answer, "spoken": "The sources do not tell which film this is."})


async def test_a_general_question_with_no_screen_is_written_once(env, monkeypatch):
    world = World(env, monkeypatch)
    good = json.loads(json.dumps(GOOD))
    good["blocks"][0]["markdown"] = "Historians cannot determine who drew it first [1]."
    world.replies = [json.dumps(good)]
    view = await finished(
        env, (await ask(env, "Who designed the Eiffel Tower?", mode="accurate"))["id"]
    )
    assert view["status"] == "done"
    assert research.GIVEUP_STEP not in [s["text"] for s in view["steps"]]
    assert world.kinds().count("write") == 1


async def test_a_quick_question_the_word_gate_puts_on_the_screen_skips_the_resolver(env, rworld):
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(SG_ANSWER)]
    await finished(env, (await ask(env, "who is this", mode="quick"))["id"])
    assert "resolve" not in rworld.kinds()


async def test_a_watch_along_remark_has_no_resolver_no_future_note_and_no_next_episode(env, rworld):
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(SG_ANSWER)]
    accepted = env.svc.research.submit(
        "owner", "will the message be enough", "quick", None, no_future=True, background=True
    )
    await finished(env, int(accepted["id"]))
    assert "resolve" not in rworld.kinds()
    write = rworld.messages_of["write"][1]["content"]
    assert research.ASKS_FUTURE_NOTE not in write
    assert "Next episode" not in write


def test_a_leak_across_a_sentence_boundary_does_not_survive_the_repair():
    # the spoiler's first words end one public sentence and its next words start the next one
    run = "Yes, the warning is enough and the loop breaks."
    reply = {
        "spoken": "In short: yes, the warning is enough. And the loop breaks for good.",
        "blocks": [
            {"type": "text", "markdown": "The setup comes from 2010 [1]."},
            {"type": "spoiler", "warning": "The ending", "markdown": SPOILER},
            {"type": "links", "items": [{"url": _found().sources[0].url}]},
        ],
        "document": {"title": "2001", "markdown": "The setup comes from 2010 [1]."},
    }
    assert run in SPOILER
    ok, problems = validate_answer(
        reply, ResearchConfig(), _found(), SG_QUESTION, strict_document=False, repair_leaks=True
    )
    assert problems == [] and ok is not None
    assert spoiler_leaks(ok, ok["document"], SG_QUESTION) == []
    assert ok["spoken"] == SPOILER_SPOKEN_DEFAULT or "enough" not in ok["spoken"]


TR_QUESTION = "bu filmde mesaj yeterince güçlü mü"
TR_GIVEUP = {
    "spoken": "Kaynaklar bu bölüm hakkında bilgi vermiyor; hangi film olduğunu bilemiyorum.",
    "blocks": [{"type": "text", "markdown": "Kaynaklar bu bölüm hakkında bilgi vermiyor."}],
    "document": {
        "title": "Bilinmiyor",
        "subtitle": "",
        "hero_image": "frame",
        "markdown": "Kaynaklar bu bölüm hakkında bilgi vermiyor.",
    },
}
SG_PAGE = Found([Source("2001 (Stargate SG-1)", PAGE_URL, "", "Stargate SG-1 2001")], {})
RESOLVED_LEAK = (
    "In Stargate SG-1 season 5 episode 10 (2001), is it true the warning is enough and the loop"
    " breaks for good?"
)
VIEWER_WORDS = "will the message stop them repeating"
LEAK_SENTENCE = "The warning is enough and the loop breaks for good [1]."
LEAK_REPLY = {
    "spoken": "The warning is enough and the loop breaks for good.",
    "blocks": [
        {"type": "text", "markdown": LEAK_SENTENCE},
        {"type": "spoiler", "warning": "The ending", "markdown": SPOILER},
        {"type": "links", "items": [{"title": "2001 (Stargate SG-1)", "url": PLOT_URL}]},
    ],
    "document": {
        "title": "The warning in 2001",
        "subtitle": "",
        "hero_image": "frame",
        "markdown": LEAK_SENTENCE,
    },
}


def _public(answer: dict) -> str:
    parts = [answer["spoken"], (answer.get("document") or {}).get("markdown") or ""]
    parts += [
        " ".join(str(v) for v in b.values()) for b in answer["blocks"] if b["type"] != "spoiler"
    ]
    return " ".join(parts)


def test_a_turkish_give_up_and_a_turkish_spoiler_pointer_are_caught():
    assert is_giveup({"spoken": TR_GIVEUP["spoken"]})
    problems = consistency_problems(
        {"spoken": "Kaynaklar bilgi vermiyor.", "blocks": []}, SG_PAGE, ["stargate", "2001"]
    )
    assert research.CONSISTENCY_HEDGE_PROBLEM in problems
    problems = consistency_problems(
        {"spoken": "Cevap spoiler'ın arkasında.", "blocks": []}, SG_PAGE, []
    )
    assert research.CONSISTENCY_SPOILER_PROBLEM in problems


@pytest.mark.parametrize("lang", ["tr", "de", "fr", "es", "it", "pt", "nl"])
def test_the_lines_a_repair_puts_in_are_in_the_answer_language(lang):
    reply = {
        "spoken": LEAK,
        "blocks": [
            {"type": "text", "markdown": "The warning is the hinge of the episode [1]."},
            {"type": "spoiler", "warning": "The treaty is called off", "markdown": SPOILER},
            {"type": "links", "items": [{"url": PAGE_URL}]},
        ],
        "document": {
            "title": "2001",
            "subtitle": "",
            "hero_image": "frame",
            "markdown": "The warning is the hinge of the episode [1].",
        },
    }
    ok, problems = validate_answer(
        reply,
        ResearchConfig(),
        _found(),
        SG_QUESTION,
        strict_document=False,
        repair_leaks=True,
        lang=lang,
    )
    assert problems == [] and ok is not None
    assert ok["spoken"] == research.SPOILER_SPOKEN_DEFAULTS[lang]
    warning = next(b for b in ok["blocks"] if b["type"] == "spoiler")["warning"]
    assert warning == research.SPOILER_WARNING_DEFAULTS[lang]


def test_the_repair_lines_fall_back_to_english():
    assert research.spoiler_spoken_default("xx") == SPOILER_SPOKEN_DEFAULT
    assert research.spoiler_warning_default("xx") == research.SPOILER_WARNING_DEFAULT


def test_the_leak_exemption_uses_the_viewers_own_words():
    reply = {
        "spoken": "The warning is enough and the loop breaks for good.",
        "blocks": [
            {"type": "text", "markdown": LEAK_SENTENCE},
            {"type": "spoiler", "warning": "The ending", "markdown": SPOILER},
            {"type": "links", "items": [{"url": PAGE_URL}]},
        ],
        "document": {
            "title": "2001",
            "subtitle": "",
            "hero_image": "frame",
            "markdown": LEAK_SENTENCE,
        },
    }
    # the resolver's rewrite names the spoiler, so it would exempt the leak; the viewer's words do not
    assert spoiler_leaks(reply, None, RESOLVED_LEAK) == []
    assert spoiler_leaks(reply, None, VIEWER_WORDS) != []
    ok, problems = validate_answer(
        reply,
        ResearchConfig(),
        _found(),
        RESOLVED_LEAK,
        strict_document=False,
        repair_leaks=True,
        known=VIEWER_WORDS,
    )
    assert problems == [] and ok is not None
    assert "loop breaks" not in _public(ok)
    assert any(b["type"] == "spoiler" for b in ok["blocks"])


async def test_a_turkish_give_up_is_searched_again_and_is_not_cached(env, rworld):
    rworld.marker = "never"
    rworld.resolve_reply = json.dumps(RESOLVED)
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(TR_GIVEUP)]
    view = await finished(env, (await ask(env, TR_QUESTION, mode="accurate"))["id"])
    assert view["status"] == "done" and view["answer_lang"] == "tr"
    assert rworld.kinds().count("write") == env.cfg.research.accurate_rounds
    assert [s["text"] for s in view["steps"]].count(research.GIVEUP_STEP) == (
        env.cfg.research.accurate_rounds - 1
    )
    stored = json.loads(
        env.svc.db.one("SELECT answer FROM research_tasks WHERE id=?", [int(view["id"])])["answer"]
    )
    assert stored.get(research.GIVEUP_KEY) is True


async def test_a_leak_the_resolvers_question_would_hide_is_repaired(env, rworld):
    rworld.resolve_reply = json.dumps({**RESOLVED, "question": RESOLVED_LEAK})
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(LEAK_REPLY)]
    rworld.queries = ["Stargate SG-1 2001 episode plot"]
    view = await finished(env, (await ask(env, SG_QUESTION, mode="accurate"))["id"])
    assert view["status"] == "done"
    assert rworld.kinds().count("write") == 2
    answer = view["answer"]
    assert "loop breaks" not in _public(answer)
    assert any(b["type"] == "spoiler" for b in answer["blocks"])


def test_the_episode_name_drops_a_spelled_out_position_and_quotes():
    subject = 'Stargate SG-1, Season 5, Episode 10, "2001"'
    assert research.episode_name(SG1, subject) == "2001"
    assert research.subject_terms(SG1, subject) == ["stargate sg-1", "2001"]
    assert research.plot_queries(SG1, subject, []) == ["Stargate SG-1 2001 episode plot"]


def test_a_youtube_video_gets_no_wider_plot_wiki_or_guide_queries():
    assert research.wider_queries(VIDEO, "A video", []) == ["A video"]


async def test_a_give_up_in_front_of_a_film_the_question_is_not_about_is_not_searched_again(
    env, rworld
):
    rworld.resolve_reply = json.dumps(
        {"about_screen": False, "question": "what is the weather", "subject": "", "related": []}
    )
    rworld.marker = "never"
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(GIVEUP_ANSWER)]
    view = await finished(env, (await ask(env, "what is the weather", mode="accurate"))["id"])
    assert view["status"] == "done"
    assert research.GIVEUP_STEP not in [s["text"] for s in view["steps"]]
    assert rworld.kinds().count("write") == 1


async def test_the_give_up_rounds_search_new_queries_and_stop_when_they_run_out(env, rworld):
    env.cfg.research.accurate_rounds = 3
    rworld.resolve_reply = json.dumps(RESOLVED)
    rworld.marker = "never"
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(GIVEUP_ANSWER)]
    view = await finished(env, (await ask(env, SG_QUESTION, mode="accurate"))["id"])
    assert view["status"] == "done"
    assert [s["text"] for s in view["steps"]].count(research.GIVEUP_STEP) == 2
    assert rworld.kinds().count("write") == 3
    wider = research.wider_queries(SG1, RESOLVED["subject"], RESOLVED["related"])
    queries = searched(rworld)
    # each wider query the planner round did not already search is searched exactly once across the two
    # give-up rounds: the evidence round plus one round (re-searching the whole list each round would
    # search it twice)
    for query in (wider[0], *wider[3:]):
        assert queries.count(query) == 2, query


def test_the_turkish_give_up_forms_the_review_named_are_read():
    for spoken in (
        "Kaynaklarda bu konuda bilgi yok.",
        "Kaynaklar bunu söylemiyor.",
        "Bu kaynaktan bahsetmiyor.",
        "İnternette bilgi bulamadım.",
        "Yeterli bilgi bulunmuyor.",
        "Hangi bölümü kastettiğinizi bilmiyorum.",
        "Dizinin adını söyler misiniz?",
    ):
        assert is_giveup({"spoken": spoken}), spoken


def test_a_good_turkish_answer_is_not_read_as_a_give_up():
    for spoken in (
        "Onun kim olduğu bilinmiyor ama rolü küçük.",
        "Nedenini bilmiyorum ama filmi çok seviyorum.",
        "Bölümü netleştirmek gerekirse yönetmen kendisi açıkladı.",
        "Filmi söylemek gerekirse senaristler yazmış.",
        "Kaynaklar bu konuyu işliyor; bölümün adını söylüyorum.",
        "Film 1999 çıkışlı, yönetmeni David Fincher.",
    ):
        assert not is_giveup({"spoken": spoken}), spoken


def test_the_turkish_give_up_shapes_the_follow_up_named_are_read():
    for spoken in (
        "Kaynaklar bu bilgiyi içermiyor.",
        "Bir şey bulamadım.",
        "Hiçbir şey bulamadım.",
        "Kaynaklar bunu açıklamıyor.",
        "Hangi bölümden bahsettiğinizi bilmiyorum.",
        "Hangi diziyi izliyorsunuz?",
        "Film adını söyleyebilirsiniz mi?",
        "Bölüm adını söylemen gerekiyor.",
    ):
        assert is_giveup({"spoken": spoken}), spoken


def test_a_turkish_fact_is_not_read_as_a_give_up():
    # the subject group takes no bare "ad", "bu" or "konu", and the asked verbs count in their request forms only
    for spoken in (
        "Aschen gezegeninin adı bilinmiyor, ama rolü kısa.",
        "O'Neill bundan kimseye bahsetmiyor.",
        "Filmin adını söyleyen karakter Daniel.",
        "Yönetmen bunu açıklamıyor.",
        "Bölümün adını belirten karakter yok.",
    ):
        assert not is_giveup({"spoken": spoken}), spoken


def test_a_hidden_episode_is_no_spoiler_pointer():
    # "gizli bölüme giriyor" is a bonus scene, not a pointer at a block the answer does not carry
    assert not research.BELOW_SPOILER_RE.search(
        "Film gizli bölüme giriyor ve sonunda her şey çözülür."
    )
    problems = consistency_problems(
        {"spoken": "Film gizli bölüme giriyor.", "blocks": []}, SG_PAGE, []
    )
    assert research.CONSISTENCY_SPOILER_PROBLEM not in problems


def test_the_episode_name_drops_every_position_shape_and_only_the_quotes_around_it():
    for subject in (
        'Stargate SG-1, Season 5, Episode 10, "2001"',
        "Stargate SG-1 S5 E10 '2001'",
        "Stargate SG-1 5. Sezon 10. Bölüm '2001'",
        "Stargate SG-1 Season Five Episode Ten 2001",
    ):
        assert research.episode_name(SG1, subject) == "2001", subject
        assert research.subject_terms(SG1, subject) == ["stargate sg-1", "2001"], subject
    assert research.episode_name(SG1, "Stargate SG-1, Season 5, Episode 10, O'Neill") == "O'Neill"


def test_a_related_episode_named_with_a_plot_word_does_not_hide_the_current_code():
    related = ["Stargate SG-1: The Lost Episode"]
    assert (
        research.with_screen_names(
            "Stargate SG-1 2001 episode plot", "Stargate SG-1", "S05E10", related
        )
        == "Stargate SG-1 2001 episode plot S05E10"
    )
    assert (
        research.with_screen_names("Stargate SG-1 lost plot", "Stargate SG-1", "S05E10", related)
        == "Stargate SG-1 lost plot"
    )


@pytest.mark.parametrize("lang", sorted(research.SPOILER_SPOKEN_DEFAULTS))
def test_the_spoken_repair_line_is_informal_in_every_answer_language(lang):
    line = research.SPOILER_SPOKEN_DEFAULTS[lang].casefold()
    assert not [formal for formal in FORMAL_PRONOUNS if formal in line], lang


def test_the_turkish_spoiler_pointer_forms_are_all_caught():
    for spoken in (
        "Aşağıdaki spoiler bölümünde.",
        "Cevap spoiler içinde.",
        "Bilgi spoiler olarak aşağıda.",
        research.spoiler_spoken_default("tr"),
    ):
        assert research.BELOW_SPOILER_RE.search(spoken), spoken
    problems = consistency_problems({"spoken": "Cevap spoiler içinde.", "blocks": []}, SG_PAGE, [])
    assert research.CONSISTENCY_SPOILER_PROBLEM in problems


async def test_a_spoiler_run_the_viewer_said_in_an_earlier_turn_is_not_a_leak(env, rworld):
    rworld.resolve_reply = json.dumps(RESOLVED)
    rworld.marker = "stargate"
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(SG_ANSWER)]
    said = "the warning is enough and the loop breaks for good right"
    first = await finished(env, (await ask(env, said, mode="accurate"))["id"])
    assert first["status"] == "done"
    rworld.replies = [json.dumps(LEAK_REPLY)]
    second = await finished(
        env, (await ask(env, "is that right", parent_id=int(first["id"]), mode="accurate"))["id"]
    )
    assert second["status"] == "done"
    answer = second["answer"]
    assert "loop breaks" in _public(answer)
    assert any(b["type"] == "spoiler" for b in answer["blocks"])


def test_the_current_episode_code_does_not_join_a_query_about_another_episode():
    related = ["Stargate SG-1: Continuity (2010)"]
    assert (
        research.with_screen_names("Stargate SG-1 2010 plot", "Stargate SG-1", "S05E10", related)
        == "Stargate SG-1 2010 plot"
    )
    assert (
        research.with_screen_names(
            "Stargate SG-1 Carter actress", "Stargate SG-1", "S05E10", related
        )
        == "Stargate SG-1 Carter actress S05E10"
    )
    assert (
        research.with_screen_names("Stargate SG-1 S04E16 2010 plot", "Stargate SG-1", "S05E10", [])
        == "Stargate SG-1 S04E16 2010 plot"
    )


async def test_a_related_episode_query_is_searched_without_the_current_code(env, rworld):
    rworld.resolve_reply = json.dumps(RESOLVED)
    rworld.queries = ["Stargate SG-1 2010 plot"]
    rworld.replies = [json.dumps(SG_ANSWER)]
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, SG_QUESTION, mode="accurate"))["id"])
    assert view["status"] == "done"
    queries = searched(rworld)
    assert "Stargate SG-1 2010 plot" in queries
    assert not any("S05E10" in q for q in queries)
