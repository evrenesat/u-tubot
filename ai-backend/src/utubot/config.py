from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from .security import is_local_host

CONFIG_ENV = "UTUBOT_CONFIG"
DEFAULT_CONFIG_PATH = "./config.toml"
DEFAULT_PROVIDER = "default"
DEFAULT_LLM_BASE_URL = "http://127.0.0.1:8000/v1"
GLANCE_MAX_TOKENS = 160
GLANCE_REASONING_EFFORT = "none"
LANG_CODE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
TRANSLATE_OFF_VALUES = frozenset({"", "off", "none"})
TRANSLATE_OFF = "off"


def check_translate_target(value: str, name: str) -> str:
    """A captions translation target: a language code, or an opt-out value ("off", "none", "")."""
    stripped = value.strip().lower()
    if stripped not in TRANSLATE_OFF_VALUES and not LANG_CODE_RE.match(stripped):
        raise ValueError(f"{name} must be a language code (e.g. 'en') or one of: off, none, ''")
    return stripped


class LLMTask(BaseModel):
    model: str
    provider: str | None = None
    reasoning_effort: str | None = None
    max_tokens: int = 1024
    reasoning_headroom_tokens: int | None = None
    temperature: float = 0.2
    fallback: list[str] = Field(default_factory=list)
    # The feature this task serves (assess, summaries, ...), so per-feature alias overrides and
    # cost/time telemetry can be attributed. Left null for ad-hoc tasks a caller builds on the fly.
    feature: str | None = None
    # The `[llm.tasks.<name>]` route this call belongs to; null is the fixed task, unchanged.
    route: str | None = None


class LLMRoute(BaseModel):
    """One `[llm.tasks.<name>]`: the alias (and its fallbacks) a call site runs on, whether it may
    reach a cloud alias, whether its calls carry the viewer's own data, and its queue class."""

    alias: str = Field(min_length=1)
    fallback: list[str] = Field(default_factory=list)
    # The queue class of the route: `llm.INTERACTIVE` (0) and `llm.BACKGROUND` (1), the same two
    # names `captions.events.PRIORITY_NAMES` prints (ai/CONTRACT.md, "LLM routes").
    priority: Literal["interactive", "background"] = "background"
    # True: this route may leave the owner's own network — an alias listed in `cloud_aliases`, or a
    # provider whose address is public. False (the default): the route stays on local providers.
    cloud_ok: bool = False
    # True: the call carries the viewer's own data; it stays on a local provider even with cloud_ok.
    personal: bool = False
    # Null: the deadline of the route's priority (`deadline_interactive_s` / `deadline_background_s`).
    timeout_s: float | None = Field(None, gt=0)
    max_prompt_tokens: int | None = Field(None, ge=1)


class GlanceTask(LLMTask):
    """`[llm.glance]`: the fast task behind the short panel summary."""

    reasoning_effort: str | None = GLANCE_REASONING_EFFORT
    max_tokens: int = GLANCE_MAX_TOKENS


class ProviderConfig(BaseModel):
    base_url: str = DEFAULT_LLM_BASE_URL
    api_key_env: str | None = None
    max_concurrent: int = 2
    reserved_interactive: int = 1
    reserved_prime: int = 1
    json_mode: bool = False


class LLMConfig(BaseModel):
    providers: dict[str, ProviderConfig] = Field(
        default_factory=lambda: {DEFAULT_PROVIDER: ProviderConfig()}
    )
    default_provider: str = DEFAULT_PROVIDER
    timeout_s: float = 120.0
    retries_on_bad_json: int = 1
    json_retry_max_tokens: int = 6000
    reasoning_headroom_tokens: int = 2048
    retry_max_attempts: int = 4
    retry_base_s: float = 1.0
    retry_max_s: float = 15.0
    deadline_interactive_s: float = 45.0
    deadline_background_s: float = 120.0
    # A user's own upstream is not in [llm.providers], so each user gets one slot pool of this size,
    # of which `reserved` slots are kept free for interactive calls.
    upstream_max_concurrent: int = Field(2, ge=1)
    upstream_reserved_interactive: int = Field(1, ge=0)
    triage: LLMTask = LLMTask(model="fast", reasoning_effort="none", max_tokens=2500)
    summary: LLMTask = LLMTask(model="worker", max_tokens=900)
    glance: GlanceTask | None = None
    answer: LLMTask = LLMTask(model="worker", max_tokens=600)
    analysis: LLMTask = LLMTask(model="worker", max_tokens=900)
    captions: LLMTask = LLMTask(model="worker", reasoning_effort="none", max_tokens=2000)
    smart: LLMTask = LLMTask(model="smart", max_tokens=1500)
    briefing: LLMTask = LLMTask(model="heavy", max_tokens=8000, feature="briefing")
    cuts: LLMTask | None = None
    cuts_vision: LLMTask | None = None
    cuts_director: LLMTask | None = None
    playback_boundary: LLMTask = LLMTask(model="fast", reasoning_effort="none", max_tokens=300)
    changelog: LLMTask | None = (
        None  # optional plain-words rewrite of the deploy notes (2 s budget)
    )
    # Aliases a cloud endpoint serves, written `provider:model` or a bare model on the default
    # provider. A route that is `personal` never reaches one; a route reaches one only with
    # `cloud_ok = true`.
    cloud_aliases: list[str] = Field(default_factory=list)
    # `[llm.tasks.<name>]`: the route table a call site names (UTB-1099). Empty: no routes exist.
    tasks: dict[str, LLMRoute] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _routes_privacy(self) -> LLMConfig:
        """A route that breaks the privacy rule refuses the config at load, naming the route and the
        alias; nothing is dropped silently. `cloud_ok` is the only way past the rule, and it has two
        limbs: an alias `is_cloud` (listed in `cloud_aliases`), and an alias whose provider's address
        is not on the owner's own network (`security.is_local_host`) — so a bare alias on a cloud
        `default_provider` with an empty `cloud_aliases` does not start either, and a `personal`
        route stays local even with `cloud_ok`. A `:` prefix counts as a provider only when that
        provider is configured (as `LLMClient.resolve` does), so a tagged model like `llama3.1:8b` is
        a model name on the default provider, not a provider pair; a prefix that is not configured is
        part of the model name."""
        from .llm_routes import PICTURE_ROUTES

        vision_provider = (
            self.cuts_vision.provider or self.default_provider
            if self.cuts_vision is not None
            else self.default_provider
        )
        for name, route in self.tasks.items():
            if name in PICTURE_ROUTES:
                if not route.personal:
                    raise ValueError(
                        f"llm.tasks.{name} alias {route.alias!r} must be personal; "
                        "pictures never leave the server"
                    )
                for alias in (route.alias, *route.fallback):
                    provider, _model = self.split_alias(alias)
                    if provider != vision_provider:
                        raise ValueError(
                            f"llm.tasks.{name} alias {alias!r} must use the same provider as "
                            "cuts_vision; pictures never go to another provider"
                        )
            stays_local = route.personal or not route.cloud_ok
            for alias in (route.alias, *route.fallback):
                provider, model = self.split_alias(alias)
                if self.is_cloud(provider, model) and stays_local:
                    raise ValueError(
                        f"llm.tasks.{name} may not use the cloud alias {alias!r}: a route "
                        + ("carries personal data" if route.personal else "needs cloud_ok = true")
                    )
                if stays_local and not self.provider_is_local(provider):
                    raise ValueError(
                        f"llm.tasks.{name} may not use the alias {alias!r}: the provider "
                        f"{provider!r} is not on your own network"
                        + (
                            "; a personal route stays local"
                            if route.personal
                            else "; set cloud_ok = true to allow a cloud provider"
                        )
                    )
        return self

    @model_validator(mode="after")
    def _vision_fallback_same_provider(self) -> LLMConfig:
        """Watched frames go only to the one provider configured for the vision task."""
        task = self.cuts_vision
        if task is None:
            return self
        provider = task.provider or self.default_provider
        for name in task.fallback:
            prefix, sep, _rest = name.partition(":")
            fallback_provider = prefix if sep and prefix in self.providers else provider
            if fallback_provider != provider:
                raise ValueError(
                    "llm.cuts_vision fallbacks must use the same provider as cuts_vision; "
                    "pictures never go to another provider"
                )
        return self

    @model_validator(mode="after")
    def _tag_features(self) -> LLMConfig:
        """Every configured task carries the feature it serves, so overrides and telemetry know
        which feature a call belongs to. A task loaded from config has no `feature`, so tag it with
        its own key; `glance_task` tags the summary copy it falls back to."""
        for key in ("summary", "answer", "triage", "analysis", "captions"):
            task = getattr(self, key)
            if task.feature is None:
                setattr(self, key, task.model_copy(update={"feature": key}))
        if self.glance is not None and self.glance.feature is None:
            self.glance = self.glance.model_copy(update={"feature": "glance"})
        if self.cuts is not None and self.cuts.feature is None:
            self.cuts = self.cuts.model_copy(update={"feature": "cuts"})
        if self.cuts_vision is not None and self.cuts_vision.feature is None:
            self.cuts_vision = self.cuts_vision.model_copy(update={"feature": "cuts_vision"})
        if self.cuts_director is not None and self.cuts_director.feature is None:
            self.cuts_director = self.cuts_director.model_copy(update={"feature": "cuts_director"})
        if self.playback_boundary.feature is None:
            self.playback_boundary = self.playback_boundary.model_copy(
                update={"feature": "playback_boundary"}
            )
        if self.briefing.feature is None:
            self.briefing = self.briefing.model_copy(update={"feature": "briefing"})
        return self

    def glance_task(self) -> LLMTask:
        """`[llm.glance]` when configured, else `[llm.summary]` with reasoning off."""
        if self.glance is not None:
            return self.glance
        return self.summary.model_copy(
            update={
                "reasoning_effort": GLANCE_REASONING_EFFORT,
                "max_tokens": GLANCE_MAX_TOKENS,
                "feature": "glance",
            }
        )

    def feature_model(self, feature: str) -> str | None:
        """The configured (config.toml) model a feature runs on, without an admin override. Null when
        the feature has no table, e.g. `[llm.cuts]` is absent."""
        task = getattr(self, feature, None) if feature in FEATURE_KEYS else None
        return task.model if isinstance(task, LLMTask) else None

    def feature_fallback(self, feature: str) -> list[str]:
        task = getattr(self, feature, None) if feature in FEATURE_KEYS else None
        return list(task.fallback) if isinstance(task, LLMTask) else []

    def feature_configured(self, feature: str) -> bool:
        return self.feature_model(feature) is not None

    def split_alias(self, target: str) -> tuple[str, str]:
        """`(provider, model)` of an alias: a `provider:` prefix counts only when that provider is
        configured (as `LLMClient.resolve` does), else the default provider serves it."""
        prefix, sep, rest = target.partition(":")
        if sep and prefix in self.providers:
            return prefix, rest
        return self.default_provider, target

    def is_cloud(self, provider: str, model: str) -> bool:
        """Whether `(provider, model)` is an alias a cloud endpoint serves (`cloud_aliases`)."""
        return (provider, model) in {self.split_alias(entry) for entry in self.cloud_aliases}

    def provider_is_local(self, provider: str) -> bool:
        """Whether a provider's endpoint is on the owner's own network (`security.is_local_host`:
        loopback, a private or link-local address, `localhost`, a private suffix). A public hostname
        or address is not, whether or not the owner listed the alias in `cloud_aliases`, so the
        privacy rule does not depend on that list being complete."""
        pc = self.providers.get(provider)
        return is_local_host(urlsplit(pc.base_url).hostname) if pc is not None else False

    def route_task(self, name: str, base: LLMTask) -> LLMTask:
        """The caller's task on the `[llm.tasks.<name>]` route. Without the table the base task
        comes back itself, so an install with no routes behaves exactly as before. The base task's
        `provider` is cleared: the route's alias is the whole specification (`provider:model` or a
        bare model on the default provider), so the pair the privacy rule checked at load is the
        pair that runs — and a route that is not `cloud_ok` may only name aliases of local
        providers, checked at load (`_routes_privacy`)."""
        route = self.tasks.get(name)
        if route is None:
            return base
        return base.model_copy(
            update={
                "model": route.alias,
                "fallback": list(route.fallback),
                "route": name,
                "provider": None,
            }
        )


class BatchConfig(BaseModel):
    """The feed-snapshot batch (`POST /v1/batch`): the visible rows' video ids with the tasks the
    TV wants preloaded (summary, answer, assess), queued at background priority so they never
    displace a viewer's interactive work."""

    max_videos_per_request: int = 50
    max_tasks_per_request: int = 150
    wait_ms_cap: int = 3000
    # How long a finished task's record is kept for `GET /v1/batch` progress before it is dropped.
    retention_s: int = 7 * 86400
    failure_cooldown_s: int = 120


class AssessConfig(BaseModel):
    batch_size: int = 25
    max_videos_per_request: int = 50
    wait_ms_cap: int = 3000
    default_wait_ms: int = 1200
    background_concurrency: int = 2
    coalesce_ms: int = 300
    tier2_daily_cap_per_user: int = 30
    tier2_clickbait_threshold: float = 0.6
    triage_cache_ttl_s: int = 7 * 86400
    title_max_chars: int = 200
    description_max_chars: int = 300
    channel_description_max_chars: int = 400
    # After the clickbait prompt gains channel/video context, re-run triage on this many of the
    # user's recent clickbait verdicts whose channel is subscribed, so a wrong label from the old
    # prompt disappears without the owner asking (`utubot assess-fixup`).
    reassess_max_per_run: int = 200


class YoutubeConfig(BaseModel):
    """Pacing and circuit breaker for every request that reaches YouTube.

    `offline` is the dev-proxy mode for tests, the emulator and E2E runs: no request ever
    reaches YouTube, and answers come from caches, the media archive and recorded fixtures
    (`youtube_fixtures`). Recorded cassettes live in `fixtures_dir` (empty: the repository's
    `fixtures/youtube`).
    """

    offline: bool = False
    fixtures_dir: str = ""

    max_concurrent: int = 1
    min_interval_s: float = 3.0
    jitter_s: float = 1.5
    cooldown_base_s: float = 300.0
    cooldown_max_s: float = 3600.0
    captions_cooldown_max_s: float = 1800.0
    captions_probe_retry_s: float = 10.0
    network_retry_s: float = 60.0
    max_background_queue: int = 5
    js_runtime: Literal["deno", "node", "bun", "quickjs"] = "deno"
    js_runtime_path: str = ""
    remote_components: list[str] = Field(default_factory=list)
    # Player clients a refused media download (audio, watched video, frame stream) is retried with
    # after yt-dlp's own default clients and `android_vr`, which are always asked first. Each is an
    # yt-dlp innertube client (`web`, `android`, `tv`, `ios`, `mweb`); a 403 or a "no such format"
    # of one player goes on to the next. See `forbidden_backoff_s`.
    player_clients: list[str] = Field(default_factory=lambda: ["web", "android"])
    # How long to wait between player-client retries of a refused (HTTP 403) download.
    forbidden_backoff_s: float = 1.0
    # The player clients the metadata and caption request asks, in order, until one gives caption
    # text. Not `player_clients`: `web` often lists a caption track whose download is an empty answer
    # (or none), where the `android` clients give the full text.
    caption_clients: list[str] = Field(default_factory=lambda: ["android", "android_vr", "web"])


class ArchiveConfig(BaseModel):
    """The media archive: every file downloaded from YouTube is kept and reused.

    Files live content-addressed by their sha256 under `path` (empty: `<data dir>/archive`),
    one row per video in the `media_archive` table. `quota_bytes` (0: no limit) is a ceiling the
    archive never frees by itself: when the usage reaches it new downloads are refused (the job
    fails with a clear message) until an admin removes entries; at `warn_frac` of the quota a
    warning is logged. Nothing in the archive is ever deleted automatically, unless the owner turns
    on `eviction = "lru"`: then a download that would start past the quota first frees the least
    recently used entries (never one used within `evict_protect_s`, a running job may be reading it)
    and is refused only when that is not enough.
    """

    path: str = ""
    quota_bytes: int = Field(0, ge=0)
    warn_frac: float = Field(0.9, ge=0.0, le=1.0)
    eviction: Literal["never", "lru"] = "never"
    evict_protect_s: int = Field(3600, ge=0)


class TranscriptConfig(BaseModel):
    cache_ttl_s: int = 30 * 86400
    no_captions_ttl_s: int = 3 * 86400
    video_failure_ttl_s: int = 900
    empty_track_retry_s: int = 900
    meta_retry_s: int = 600
    fetch_timeout_s: float = 60.0
    prefer_manual: bool = True
    default_language: str = "en"
    cookies_file: str | None = None
    skip_if_longer_than_s: int = 4 * 3600
    client_max_tracks: int = Field(10, ge=1)  # caption tracks one client upload may carry
    client_max_track_bytes: int = Field(2 * 1024 * 1024, ge=1)  # timed text of one uploaded track
    client_body_slack_bytes: int = Field(64 * 1024, ge=0)  # JSON framing around the track bodies

    @property
    def client_max_body_bytes(self) -> int:
        """The request cap of a client caption upload: every track at its limit, plus framing."""
        return self.client_max_tracks * self.client_max_track_bytes + self.client_body_slack_bytes


class SummaryConfig(BaseModel):
    token_budget: int = 24000
    chunk_tokens: int = 8000
    chars_per_token: int = 4
    strategy: str = "map_reduce"
    default_wait_ms: int = 20000
    wait_ms_cap: int = 60000
    adhoc_ttl_s: int = 3600
    max_summary_chars: int = 1200
    failure_cooldown_s: int = 120
    condensed_max_tokens: int = 700
    max_import_bytes: int = 256 * 1024
    import_timeout_s: float = 15.0
    import_allow_hosts: list[str] = Field(default_factory=list)
    import_max_redirects: int = 5
    panel_prompt: str = "builtin/glance"
    auto_long: bool = False
    auto_long_max_concurrent: int = 2


WATCHED_MODES = ("quick", "watched")
VIDEO_KIND = "video"
GRID_PLAN_VERSION = 1


class WatchedCutsConfig(BaseModel):
    """The picture-aware cut: grids sampled from a small stored video copy, described by a
    vision model, then joined with the transcript for the same editor model Quick uses.

    Every tunable here belongs to `[cuts.watched]`; the defaults are the balanced
    scene-analyser preset the owner's repository measured, adapted for YouTube.
    """

    enabled: bool = True
    max_video_minutes: int = Field(90, ge=1)
    video_max_bytes: int = Field(1073741824, ge=1)
    video_format: str = (
        "bestvideo[height<=360][ext=mp4]/bestvideo[height<=360]/best[height<=360]/worst"
    )
    keep_video: bool = True
    keep_grids: bool = False
    min_free_bytes: int = Field(2147483648, ge=0)
    scene_threshold: float = 0.4
    analysis_fps: float = Field(2.0, gt=0)
    analysis_width: int = Field(128, ge=16)
    min_chunk_s: float = Field(4.0, gt=0)
    max_chunk_s: float = Field(15.0, gt=0)
    quiet_max_chunk_s: float = Field(45.0, gt=0)
    cut_merge_s: float = Field(1.5, ge=0)
    min_frame_distance: int = Field(6, ge=0)
    black_frame_luma: float = Field(18.0, ge=0)
    grid_cell_max_px: int = Field(512, ge=16)
    max_grids: int = Field(240, ge=1)
    cap_growth: float = Field(1.25, gt=1.0)
    cap_steps: int = Field(4, ge=0)
    ffmpeg_threads: int = Field(2, ge=1)
    describe_concurrency: int = Field(1, ge=1)
    recent_window_count: int = Field(3, ge=1)
    carry_forward_scenes: int = Field(2, ge=0)
    describe_context_chars: int = Field(4000, ge=1)
    max_unseen_frac: float = Field(0.2, ge=0.0, le=1.0)
    # A watched answer still below the length band after the one retry is accepted when it keeps at
    # least this share of the target (a 4 min cut for a 5 min ask beats a failed build).
    short_accept_frac: float = Field(0.75, gt=0.0, le=1.0)
    max_input_tokens: int = Field(48000, ge=1)
    snap_s: float = Field(1.0, ge=0)
    silent_unit_min_s: float = Field(4.0, ge=0)
    max_concurrent: int = Field(1, ge=1)
    describe_timeout_s: float = Field(60.0, gt=0)
    describe_s_per_grid_max: float = Field(20.0, gt=0)
    build_timeout_s: float = Field(3600.0, gt=0)
    eta_grids_per_minute: float = Field(3.5, gt=0)
    eta_grid_stage_s_per_minute: float = Field(3.0, ge=0)
    eta_s_per_grid: float = Field(14.0, gt=0)
    eta_fixed_s: float = Field(20.0, ge=0)
    eta_window: int = Field(20, ge=1)
    progress_weight_video: float = 0.05
    progress_weight_grids: float = 0.10
    progress_weight_describing: float = 0.75
    progress_weight_model: float = 0.10
    # Watch it for films: the server downloads the release the TV names (`stream_url` of the cut
    # request) into a bounded cache, so a long film is not held to the YouTube length cap.
    film_max_minutes: int = Field(240, ge=1)
    film_max_bytes: int = Field(64 * 1024**3, ge=1)
    film_cache_bytes: int = Field(48 * 1024**3, ge=0)
    film_cache_hours: float = Field(24.0, gt=0)
    film_timeout_s: float = Field(60.0, gt=0)
    film_max_redirects: int = Field(5, ge=0)
    # Hosts the server may fetch a film stream from although they are private or use a port other
    # than 80/443 (a media host on the LAN, a test file server). Empty keeps the public-only rule.
    film_stream_hosts: list[str] = Field(default_factory=list)
    # The environment variable that holds the Real-Debrid proxy address (http://[user:password@]host:port
    # or socks5://...), the owner's home connection. Real-Debrid bans an account used from several IP
    # addresses, so with it set every hop to a Real-Debrid host goes through it, never direct. The
    # address is a secret: it comes from the environment, never from this file.
    film_rd_proxy_env: str = "UTUBOT_RD_PROXY_URL"
    # How long the admin status waits for the proxy to accept a connection before it reads "unreachable".
    film_rd_proxy_probe_s: float = Field(3.0, gt=0)

    def rd_proxy_url(self) -> str | None:
        return os.environ.get(self.film_rd_proxy_env, "").strip() or None

    @model_validator(mode="after")
    def _chunk_order(self) -> WatchedCutsConfig:
        if self.max_chunk_s < self.min_chunk_s:
            raise ValueError("cuts.watched max_chunk_s must be at least min_chunk_s")
        if self.quiet_max_chunk_s < self.max_chunk_s:
            raise ValueError("cuts.watched quiet_max_chunk_s must be at least max_chunk_s")
        return self


class AutoCutsConfig(BaseModel):
    """Cuts the server asks for by itself (UTB-521): a film's Trailer, and the presets a channel's rule names.

    They run at the back of the model line (`[cuts] model_slots`), behind every cut a viewer asked for.
    """

    enabled: bool = True
    # A channel rule builds cuts for videos published within this many hours (an unknown age counts as old).
    max_age_h: float = Field(default=72.0, gt=0)
    max_duration_s: int = Field(default=4 * 3600, ge=60)
    # Videos of one feed answer that start cuts at most; the rest wait for the next time they are seen.
    max_per_request: int = Field(default=5, ge=1)
    # Automatic cuts waiting or building per user; past it nothing new is queued.
    max_pending_per_user: int = Field(default=20, ge=1)
    # The Trailer is picked from the first part of the film only, so it cannot show the ending.
    trailer_story_frac: float = Field(default=0.7, gt=0.1, le=1.0)


class StudioConfig(BaseModel):
    """The cut studio: what a cut build leaves behind so it can be read afterwards (the frames the
    picture model saw as small thumbnails, every model call with its prompt, reasoning and answer).
    Rows and thumbnails older than `retention_days` are deleted; the cuts themselves stay."""

    enabled: bool = True
    retention_days: int = Field(default=30, ge=1)
    thumb_px: int = Field(default=192, ge=32, le=512)
    thumb_quality: int = Field(default=55, ge=20, le=95)
    # A prompt keeps its system message whole; the user message (which carries the transcript
    # lines) keeps this many characters from its start and `message_tail_chars` from its end.
    message_head_chars: int = Field(default=6000, ge=200)
    message_tail_chars: int = Field(default=1500, ge=0)
    max_answer_chars: int = Field(default=20000, ge=200)
    max_reasoning_chars: int = Field(default=8000, ge=0)
    prune_interval_s: int = Field(default=3600, ge=60)
    search_limit: int = Field(default=40, ge=1, le=200)


class CutsConfig(BaseModel):
    """Director's cuts: model-picked skip timelines built from the transcript.

    The model behind them is `[llm.cuts]` (an explicit alias; without it every cuts route
    reports "not configured"). Caption fragments are merged into sentence-like units before
    the model sees them, its kept unit ranges are validated and repaired, and the result is
    cached per (video, preset or prompt, model, transcript).
    """

    default_mode: Literal["quick", "watched"] = "quick"
    # Tokens (chars / chars_per_token) one request may carry. Set it to about 80% of the context
    # of the `[llm.cuts]` alias; a transcript over it is cut by map/reduce instead of one pass.
    max_input_tokens: int = 80000
    chars_per_token: int = 4
    # Map/reduce (long videos): the token budget of one excerpt, how many units an excerpt shares
    # with its predecessor, how many excerpts are asked at once (the model limiter still caps
    # the real concurrency), how much candidate text the reduce call sees, how many reduce rounds
    # a huge candidate list may take.
    map_chunk_tokens: int = Field(default=30000, ge=1)
    map_overlap_units: int = Field(default=4, ge=0)
    map_parallel: int = Field(default=4, ge=1)
    reduce_excerpt_chars: int = Field(default=160, ge=0)
    max_reduce_rounds: int = Field(default=4, ge=1)
    unit_max_pause_s: float = 0.6
    unit_max_s: float = 15.0
    merge_gap_s: float = 2.0
    min_part_s: float = 4.0
    pad_before_s: float = 0.3
    pad_after_s: float = 0.5
    min_keep_frac: float = 0.10
    # Presets whose answer is short by design; the min_keep_frac refusal never applies to them.
    short_presets: list[str] = Field(
        default_factory=lambda: ["cut-answer", "cut-demo", "cut-highlights-5"]
    )
    max_keep_frac: float = 0.95
    # Map/reduce without a target (cut-demo, a saved preset with no length): each excerpt may not
    # propose more than its share of this cap, and the final choice is trimmed to it. The model
    # still decides which parts to keep; this only stops a long video from keeping nearly all.
    map_max_keep_frac: float = Field(default=0.90, gt=0.0, le=1.0)
    max_active_per_user: int = 2
    max_queued_per_user: int = 100
    # One server-wide line for cut builds: this many run their model work at once (set it to the
    # model slots a cut may use); the rest wait, and the cut reports "queued, N ahead".
    model_slots: int = Field(default=1, ge=1)
    # A model call may wait this long in the model service's own queue and answer slowly before it
    # counts as failed; a busy or timed-out call is retried `model_busy_retries` more times with
    # a doubling pause from `model_busy_backoff_s` before the cut fails.
    model_deadline_s: float = Field(default=1800.0, gt=0)
    model_read_timeout_s: float = Field(default=900.0, gt=0)
    model_busy_retries: int = Field(default=3, ge=0)
    model_busy_backoff_s: float = Field(default=5.0, ge=0)
    max_prompt_chars: int = 2000
    default_wait_ms: int = 3000
    wait_ms_cap: int = 20000
    transcript_wait_s: float = 900.0
    poll_s: float = 2.0
    # After a YouTube download is refused (HTTP 403), how long to wait for the TV to upload its own
    # captions (the client proxy path) before the cut fails. The TV only uploads while it plays the
    # video, so this is the window a viewer has to have it open.
    client_captions_wait_s: float = 120.0
    max_report_chars: int = 4000
    # Repair of old near-full map/reduce cuts: a kept share over this, on a preset without a
    # target, is rebuilt once (`utubot cuts repair`, and on server start). A cut with no stored
    # transcript is treated as long above `repair_min_duration_s`.
    repair_near_full_frac: float = Field(default=0.90, gt=0.0, le=1.0)
    repair_min_duration_s: float = Field(default=1800.0, ge=0.0)
    # A long video (over this many seconds) suggests the tight no-filler preset first: on a long
    # talk the aggressive cut is usually the one the viewer wants, and it can be picked in one tap.
    tight_suggest_after_s: float = Field(default=1800.0, ge=0.0)
    repair_on_start: bool = True
    # Presets with a target kept length (s); typed prompts and saved presets have none.
    preset_target_s: dict[str, int] = Field(
        default_factory=lambda: {"cut-highlights-5": 300, "cut-trailer": 180}
    )
    # Presets whose target is a fraction of the video's length (kept seconds = duration * frac),
    # for a film-length cut such as "skim the film" that keeps about half a film. A fixed
    # preset_target_s for the same preset id wins over this fraction.
    preset_target_frac: dict[str, float] = Field(default_factory=lambda: {"cut-skim-film": 0.5})
    length_tolerance: float = 0.15  # accepted kept length: target +/- this fraction
    over_ask_frac: float = 0.2  # the model is asked for this much more than the target
    # A model that ranks (almost) the whole video instead of choosing is asked once more to choose.
    # Its answer counts as such when it keeps more than `non_selection_factor` times the target (or
    # maximum), or when the ranks follow video order over a tail of `rank_tail_min` parts or more
    # while the total is over the asked amount plus the band. If trimming is still needed it is spread over the
    # video, never by rank alone: no stretch the trim removes is longer than `max_skip_s`.
    non_selection_factor: float = Field(default=2.5, gt=1.0)
    rank_tail_min: int = Field(default=6, ge=2)
    max_skip_s: float = Field(default=600.0, gt=0.0)
    release_duration_tolerance_ms: int = 2000
    # Carrying a film cut to another release by subtitle alignment: cue texts matched between the two
    # subtitle files give `new = scale * old + offset`; the fit is refused unless enough cues agree and
    # the leftover error is small, and the cut is then built again with the model instead.
    align_min_matches: int = Field(default=12, ge=3)
    align_min_inlier_share: float = Field(default=0.6, gt=0.0, le=1.0)
    align_max_median_error_ms: int = Field(default=250, ge=1)
    align_max_p95_error_ms: int = Field(default=800, ge=1)
    align_scale_min: float = Field(default=0.9, gt=0.0)
    align_scale_max: float = Field(default=1.1, gt=0.0)
    # The cut list and each ready cut are immutable per cut key, so they carry a strong ETag and a
    # long cache lifetime: the client serves the menu from them and re-validates with If-None-Match,
    # which the list answers 304 for when nothing changed (offline-first, issue 146).
    cache_max_age_s: int = 900
    # Aliases a cut request may name in `model` besides `[llm.cuts].model`: a way to pick a cloud
    # model on purpose for one request. Empty means only the configured model can be used.
    choosable_models: list[str] = Field(default_factory=list)
    # Earlier `[llm.cuts].model` values whose stored cuts still show as ready after the model is
    # switched (the cut stays the one that model made; a new build uses the current model).
    reuse_models: list[str] = Field(default_factory=list)
    watched: WatchedCutsConfig = Field(default_factory=WatchedCutsConfig)
    auto: AutoCutsConfig = Field(default_factory=AutoCutsConfig)
    studio: StudioConfig = Field(default_factory=StudioConfig)

    @model_validator(mode="after")
    def _frac_range(self) -> CutsConfig:
        for preset_id, frac in self.preset_target_frac.items():
            if not 0.0 < frac < 1.0:
                raise ValueError(
                    f"preset_target_frac[{preset_id!r}] must be between 0 and 1 (exclusive)"
                )
        return self


class CutEvalConfig(BaseModel):
    """Scoring a stored cut against labelled scenes (`cuteval/score.py`): arithmetic on time ranges,
    never a model's opinion.

    A scene is *caught* when at least `caught_frac` of its length is removed, and `worst_leak` then
    reports the highest intensity that was not. A removal counts as on target when it lies inside a
    scene widened by `pad_s` on both sides; everything else is collateral, reported per hour of video.
    A cut edge is *ok* when it differs from the labelled one by no more than `boundary_ok_s`.
    """

    # One weight per intensity level (1 mild, 2 clear, 3 severe): a severe scene counts more in the
    # weighted recall than a mild one.
    intensity_weights: list[float] = Field(default_factory=lambda: [1.0, 2.0, 4.0])
    caught_frac: float = Field(0.8, gt=0, le=1)
    boundary_ok_s: float = Field(2.0, gt=0)
    pad_s: float = Field(2.0, ge=0)

    @field_validator("intensity_weights")
    @classmethod
    def _intensity_weights(cls, v: list[float]) -> list[float]:
        if len(v) != 3:
            raise ValueError(
                "intensity_weights must hold one weight per intensity level: 1, 2 and 3"
            )
        return v


class ReportsConfig(BaseModel):
    """Crash reports and player logs a TV uploads (`POST /v1/device/reports`), kept per user and device."""

    keep_days: int = Field(30, ge=1)
    max_bytes_per_user: int = Field(50 * 1024 * 1024, ge=1024)
    # A report is refused past this size, compressed and once unpacked.
    max_report_bytes: int = Field(2 * 1024 * 1024, ge=1024)


class BriefingConfig(BaseModel):
    """Briefings for the TV (`/v1/me/briefings`), kept per user for `keep_days`. The writer (`briefing_writer.py`)
    searches the open web for `search_queries` queries, reads at most `max_pages` pages and gives the model
    at most `source_chars` characters of each. Pictures (`[briefing]`, `src/utubot/briefing_assets.py`) are
    fetched once, re-encoded as a JPEG with their longest side at most `asset_max_side`, kept for
    `asset_keep_days` and never served from their source."""

    keep_days: int = Field(30, ge=1)
    default_mode: Literal["quick", "accurate", "deep"] = "accurate"
    search_queries: int = Field(4, ge=1, le=10)
    max_pages: int = Field(12, ge=1, le=40)
    source_chars: int = Field(4000, ge=500, le=20000)
    write_deadline_s: float = Field(300.0, gt=0)
    # how long a TV's view token for one briefing lives (POST /v1/device/briefings/{id}/view)
    view_ttl_s: float = Field(60.0, gt=0)
    # folder of the stored briefing asset files; empty means no asset files are served
    assets_dir: str = ""
    asset_fetch_timeout_s: float = Field(10.0, gt=0)
    asset_fetch_max_bytes: int = Field(10 * 1024 * 1024, ge=1024)
    asset_max_redirects: int = Field(3, ge=0)
    asset_max_side: int = Field(1920, ge=64)
    asset_max_pixels: int = Field(40_000_000, ge=1)
    asset_keep_days: int = Field(30, ge=1)
    asset_min_side: int = Field(480, ge=1)
    asset_search_limit: int = Field(8, ge=1)


SCREEN_HISTORY_KEEP_S = 2 * 60 * 60
SCREEN_HISTORY_KEEP_BYTES = 8 * 1024 * 1024
SCREEN_STALE_S = 150.0
SCREEN_RESOLVE_SLACK_S = 0.75
SCREEN_ONE_WAY_DELAY_S = 0.05
SCREEN_AGO_MAX_MS = 600_000
SCREEN_SEND_DELAY_DEFAULT_S = 1.0
SCREEN_HEARTBEAT_S = 60.0
SCREEN_SAME_CHANGE_S = 0.5
SCREEN_PRUNE_INTERVAL_S = 600.0
VOICE_PRUNE_INTERVAL_S = 86400.0


class IntentConfig(BaseModel):
    """The intent gate (`intentgate.py`): a voice question that is accidental or partial is held, not answered.

    Rules first; then one small fast-tier judgement for texts up to `judge_max_words` that the rules did not place. The judge
    holds only a short text (up to `judge_hold_max_words`) with no question or command cue. A failed judgement counts as clear.
    Typed text is never gated.
    """

    enabled: bool = True
    min_words: int = Field(3, ge=1)
    judge_max_words: int = Field(8, ge=1)
    judge_hold_max_words: int = Field(5, ge=1)
    judge_timeout_s: float = Field(3.0, gt=0)
    judge_tier: str = "fast"
    # About 70 words; a longer voice text that does not end with a question mark is taken for the show's dialogue.
    tv_audio_max_chars: int = Field(400, ge=1)
    # The subtitle lines the TV reported within this many seconds of the position are the show's own words. The TV
    # itself sends only [-20 s, +5 s] around the position, so this wider window only bounds a state from another client.
    tv_audio_window_s: int = Field(90, ge=1)
    # A voice text the rules do not decide, whose words appear in order in those lines up to this share, is held.
    tv_audio_overlap: float = Field(0.6, gt=0, le=1)
    question_words: list[str] = Field(
        default_factory=lambda: [
            "who",
            "what",
            "where",
            "when",
            "why",
            "how",
            "which",
            "is",
            "are",
            "was",
            "were",
            "does",
            "do",
            "did",
            "can",
            "could",
            "should",
            "would",
            "will",
            "has",
            "have",
            "kim",
            "bu",
            "bunu",
            "ne",
            "nerede",
            "nasıl",
            "neden",
            "hangi",
            "mi",
            "mı",
            "mu",
            "mü",
        ]
    )
    command_verbs: list[str] = Field(
        default_factory=lambda: [
            "play",
            "pause",
            "stop",
            "summarize",
            "summarise",
            "explain",
            "tell",
            "show",
            "find",
            "search",
            "open",
            "skip",
            "rewind",
            "repeat",
            "translate",
            "define",
            "describe",
            "remind",
            "list",
            "name",
            "give",
            "read",
            "turn",
            "set",
            "go",
            "oynat",
            "durdur",
            "özetle",
            "anlat",
            "göster",
            "bul",
            "aç",
            "söyle",
        ]
    )


class ScreensConfig(BaseModel):
    """What the TV shows (`POST /v1/device/screen`, `GET /v1/me/screen`), its frame and the asks about it.

    See `ai/CONTRACT.md` ("Screen state, frame and asks").
    """

    # one state, refused past this size
    max_state_bytes: int = Field(32 * 1024, ge=1024)
    # the screen history keeps full rows, bounded by age and by bytes per device (never by count)
    history_keep_s: int = Field(SCREEN_HISTORY_KEEP_S, ge=60)
    history_keep_bytes: int = Field(SCREEN_HISTORY_KEEP_BYTES, ge=1024)
    # a row older than this at the asked moment is "stale": the TV may have left the app
    stale_s: float = Field(SCREEN_STALE_S, gt=0)
    # a change reported just after the moment still counts (the TV's debounce, the network)
    resolve_slack_s: float = Field(SCREEN_RESOLVE_SLACK_S, ge=0)
    # the phone's onset is the request time minus onset_ago_ms minus this one-way delay
    one_way_delay_s: float = Field(SCREEN_ONE_WAY_DELAY_S, ge=0)
    # a state is not moved on past the last report plus this (one idle heartbeat)
    heartbeat_s: float = Field(SCREEN_HEARTBEAT_S, gt=0)
    # rows whose change times differ by less than this are one unchanged stretch (heartbeats)
    same_change_s: float = Field(SCREEN_SAME_CHANGE_S, ge=0)
    # the history is pruned by age at start and then this often, so a TV that went quiet loses its rows too
    prune_interval_s: float = Field(SCREEN_PRUNE_INTERVAL_S, gt=0)
    # the age of a change assumed for a TV that does not say it
    send_delay_default_s: float = Field(SCREEN_SEND_DELAY_DEFAULT_S, ge=0)
    long_poll_max_ms: int = Field(25000, ge=0)
    # a frame grabbed from a video or film, scaled to this width
    frame_width: int = Field(1280, ge=160)
    # frames are reused for this many seconds (Cache-Control max-age) and the cache holds at most this many MB
    frame_max_age_s: int = Field(5, ge=0)
    frame_cache_mb: int = Field(64, ge=1)
    # the position of a frame is rounded to this many seconds for the cache key
    frame_position_step_s: int = Field(5, ge=1)
    frame_timeout_s: float = Field(120.0, gt=0)
    # at most this many frame grabs (ffmpeg runs) at once
    frame_max_concurrent: int = Field(2, ge=1)
    # one frame (download, lookup and grab together) is given up after this long
    frame_total_timeout_s: float = Field(180.0, gt=0)
    # a frame is one JPEG; a larger output is refused (a film's ffmpeg seeks ranges, it never downloads the film)
    frame_max_bytes: int = Field(8 * 1024**2, ge=1024)
    # an ask fails past this; every ask left `working` is queued again when the server starts
    ask_timeout_s: float = Field(300.0, gt=0)
    ask_workers: int = Field(1, ge=1)
    ask_keep_days: int = Field(7, ge=1)
    ask_max_chars: int = Field(4000, ge=200)
    ask_max_question_chars: int = Field(1000, ge=1)


class TasteConfig(BaseModel):
    """The taste profile (`taste_profile.py`): a compact summary of the user's watching, precomputed on the server.

    The profile is personal data. It goes only to local model aliases and is never logged in full. `enabled` is
    the switch the owner or the user turns off; `half_life_days` weights recent watching more than old watching.
    """

    enabled: bool = True
    half_life_days: float = Field(default=30.0, gt=0.0)
    window_days: float = Field(default=90.0, gt=0.0)
    trend_days: float = Field(default=30.0, gt=0.0)
    brief_max_chars: int = Field(default=600, ge=100)
    abandon_days: float = Field(default=14.0, gt=0.0)
    # The daily pass recomputes a profile older than this; a debounced recompute follows a finished film, a like or a Stremio import.
    max_age_s: float = Field(default=24 * 3600.0, gt=0.0)
    debounce_s: float = Field(default=60.0, ge=0.0)
    top_n: int = Field(default=5, ge=1)
    # Titles named per list in the profile and the brief; a share is named only when this many titles share it.
    list_n: int = Field(default=3, ge=1)
    share_min: int = Field(default=2, ge=1)
    # A series or film stopped between this share of its length and the watched share, and not resumed, is abandoned.
    abandon_min_frac: float = Field(default=0.05, ge=0.0, lt=1.0)
    # The title facts (genres, languages, cast) are fetched in the background: at most `meta_per_run` titles per pass,
    # a failed fetch waits `meta_retry_s`, doubling up to `meta_retry_max_s`.
    meta_per_run: int = Field(default=20, ge=1)
    meta_retry_s: float = Field(default=3600.0, gt=0.0)
    meta_retry_max_s: float = Field(default=7 * 24 * 3600.0, gt=0.0)
    max_exclude: int = Field(default=500, ge=1)
    max_key_chars: int = Field(default=200, ge=1)
    # The viewer's clock offset from UTC in minutes, for the time of day ("usually in the evening").
    utc_offset_min: int = Field(default=0, ge=-840, le=840)
    # Phrases (any language) that make a question one where taste matters, checked before the planner's class.
    cue_words: list[str] = Field(
        default_factory=lambda: [
            "recommend",
            "suggest",
            "what should i watch",
            "what to watch",
            "something like",
            "for me",
            "will i like",
            "would i like",
            "good for me",
            "what's new",
            "whats new",
            "new for me",
            "which one should",
            "aanbevel",
            "wat zal ik kijken",
            "iets zoals",
            "voor mij",
            "vind ik",
            "empfehl",
            "empfiehl",
            "was soll ich",
            "für mich",
            "ähnlich",
            "recomiend",
            "qué ver",
            "para mí",
            "recommande",
            "que regarder",
            "pour moi",
            "consiglia",
            "cosa guardare",
            "per me",
        ]
    )
    # Phrases (any language) that make a question factual, so taste is never added to it, even with a taste cue.
    factual_cues: list[str] = Field(
        default_factory=lambda: [
            "who plays",
            "who is the",
            "who was",
            "what year",
            "which year",
            "when was",
            "where was",
            "what does the sign",
            "what is the name",
            "what's the name",
            "explain the ending",
            "what happened",
            "wie spielt",
            "wer ist",
            "wann",
            "welches jahr",
            "wie speelt",
            "wie is ",
            "wanneer",
            "welk jaar",
            "qui joue",
            "qui est",
            "quand",
            "quién",
            "cuándo",
            "qual é",
        ]
    )


class ResearchConfig(BaseModel):
    """Phone research (`POST /v1/me/research`): a question about what the TV shows, answered with sources and rich blocks.

    Model fields name an alias; empty means the task default (quick: `[llm.summary]`, accurate: `[llm.answer]`,
    plan and resolve: `[llm.summary]`, vision: `[llm.cuts_vision]` when configured, else `[llm.summary]`).
    See `ai/CONTRACT.md` ("Phone research").
    """

    # SearXNG JSON endpoint; the host is allowed even at a private address (the search runs on the LAN)
    search_url: str = ""
    search_timeout_s: float = Field(15.0, gt=0)
    search_max_bytes: int = Field(1024 * 1024, ge=1024)
    # the research browser: the Playwright MCP server over Streamable HTTP (empty: no browser reads); its bearer
    # token is read from the environment variable named here, never from this file
    browser_mcp_url: str = ""
    browser_token_env: str = "RESEARCH_MCP_TOKEN"
    # the read-only research gateway (VM104): page reads by GET {url}/page?url=; empty: no gateway (no default host)
    browser_gateway_url: str = ""
    # one browser read waits this long for the shared browser, then gives up; a read may take `reader_timeout_s`
    reader_wait_s: float = Field(20.0, gt=0)
    reader_timeout_s: float = Field(30.0, gt=0)
    # the research browser: one snapshot at most this many bytes; a larger one is refused while it is read
    browser_snapshot_max_bytes: int = Field(256 * 1024, ge=1024)
    # host suffixes read through the research browser instead of a plain fetch (the sites that need the owner's
    # session); empty reads every page with plain HTTP, as before
    browser_read_hosts: list[str] = Field(default_factory=list, max_length=60)
    # web results and image results kept per query
    search_results: int = Field(6, ge=1)
    search_images: int = Field(6, ge=0)
    # source quality: host suffixes of the plot and reference pages to read first, and of the social, podcast and
    # download pages to read only while no better result exists; the lists are yours to edit (UTB-1238)
    preferred_source_hosts: list[str] = Field(
        default_factory=lambda: [
            "fandom.com",
            "wikipedia.org",
            "imdb.com",
            "gateworld.net",
            "tvtropes.org",
            "reddit.com",
        ]
    )
    low_quality_source_hosts: list[str] = Field(
        default_factory=lambda: [
            "facebook.com",
            "instagram.com",
            "tiktok.com",
            "twitter.com",
            "x.com",
            "pinterest.com",
            "t.me",
            "telegram.me",
            "podcasts.apple.com",
            "spotify.com",
        ]
    )
    quick_queries: int = Field(1, ge=1)
    # a quick answer waits this long for its picture and its search; what is not ready by then is left out
    quick_budget_s: float = Field(12.0, gt=0)
    accurate_queries: int = Field(4, ge=1)
    # an accurate answer that says the sources do not tell searches again with wider queries, and writes again,
    # for at most this many rounds in all
    accurate_rounds: int = Field(2, ge=1)
    # accurate mode reads this many of the top pages, at most `read_concurrency` at once
    read_pages: int = Field(3, ge=0)
    read_concurrency: int = Field(3, ge=1)
    page_timeout_s: float = Field(10.0, gt=0)
    page_max_bytes: int = Field(1024 * 1024, ge=1024)
    page_max_chars: int = Field(4000, ge=200)
    page_max_redirects: int = Field(3, ge=0)
    image_timeout_s: float = Field(10.0, gt=0)
    image_max_bytes: int = Field(5 * 1024 * 1024, ge=1024)
    image_cache_mb: int = Field(64, ge=1)
    image_max_age_s: int = Field(3600, ge=0)
    quick_model: str = ""
    accurate_model: str = ""
    plan_model: str = ""
    # the resolver reads the spoken question against the screen and repairs it (UTB-1238)
    resolve_model: str = ""
    vision_model: str = ""
    # the vision alias of each `analysis_speed` (empty: `vision_model` is used for that speed too)
    vision_fast_model: str = ""
    vision_accurate_model: str = ""
    plan_max_tokens: int = Field(400, ge=50)
    resolve_max_tokens: int = Field(400, ge=50)
    interpret_min_confidence: float = Field(0.6, ge=0, le=1)
    vision_max_tokens: int = Field(500, ge=50)
    write_max_tokens: int = Field(6000, ge=200)
    # transcript lines this far either side of the position go into the context
    transcript_window_s: int = Field(90, ge=1)
    transcript_max_chars: int = Field(3000, ge=100)
    # research tools (the agent's captions, search, page and screen reads): the most one tool result carries to the
    # model, in characters; captions over `tool_captions_max_chars` are condensed to notes with [mm:ss] first
    tool_result_max_chars: int = Field(4000, ge=200)
    tool_captions_max_chars: int = Field(24000, ge=200)
    # the bounded research agent loop (`research_agent.py`): off uses the old direct pipeline; on delegates the
    # question to the agent conversation, which runs at most `agent_iterations` tool-call rounds
    agent: bool = False
    agent_iterations: int = Field(5, ge=1)
    # "challenge this video" (`challenge.py`): the most claims one challenge checks
    challenge_max_claims: int = Field(6, ge=1)
    # the longest transcript and statement one challenge accepts, and the seconds one user must wait before challenging
    # the same video again
    challenge_transcript_max_chars: int = Field(50_000, ge=1)
    challenge_statement_max_chars: int = Field(2_000, ge=1)
    challenge_cooldown_s: float = Field(60.0, ge=0)
    # a page the model asks for with a query string longer than this is refused (no text leaves in a URL)
    tool_url_query_max_chars: int = Field(200, ge=0)
    # a film's subtitle line runs to the next line or this many seconds, whichever is first (the TV sends start times only)
    tool_film_cue_s: float = Field(4.0, gt=0)
    # the agent's transcribe(start, end): one slice is at most `transcribe_slice_s` long, one question may transcribe
    # `transcribe_total_s` in all, and one slice's ffmpeg cut and speech to text may take `transcribe_timeout_s`
    transcribe_slice_s: float = Field(300.0, gt=0)
    transcribe_total_s: float = Field(900.0, gt=0)
    transcribe_timeout_s: float = Field(180.0, gt=0)
    # the bytes one film slice may read from the film (its cut), and the bytes its container header may read (the track probe)
    transcribe_max_bytes: int = Field(256 * 1024 * 1024, ge=1024)
    transcribe_probe_bytes: int = Field(16 * 1024 * 1024, ge=1024)
    transcribe_probe_timeout_s: float = Field(30.0, gt=0)
    # the picture of a question is a strip of frames at these offsets (seconds) from the paused position; 0 is the moment
    vision_offsets_s: list[float] = Field(
        default_factory=lambda: [-3.0, -1.5, 0.0, 1.0], max_length=8
    )
    # several images in one request (true), or one contact sheet of the strip (false, for a vision model that takes one image)
    vision_multi_image: bool = True
    # the research tool `frames` (`research_tools.py`): most pictures one call takes; a request for more is capped here
    frames_max_count: int = Field(6, ge=1, le=8)
    # transcript lines this far before and after the position go into the vision prompt
    vision_transcript_before_s: int = Field(20, ge=0)
    vision_transcript_after_s: int = Field(5, ge=0)
    context_max_chars: int = Field(6000, ge=500)
    # the context budget of an answer: the answering alias's window (`context_windows`, else `context_window_default`)
    # times this share, minus `answer_reserve_tokens` for the answer; quick answers use `quick_context_share` instead
    context_share: float = Field(0.6, gt=0, le=1)
    quick_context_share: float = Field(0.3, gt=0, le=1)
    answer_reserve_tokens: int = Field(8000, ge=0)
    context_window_default: int = Field(100000, ge=1000)
    # the context window of an alias in tokens, by the alias name the model call uses (the gateway's contract)
    context_windows: dict[str, int] = Field(default_factory=dict)
    # other episodes of the same series, whose stored captions the server holds, added after the title, at most
    # this many; 0 turns them off
    max_other_episodes: int = Field(8, ge=0)
    # answers are reused for this long when the question, the screen position bucket and the mode match
    cache_ttl_s: int = Field(3600, ge=0)
    position_bucket_s: int = Field(30, ge=1)
    # the TV's screen counts for a question only when it reported within this many seconds (and the app is in front)
    screen_max_age_s: float = Field(600.0, gt=0)
    timeout_s: float = Field(240.0, gt=0)
    # an article task runs on its own worker lane and waits this long; quick and accurate use `timeout_s`
    article_timeout_s: float = Field(600.0, gt=0)
    workers: int = Field(2, ge=1)
    # queued and working questions one user may have at once
    max_active: int = Field(4, ge=1)
    keep_days: int = Field(7, ge=1)
    # the picture a question looked at (`research_tasks.frame`) is cleared after this many days; the answer stays
    frame_keep_days: int = Field(7, ge=1)
    question_max_chars: int = Field(1000, ge=1)
    long_poll_max_ms: int = Field(25000, ge=0)
    history_max: int = Field(100, ge=1)
    # the limit of the short spoken answer
    spoken_max_chars: int = Field(400, ge=50)
    # the short answer is `spoken_max_chars`; medium and full are built from the answer's blocks and cut at a sentence end at these lengths
    spoken_medium_max_chars: int = Field(700, ge=50)
    spoken_full_max_chars: int = Field(6000, ge=100)
    # words at the start or end of a question that set how much is read back for that question only
    spoken_short_cues: list[str] = Field(
        default_factory=lambda: ["briefly", "in short", "quickly", "kısaca"]
    )
    spoken_full_cues: list[str] = Field(
        default_factory=lambda: ["in detail", "tell me everything", "read it all"]
    )
    text_max_chars: int = Field(3000, ge=100)
    blocks_max: int = Field(14, ge=1)
    items_max: int = Field(10, ge=1)
    table_rows_max: int = Field(20, ge=1)
    # the long-form document of an answer: Markdown length and the subtitle
    document_max_chars: int = Field(12000, ge=500)
    document_subtitle_max_chars: int = Field(300, ge=20)
    # earlier questions of a follow-up's thread given to the writer: how many answers back, and the characters
    followup_depth: int = Field(4, ge=1)
    followup_context_chars: int = Field(3000, ge=200)
    # a question on the same title asked within this many minutes, with no subject of its own, follows the last one
    followup_window_min: int = Field(10, ge=1)
    # ... and only when the screen is within this many seconds of the last question's position (a scene change ends it)
    followup_position_s: float = Field(120.0, ge=1)
    # the scene brief (who is on screen and what is happening) written before the search: its model, tokens and length
    scene_model: str = ""
    scene_max_tokens: int = Field(300, ge=50)
    scene_max_chars: int = Field(800, ge=100)
    # the cast and the episode synopsis put in the scene brief: the cast names and the synopsis length
    scene_cast_max: int = Field(20, ge=0)
    scene_synopsis_max_chars: int = Field(600, ge=100)
    # the language of an answer: the languages the server writes in and detects (`research_lang.py`), the default when
    # the question is too short to tell, and the voice of each language (a language without one gets no spoken answer)
    answer_languages: list[str] = Field(
        default_factory=lambda: ["en", "tr", "de", "fr", "es", "it", "pt", "nl"]
    )
    answer_default_lang: str = Field("en", min_length=2)
    # the spoken answer is made here, by an OpenAI-compatible text-to-speech service (answers 429 when busy);
    # off until `tts_enabled` and `tts_url` are set, and the page then uses the phone's own voice
    tts_url: str = ""
    tts_model: str = "kitten-tts-nano-0.8-int8"
    tts_voice: str = "Jasper"
    # one voice per answer language, so an answer is read in the language it was written in and never with the
    # default voice: `answer_default_lang` keeps `tts_voice`, the rest take the built-in voices in their listed
    # order. The built-in service speaks English only, so these are the names to replace with the voices of the
    # service the owner points `tts_url` at. `tests/test_voice_language.py` holds every answer language to an entry.
    tts_voices: dict[str, str] = Field(
        default_factory=lambda: {
            "en": "Jasper",
            "tr": "Bella",
            "de": "Luna",
            "fr": "Bruno",
            "es": "Rosie",
            "it": "Hugo",
            "pt": "Kiki",
            "nl": "Leo",
        }
    )
    tts_key_file: str = ""
    tts_speed: float = Field(1.0, gt=0)
    tts_timeout_s: float = Field(30.0, gt=0)
    tts_retry_wait_s: float = Field(2.0, ge=0)
    # one request carries one sentence of at most this many characters (the service takes 5000)
    tts_sentence_max_chars: int = Field(400, ge=20, le=5000)
    tts_max_chars: int = Field(6000, ge=20)
    tts_enabled: bool = False
    # a transcript made only of these phrases (cleaned, ignoring case and punctuation) is acknowledged without a model call
    chatter_phrases: list[str] = Field(
        default_factory=lambda: [
            "testing",
            "test",
            "i'm just testing",
            "hello",
            "hi",
            "hey",
            "can you hear me",
            "are you there",
            "one two three",
            "okay",
        ]
    )


class CastConfig(BaseModel):
    """The credited cast of a film or an episode (`castlist.py`), read from TMDB for the research
    "who is that actor" question, and from Wikidata main cast with Commons photos for an episode when TMDB
    has no key or no answer.

    The TMDB service needs an API key. Its *name* is a config field (`tmdb_key_env`) and the key itself is read
    from the environment when a cast is asked for: it is never in this file, never logged and never in an error
    message. Without that variable TMDB is off and the lookup falls back to Wikidata for an episode. Each answer
    is cached per title for `cache_days`. Nothing here compares a face.
    """

    tmdb_key_env: str = "UTUBOT_TMDB_KEY"
    timeout_s: float = Field(10.0, gt=0)
    # the credited people kept per title, main cast first and guests after
    people_max: int = Field(30, ge=1)
    # one answer of the service is held to this many bytes while it is read
    response_max_bytes: int = Field(1024 * 1024, ge=1024)
    # a cached cast answer is fresh for this many days
    cache_days: int = Field(30, ge=1)


class ResearchModeSearchConfig(BaseModel):
    """The SearXNG endpoint of research mode (`ai/RESEARCH_MODE_PLAN.md`, 2.4). A configured service, reached
    directly: `url` has no default because a personal address never enters the tree; empty means not configured."""

    url: str = ""
    # sent as the SearXNG `language` parameter; empty asks for the engine's default
    language: str = ""
    timeout_s: float = Field(15.0, gt=0)
    max_bytes: int = Field(1024 * 1024, ge=1024)
    max_redirects: int = Field(3, ge=0)
    # at most one search in flight and this long between two searches
    min_interval_s: float = Field(1.0, ge=0)


class ResearchModeUrlsConfig(BaseModel):
    """The deny and allow lists of research mode (2.4). Both are suffix matches on the host. `allow_hosts` is
    empty by default (every public host); when filled, only those are fetched."""

    # every YouTube access stays behind `YoutubeGate`; research never fetches YouTube
    deny_hosts: list[str] = Field(
        default_factory=lambda: [
            "youtube.com",
            "youtu.be",
            "googlevideo.com",
            "ytimg.com",
            "youtube-nocookie.com",
        ]
    )
    allow_hosts: list[str] = Field(default_factory=list)


class ResearchModeConfig(BaseModel):
    """Research mode: answers about a video that are looked up on the open web, with sources
    (`ai/RESEARCH_MODE_PLAN.md`). Off until `enabled`; checkpoint 2 lands the search, fetch, extraction and
    caches without any model call. The plan's `[research]` section is the phone research's (`ResearchConfig`),
    which landed first, so research mode keeps its own section and package."""

    enabled: bool = False
    search: ResearchModeSearchConfig = Field(default_factory=ResearchModeSearchConfig)
    urls: ResearchModeUrlsConfig = Field(default_factory=ResearchModeUrlsConfig)
    # the plan's bounds (2.1) that the search and fetch stages use; the model bounds come with checkpoint 3
    results_per_query: int = Field(8, ge=1)
    max_pages: int = Field(10, ge=1)
    max_pages_per_host: int = Field(3, ge=1)
    query_max_chars: int = Field(120, ge=10)
    # fetch (2.4): public addresses only, default ports, one request per host at a time
    fetch_timeout_s: float = Field(20.0, gt=0)
    page_max_bytes: int = Field(2 * 1024 * 1024, ge=1024)
    page_max_redirects: int = Field(4, ge=0)
    host_min_interval_s: float = Field(2.0, ge=0)
    # a page under this many extracted characters, a 401/403/429 or a redirect to a login path is "refused"
    min_text_chars: int = Field(400, ge=0)
    # extraction and caches (2.4, 2.6)
    page_store_chars: int = Field(200000, ge=100)
    search_ttl_h: int = Field(24, ge=0)
    page_ttl_d: int = Field(7, ge=0)
    page_fail_ttl_h: int = Field(1, ge=0)
    robots_ttl_h: int = Field(24, ge=0)


class WatchAlongRoles(BaseModel):
    """Model aliases of the watch-along engine roles (`ai/CONTRACT.md`, "Watch along"). A bare alias runs on
    `[watchalong] provider`; `provider:alias` names another one. Nothing here falls back to a cloud engine."""

    watcher: str = "watch-vision"
    planner: str = "watch-plan"
    talker: str = "watch-talk"


class WatchAlongShares(BaseModel):
    """Each role's share of `engine_s_per_hour`. A role at its share stops its own work first."""

    watcher: float = Field(0.35, ge=0, le=1)
    planner: float = Field(0.25, ge=0, le=1)
    talker: float = Field(0.40, ge=0, le=1)


class WatchAlongConfig(BaseModel):
    """Watch along: a persona that watches a YouTube video with the viewer (`ai/CONTRACT.md`, "Watch along").
    Off until `enabled`; every model call runs in the background class and inside `engine_s_per_hour`."""

    enabled: bool = False
    # the model provider (`[llm.providers.<name>]`) of bare role aliases; empty: the default provider.
    # Give watch-along its own gateway client token by pointing this at its own provider table.
    provider: str = ""
    roles: WatchAlongRoles = Field(default_factory=WatchAlongRoles)
    shares: WatchAlongShares = Field(default_factory=WatchAlongShares)
    # engine time per hour for one viewer, across roles; questions always pass
    engine_s_per_hour: int = Field(600, ge=0)
    engine_s_per_hour_max: int = Field(3600, ge=1)
    # the whole budget fractions at which pre-watch stops and the picture depth drops (a role share stops that role)
    prewatch_stop_share: float = Field(0.7, ge=0, le=1)
    depth_drop_share: float = Field(0.85, ge=0, le=1)
    # a queue wait longer than this, or a busy answer, pauses pre-watch and drops the depth one level
    busy_queue_ms: int = Field(8000, ge=1)
    busy_pause_s: float = Field(120.0, ge=0)
    # the loop
    tick_s: float = Field(2.0, gt=0)
    # the TV reports about every 30 s; the playhead is extrapolated from the last report by at most this long
    extrapolate_max_s: float = Field(35.0, ge=0)
    # a report that differs from the extrapolated position by more than this is a seek
    seek_jump_s: float = Field(10.0, ge=0)
    caption_retry_s: float = Field(20.0, gt=0)
    session_idle_end_s: float = Field(1800.0, gt=0)
    # the TV reports about every `tv_report_s`; a state older than `tv_stale_reports` reports counts as no TV (not while paused)
    tv_report_s: float = Field(30.0, gt=0)
    tv_stale_reports: int = Field(3, ge=1)
    # a session ends when its page has not asked for events for this long
    poll_idle_end_s: float = Field(600.0, gt=0)
    probe_retry_s: float = Field(60.0, gt=0)
    probe_retry_max_s: float = Field(3600.0, gt=0)
    # a transcript that failed, or a caption request that was refused, is not tried again before this long
    transcript_retry_s: float = Field(900.0, gt=0)
    # while a TV plays the video, the TV's own caption upload is waited for this long before YouTube is asked
    client_captions_wait_s: float = Field(120.0, gt=0)
    # after this many failed speech-to-text jobs a video is unavailable for 6 times `transcript_retry_s`
    transcript_attempts_max: int = Field(3, ge=1)
    # a film's subtitle line runs to the next line the TV sent or this many seconds (the TV sends start times only)
    film_line_s: float = Field(4.0, gt=0)
    # subtitle lines of a film kept per session; over this many the earliest times are dropped
    film_lines_max: int = Field(600, ge=1)
    # the whole call, queue included, may take at most this long
    call_deadline_s: float = Field(90.0, gt=0)
    # pictures: one frame about every `glance_frame_s` of watching; allowed range per persona and setting
    glance_frame_s: int = Field(30, ge=5, le=600)
    glance_frame_min_s: int = Field(10, ge=1)
    glance_frame_max_s: int = Field(600, ge=5)
    vision_max_tokens: int = Field(120, ge=20)
    vision_failures_max: int = Field(3, ge=1)
    frame_max_chars: int = Field(400, ge=50)
    # remarks
    cooldown_s: int = Field(90, ge=0)
    decision_min_new_chars: int = Field(80, ge=0)
    # video seconds between two decisions (at most two a minute)
    decision_interval_s: int = Field(30, ge=0)
    decision_max_tokens: int = Field(220, ge=50)
    threshold_high: float = Field(0.95, ge=0, le=1)
    threshold_low: float = Field(0.35, ge=0, le=1)
    talk_step: int = Field(15, ge=1)
    bias_step: float = Field(0.05, ge=0, le=1)
    remark_max_chars: int = Field(220, ge=20)
    answer_max_tokens: int = Field(320, ge=50)
    answer_max_chars: int = Field(700, ge=50)
    ask_max_chars: int = Field(500, ge=1)
    ask_max_active: int = Field(3, ge=1)
    quiet_default_s: int = Field(600, ge=1)
    quiet_max_s: int = Field(3 * 3600, ge=1)
    chars_per_s: float = Field(15.0, gt=0)
    gap_margin_s: float = Field(0.8, ge=0)
    late_max_s: float = Field(20.0, ge=0)
    # a remark needs heard speech: the playhead may be this far past the last heard line before it stops commenting
    gap_tolerance_s: float = Field(20.0, ge=0)
    # with a transcript, a quiet gap is looked for this long; none then follows the persona's no_gap_mode
    gap_wait_s: float = Field(4.0, ge=0)
    # how long the page says "Updated to vN" after a persona changed mid-watch
    reload_notice_s: float = Field(300.0, ge=0)
    release_lead_s: float = Field(0.5, ge=0)
    # how long a remark waits for its voice before it is shown as text
    speech_wait_s: float = Field(8.0, ge=0)
    # the append-only prefix of the live strategy (see `prefix.py`)
    prefix_max_tokens: int = Field(6000, ge=500)
    chars_per_token: float = Field(4.0, gt=0)
    epoch_keep_s: int = Field(180, ge=0)
    prime_min_new_chars: int = Field(600, ge=0)
    # prompt-cache probe and the automatic strategy
    probe_tokens: int = Field(2000, ge=100)
    probe_extra_tokens: int = Field(200, ge=10)
    probe_max_age_s: int = Field(86400, ge=60)
    cache_ttft_ratio: float = Field(0.5, gt=0, le=1)
    live_ttft_ms: int = Field(4000, ge=1)
    # pre-watch
    digest_chunk_s: int = Field(90, ge=10)
    digest_max_tokens: int = Field(700, ge=100)
    digest_input_chars: int = Field(9000, ge=500)
    prewatch_lead_s: int = Field(300, ge=0)
    prewatch_commit_s: int = Field(120, ge=0)
    scene_line_max_chars: int = Field(300, ge=20)
    # research and fact-check remarks (a persona's own allowance applies as well)
    research_poll_s: float = Field(2.0, gt=0)
    # built-in voices (the speech service's own names; see `[research] tts_*`)
    voices: list[str] = Field(
        default_factory=lambda: ["Bella", "Jasper", "Luna", "Bruno", "Rosie", "Hugo", "Kiki", "Leo"]
    )
    voice_preview_text: str = "Hello, this is how I sound. Shall we watch something?"
    voice_preview_per_min: int = Field(6, ge=1)
    # events and storage
    long_poll_max_ms: int = Field(25000, ge=0)
    events_page_max: int = Field(100, ge=1)
    keep_days: int = Field(7, ge=1)
    personas_max: int = Field(30, ge=3)
    prompt_max_chars: int = Field(4000, ge=100)
    persona_versions_max: int = Field(50, ge=1)

    @property
    def tv_stale_s(self) -> float:
        return self.tv_report_s * self.tv_stale_reports


class StremioConfig(BaseModel):
    """The two Stremio endpoints (one host, `api.strem.io`) the server reaches for a films library import.

    `auth` logs in (email + password -> auth key); `datastore` reads the library with that key.
    Both are the public Stremio service; the library read is pinned to the datastore host so the
    auth key cannot be sent elsewhere.
    """

    auth_url: str = Field(default="https://api.strem.io/api/login")
    datastore_url: str = Field(default="https://api.strem.io/api/datastoreGet")
    addon_collection_url: str = Field(default="https://api.strem.io/api/addonCollectionGet")
    # stremio-core DatastoreRequest with DatastoreCommand::Put: the library write of the two-way states sync
    datastore_put_url: str = Field(default="https://api.strem.io/api/datastorePut")
    # Films open: the states are synced with Stremio when the last sync is older than this
    open_sync_min_age_s: float = Field(default=300.0, ge=0.0)
    # A change made on a TV or the web is pushed to Stremio after this delay, so a burst goes out as one write
    push_delay_s: float = Field(default=5.0, ge=0.0)
    # the catalog rows of the user's add-ons (stremio_catalogs.py)
    max_catalog_bytes: int = Field(default=2 * 1024 * 1024, ge=65536)
    catalog_rows_ttl_s: float = Field(default=3600.0, gt=0.0)
    catalog_page_ttl_s: float = Field(default=600.0, gt=0.0)
    max_catalog_rows: int = Field(default=40, ge=1, le=200)
    max_catalog_items: int = Field(default=100, ge=1, le=500)
    timeout_s: float = Field(default=20.0, gt=0.0)
    max_library_bytes: int = Field(default=8 * 1024 * 1024, ge=1024 * 1024)
    refresh_interval_s: float = Field(default=24 * 3600.0, gt=0.0)
    refresh_check_s: float = Field(default=3600.0, gt=0.0)


class FilmRatingsConfig(BaseModel):
    """The scores of a title (IMDb, Rotten Tomatoes), asked by IMDb id from one public ratings service.

    The service needs an API key. Its *name* is a config field; the key itself is read from the
    environment when a title is fetched, never stored, never logged and never sent to a client.
    Without the variable the feature is off and every answer says so (`film_ratings.py`).
    """

    url: str = "https://www.omdbapi.com"
    api_key_env: str = "UTUBOT_OMDB_API_KEY"
    # A score of a title changes with a new season or a re-release, so it is kept for a month.
    ttl_s: float = Field(default=30 * 24 * 3600.0, gt=0.0)
    # A title the service does not know (or an outage) is asked again after this wait, not on every open.
    retry_s: float = Field(default=24 * 3600.0, gt=0.0)
    # At most this many titles one request asks for, and this many fetched at a time.
    max_ids: int = Field(default=120, ge=1, le=500)
    max_parallel: int = Field(default=6, ge=1, le=16)
    max_bytes: int = Field(default=64 * 1024, ge=1024)
    timeout_s: float = Field(default=10.0, gt=0.0)
    # IMDb's daily files (`title.ratings.tsv.gz`, `title.episode.tsv.gz`): the IMDb score and votes of a series and
    # its episodes, kept only for the series in the owner's lists and with no key. The downloads are streamed,
    # checked for free disk first and deleted afterwards (`film_ratings.py`).
    imdb_ratings_url: str = "https://datasets.imdbws.com/title.ratings.tsv.gz"
    imdb_episode_url: str = "https://datasets.imdbws.com/title.episode.tsv.gz"
    imdb_max_age_s: float = Field(default=24 * 3600.0, gt=0.0)
    imdb_retry_s: float = Field(default=3600.0, gt=0.0)
    imdb_min_free_bytes: int = Field(default=256 * 1024 * 1024, ge=0)
    imdb_max_download_bytes: int = Field(default=128 * 1024 * 1024, ge=1024)
    imdb_timeout_s: float = Field(default=120.0, gt=0.0)
    imdb_work_dir: str = ""
    imdb_download_dir: str = ""


class FilmSyncConfig(BaseModel):
    """Subtitle auto-sync (`subsync.py`): the verdict rules of the fit and the sync job's limits.

    The fit turns the text anchors of a few sampled windows into one verdict for the whole file
    (new cue time = `scale * old + offset_ms`); the job listens to the film through the seek proxy
    under `max_bytes` and keeps the last windows as evidence.
    """

    # Fewer anchors than this in all windows, or fewer windows with anchors: uncertain, nothing changes.
    min_anchors: int = Field(default=12, ge=1)
    min_windows: int = Field(default=2, ge=1)
    # This share of the anchors on one line: the line is accepted (in sync, or a shift worth applying).
    inlier_share: float = Field(default=0.7, gt=0.0, le=1.0)
    # An anchor counts on the line within this of it (also the held-out prediction tolerance).
    tolerance_s: float = Field(default=0.5, gt=0.0)
    # A frame-rate ratio replaces scale 1 only when its share beats it by this, with anchors from at least 3 windows.
    scale_gain: float = Field(default=0.2, ge=0.0, le=1.0)
    # The per-window medians this far apart: a different cut of the film, not a shift.
    cut_spread_s: float = Field(default=1.5, gt=0.0)
    # An offset below this is nothing to change (the dead band around zero).
    dead_band_ms: int = Field(default=250, ge=0)
    # An offset above this is not a sync of this file.
    max_offset_s: float = Field(default=600.0, gt=0.0)
    # High confidence needs a median residual at most this many milliseconds.
    max_median_error_ms: int = Field(default=250, ge=0)
    # The film bytes one sync job may read through the proxy (2 GiB).
    max_bytes: int = Field(default=2 * 1024 * 1024 * 1024, ge=1024)
    # One audio window's ffmpeg run, and the whole sync job.
    window_timeout_s: float = Field(default=45.0, gt=0.0)
    job_timeout_s: float = Field(default=180.0, gt=0.0)
    # At most this many sync jobs at a time.
    max_jobs: int = Field(default=1, ge=1)
    # Window recordings kept as evidence of the last sync.
    evidence_max_files: int = Field(default=200, ge=1)
    # The lowest accepted scale of the fitted line.
    scale_min: float = Field(default=0.9, gt=0.0)
    # The highest accepted scale of the fitted line.
    scale_max: float = Field(default=1.1, gt=0.0)
    # A free slope this close to a known frame-rate ratio snaps to that exact ratio.
    scale_snap_tolerance: float = Field(default=0.0015, ge=0.0)
    # The fitted scale is used only with anchors from at least this many windows.
    scale_min_windows: int = Field(default=3, ge=1)
    # A free scale is kept only when the median residual is at most this many milliseconds.
    free_scale_median_ms: int = Field(default=150, ge=0)
    # High confidence needs at least this many windows with anchors.
    high_windows: int = Field(default=4, ge=1)
    # High confidence needs this many windows with anchors when the film is shorter than short_film_s.
    high_windows_short: int = Field(default=3, ge=1)
    # A film shorter than this many seconds uses high_windows_short.
    short_film_s: float = Field(default=1800.0, gt=0.0)
    # High confidence needs at least this many anchors.
    high_anchors: int = Field(default=25, ge=1)
    # High confidence needs a 95th percentile residual at most this many milliseconds.
    high_p95_ms: int = Field(default=600, ge=0)
    # The held-out window passes when at least this share of its anchors fit the prediction.
    heldout_share: float = Field(default=0.7, gt=0.0, le=1.0)
    # Medium confidence needs at least this many anchors.
    medium_anchors: int = Field(default=10, ge=1)
    # Medium confidence needs a median residual at most this many milliseconds.
    medium_median_ms: int = Field(default=350, ge=0)


class FilmsConfig(BaseModel):
    """Film cuts: the transcript of a film comes from its subtitles, found by IMDb id.

    The server asks a Stremio subtitles add-on (OpenSubtitles v3 by default) for the title's
    subtitles. Only the IMDb id, season and episode and the stream's file name and size are sent,
    never anything about the user. A subtitle is used only when its timing fits the release.
    """

    # The subtitles sources in the order they are asked (Stremio add-on style). `subtitles_url` is the
    # first one, kept for older configs; `subtitles_urls` lists them all, the first entry wins.
    subtitles_url: str = "https://opensubtitles-v3.strem.io"
    subtitles_urls: list[str] = Field(default_factory=list)
    # The Stremio meta add-on (Cinemeta by default) that names an episode when the TV has no name for it.
    # The catalogue (Cinemeta-style `/meta/series/<imdb>.json`) of a series: the episode titles and
    # the numbering the fallbacks need. Only the IMDb id of the series leaves the server.
    meta_url: str = "https://v3-cinemeta.strem.io"
    max_meta_bytes: int = Field(default=1024 * 1024, ge=1024)
    # The server's episode list of a series (`film_episodes.py`): refreshed after this age, and a failed fetch is asked again after the retry wait.
    episodes_max_age_s: float = Field(default=24 * 3600.0, gt=0.0)
    episodes_retry_s: float = Field(default=3600.0, gt=0.0)
    # At most this many episode lists are fetched in the background by one progress write; the rest wait for the daily pass.
    episodes_kick_max: int = Field(default=5, ge=0)
    # How long a paired device may stay behind the newest progress before it is named as showing an old Continue watching list.
    continue_seen_wait_hours: float = Field(default=24.0, gt=0)
    # How often the daily consistency check runs for every active user's devices.
    continue_seen_check_s: float = Field(default=86400.0, gt=0.0)
    # The characters a kept episode synopsis is cut to (the details screen shows a few lines of it); 0 keeps it whole.
    episode_synopsis_chars: int = Field(default=500, ge=0)
    # TVmaze (`film_episodes.py`): fills a missing episode description and carries the episode's TVmaze score (the IMDb
    # score wins when known). It is asked slowly, cached per series for `tvmaze_cache_days`, and guest stars are asked
    # only when an episode page opens.
    tvmaze_url: str = "https://api.tvmaze.com"
    tvmaze_cache_days: int = Field(default=30, ge=1)
    tvmaze_retry_s: float = Field(default=3600.0, gt=0.0)
    tvmaze_max_calls: int = Field(default=20, ge=1)
    tvmaze_window_s: float = Field(default=10.0, gt=0.0)
    tvmaze_timeout_s: float = Field(default=2.0, gt=0.0)
    tvmaze_max_bytes: int = Field(default=1024 * 1024, ge=1024)
    # The guest stars kept per episode (name and role), in the order TVmaze names them.
    episode_guest_max: int = Field(default=10, ge=1)
    # Hosts besides the add-on's own that subtitle files may be downloaded from even when they
    # resolve to a private address (an add-on on the LAN serving its own files). Empty by default:
    # a subtitle address in an add-on's answer is otherwise held to the public-address rules.
    download_hosts: list[str] = Field(default_factory=list)
    # Origins a film's poster may be shown from on the phone (the page's image policy allows
    # exactly these): the poster a TV sends from any other origin is not stored.
    poster_origins: list[str] = Field(default_factory=lambda: ["https://images.metahub.space"])
    timeout_s: float = Field(default=20.0, gt=0.0)
    max_subtitle_bytes: int = Field(default=2 * 1024 * 1024, ge=1024)
    max_candidates_tried: int = Field(default=3, ge=1)
    # Film frames read for the OpenSubtitles file hash (the hash is sent to the add-on, never the bytes).
    hash_frames: bool = True
    # The last cue may end this much after the stream (credits, a trailing cue) before the
    # subtitle is refused: the larger of the two.
    end_margin_s: float = Field(default=60.0, ge=0.0)
    end_margin_frac: float = Field(default=0.02, ge=0.0)
    # The last cue must reach this share of the stream, and the cues together must cover this
    # share of it (a partial file or a different cut of the film would not).
    min_last_cue_frac: float = Field(default=0.75, gt=0.0, le=1.0)
    min_cover_frac: float = Field(default=0.08, gt=0.0, le=1.0)
    min_cues: int = Field(default=30, ge=1)
    # A subtitle synced to another frame rate drifts: refused when its frame rate and the
    # stream's (when the TV knows it) differ by more than this fraction.
    fps_tolerance: float = Field(default=0.01, ge=0.0)
    # A cut applies to a stream whose length differs from the one it was built for by up to this
    # (subtitle sync is not frame exact, and the details screen only knows the length it saw).
    apply_tolerance_ms: int = Field(default=30_000, ge=0)
    # Stremio account: log in (api/auth) and read the library (datastoreGet on libraryItem). The
    # server keeps only the returned auth key; the password never leaves this call.
    stremio: StremioConfig = Field(default_factory=StremioConfig)
    # The scores of a title (IMDb, Rotten Tomatoes) shown on the films cards and details (`film_ratings.py`).
    ratings: FilmRatingsConfig = Field(default_factory=FilmRatingsConfig)
    # Subtitle auto-sync (`subsync.py`): the fit of the window anchors and the sync job's limits.
    sync: FilmSyncConfig = Field(default_factory=FilmSyncConfig)

    def source_urls(self) -> list[str]:
        """Every subtitles source in the order it is asked, without repeats: `subtitles_url` first."""
        urls = [u.strip().rstrip("/") for u in [self.subtitles_url, *self.subtitles_urls]]
        return list(dict.fromkeys(u for u in urls if u))


class ClassConfig(BaseModel):
    """What one user class may start; `UserPolicy` and the cut/watched limits still apply."""

    cut_mode: Literal["quick", "watched"] = "quick"
    watched_effort: Literal["keyframes", "standard", "dense"] = "keyframes"
    watched_max_effort: Literal["keyframes", "standard", "dense"] = "keyframes"
    max_active_cuts: int = Field(default=2, ge=0)
    routes: dict[str, list[str]] = Field(
        default_factory=lambda: {"text": ["local"], "pictures": ["local"], "speech": ["local"]}
    )

    @model_validator(mode="after")
    def _effort_order(self) -> ClassConfig:
        levels = {"keyframes": 0, "standard": 1, "dense": 2}
        if levels[self.watched_effort] > levels[self.watched_max_effort]:
            raise ValueError("watched_effort is above watched_max_effort")
        return self


class ClassesConfig(BaseModel):
    """Per-class defaults; the config keys are `[classes.prime]` and `[classes.normal]`."""

    prime: ClassConfig = Field(
        default_factory=lambda: ClassConfig(
            cut_mode="watched",
            watched_effort="standard",
            watched_max_effort="dense",
            routes={"text": ["local", "cloud"], "pictures": ["claimed"], "speech": ["local"]},
        )
    )
    normal: ClassConfig = Field(default_factory=ClassConfig)

    def for_class(self, klass: str) -> ClassConfig:
        return self.prime if klass == "prime" else self.normal


class EngineClaimConfig(BaseModel):
    """The engine claim service (`ai/ENGINE_CLAIM_CONTRACT.md`); without it `claimed` is unavailable."""

    url: str
    token_env: str
    engine: str
    ttl_s: int = Field(default=1800, ge=1)
    renew_every_s: int = Field(default=300, ge=1)
    renew_retry_s: int = Field(default=20, ge=1)
    claim_wait_max_s: int = Field(default=900, ge=1)
    release_idle_s: int = Field(default=60, ge=1)
    claim_retry_max: int = Field(default=1, ge=1)


class SpeechConfig(BaseModel):
    """Voice prompts for director's cuts: the phone's recording goes to the gateway only.

    `alias` is the gateway transcription alias (the `/v1/audio/transcriptions` route);
    without it the speech route reports "not configured". The upload has its own cap because
    audio is far larger than the JSON bodies the global `security.max_body_bytes` covers.
    """

    # The live gateway route (oMLX whisper) refuses a chunk over about 55 s (upstream 500,
    # "Engine not started"). A longer WAV recording (a film cut is described at length,
    # up to `long_record_s`; the phone's `max_record_s` stays below the limit) is cut here into pieces of `chunk_s` at quiet points, transcribed
    # one after the other and joined, so the client records once.
    alias: str = ""
    provider: str | None = None
    max_upload_bytes: int = 8 * 1024 * 1024
    max_record_s: int = 50
    long_record_s: int = 120
    chunk_s: int = 45
    per_user_per_min: int = 10
    timeout_s: float = 60.0
    language: str | None = None
    # the phrases that end a hands-free capture (no silence end); `thanks jarvis` is opt-in because
    # Whisper invents `thank you` on silence
    stop_phrases: list[str] = Field(default_factory=lambda: ["send it jarvis", "goodbye jarvis"])


class SettingsSyncConfig(BaseModel):
    """Web settings (ai/WEB_SETTINGS_PLAN.md): the schema, the device channel and the history.

    Off by default: with `enabled = false` the routes answer 404, `GET /v1/me` has no
    `features.settings_sync` and the settings document has no `values`.
    """

    enabled: bool = False
    audit_days: int = Field(180, ge=1)
    audit_max_rows_per_user: int = Field(5000, ge=1)
    max_changes_per_post: int = Field(200, ge=1)
    max_body_bytes: int = Field(65536, ge=1024)
    history_max: int = Field(200, ge=1)
    # the longest a TV's settings request may be held open waiting for a change (the long poll)
    long_poll_max_ms: int = Field(20000, ge=0)


class VoiceConfig(BaseModel):
    """Voice control (ai/VOICE_CONTROL_PLAN.md): consent, history and the live server's address.

    Off by default: with `enabled = false` the voice routes answer 404, `GET /v1/me` says
    `features.voice = false` and `/setup.json` has no `realtime_url`.
    """

    enabled: bool = False
    # where the proxy sends the live server; `realtime_url` of /setup.json is public_base_url + this
    realtime_path: str = "/rt"
    # how long the command text and outcome are kept unless the user chose another number (0 keeps nothing)
    retention_days: int = Field(30, ge=0, le=365)
    max_text_chars: int = Field(500, ge=1)
    max_args_bytes: int = Field(4096, ge=2)
    history_page_max: int = Field(200, ge=1)
    commands_per_min: int = Field(120, ge=1)
    # how often the retention job walks every user's command history and drops the expired rows
    prune_interval_s: float = Field(VOICE_PRUNE_INTERVAL_S, gt=0)
    # the command channel to a paired TV (`device_commands.py`): a command lives `command_ttl_s` and is
    # sent once, a TV's long poll is held at most `command_poll_max_ms`, its record is kept
    # `command_keep_s` so a late ack still lands, and a text argument is at most `command_arg_chars`
    command_ttl_s: float = Field(10.0, gt=0)
    command_poll_max_ms: int = Field(25_000, ge=0)
    command_keep_s: float = Field(600.0, gt=0)
    command_arg_chars: int = Field(200, ge=1)
    # the TV waker of the host (`GET /state?tv=`, `POST /wake?tv=`): the wake call before a briefing is sent to an idle TV.
    # Unset `tv_waker_url` sends without a wake; the bearer token comes from the env var named by `tv_waker_token_env`
    # (the vault item `tv-waker-token` supplies it through `vault-run`).
    tv_waker_url: str = ""
    tv_waker_token_env: str = "TV_WAKER_TOKEN"
    tv_waker_wake_path: str = "/wake"
    tv_waker_timeout_s: float = Field(8.0, gt=0)
    # paired device name -> the waker's short TV name (`tv-tcl` -> `tcl`)
    tv_waker_names: dict[str, str] = Field(default_factory=dict)


WORDS_REAL_MIN_SHARE = 0.9
ASR_KIND_OPENAI = "openai"
ASR_KIND_FASTER_WHISPER = "faster_whisper"
LEGACY_ENGINE_NAME = "default"
DEFAULT_OPENAI_ASR_MODEL = "whisper-1"
DEFAULT_FASTER_WHISPER_MODEL = "small"


class AsrEngineConfig(BaseModel):
    """One speech-to-text engine of the chain (`[[captions.asr_engines]]`)."""

    name: str
    kind: Literal["openai", "faster_whisper"] = ASR_KIND_OPENAI
    url: str = ""
    model: str = ""
    api_key_env: str | None = None
    key_optional: bool = False
    languages: list[str] = Field(default_factory=list)
    max_chunk_s: int = Field(default=600, ge=0)
    max_parallel: int = Field(default=1, ge=1)
    timeout_s: float = 900.0
    priority: int = 100
    background_only: bool = False
    speed_factor: float = 1.5
    overhead_s: float = 2.0
    compute_type: str | None = None
    threads: int | None = None
    # how an openai-kind server is asked for word times; "auto" probes `both` first (see engines.py)
    word_timestamps: Literal["auto", "granularities", "flag", "both", "none"] = "auto"
    # extra multipart form fields sent with every request (never a secret)
    extra_form: dict[str, str] = Field(default_factory=dict)
    # faster_whisper kind only: let each window see the previous text (off: fewer repeat loops)
    condition_on_previous_text: bool = False

    @model_validator(mode="after")
    def _defaults(self) -> AsrEngineConfig:
        if not self.model:
            self.model = (
                DEFAULT_FASTER_WHISPER_MODEL
                if self.kind == ASR_KIND_FASTER_WHISPER
                else DEFAULT_OPENAI_ASR_MODEL
            )
        if self.kind == ASR_KIND_OPENAI and not self.url:
            raise ValueError(f"asr engine {self.name}: kind openai needs a url")
        self.languages = [lang.strip().lower() for lang in self.languages if lang.strip()]
        return self


class CaptionsConfig(BaseModel):
    asr_engines: list[AsrEngineConfig] = Field(default_factory=list)
    asr_unhealthy_s: float = 300.0
    asr_failure_window_s: float = 600.0
    asr_warmup_wait_s: float = Field(
        default=90.0, ge=0
    )  # total wait for an engine that is still starting
    asr_warmup_retry_s: float = Field(default=3.0, gt=0)  # first pause; doubles each retry
    asr_warmup_max_step_s: float = Field(default=20.0, gt=0)  # longest single pause
    asr_chunk_overlap_s: float = 2.0
    # speech to text of a video longer than `asr_part_min_s` is stored piece by piece: pieces of `asr_part_s` seconds
    asr_part_s: float = Field(600.0, gt=0)
    asr_part_min_s: float = Field(3600.0, gt=0)
    asr_backend: Literal["openai", "faster_whisper"] = ASR_KIND_OPENAI
    asr_url: str = "http://127.0.0.1:8000/v1/audio/transcriptions"
    asr_api_key_env: str = "UTUBOT_ASR_API_KEY"
    asr_model: str = "whisper-1"
    asr_timeout_s: float = 1800.0
    whisper_model: str = "small"
    whisper_compute_type: str = "int8"
    whisper_threads: int = 8
    diarization: str = "none"
    hf_token_env: str = "UTUBOT_HF_TOKEN"
    sample_rate: int = 16000
    max_duration_s: int = 3 * 3600
    keep_media: bool = False
    max_chars_per_line: int = 42
    max_lines: int = 2
    min_cue_s: float = 1.0
    max_cue_s: float = 7.0
    max_cps: float = 20.0
    align_silence: bool = True
    align_window_s: float = 0.4
    silence_min_s: float = 0.25
    translate_to: str = "en"
    proofread: bool = True
    proofread_batch: int = Field(default=40, ge=1)
    proofread_max_ratio: float = 1.6
    proofread_context_chars: int = 600
    # `segment.split_cue`: a split point may move this share of the cue's time from the character
    # proportion to reach a wider pause between words
    split_search_frac: float = Field(default=0.2, ge=0, le=1)
    separation: Literal["off", "demucs"] = "off"
    separation_cmd: list[str] = Field(default_factory=lambda: ["demucs", "--two-stems", "vocals"])
    separation_timeout_s: float = 3600.0
    speaker_gap_s: float = 1.0
    sentence_gap_s: float = 0.6
    job_concurrency: int = 1
    job_poll_s: float = 2.0
    asr_speed_factor: float = 1.5
    asr_overhead_s: int = 30
    download_overhead_s: float = 5.0
    download_speed_factor: float = 300.0
    transcribe_max_active_per_user: int = 5
    job_max_attempts: int = 3
    media_orphan_age_s: int = 3600
    max_download_bytes: int = 400 * 1024 * 1024
    audio_format: str = "bestaudio/best"
    asr_chunk_s: int = 600
    translate_batch: int = 40
    translate_max_untranslated_share: float = Field(0.1, ge=0.0, le=1.0)
    job_events_max: int = 400
    delivery_coalesce_s: float = 300.0
    delivery_events_max: int = 50
    # an engine that returns no word times is passed over while another engine remains in the chain
    asr_words_required: bool = False
    # share of words with real engine times at or above which a transcript counts as "real"
    words_real_min_share: float = WORDS_REAL_MIN_SHARE
    # word-time repair (`captions/wordtimes.py`)
    word_min_s: float = 0.06  # a word shorter than this is zero-length and gets borrowed time
    word_max_s: float = 1.2  # a word longer than this is stretched (usually over a pause)
    word_char_s: float = 0.09  # nominal spoken seconds per character
    word_nominal_min_s: float = 0.2  # lower bound of the nominal word length
    word_rate_max: float = 7.0  # words per second above which a run of words is squeezed
    word_squeeze_min_words: int = Field(default=4, ge=2)  # shortest run counted as squeezed
    # "words": cues come from the words' own times; "legacy": the old caption-window merge
    timing_mode: Literal["words", "legacy"] = "words"
    # `utubot captions-regen` queues at most this many tracks per run unless --limit says otherwise
    regen_limit_default: int = Field(default=20, ge=1)
    cue_linger_s: float = 0.2  # a cue stays on screen this long after its last word (if room)
    # sync metric (`captions/syncscore.py`): a phrase onset is "hit" when the nearest cue start lies
    # within [-sync_early_s, +sync_late_s] of it, "loose" within sync_loose_s
    sync_late_s: float = 0.3
    sync_early_s: float = 0.5
    sync_loose_s: float = 1.0
    # check against YouTube's own word times (`captions/reference.py`): the audio is cut into blocks,
    # tokens of both sides are matched inside a block, and a pair counts only when its two starts
    # lie within ref_max_offset_s; a match of fewer tokens than ref_min_run needs a token unique on both sides
    ref_block_s: float = Field(default=60.0, gt=0)
    ref_block_overlap_s: float = Field(default=5.0, ge=0)
    ref_min_run: int = Field(default=2, ge=1)
    ref_max_offset_s: float = Field(default=3.0, gt=0)
    ref_agree_s: float = Field(default=0.3, gt=0)  # "agrees" = within this of the median offset
    ref_region_min_anchors: int = Field(
        default=5, ge=2
    )  # shortest run of anchors that makes a region
    ref_region_off_s: float = Field(
        default=0.6, gt=0
    )  # a region's median differs from the global one by more
    ref_min_anchor_share: float = Field(default=0.2, ge=0, le=1)  # below: too few anchors to judge
    ref_script_gap_share: float = Field(
        default=0.5, ge=0, le=1
    )  # Latin-share gap that means another script
    # chunk review (`captions/sanity.py`): wrong-language and hallucinated chunks are re-listened to,
    # then the segments that are still not speech are dropped
    asr_recheck: bool = True
    asr_recheck_chunk_s: float = Field(default=120.0, gt=0)  # window of the "smaller window" retry
    asr_expected_override_share: float = Field(
        default=0.5, ge=0, le=1
    )  # audio share above which the
    # detected language beats the video's metadata language as the expected one
    # share of the audio heard in one language that makes it the expected one when the video has no
    # metadata language
    asr_expected_dominant_share: float = Field(default=0.8, ge=0, le=1)
    # a language mismatch with nothing else wrong re-listens only while the mismatching chunks are at
    # most this share of the audio (more than that is a bilingual video, not a mislabelled chunk)
    asr_mismatch_minority_share: float = Field(default=0.25, ge=0, le=1)
    # a re-listen in another language replaces the first answer only when it is not clearly worse:
    asr_recheck_min_chars_ratio: float = Field(
        default=0.5, ge=0
    )  # at least this share of the characters
    # without avg_logprob on either side the new answer must hold this share of the first one's characters
    asr_recheck_min_chars_ratio_no_logprob: float = Field(default=0.8, ge=0)
    asr_recheck_logprob_slack: float = Field(
        default=0.3, ge=0
    )  # avg_logprob of its speech not lower by more
    asr_recheck_chars_cap: float = Field(
        default=1.3, ge=1
    )  # more text than this times the first counts as no gain
    asr_recheck_max_share: float = Field(
        default=0.25, ge=0, le=1
    )  # audio share re-listened to per job
    asr_recheck_max_requests: int = Field(default=12, ge=0)  # extra engine requests per job
    sparse_min_chunk_s: float = Field(
        default=60.0, ge=0
    )  # a chunk shorter than this is never "sparse"
    halluc_no_speech_prob: float = 0.6  # a segment above this ...
    halluc_avg_logprob: float = -1.0  # ... and below this is not speech (Whisper's own rule)
    halluc_compression_ratio: float = 2.4  # above this a segment counts as repetitive text
    halluc_repeat_min: int = Field(default=3, ge=2)  # consecutive equal segments that make a loop
    halluc_phrases: list[str] = Field(
        default_factory=lambda: [
            "thank you",
            "thanks for watching",
            "thank you for watching",
            "you",
        ]
    )  # what Whisper makes up over silence or music
    # credit lines Whisper invents over music: dropped in every chunk, whatever the rate
    halluc_credits: list[str] = Field(
        default_factory=lambda: [
            "altyazı m.k.",
            "altyazi m.k.",
            "subtitles by the amara.org community",
            "amara.org",
        ]
    )
    halluc_min_rate: float = 0.5  # words per second below which a phrase above is a phantom
    halluc_chunk_share: float = 0.3  # share of a chunk's seconds flagged that asks for a re-listen
    sparse_chunk_ratio: float = (
        0.15  # a chunk with under this share of the median characters per second
    )
    sparse_min_chunks: int = Field(
        default=3, ge=1
    )  # ... counts only with at least this many chunks
    # `utubot captions-score` defaults
    score_windows: int = Field(default=4, ge=1)
    score_window_s: float = Field(default=120.0, gt=0)
    # `utubot captions-gate`: a candidate track ships only when it beats the baseline on sync
    gate_hit_min: float = 0.60
    gate_hit_margin: float = 0.20
    gate_loose_min: float = 0.85
    gate_words_within_min: float = 0.85
    gate_max_short_cues: int = Field(default=2, ge=0)
    gate_short_cue_s: float = Field(default=0.7, gt=0)
    # the cue-offset tail: absolute median and p95 seconds, and no worse than the baseline
    gate_median_max_s: float = Field(default=0.30, gt=0)
    gate_p95_max_s: float = Field(default=1.0, gt=0)
    # token F1 against a reference translation (`captions/meaning.py`)
    gate_meaning_min: float = Field(default=0.5, ge=0, le=1)
    # a captions job refuses to store a track unless a `captions-gate` attestation says it passed
    gate_required: bool = False
    gate_attestation: str | None = None
    # non-English automatic captions are rebuilt from the audio instead of improved as text
    prefer_asr_non_english: bool = True

    @field_validator("translate_to")
    @classmethod
    def _validate_translate_to(cls, value: str) -> str:
        """The default translation target must be a language code, or an opt-out value.

        Validated here so a bad config default (say `translate_to = "english"`) fails at startup
        instead of making every captions request answer 400.
        """
        return check_translate_target(value, "translate_to")

    def engines(self) -> list[AsrEngineConfig]:
        """The engine chain: `asr_engines`, or the legacy `asr_backend`/`asr_*` keys as one engine."""
        if self.asr_engines:
            return list(self.asr_engines)
        faster = self.asr_backend == ASR_KIND_FASTER_WHISPER
        return [
            AsrEngineConfig(
                name=LEGACY_ENGINE_NAME,
                kind=ASR_KIND_FASTER_WHISPER if faster else ASR_KIND_OPENAI,
                url=self.asr_url,
                model=self.whisper_model if faster else self.asr_model,
                api_key_env=self.asr_api_key_env,
                key_optional=True,
                max_chunk_s=self.asr_chunk_s,
                timeout_s=self.asr_timeout_s,
                speed_factor=self.asr_speed_factor,
                overhead_s=float(self.asr_overhead_s),
                compute_type=self.whisper_compute_type,
                threads=self.whisper_threads,
            )
        ]


TASK_ANSWER = "answer"
TASK_TRIAGE = "triage"
TASK_ANALYSIS = "analysis"
MODEL_TASKS = ("glance", "summary", TASK_ANSWER, TASK_TRIAGE, TASK_ANALYSIS)
# Every feature the admin can point at a gateway alias. These are the `[llm.<task>]` tables; a
# feature with no table (cuts, cuts_vision, cuts_director) is only listed once configured (`feature_configured`).
FEATURE_KEYS = (
    "glance",
    "summary",
    "answer",
    "triage",
    "analysis",
    "captions",
    "cuts",
    "cuts_vision",
    "cuts_director",
    "playback_boundary",
    "briefing",
)
MAX_TOPICS = 50
MAX_TOPIC_CHARS = 80
MAX_MODEL_CHARS = 200
MAX_LANGUAGE_CHARS = 40
MAX_THRESHOLD = 1.01
MAX_TRANSCRIBE_MINUTES = 24 * 60
MAX_SUMMARY_DELAY_MS = 10_000
MAX_INFLATED_MIN_S = 24 * 3600
Threshold = Annotated[float, Field(ge=0.0, le=MAX_THRESHOLD)]


DEFAULT_SUMMARY_DELAY_MS = 1800


MAX_SPEECH_ALIAS_CHARS = 64
SPEECH_ALIAS_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


class UserPolicy(BaseModel):
    """Everything the server keeps per user: filtering rules, models, transcript and TV settings.

    Resolution, lowest to highest: these defaults, `[default_policy]`, the user's `[users.policy]`,
    then the runtime override row (`PUT /v1/me/settings`, `PUT /v1/me/policy`). A field left `None`
    follows its server-wide setting (`auto_long` -> `[summary]`, `mark_only`, `summary_panel`,
    `auto_captions` -> `[setup.defaults]`, `captions_translate_to` -> `[captions] translate_to`); a task without a `models` entry follows `[llm.<task>]`.
    """

    language: str = Field("en", min_length=1, max_length=MAX_LANGUAGE_CHARS)
    hide_topics: list[str] = Field(default_factory=list)
    mark_topics: list[str] = Field(default_factory=list)
    hide_clickbait_above: Threshold = 0.9
    mark_clickbait_above: Threshold = 0.6
    hide_low_quality_above: Threshold = 0.9
    mark_low_quality_above: Threshold = 0.65
    mark_inflated_ratio_below: Threshold = 0.35
    inflated_min_duration_s: int = Field(300, ge=0, le=MAX_INFLATED_MIN_S)
    answer_in_label: bool = False
    auto_long: bool | None = None
    mark_only: bool | None = None
    models: dict[str, str] = Field(default_factory=dict)
    auto_transcribe: Literal["off", "on_dwell", "on_open"] = "on_open"
    auto_transcribe_max_minutes: int = Field(30, ge=1, le=MAX_TRANSCRIBE_MINUTES)
    summary_delay_ms: int = Field(DEFAULT_SUMMARY_DELAY_MS, ge=0, le=MAX_SUMMARY_DELAY_MS)
    summary_panel: bool | None = None
    auto_captions: bool | None = None
    captions_translate_to: str | None = Field(None, max_length=MAX_LANGUAGE_CHARS)
    update_checks: bool = True
    cut_mode: Literal["quick", "watched"] | None = None
    cuts_model: str | None = Field(None, max_length=MAX_SPEECH_ALIAS_CHARS)
    speech_alias: str | None = Field(None, max_length=MAX_SPEECH_ALIAS_CHARS)
    analysis_speed: Literal["fast", "balanced", "accurate"] = "balanced"

    @field_validator("speech_alias")
    @classmethod
    def _speech_alias(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip()
        if clean and not SPEECH_ALIAS_RE.fullmatch(clean):
            raise ValueError("speech_alias is a gateway alias name")
        return clean or None

    @field_validator("captions_translate_to")
    @classmethod
    def _captions_translate_to(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = check_translate_target(v, "captions_translate_to")
        return TRANSLATE_OFF if clean in TRANSLATE_OFF_VALUES else clean

    @field_validator("hide_topics", "mark_topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for topic in v:
            clean = " ".join(str(topic).split())
            if not clean:
                continue
            if len(clean) > MAX_TOPIC_CHARS:
                raise ValueError(f"a topic is longer than {MAX_TOPIC_CHARS} characters")
            if clean not in out:
                out.append(clean)
        if len(out) > MAX_TOPICS:
            raise ValueError(f"at most {MAX_TOPICS} topics")
        return out

    @field_validator("models")
    @classmethod
    def _models(cls, v: dict[str, str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for task, name in v.items():
            if task not in MODEL_TASKS:
                raise ValueError(f"unknown task {task!r}; use one of {', '.join(MODEL_TASKS)}")
            clean = str(name).strip()
            if not clean:
                continue
            if len(clean) > MAX_MODEL_CHARS or any(ch.isspace() or ord(ch) < 32 for ch in clean):
                raise ValueError(f"invalid model name for {task}")
            out[task] = clean
        return out


class UserConfig(BaseModel):
    name: str
    token_sha256: str = ""
    admin: bool = False
    prime: bool = False
    # may read pages through the research browser (signed-in sessions); off by default, set in users.toml
    research_browser: bool = False
    policy: UserPolicy = Field(default_factory=UserPolicy)
    # Per-user overrides of the global `[usage]` limits (issue 247, follow-up to #212). Left null
    # the server-wide value applies; a non-null value caps just this user, so an owner keeps the
    # global key and issues one with a lower cap from users.toml.
    user_budget_usd: float | None = Field(default=None, ge=0)
    user_requests_per_min: int | None = Field(default=None, ge=0)

    @property
    def klass(self) -> str:
        return "prime" if self.prime else "normal"

    def budget_usd(self, default: float) -> float:
        """This user's daily cost ceiling: their override, else the server-wide default."""
        return self.user_budget_usd if self.user_budget_usd is not None else default

    def requests_per_min(self, default: int) -> int:
        """This user's model-call cap: their override, else the server-wide default."""
        return self.user_requests_per_min if self.user_requests_per_min is not None else default


DEFAULT_PUBLIC_BASE_URL = "http://127.0.0.1:8790"


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8790
    data_dir: str = "./data"
    users_file: str | None = None
    app_dir: str = "./app"
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL
    # Longer than the TV client's own idle limit, so a client never reuses a connection
    # the server already closed ("unexpected end of stream").
    keep_alive_s: int = 75

    def download_url(self, filename: str) -> str:
        base = self.public_base_url.strip().rstrip("/")
        if not base or base == DEFAULT_PUBLIC_BASE_URL:
            return f"/app/{filename}"
        return f"{base}/app/{filename}"


class AuthConfig(BaseModel):
    """Sign-in from a Tailscale Serve identity header.

    Off by default. Enable it only on a tailnet-only listener: Tailscale Serve connects from
    loopback and names the signed-in tailnet user in `Tailscale-User-Login`; each login listed
    in `tailscale_users` signs in as the local user it maps to.
    """

    tailscale_identity: bool = False
    tailscale_users: dict[str, str] = Field(default_factory=dict)

    def tailscale_user(self, login: str | None) -> str | None:
        """The local user mapped to a tailnet login; matching is case-insensitive."""
        if not self.tailscale_identity or not login:
            return None
        clean = login.strip()
        if not clean:
            return None
        folded = clean.casefold()
        for name, local in self.tailscale_users.items():
            if name.strip().casefold() == folded:
                return local.strip() or None
        return None


class SecurityConfig(BaseModel):
    # the environment variable holding the base64 master key of the secret store (never in this file)
    secrets_key_env: str = "UTUBOT_SECRETS_KEY"
    trusted_proxies: list[str] = Field(default_factory=lambda: ["127.0.0.1", "::1"])
    client_ip_header: str = ""
    client_ip_header_secret_env: str = "UTUBOT_PROXY_SECRET"
    rate_per_token_per_min: int = 240
    rate_per_ip_per_min: int = 600
    rate_per_ip_per_min_realtime: int = 6000
    realtime_secret_env: str = "UTUBOT_REALTIME_SECRET"
    rate_window_s: int = 60
    pair_code_digits: int = 6
    pair_code_ttl_s: int = 900
    pair_attempts_per_ip_per_min: int = 5
    # One-time enrollment links a signed-in admin makes for a TV: the link applies the setup and
    # pairs in one step (GET /enroll/{token}), so it carries a device token and must stay short-lived.
    enrollment_ttl_s: int = 900
    enrollment_attempts_per_ip_per_min: int = 10
    # First-run admin creation is unauthenticated until the first user exists; cap guesses per IP.
    bootstrap_attempts_per_ip_per_min: int = 5
    # The `data` a QR code may carry (GET /v1/qr): enrollment links are short, anything longer is a mistake.
    qr_max_chars: int = 512
    web_login_ttl_s: int = 60
    web_login_attempts_per_ip_per_min: int = 10
    pair_lockout_failures: int = 5
    pair_lockout_s: int = 900
    pair_global_failures: int = 40
    pair_global_window_s: int = 3600
    max_body_bytes: int = 262144
    max_device_name_chars: int = 64
    max_devices_per_user: int = 20
    session_cookie: str = "utubot_session"
    session_ttl_s: int = 30 * 86400
    session_refresh_s: int = 3600
    max_sessions_per_user: int = 20
    password_min_chars: int = 10
    password_max_chars: int = 256
    scrypt_n: int = 2**17
    scrypt_max_concurrent: int = 2
    scrypt_r: int = 8
    scrypt_p: int = 1
    login_attempts_per_ip_per_min: int = 10
    login_lockout_failures: int = 5
    login_lockout_s: int = 900
    login_user_lockout_failures: int = 10
    login_global_failures: int = 200
    login_global_window_s: int = 3600


class ModelsConfig(BaseModel):
    """The live model list the web UI offers (`GET /v1/models`)."""

    cache_ttl_s: int = 300
    error_ttl_s: int = 30
    refresh_min_interval_s: int = 10
    timeout_s: float = 10.0
    new_for_s: int = 3 * 86400
    max_models_per_provider: int = 2000
    refresh_interval_s: int = 3600
    default_summary_model: str = ""


class SetupDefaults(BaseModel):
    """App settings a client applies when it imports /setup.json."""

    assess: bool = True
    mark_only: bool = False
    answer_in_menu: bool = True
    summary_panel: bool = False
    auto_captions: bool = True


class SetupConfig(BaseModel):
    name: str = "u·tubot server"
    pairing: bool = True
    defaults: SetupDefaults = Field(default_factory=SetupDefaults)
    prompt_set_urls: list[str] = Field(default_factory=list)


class AppConfig(BaseModel):
    """Public download page and update channel."""

    downloader_codes: dict[str, str] = Field(default_factory=dict)
    github_repo: str = ""
    github_token_env: str = "UTUBOT_GITHUB_TOKEN"
    forge: str = "github"
    forgejo_url: str = ""
    signing_cert_sha256: str = ""
    apksigner_path: str = ""
    apksigner_timeout_s: float = 120.0
    sync_timeout_s: float = 60.0
    sync_releases_per_page: int = 20
    sync_max_apk_bytes: int = 200 * 1024 * 1024
    keep_versions: int = 0
    release_check_ttl_s: int = 600
    release_check_error_ttl_s: int = 60
    release_check_min_interval_s: int = 30


class ServicesConfig(BaseModel):
    """The health probes behind `GET /v1/admin/services` (`services.py`): one GET per dependency."""

    # one probe waits this long for an answer, then the service is "down" ("timed out")
    timeout_s: float = Field(3.0, gt=0)
    # a snapshot is reused this long; `?refresh=true` probes again at once (0: never reuse one)
    cache_ttl_s: float = Field(30.0, ge=0)
    # a probe reads at most this much of the answer body before dropping it: only the status counts
    max_bytes: int = Field(8192, ge=64)


class UsageConfig(BaseModel):
    """Per-feature cost/time telemetry.

    The gateway reports a real dollar cost per alias; this server has no gateway, so cost is
    estimated from tokens and an optional per-alias price. `price_usd_per_million`
    maps an alias (the value `GET /v1/models` shows, e.g. `worker` or `openai:gpt-5`) to its price in
    US dollars per 1M prompt+completion tokens. An alias with no price reports an unknown cost rather
    than a wrong one. The telemetry window is how many days the per-feature page looks back.
    """

    price_usd_per_million: dict[str, float] = Field(default_factory=dict)
    window_days: int = Field(7, ge=1)
    # how long per-call rows are kept before the sweep drops them (keeps the table from growing).
    keep_days: int = Field(30, ge=1)
    # Per-user limits for a user who runs their calls on their own upstream (issue 212). A user's
    # own provider key overrides the owner's gateway budget for their cuts/answers; these cap how
    # much and how fast they may spend, shared with the owner on the admin page. 0 = no limit.
    user_budget_usd: float = Field(0, ge=0)  # daily (UTC) cost ceiling per user; 0 = unlimited
    # Price in US dollars per 1M prompt+completion tokens charged to a user for calls on their own
    # upstream (the server's price table does not know that provider). 0 means not priced, so the
    # budget never fills; set it to make the ceiling count own-upstream spending.
    own_upstream_price_usd_per_million: float = Field(0, ge=0)
    user_requests_per_min: int = Field(
        0, ge=0
    )  # model calls per user per minute; 0 = follow the global limit


class LedgerConfig(BaseModel):
    """The error ledger: how long recorded failures are kept before the sweep drops them.

    The ledger itself is always on; there is nothing to switch off. `keep_days` only bounds the table.
    """

    keep_days: int = Field(90, ge=1)


class PlaybackConfig(BaseModel):
    """Boundary candidates for voice playback control (`[playback]`, `src/utubot/playback/`).

    Candidates are sentence gaps, chapter starts and (optional) speaker turns after the onset, within
    `horizon_s`; a shot cut within `snap_s` moves a candidate onto the cut. The same horizon and
    window bound the transcript the model reads.
    """

    horizon_s: float = Field(600.0, gt=0)
    gap_min_s: float = Field(1.2, gt=0)
    # a unit ending with sentence punctuation is a boundary after this much silence
    sentence_pause_s: float = Field(0.6, ge=0)
    max_candidates: int = Field(40, ge=1)
    window_max_chars: int = Field(24000, ge=1000)
    snap_s: float = Field(2.0, ge=0)
    # how far before the onset the transcript window starts
    window_before_s: float = Field(60.0, ge=0)
    # candidates closer than this are the same boundary; the chapter or stronger one stays
    dedupe_s: float = Field(1.0, ge=0)
    # resolver (playback/resolver.py): fewer transcript units in the window than this is no text
    min_units: int = Field(3, ge=1)
    # a skip is never shorter than this (speech start plus answer time)
    min_skip_s: float = Field(15.0, ge=0)
    # the skip lands this long before the chosen boundary, so the viewer still sees the end
    pre_roll_s: float = Field(2.0, ge=0)
    # model confidence at or above which the chosen candidate is taken
    jump_conf: float = Field(0.7, ge=0, le=1)
    # model confidence at or above which the earliest plausible candidate is taken (and "more" is offered)
    ask_conf: float = Field(0.4, ge=0, le=1)
    # a skip longer than these (seconds, fraction of the video) asks for confirmation first
    ask_over_s: float = Field(300.0, ge=0)
    ask_over_frac: float = Field(0.15, ge=0, le=1)
    # no text or low confidence: jump this far ahead (or to the next chapter)
    no_text_jump_s: float = Field(30.0, ge=0)
    # a target is never closer than this to the end of the video
    end_margin_s: float = Field(5.0, ge=0)
    alternatives_max: int = Field(3, ge=0)
    # the viewer's words and the description are quoted to the model cut to this length
    text_max_chars: int = Field(300, ge=1)
    # the unit the explanation and the confirmation question use for long skips
    seconds_per_minute: float = Field(60.0, gt=0)
    # the model call deadline; an answer is due within 8 s of the request
    model_deadline_s: float = Field(6.0, gt=0)
    intro_words: list[str] = Field(
        default_factory=lambda: ["intro", "opening", "welcome", "giriş", "açılış", "inleiding"]
    )
    recap_words: list[str] = Field(
        default_factory=lambda: [
            "recap",
            "previously",
            "last time",
            "özet",
            "eerder",
            "samenvatting",
        ]
    )
    credits_words: list[str] = Field(
        default_factory=lambda: ["credits", "outro", "jeneriğ", "aftiteling", "end card"]
    )
    # routes (playback/routes.py): a whole resolve answers within this, else "gave up"
    resolve_timeout_s: float = Field(8.0, gt=0)
    # a resolve body (JSON) above this many bytes is refused with 413
    resolve_body_max_bytes: int = Field(4096, ge=256)
    # the same video asks for its transcript job at most once in this window
    no_text_job_cooldown_s: float = Field(600.0, ge=0)
    # a "skip N seconds" phrase longer than this is not a skip (playback/phrases.py)
    say_skip_max_s: float = Field(3600.0, gt=0)
    # the boundaries route: at most this many candidates in one answer, one span at most this long
    boundaries_max: int = Field(200, ge=1)
    boundaries_span_max_s: float = Field(3600.0, gt=0)
    sponsor_words: list[str] = Field(
        default_factory=lambda: ["sponsor", "reklam", "tanıtım", "gesponsord", "promo"]
    )


class McpConfig(BaseModel):
    """The admin MCP endpoint (`[mcp]`, `src/utubot/mcp_server.py`, `ai/CONTRACT.md` "MCP endpoint").

    Off until `enabled`; admin tokens only. A subset of `ai/MCP_CONFIG_PLAN.md`.
    """

    enabled: bool = False
    # the protocol version `initialize` reports
    protocol_version: str = "2025-06-18"
    # the server name `initialize` reports
    server_name: str = "utubot"


class Config(BaseModel):
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    assess: AssessConfig = Field(default_factory=AssessConfig)
    batch: BatchConfig = Field(default_factory=BatchConfig)
    youtube: YoutubeConfig = Field(default_factory=YoutubeConfig)
    archive: ArchiveConfig = Field(default_factory=ArchiveConfig)
    transcripts: TranscriptConfig = Field(default_factory=TranscriptConfig)
    summary: SummaryConfig = Field(default_factory=SummaryConfig)
    cuts: CutsConfig = Field(default_factory=CutsConfig)
    cut_eval: CutEvalConfig = Field(default_factory=CutEvalConfig)
    films: FilmsConfig = Field(default_factory=FilmsConfig)
    reports: ReportsConfig = Field(default_factory=ReportsConfig)
    briefing: BriefingConfig = Field(default_factory=BriefingConfig)
    screens: ScreensConfig = Field(default_factory=ScreensConfig)
    research: ResearchConfig = Field(default_factory=ResearchConfig)
    cast: CastConfig = Field(default_factory=CastConfig)
    taste: TasteConfig = Field(default_factory=TasteConfig)
    researchmode: ResearchModeConfig = Field(default_factory=ResearchModeConfig)
    intent: IntentConfig = Field(default_factory=IntentConfig)
    watchalong: WatchAlongConfig = Field(default_factory=WatchAlongConfig)
    classes: ClassesConfig = Field(default_factory=ClassesConfig)
    engine_claim: EngineClaimConfig | None = None
    speech: SpeechConfig = Field(default_factory=SpeechConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    settings_sync: SettingsSyncConfig = Field(default_factory=SettingsSyncConfig)
    captions: CaptionsConfig = Field(default_factory=CaptionsConfig)
    setup: SetupConfig = Field(default_factory=SetupConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    app: AppConfig = Field(default_factory=AppConfig)
    usage: UsageConfig = Field(default_factory=UsageConfig)
    services: ServicesConfig = Field(default_factory=ServicesConfig)
    ledger: LedgerConfig = Field(default_factory=LedgerConfig)
    playback: PlaybackConfig = Field(default_factory=PlaybackConfig)
    mcp: McpConfig = Field(default_factory=McpConfig)
    default_policy: UserPolicy = Field(default_factory=UserPolicy)
    users: list[UserConfig] = Field(default_factory=list)
    config_path: str = ""
    config_user_names: list[str] = Field(default_factory=list)
    declared_users: list[UserConfig] | None = None
    # Whether `[classes]` was present in the loaded config; the per-class limiter reservation
    # (reserved_prime) and the per-class routes only apply when the class system is configured.
    classes_configured: bool = False

    @property
    def data_dir(self) -> Path:
        return Path(self.server.data_dir)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "utubot.sqlite"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def archive_dir(self) -> Path:
        """Where the media archive keeps its files (`[archive] path`, else `<data dir>/archive`)."""
        return Path(self.archive.path) if self.archive.path else self.data_dir / "archive"

    @property
    def users_path(self) -> Path:
        if self.server.users_file:
            return Path(self.server.users_file)
        return self.data_dir / "users.toml"

    @property
    def app_dir(self) -> Path:
        return Path(self.server.app_dir)

    def client_ip_secret(self) -> str | None:
        """The shared secret a trusted proxy sends with `client_ip_header`; unset disables the header."""
        env = self.security.client_ip_header_secret_env
        return (os.environ.get(env) or None) if env else None

    def realtime_secret(self) -> str | None:
        """The shared secret the live server sends with `X-Utubot-Client: realtime`; unset means no separate bucket."""
        env = self.security.realtime_secret_env
        return (os.environ.get(env) or None) if env else None

    def tv_waker_token(self) -> str | None:
        env = self.voice.tv_waker_token_env
        return ((os.environ.get(env) or "").strip() or None) if env else None

    def api_key(self, provider: str) -> str | None:
        env = self.llm.providers[provider].api_key_env
        if not env:
            return None
        return os.environ.get(env) or None

    def per_user_budget(self, name: str | None) -> float:
        """A user's daily cost ceiling: their users.toml override, else the global `[usage]` value.
        An unknown or anonymous name falls back to the global."""
        if not name:
            return self.usage.user_budget_usd
        for u in self.users:
            if u.name == name:
                return u.budget_usd(self.usage.user_budget_usd)
        return self.usage.user_budget_usd

    def per_user_requests_per_min(self, name: str | None) -> int:
        """A user's model-call cap: their users.toml override, else the global `[usage]` value."""
        if not name:
            return self.usage.user_requests_per_min
        for u in self.users:
            if u.name == name:
                return u.requests_per_min(self.usage.user_requests_per_min)
        return self.usage.user_requests_per_min


def _merge_policy(default: UserPolicy, override: dict) -> UserPolicy:
    return UserPolicy(**{**default.model_dump(), **override})


def resolve_users(cfg: Config, declared: list[UserConfig]) -> list[UserConfig]:
    """Declared users plus users.toml entries, each policy resolved over `[default_policy]`."""
    users = {u.name: u for u in declared}
    users_path = cfg.users_path
    if users_path.exists():
        extra = tomllib.loads(users_path.read_text())
        for entry in extra.get("users", []):
            existing = users.get(entry["name"])
            if existing:
                users[entry["name"]] = existing.model_copy(
                    update={
                        "token_sha256": entry.get("token_sha256") or existing.token_sha256,
                        "user_budget_usd": entry.get("user_budget_usd", existing.user_budget_usd),
                        "user_requests_per_min": entry.get(
                            "user_requests_per_min", existing.user_requests_per_min
                        ),
                    }
                )
            else:
                users[entry["name"]] = UserConfig(**entry)
    resolved = []
    for user in users.values():
        policy_raw = user.policy.model_dump(exclude_unset=True)
        resolved.append(
            user.model_copy(update={"policy": _merge_policy(cfg.default_policy, policy_raw)})
        )
    return resolved


def load_config(path: str | os.PathLike | None = None) -> Config:
    cfg_path = Path(path or os.environ.get(CONFIG_ENV, DEFAULT_CONFIG_PATH))
    raw: dict = {}
    if cfg_path.exists():
        raw = tomllib.loads(cfg_path.read_text())
    cfg = Config(**raw)
    cfg.config_path = str(cfg_path)
    cfg.classes_configured = "classes" in raw
    cfg.config_user_names = [u.name for u in cfg.users]
    cfg.declared_users = list(cfg.users)
    cfg.users = resolve_users(cfg, cfg.declared_users)
    return cfg
