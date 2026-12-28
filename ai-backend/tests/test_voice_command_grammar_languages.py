"""UTB-1104 A1 step A1b (card UTB-2803): the same voice command grammar in Turkish and in Dutch.

One table of spoken commands per language, one table of questions that must stay `None`, and one
cross-language table: the same command said in English, Turkish and Dutch gives the same action and
the same arguments. The words live in `voice_phrases/<language>.toml`, the rules in
`voice_commands.py`; these tests call no model and touch no network.
"""

from __future__ import annotations

import pathlib
import tomllib

import pytest

from utubot import voice_commands
from utubot.voice_commands import ACTIONS, MAX_SEEK_S, Command, load_phrases, parse_command

LANGUAGES = ("en", "tr", "nl")

# (English, Turkish, Dutch) saying one command, and what all three must give.
PARITY = [
    (("play", "oynat", "speel"), "play", {}, False),
    (("pause", "duraklat", "pauzeer"), "pause", {}, False),
    (("resume", "devam et", "hervatten"), "resume", {}, False),
    (("restart", "yeniden başlat", "herstart"), "restart", {}, False),
    (("stop", "durdur", "stop"), "stop", {}, False),
    (("next episode", "sonraki bölüm", "volgende aflevering"), "next_episode", {}, False),
    (("previous episode", "önceki bölüm", "vorige aflevering"), "previous_episode", {}, False),
    (("next part", "sonraki sahne", "volgende deel"), "next_part", {}, False),
    (("previous part", "önceki sahne", "vorige deel"), "previous_part", {}, False),
    (("back", "geri", "terug"), "back", {}, False),
    (("home", "ana ekran", "hoofdmenu"), "home", {}, False),
    (("subtitles", "altyazılar", "ondertitels"), "subtitles", {}, False),
    (("what's playing", "ne oynuyor", "wat speelt er"), "whats_playing", {}, False),
    (
        ("skip 30 seconds", "30 saniye ileri git", "30 seconden vooruit"),
        "seek",
        {"by_s": 30},
        False,
    ),
    (
        ("rewind 15 seconds", "15 saniye geri sar", "15 seconden achteruit"),
        "seek",
        {"by_s": -15},
        False,
    ),
    (
        ("go forward 2 minutes", "2 dakika ileri git", "2 minuten vooruit"),
        "seek",
        {"by_s": 120},
        False,
    ),
    (
        ("search for stargate", "stargate ara", "zoek naar stargate"),
        "search",
        {"query": "stargate", "scope": "all"},
        False,
    ),
    (
        ("search films for Dune", "filmler dune ara", "zoek films naar Dune"),
        "search",
        {"query": "dune", "scope": "films"},
        False,
    ),
    (
        ("search for Dune on YouTube", "youtube dune ara", "zoek Dune op YouTube"),
        "search",
        {"query": "dune", "scope": "youtube"},
        False,
    ),
    (("open Dune", "dune aç", "open Dune"), "open_title", {"title": "dune"}, True),
    (
        ("open the series The Expanse", "the expanse aç", "open de serie The Expanse"),
        "open_title",
        {"title": "the expanse"},
        True,
    ),
    (("hey jarvis, pause", "hey jarvis duraklat", "hey jarvis pauzeer"), "pause", {}, False),
]

# (spoken text, action, args, confirm) per language: the wake word, the politeness, the seek family
# with digits and with words and at the clamp, the search family and the open family.
COMMANDS = {
    "tr": [
        ("çal", "play", {}, False),
        ("videoyu oynat", "play", {}, False),
        ("ok jarvis duraklat", "pause", {}, False),
        ("beklet", "pause", {}, False),
        ("devam", "resume", {}, False),
        ("kaldığın yerden devam et", "resume", {}, False),
        ("baştan başlat", "restart", {}, False),
        ("tekrar oynat", "restart", {}, False),
        ("oynatmayı durdur", "stop", {}, False),
        ("bitir", "stop", {}, False),
        ("sonraki bölüm", "next_episode", {}, False),
        ("sonraki bölüme geç", "next_episode", {}, False),
        ("önceki bölüm", "previous_episode", {}, False),
        ("önceki bölüme geç", "previous_episode", {}, False),
        ("sonraki sahne", "next_part", {}, False),
        ("sonraki sahneye geç", "next_part", {}, False),
        ("önceki sahne", "previous_part", {}, False),
        ("önceki sahneye dön", "previous_part", {}, False),
        ("geri git", "back", {}, False),
        ("önceki ekran", "back", {}, False),
        ("ana menü", "home", {}, False),
        ("eve git", "home", {}, False),
        ("altyazıları kapat", "subtitles", {}, False),
        ("altyazı aç", "subtitles", {}, False),
        ("şu an ne var", "whats_playing", {}, False),
        ("ne oynuyor", "whats_playing", {}, False),
        ("5 dakika ileri", "seek", {"by_s": 300}, False),
        ("otuz saniye geri sar", "seek", {"by_s": -30}, False),
        ("yüz saniye ileri git", "seek", {"by_s": 100}, False),
        ("100000 saniye ileri", "seek", {"by_s": MAX_SEEK_S}, False),
        ("dune için ara", "search", {"query": "dune", "scope": "all"}, False),
        ("dizi the expanse ara", "search", {"query": "the expanse", "scope": "films"}, False),
        ("hepsi için dune ara", "search", {"query": "dune", "scope": "all"}, False),
        ("youtube dune ara", "search", {"query": "dune", "scope": "youtube"}, False),
        ("stargate göster", "open_title", {"title": "stargate"}, True),
        ("arrival aç", "open_title", {"title": "arrival"}, True),
    ],
    "nl": [
        ("speel maar", "play", {}, False),
        ("video afspelen", "play", {}, False),
        ("pauzeer even", "pause", {}, False),
        ("onderbreken", "pause", {}, False),
        ("ga verder", "resume", {}, False),
        ("doorgaan", "resume", {}, False),
        ("vanaf het begin", "restart", {}, False),
        ("opnieuw beginnen", "restart", {}, False),
        ("beëindig", "stop", {}, False),
        ("stop de video", "stop", {}, False),
        ("volgende aflevering", "next_episode", {}, False),
        ("ga naar de volgende aflevering", "next_episode", {}, False),
        ("vorige aflevering", "previous_episode", {}, False),
        ("de vorige aflevering", "previous_episode", {}, False),
        ("volgende deel", "next_part", {}, False),
        ("spring naar het volgende deel", "next_part", {}, False),
        ("vorige scène", "previous_part", {}, False),
        ("ga terug naar het vorige deel", "previous_part", {}, False),
        ("ga terug", "back", {}, False),
        ("vorige scherm", "back", {}, False),
        ("hoofdscherm", "home", {}, False),
        ("naar home", "home", {}, False),
        ("zet de ondertitels aan", "subtitles", {}, False),
        ("ondertitels uit", "subtitles", {}, False),
        ("wat is dit", "whats_playing", {}, False),
        ("wat spelen we", "whats_playing", {}, False),
        ("spring 5 minuten achteruit", "seek", {"by_s": -300}, False),
        ("20 seconden terug", "seek", {"by_s": -20}, False),
        ("dertig seconden vooruit", "seek", {"by_s": 30}, False),
        ("spring vooruit 99999 seconden", "seek", {"by_s": MAX_SEEK_S}, False),
        ("zoek stargate", "search", {"query": "stargate", "scope": "all"}, False),
        (
            "zoek serie naar The Expanse",
            "search",
            {"query": "the expanse", "scope": "films"},
            False,
        ),
        ("zoek alles naar Dune", "search", {"query": "dune", "scope": "all"}, False),
        ("zoek Dune op YouTube", "search", {"query": "dune", "scope": "youtube"}, False),
        ("kijk naar Stargate", "open_title", {"title": "stargate"}, True),
        ("speel de film Inception", "open_title", {"title": "inception"}, True),
        ("open de serie The Expanse", "open_title", {"title": "the expanse"}, True),
    ],
}

# A question, a chat line or a text that is not a command: all of these stay with the model.
QUESTIONS = {
    "tr": [
        "bu film iyi mi",
        "neyi oynuyorsun",
        "kim geldi",
        "nerede",
        "neden durdu",
        "nasıl çalışıyor",
        "hangi bölüm",
        "kaç dakika",
        "oynatma",
        "ara",
        "aç",
        "30 saniye",
        "dune hakkında ne düşünüyorsun",
        "https://utubot.example.com/watch?v=abc",
        "192.168.1.1",
        "tamam",
        "",
    ],
    "nl": [
        "wie is die actor",
        "waarom stopte dit",
        "hoe werkt dit",
        "waar gaat dit over",
        "kun je dit pauzeren",
        "ik zie de film niet",
        "vertel me over Dune",
        "zoek",
        "open",
        "30 seconden",
        "https://utubot.example.com/watch?v=abc",
        "www.imdb.com/title/tt0000000",
        "alstublieft",
        "",
    ],
}


@pytest.mark.parametrize(("texts", "action", "args", "confirm"), PARITY)
def test_the_same_command_in_three_languages_gives_one_action(texts, action, args, confirm):
    for language, text in zip(LANGUAGES, texts, strict=True):
        assert parse_command(text, language) == Command(
            action=action, args=args, confirm=confirm
        ), (language, text)


@pytest.mark.parametrize(("text", "action", "args", "confirm"), COMMANDS["tr"])
def test_a_turkish_spoken_command_becomes_its_action(text, action, args, confirm):
    assert parse_command(text, "tr") == Command(action=action, args=args, confirm=confirm)


@pytest.mark.parametrize(("text", "action", "args", "confirm"), COMMANDS["nl"])
def test_a_dutch_spoken_command_becomes_its_action(text, action, args, confirm):
    assert parse_command(text, "nl") == Command(action=action, args=args, confirm=confirm)


@pytest.mark.parametrize("language", ("tr", "nl"))
def test_every_action_of_the_grammar_is_used_at_least_twice(language):
    seen = [action for _, action, _, _ in COMMANDS[language]]
    assert len(seen) >= 20, language
    for action in ACTIONS:
        if action in ("search", "open_title"):
            continue
        assert seen.count(action) >= 2, (language, action)


@pytest.mark.parametrize("text", QUESTIONS["tr"])
def test_a_turkish_question_or_chat_line_is_not_a_command(text):
    assert parse_command(text, "tr") is None


@pytest.mark.parametrize("text", QUESTIONS["nl"])
def test_a_dutch_question_or_chat_line_is_not_a_command(text):
    assert parse_command(text, "nl") is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_phrase_file_of_a_language_holds_the_same_shape(language):
    path = pathlib.Path(voice_commands.__file__).parent / "voice_phrases" / f"{language}.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert data["language"] == language
    for key in ("wake", "fillers", "question_words", "phrases", "numbers", "units"):
        assert data[key], (language, key)
    for section in ("question", "seek", "search", "open_title"):
        assert data[section], (language, section)
    for key in ("forward", "backward", "gap"):
        assert key in data["seek"], (language, key)
    for key in ("verbs", "rows", "link", "empty", "on"):
        assert key in data["search"], (language, key)
    for key in ("verbs", "lead", "kinds"):
        assert key in data["open_title"], (language, key)
    assert isinstance(data["verb_last"], bool)


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_language_names_the_same_actions(language):
    actions = set(load_phrases(language).exact.values())
    assert actions == set(load_phrases("en").exact.values()), language
    # The two families that carry an argument are read by their rules, never as a whole phrase.
    assert "search" not in actions and "open_title" not in actions


def test_a_turkish_question_particle_makes_a_question_wherever_it_stands():
    for text in ("bu film iyi mi", "dune iyi midir", "oynat mı", "geri mi gidiyoruz"):
        assert parse_command(text, "tr") is None
    assert parse_command("duraklat", "tr") == Command(action="pause", args={}, confirm=False)


def test_a_phrase_file_that_names_no_scope_or_no_phrase_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(voice_commands, "PHRASES_DIR", tmp_path)
    good = (pathlib.Path(voice_commands.__file__).parent / "voice_phrases" / "en.toml").read_text(
        encoding="utf-8"
    )
    (tmp_path / "zz.toml").write_text(good.replace("[phrases]", "[phrase]", 1), encoding="utf-8")
    with pytest.raises(ValueError):
        load_phrases("zz")
    (tmp_path / "zz.toml").write_text(
        good.replace('series = "films"', 'series = "movie"', 1), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        load_phrases("zz")


def test_the_three_phrase_files_are_the_only_ones():
    directory = pathlib.Path(voice_commands.__file__).parent / "voice_phrases"
    assert sorted(path.name for path in directory.glob("*.toml")) == [
        "en.toml",
        "nl.toml",
        "tr.toml",
    ]
