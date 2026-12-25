"""A film release for the Watched build: one guarded download into a bounded server cache.

The TV hands the server its stream address for one job (it can carry the Real-Debrid key); the
address lives in memory only and never reaches a log line, an event or an exception message. The
file is stored under the release id, so a second preset of the same film does not download it
again, and the cache is kept inside `film_cache_bytes` and `film_cache_hours`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from ..browser_headers import browser_headers
from ..config import Config
from ..urlguard import (
    RD_PROXY_INVALID,
    RD_PROXY_UNREACHABLE,
    RdProxyInvalid,
    RdProxyUnreachable,
    UrlRejected,
    guarded_get,
)

log = logging.getLogger("utubot.watch")

CACHE_DIR = "film_watch"
PART_SUFFIX = ".part"
FILE_SUFFIX = ".film"
CHUNK_BYTES = 1 << 20
HTTP_OK = 200
STALE_PART_S = 3600.0
HOUR_S = 3600.0
DOWNLOAD_FAILED = "The server could not download the film from the stream the TV gave it."
STREAM_REFUSED = "The stream address was refused; open the film again and ask again."
TOO_BIG = "The film file is larger than the server allows for Watch it."
NO_ROOM = "The disk has too little free space to download the film for Watch it."


class FilmDownloadError(Exception):
    """A download that failed; the message is safe to show (no address in it)."""


def cache_dir(cfg: Config) -> Path:
    return cfg.media_dir / CACHE_DIR


def synthetic_sha(video_id: str) -> str:
    """The release id stands in for a content hash: the file of a release does not change."""
    return hashlib.sha256(f"film|{video_id}".encode()).hexdigest()


def cached_file(cfg: Config, video_id: str) -> Path:
    return cache_dir(cfg) / f"{video_id}{FILE_SUFFIX}"


def clean_cache(cfg: Config, keep: Path | None = None) -> None:
    """Drop stale partial files and files past their age, then the oldest until the cap holds."""
    watched = cfg.cuts.watched
    directory = cache_dir(cfg)
    if not directory.is_dir():
        return
    now = time.time()
    files: list[tuple[float, int, Path]] = []
    for path in directory.iterdir():
        try:
            stat = path.stat()
        except OSError:
            continue
        if path == keep:
            continue
        stale_part = path.name.endswith(PART_SUFFIX) and now - stat.st_mtime > STALE_PART_S
        expired = (
            path.name.endswith(FILE_SUFFIX)
            and now - stat.st_mtime > watched.film_cache_hours * HOUR_S
        )
        if stale_part or expired:
            path.unlink(missing_ok=True)
        elif path.name.endswith(FILE_SUFFIX):
            files.append((stat.st_mtime, stat.st_size, path))
    kept_size = keep.stat().st_size if keep is not None and keep.exists() else 0
    total = kept_size + sum(size for _m, size, _p in files)
    for _mtime, size, path in sorted(files):
        if total <= watched.film_cache_bytes:
            break
        path.unlink(missing_ok=True)
        total -= size


def _free(path: Path) -> int:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0


async def download_film(
    cfg: Config,
    video_id: str,
    stream_url: str,
    expected_size: int,
    progress: Callable[[float], None],
) -> dict[str, Any]:
    """The cached file of this release, downloading it first when missing.

    Returns an archive-like entry `{sha256, size, film_file}`. `progress` gets the downloaded share
    (0 to 1) when the size is known. Every failure is a `FilmDownloadError` with a fixed message.
    """
    watched = cfg.cuts.watched
    directory = cache_dir(cfg)
    directory.mkdir(parents=True, exist_ok=True)
    target = cached_file(cfg, video_id)
    entry = {"sha256": synthetic_sha(video_id), "film_file": target}
    if target.is_file() and target.stat().st_size > 0:
        os.utime(target)
        progress(1.0)
        entry["size"] = target.stat().st_size
        return entry
    clean_cache(cfg)
    part = target.with_suffix(FILE_SUFFIX + PART_SUFFIX)
    part.unlink(missing_ok=True)
    try:
        async with guarded_get(
            stream_url,
            allow_hosts=watched.film_stream_hosts,
            max_redirects=watched.film_max_redirects,
            timeout_s=watched.film_timeout_s,
            headers=browser_headers(),
            proxy_url=watched.rd_proxy_url(),
        ) as resp:
            if resp.status_code != HTTP_OK:
                raise FilmDownloadError(DOWNLOAD_FAILED)
            total = int(resp.headers.get("content-length") or 0) or expected_size
            if total > watched.film_max_bytes:
                raise FilmDownloadError(TOO_BIG)
            if _free(directory) < (total or 0) + watched.min_free_bytes:
                raise FilmDownloadError(NO_ROOM)
            done = 0
            with part.open("wb") as out:
                async for chunk in resp.aiter_bytes(CHUNK_BYTES):
                    done += len(chunk)
                    if done > watched.film_max_bytes:
                        raise FilmDownloadError(TOO_BIG)
                    out.write(chunk)
                    if total:
                        progress(min(1.0, done / total))
            if done == 0:
                raise FilmDownloadError(DOWNLOAD_FAILED)
    except UrlRejected:
        part.unlink(missing_ok=True)
        raise FilmDownloadError(STREAM_REFUSED) from None
    except RdProxyUnreachable:
        part.unlink(missing_ok=True)
        raise FilmDownloadError(RD_PROXY_UNREACHABLE) from None
    except RdProxyInvalid:
        part.unlink(missing_ok=True)
        raise FilmDownloadError(RD_PROXY_INVALID) from None
    except FilmDownloadError:
        part.unlink(missing_ok=True)
        raise
    except (httpx.HTTPError, OSError):
        part.unlink(missing_ok=True)
        log.warning("film %s: the download failed", video_id)
        raise FilmDownloadError(DOWNLOAD_FAILED) from None
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(target)
    progress(1.0)
    entry["size"] = target.stat().st_size
    clean_cache(cfg, keep=target)
    return entry
