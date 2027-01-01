def test_server_keep_alive_outlasts_the_tv_client_pool():
    from utubot.config import ServerConfig

    assert ServerConfig().keep_alive_s > 30


def test_playback_example_matches_defaults():
    import tomllib
    from pathlib import Path

    from utubot.config import PlaybackConfig

    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    section = tomllib.loads(example.read_text())["playback"]
    defaults = PlaybackConfig().model_dump()
    assert set(section) == set(defaults)
    for key, value in section.items():
        assert defaults[key] == value, key


def test_cast_example_documents_every_key():
    from pathlib import Path

    from utubot.config import CastConfig

    text = (Path(__file__).resolve().parents[1] / "config.example.toml").read_text()
    for name in CastConfig.model_fields:
        assert f"# {name} =" in text, name


def test_briefing_example_matches_defaults():
    import tomllib
    from pathlib import Path

    from utubot.config import BriefingConfig

    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    section = tomllib.loads(example.read_text())["briefing"]
    defaults = BriefingConfig().model_dump()
    assert set(section) == set(defaults)
    for key, value in section.items():
        assert defaults[key] == value, key
