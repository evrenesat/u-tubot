"""URL helpers of research mode: the canonical form behind the page cache key (plan 2.1), the folded
query behind the search cache key (2.6) and the host suffix match of the deny and allow lists (2.4)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..config import ResearchModeConfig

DEFAULT_PORTS = {"http": 80, "https": 443}
# click identifiers and campaign parameters a page carries in one copy and many: the canonical URL
# drops them so the same page is cached once
TRACKING_PREFIXES = ("utm_",)
TRACKING_PARAMS = frozenset({"fbclid", "gclid", "msclkid", "igshid", "mc_cid", "mc_eid"})


def fold_query(query: str) -> str:
    """The query as it is searched and keyed: whitespace folded, trimmed."""
    return " ".join(query.split())


def is_tracking_param(key: str) -> bool:
    key = key.lower()
    return key.startswith(TRACKING_PREFIXES) or key in TRACKING_PARAMS


def canonical_url(url: str) -> str | None:
    """The cache-key form of a page URL (plan 2.1): scheme and host lowercased, userinfo, fragment and
    tracking parameters removed. `None` for anything that is not a plain http(s) URL."""
    try:
        parts = urlsplit(url.strip())
        parts.port  # noqa: B018 - a bad port raises ValueError
    except ValueError:
        return None
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if ":" in host:  # an IPv6 literal goes back into brackets for the netloc
        host = f"[{host}]"
    port = parts.port
    if port is not None and port != DEFAULT_PORTS[parts.scheme]:
        host = f"{host}:{port}"
    pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not is_tracking_param(key)
    ]
    return urlunsplit((parts.scheme, host, parts.path or "/", urlencode(pairs), ""))


def host_matches(host: str, suffixes: Iterable[str]) -> bool:
    """Suffix match on host labels: `www.example.com` matches `example.com`, never `noteexample.com`."""
    host = (host or "").lower().rstrip(".")
    return any(
        host == s or host.endswith("." + s) for s in (suffix.strip().lower() for suffix in suffixes)
    )


def settings_version(rc: ResearchModeConfig) -> str:
    """sha256 of the search settings the cache key depends on (plan 2.6): a changed engine URL, deny or
    allow list, result cap or ranking bound invalidates the stored search answers without a version
    column (another engine answers another question)."""
    payload = {
        "results_per_query": rc.results_per_query,
        "max_pages": rc.max_pages,
        "max_pages_per_host": rc.max_pages_per_host,
        "query_max_chars": rc.query_max_chars,
        "url": rc.search.url,
        "language": rc.search.language,
        "deny_hosts": sorted(rc.urls.deny_hosts),
        "allow_hosts": sorted(rc.urls.allow_hosts),
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()
