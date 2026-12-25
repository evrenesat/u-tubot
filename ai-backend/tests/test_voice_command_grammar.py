"""UTB-1104 A1 (card UTB-2400) and UTB-1104-2: the voice command grammar in English, Turkish and Dutch.

A spoken command in, a `Command` out; a question, a chat line, an address or a text too long to be
a command stays `None` and reaches the model as today. No model is imported or called here.
"""

from __future__ import annotations

import ast
import pathlib
import sys

import pytest

from utubot import voice_commands
from utubot.voice_commands import (
    ACTIONS,
    MAX_ARG_CHARS,
    MAX_SEEK_S,
    Command,
    load_phrases,
    parse_command,
)

# (spoken text, action, args, confirm). Every action of `ACTIONS` appears at least twice; the seek
# rows cover digits and words, both directions and the clamp; the search rows every scope.
COMMANDS = [
    ("play", "play", {}, False),
    ("play it", "play", {}, False),
    ("hey jarvis, play", "play", {}, False),
    ("play the video.", "play", {}, False),
    ("start playing", "play", {}, False),
    ("pause", "pause", {}, False),
    ("please pause", "pause", {}, False),
    ("pause it", "pause", {}, False),
    ("hey jarvis pause", "pause", {}, False),
    ("resume", "resume", {}, False),
    ("continue", "resume", {}, False),
    ("could you resume", "resume", {}, False),
    ("skip 30 seconds", "seek", {"by_s": 30}, False),
    ("forward 10 seconds", "seek", {"by_s": 10}, False),
    ("go forward 2 minutes", "seek", {"by_s": 120}, False),
    ("fast forward 5 minutes", "seek", {"by_s": 300}, False),
    ("skip ahead 45 seconds", "seek", {"by_s": 45}, False),
    ("jump forward one minute", "seek", {"by_s": 60}, False),
    ("go forward thirty seconds", "seek", {"by_s": 30}, False),
    ("rewind 15 seconds", "seek", {"by_s": -15}, False),
    ("go back 30 seconds", "seek", {"by_s": -30}, False),
    ("back 2 minutes", "seek", {"by_s": -120}, False),
    ("skip back ten seconds", "seek", {"by_s": -10}, False),
    ("jump back 20 seconds", "seek", {"by_s": -20}, False),
    ("rewind one minute", "seek", {"by_s": -60}, False),
    ("skip 100000 seconds", "seek", {"by_s": MAX_SEEK_S}, False),
    ("rewind 99999 minutes", "seek", {"by_s": -MAX_SEEK_S}, False),
    ("restart", "restart", {}, False),
    ("start over", "restart", {}, False),
    ("hey jarvis, start over please", "restart", {}, False),
    ("stop", "stop", {}, False),
    ("stop playback", "stop", {}, False),
    ("please stop", "stop", {}, False),
    ("next episode", "next_episode", {}, False),
    ("play next episode", "next_episode", {}, False),
    ("skip to next episode", "next_episode", {}, False),
    ("play the next episode", "next_episode", {}, False),
    ("previous episode", "previous_episode", {}, False),
    ("last episode", "previous_episode", {}, False),
    ("play previous episode", "previous_episode", {}, False),
    ("next part", "next_part", {}, False),
    ("play next part", "next_part", {}, False),
    ("next chapter", "next_part", {}, False),
    ("previous part", "previous_part", {}, False),
    ("previous scene", "previous_part", {}, False),
    ("search for stargate", "search", {"query": "stargate", "scope": "all"}, False),
    ("search dune", "search", {"query": "dune", "scope": "all"}, False),
    ("search films for Dune", "search", {"query": "dune", "scope": "films"}, False),
    ("hey jarvis, search films for Dune", "search", {"query": "dune", "scope": "films"}, False),
    ("search for Dune on YouTube", "search", {"query": "dune", "scope": "youtube"}, False),
    ("search series for The Expanse", "search", {"query": "the expanse", "scope": "films"}, False),
    ("search movies for Inception", "search", {"query": "inception", "scope": "films"}, False),
    ("search youtube for cat videos", "search", {"query": "cat videos", "scope": "youtube"}, False),
    ("search everything for Dune", "search", {"query": "dune", "scope": "all"}, False),
    ("can you search for Stargate", "search", {"query": "stargate", "scope": "all"}, False),
    ("open Dune", "open_title", {"title": "dune"}, True),
    ("open the series The Expanse", "open_title", {"title": "the expanse"}, True),
    ("play Stargate", "open_title", {"title": "stargate"}, True),
    ("open movie Inception", "open_title", {"title": "inception"}, True),
    ("hey jarvis, open the film Arrival.", "open_title", {"title": "arrival"}, True),
    ("open series Breaking Bad", "open_title", {"title": "breaking bad"}, True),
    ("back", "back", {}, False),
    ("go back", "back", {}, False),
    ("hey jarvis go back", "back", {}, False),
    ("home", "home", {}, False),
    ("go home", "home", {}, False),
    ("subtitles", "subtitles", {}, False),
    ("toggle subtitles", "subtitles", {}, False),
    ("turn subtitles on", "subtitles", {}, False),
    ("turn captions off", "subtitles", {}, False),
    ("what's playing", "whats_playing", {}, False),
    ("what is playing", "whats_playing", {}, False),
    ("hey jarvis what is playing", "whats_playing", {}, False),
    ("what are we watching", "whats_playing", {}, False),
]

# A question, a chat line or a text that is not a command: all of these stay with the model.
QUESTIONS = [
    "what happened to him",
    "who is that actor",
    "why did she leave",
    "play the part again where he laughs",
    "tell me about Dune",
    "where was this filmed",
    "when did this come out",
    "how does this work",
    "is this story true",
    "are they friends",
    "did he say that",
    "does she know",
    "which one is better",
    "how many episodes are there",
    "what is the name of this song",
    "who wrote this",
    "where can I watch this",
    "why is he wearing that",
    "what does the button do",
    "can you explain the ending",
    "the weather",
    "um",
    "",
    "   ",
    "hey jarvis",
    "please",
    "hello",
    "thanks",
    "https://example.com/watch?v=abc",
    "www.imdb.com/title/tt0000000",
    "192.168.1.1",
    "search",
    "open",
    "go back to the part where he laughs at the joke",
    "skip",
    "volume up",
    "summarize this video",
    "make a cut of the chase scene",
    "what's his name",
    "how's the weather",
    "do you like this movie",
    "play the long title with many words in it indeed yes",
]


@pytest.mark.parametrize(("text", "action", "args", "confirm"), COMMANDS)
def test_a_spoken_command_becomes_its_action(text, action, args, confirm):
    assert parse_command(text) == Command(action=action, args=args, confirm=confirm)


@pytest.mark.parametrize("text", QUESTIONS)
def test_a_question_or_a_chat_line_is_not_a_command(text):
    assert parse_command(text) is None


def test_every_action_of_the_grammar_is_used_at_least_twice():
    seen = [action for _, action, _, _ in COMMANDS]
    assert set(seen) == set(ACTIONS)
    for action in ACTIONS:
        assert seen.count(action) >= 2, action


def test_the_table_is_long_enough():
    assert len(COMMANDS) >= 60
    assert len(QUESTIONS) >= 30


def test_a_text_over_the_argument_limit_is_not_a_command():
    assert parse_command("search for " + "dune " * (MAX_ARG_CHARS // 5 + 10)) is None
    assert parse_command("play " + "x" * (MAX_ARG_CHARS + 1)) is None


def test_an_address_is_never_a_command():
    for text in ("search for https://utubot.example.com", "open www.imdb.com", "play 10.0.0.1"):
        assert parse_command(text) is None


def test_the_phrase_file_ships_inside_the_package():
    path = pathlib.Path(voice_commands.__file__).parent / "voice_phrases" / "en.toml"
    assert path.is_file()
    assert load_phrases("en").exact


# UTB-1104-2: the same grammar in Turkish and Dutch. Every action of `ACTIONS` appears at least
# once in each table; the questions must stay `None`.
TR_COMMANDS = [
    ("oynat", "play", {}, False),
    ("başlat", "play", {}, False),
    ("videoyu başlat", "play", {}, False),
    ("duraklat", "pause", {}, False),
    ("beklet", "pause", {}, False),
    ("lütfen duraklat", "pause", {}, False),
    ("devam et", "resume", {}, False),
    ("kaldığın yerden devam et", "resume", {}, False),
    ("10 saniye ileri", "seek", {"by_s": 10}, False),
    ("30 saniye geri sar", "seek", {"by_s": -30}, False),
    ("atla 30 saniye", "seek", {"by_s": 30}, False),
    ("yirmi saniye ileri", "seek", {"by_s": 20}, False),
    ("5 dakika ileri", "seek", {"by_s": 300}, False),
    ("yeniden başlat", "restart", {}, False),
    ("baştan başlat", "restart", {}, False),
    ("durdur", "stop", {}, False),
    ("bitir", "stop", {}, False),
    ("sonraki bölüm", "next_episode", {}, False),
    ("bir sonraki bölüm", "next_episode", {}, False),
    ("önceki bölüm", "previous_episode", {}, False),
    ("önceki bölüme geç", "previous_episode", {}, False),
    ("sonraki sahne", "next_part", {}, False),
    ("sonraki parça", "next_part", {}, False),
    ("önceki sahne", "previous_part", {}, False),
    ("önceki parça", "previous_part", {}, False),
    ("ara dune", "search", {"query": "dune", "scope": "all"}, False),
    ("ara filmler için dune", "search", {"query": "dune", "scope": "films"}, False),
    ("bul stargate", "search", {"query": "stargate", "scope": "all"}, False),
    ("ara hepsi için dune", "search", {"query": "dune", "scope": "all"}, False),
    ("aç stargate", "open_title", {"title": "stargate"}, True),
    ("oynat dune", "open_title", {"title": "dune"}, True),
    ("göster film arrival", "open_title", {"title": "arrival"}, True),
    ("göster dizi arrival", "open_title", {"title": "arrival"}, True),
    ("geri git", "back", {}, False),
    ("geri", "back", {}, False),
    ("önceki ekran", "back", {}, False),
    ("ana sayfa", "home", {}, False),
    ("ana menü", "home", {}, False),
    ("eve git", "home", {}, False),
    ("altyazıyı aç", "subtitles", {}, False),
    ("altyazıları kapat", "subtitles", {}, False),
    ("altyazı", "subtitles", {}, False),
    ("ne oynuyor", "whats_playing", {}, False),
    ("şu an ne var", "whats_playing", {}, False),
    ("hey jarvis duraklat", "pause", {}, False),
]

TR_QUESTIONS = [
    "bu oyuncu kim",
    "ne oldu",
    "kim bu adam",
    "nerede çekildi",
    "neden ayrıldı",
    "nasıl çalışıyor",
    "hangi daha iyi",
    "kaç bölüm var",
    "ne zaman çıktı",
    "niye ağlıyor",
    "o kimdi",
    "bu film gerçek mi",
    "ne kadar sürüyor",
    "merhaba",
    "teşekkürler",
    "hava durumu",
    "ara",
    "aç",
    "dune",
    "iyi akşamlar",
]

NL_COMMANDS = [
    ("speel", "play", {}, False),
    ("afspelen", "play", {}, False),
    ("video afspelen", "play", {}, False),
    ("pauzeer", "pause", {}, False),
    ("pauzeer even", "pause", {}, False),
    ("alstublieft pauzeer", "pause", {}, False),
    ("ga verder", "resume", {}, False),
    ("hervatten", "resume", {}, False),
    ("doorgaan", "resume", {}, False),
    ("10 seconden vooruit", "seek", {"by_s": 10}, False),
    ("30 seconden terug", "seek", {"by_s": -30}, False),
    ("spring 5 minuten vooruit", "seek", {"by_s": 300}, False),
    ("dertig seconden terug", "seek", {"by_s": -30}, False),
    ("een minuut vooruit", "seek", {"by_s": 60}, False),
    ("herstart", "restart", {}, False),
    ("opnieuw beginnen", "restart", {}, False),
    ("vanaf het begin", "restart", {}, False),
    ("stop", "stop", {}, False),
    ("beëindig", "stop", {}, False),
    ("volgende aflevering", "next_episode", {}, False),
    ("speel volgende aflevering", "next_episode", {}, False),
    ("vorige aflevering", "previous_episode", {}, False),
    ("terug naar vorige aflevering", "previous_episode", {}, False),
    ("volgende scène", "next_part", {}, False),
    ("volgende deel", "next_part", {}, False),
    ("vorige scène", "previous_part", {}, False),
    ("vorige deel", "previous_part", {}, False),
    ("zoek stargate", "search", {"query": "stargate", "scope": "all"}, False),
    ("zoek naar dune", "search", {"query": "dune", "scope": "all"}, False),
    ("zoek films voor dune", "search", {"query": "dune", "scope": "films"}, False),
    ("zoek dune op youtube", "search", {"query": "dune", "scope": "youtube"}, False),
    ("open stargate", "open_title", {"title": "stargate"}, True),
    ("speel de film dune", "open_title", {"title": "dune"}, True),
    ("bekijk inception", "open_title", {"title": "inception"}, True),
    ("ga terug", "back", {}, False),
    ("terug", "back", {}, False),
    ("vorige scherm", "back", {}, False),
    ("ga naar home", "home", {}, False),
    ("hoofdmenu", "home", {}, False),
    ("naar home", "home", {}, False),
    ("ondertitels aan", "subtitles", {}, False),
    ("zet ondertitels uit", "subtitles", {}, False),
    ("ondertitels", "subtitles", {}, False),
    ("wat speelt er", "whats_playing", {}, False),
    ("wat is er te zien", "whats_playing", {}, False),
    ("hey jarvis speel", "play", {}, False),
]

NL_QUESTIONS = [
    "wie is die acteur",
    "wat gebeurde er",
    "waar is dit gefilmd",
    "wanneer komt dit uit",
    "waarom is hij boos",
    "hoe werkt dit",
    "welke is beter",
    "is dit waar",
    "heeft zij dat gezegd",
    "kan jij dit uitleggen",
    "wat is zijn naam",
    "hoeveel episodes zijn er",
    "het weer",
    "hallo",
    "bedankt",
    "zoek",
    "open",
    "de film",
    "zijn we op de film",
]


@pytest.mark.parametrize(("text", "action", "args", "confirm"), TR_COMMANDS)
def test_a_spoken_turkish_command_becomes_its_action(text, action, args, confirm):
    assert parse_command(text, "tr") == Command(action=action, args=args, confirm=confirm)


@pytest.mark.parametrize("text", TR_QUESTIONS)
def test_a_turkish_question_or_chat_line_is_not_a_command(text):
    assert parse_command(text, "tr") is None


@pytest.mark.parametrize(("text", "action", "args", "confirm"), NL_COMMANDS)
def test_a_spoken_dutch_command_becomes_its_action(text, action, args, confirm):
    assert parse_command(text, "nl") == Command(action=action, args=args, confirm=confirm)


@pytest.mark.parametrize("text", NL_QUESTIONS)
def test_a_dutch_question_or_chat_line_is_not_a_command(text):
    assert parse_command(text, "nl") is None


@pytest.mark.parametrize(
    ("language", "commands", "questions"),
    (("tr", TR_COMMANDS, TR_QUESTIONS), ("nl", NL_COMMANDS, NL_QUESTIONS)),
)
def test_the_new_language_tables_cover_every_action(language, commands, questions):
    assert len(commands) >= 40
    assert len(questions) >= 15
    seen = [action for _, action, _, _ in commands]
    assert set(seen) == set(ACTIONS)


def test_turkish_dotless_i_is_normalised():
    # "İ" casefolds to "i" plus a combining dot and "I" to "i"; for tr both are put in place first,
    # so every capitalisation of "ileri" matches the same command.
    want = Command(action="seek", args={"by_s": 10}, confirm=False)
    assert parse_command("10 saniye ileri", "tr") == want
    assert parse_command("10 saniye İleri", "tr") == want
    assert parse_command("10 saniye İLERİ", "tr") == want


def test_the_phrase_files_of_the_three_languages_ship_inside_the_package():
    directory = pathlib.Path(voice_commands.__file__).parent / "voice_phrases"
    for language in ("en", "tr", "nl"):
        assert (directory / f"{language}.toml").is_file()
        assert load_phrases(language).exact


def test_an_unknown_language_is_refused():
    for language in ("xx", "", "en/../en", "../en"):
        with pytest.raises(ValueError):
            parse_command("pause", language)


def test_the_phrase_set_is_read_once_per_language():
    assert load_phrases("en") is load_phrases("en")


def test_no_model_is_imported_or_called():
    source = pathlib.Path(voice_commands.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert not any(name.split(".")[0] == "utubot" for name in imported), imported
    assert imported <= set(sys.stdlib_module_names), imported


def test_parsing_is_pure():
    first = parse_command("search for Dune")
    assert first == parse_command("search for Dune")
    first.args["query"] = "changed"
    assert parse_command("search for Dune").args["query"] == "dune"
