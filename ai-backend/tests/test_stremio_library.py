"""The daily loop of the Stremio library: an episode-list failure must not stop the Stremio refresh."""

from __future__ import annotations

import sqlite3

import pytest

from tests.test_stremio import Library
from tests.test_stremio_routes import connect, mixed_library
from utubot import secretstore as ss
from utubot.stremio_library import FilmsLibrary

KEY = ss.new_master_key()


@pytest.fixture
def cfg(cfg, monkeypatch):
    monkeypatch.setenv(cfg.security.secrets_key_env, KEY)
    return cfg


class StopLoop(Exception):
    pass


async def test_a_failed_episode_pass_does_not_stop_the_stremio_refresh(env, monkeypatch):
    await connect(env)
    library = Library(mixed_library())
    env.svc.stremio_transport = library.transport()
    keeper = FilmsLibrary(env.svc)
    sleeps = []

    # Neutralise taste so its debounced recompute and shutdown do not consume the patched asyncio.sleep.
    monkeypatch.setattr(env.svc.taste, "mark", lambda user: False)

    async def noop_close():
        pass

    monkeypatch.setattr(env.svc.taste, "close", noop_close)

    def boom(*args, **kwargs):
        raise sqlite3.OperationalError("database or disk is full")

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 1:
            env.svc.db.execute("UPDATE films_library SET synced_at=0")
            library.seen = None
            return
        raise StopLoop

    monkeypatch.setattr(env.svc.film_episodes, "refresh_due", boom)
    monkeypatch.setattr("utubot.stremio_library.asyncio.sleep", fake_sleep)

    with pytest.raises(StopLoop):
        await keeper.run()

    assert len(sleeps) == 2
    assert library.seen is not None
    assert (
        env.svc.db.one("SELECT synced_at FROM films_library WHERE user=?", ["owner"])["synced_at"]
        > 0
    )
