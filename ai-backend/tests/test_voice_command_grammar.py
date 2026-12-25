"""UTB-1104 A1 (card UTB-2400): the English voice command grammar.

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
