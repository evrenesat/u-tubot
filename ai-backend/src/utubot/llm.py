from __future__ import annotations

import asyncio
import heapq
import itertools
import json
import logging
import random
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .classes import NORMAL, RANK, current_class, normalize_class
from .config import DEFAULT_PROVIDER, Config, LLMTask
from .db import Database
from .feature import FeatureStore, cost_for, own_upstream_cost, run_accumulate
from .llm_routes import RouteUsage
from .studio import RECORDER as STUDIO_RECORDER
from .usage import (
    METRIC_LLM_CALLS,
    METRIC_LLM_COMPLETION_TOKENS,
    METRIC_LLM_ERRORS,
    METRIC_LLM_PROMPT_TOKENS,
    Usage,
)
from .userproviders import (
    USER_PROVIDER,
    PerUserUsage,
    UserBudgetError,
    UserProvider,
    current_user,
    current_user_provider,
    own_upstream_active,
)

THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
THINK_OPEN_RE = re.compile(r"^.*?</think>", re.DOTALL | re.IGNORECASE)
FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


log = logging.getLogger("utubot.llm")

INTERACTIVE = 0
BACKGROUND = 1
RETRYABLE_STATUS = frozenset({429, 502, 503, 504})
HTTP_ERROR_FLOOR = 400
HTTP_SERVER_ERROR_FLOOR = 500
JITTER_LOW = 0.5
TRUNCATION_RETRY_FACTOR = 2
CUT_MARK = " …"
MIN_HTTP_TIMEOUT_S = 0.001
JSON_NUDGE = "Reply with JSON only, no prose, no reasoning."
# The same chars-per-token estimate as the cut engine's `[cuts].chars_per_token`, but fixed: a route's
# `max_prompt_tokens` cap needs one number for every call site, not a per-engine tunable.
PROMPT_CHARS_PER_TOKEN = 4
RETRYABLE_TRANSPORT = (
    httpx.NetworkError,
    httpx.TimeoutException,
    httpx.RemoteProtocolError,
)


class LLMError(RuntimeError):
    """Model call failed. `failover` means another model may still succeed. `queue_ms` is how long
    the failed attempt waited for a slot, so a failure row keeps its share of the latency."""

    def __init__(self, message: str, *, failover: bool = False, queue_ms: int = 0):
        super().__init__(message)
        self.failover = failover
        self.queue_ms = queue_ms


class LLMBadJSONError(LLMError):
    """The model kept answering with text that holds no JSON (after the JSON nudges)."""


class LLMBusyError(LLMError):
    """The endpoint kept answering busy (429/503/connection errors) until the deadline."""

    def __init__(self, message: str, *, queue_ms: int = 0):
        super().__init__(message, failover=True, queue_ms=queue_ms)


class PriorityLimiter:
    """Slot limiter; prime waiters, then interactive ones, go first.

    `reserve` keeps background work off some slots and `reserved_prime` keeps normal work off one
    more, so a prime request never waits for normal work to drain.
    """

    def __init__(self, limit: int, reserve: int = 0, reserved_prime: int = 0):
        self.limit = max(1, limit)
        self.reserve = max(0, min(reserve, self.limit - 1))
        self.reserved_prime = max(0, min(reserved_prime, self.limit - 1))
        self.in_use = 0
        self._waiters: list[tuple[int, int, int, asyncio.Future]] = []
        self._seq = itertools.count()

    def _free_for(self, priority: int, klass: str) -> bool:
        if klass == "prime":
            return self.in_use < self.limit
        cap = self.limit - self.reserved_prime
        if priority != INTERACTIVE:
            cap -= self.reserve
        return self.in_use < max(1, min(self.limit, cap))

    @staticmethod
    def _rank(priority: int, klass: str) -> tuple[int, int]:
        return RANK[klass], priority

    async def acquire(self, priority: int, klass: str = NORMAL) -> None:
        klass = normalize_class(klass)
        key = self._rank(priority, klass)
        ahead = any(
            ((w_class_rank, w_priority) <= key and not fut.done())
            for w_class_rank, w_priority, _, fut in self._waiters
        )
        if self._free_for(priority, klass) and not ahead:
            self.in_use += 1
            return
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        heapq.heappush(self._waiters, (key[0], key[1], next(self._seq), fut))
        try:
            await fut
        except asyncio.CancelledError:
            if fut.done() and not fut.cancelled():
                self.release()
            raise

    def release(self) -> None:
        self.in_use -= 1
        while self._waiters:
            class_rank, priority, _, fut = self._waiters[0]
            if fut.done():
                heapq.heappop(self._waiters)
                continue
            klass = "prime" if class_rank == RANK["prime"] else NORMAL
            if not self._free_for(priority, klass):
                return
            heapq.heappop(self._waiters)
            self.in_use += 1
            fut.set_result(None)


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def error_code_suffix(resp: httpx.Response) -> str:
    try:
        err = resp.json()["error"]
        code = err.get("code") if isinstance(err, dict) else None
    except (KeyError, ValueError, TypeError, AttributeError):
        return ""
    return f" (code={str(code)[:60]})" if code else ""


@dataclass
class ToolCall:
    """One call the model asked for. `arguments` is the parsed object, or None when the arguments are not
    a JSON object; `raw_arguments` keeps the string the model sent and `error` says what was wrong with it."""

    id: str
    name: str
    arguments: dict[str, Any] | None
    raw_arguments: str
    error: str | None = None


@dataclass
class ChatResult:
    text: str
    truncated: bool
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class Completion:
    text: str
    reasoning: bool
    finish_reason: str | None
    reasoning_text: str = ""
    raw_text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class Measured:
    """One streamed call with the numbers a watcher needs: time to the first token, time in the queue, the tokens
    the engine answered from its prompt cache (`prompt_tokens_details.cached_tokens` of the usage)."""

    text: str
    alias: str
    ttft_ms: int | None
    total_ms: int
    queue_ms: int
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    finish_reason: str | None = None
    cost: float | None = None


def strip_thinking(text: str) -> str:
    text = THINK_RE.sub("", text)
    if "</think>" in text.lower():
        text = THINK_OPEN_RE.sub("", text)
    return text.strip()


def extract_json(text: str) -> Any:
    text = strip_thinking(text)
    candidates = [text]
    candidates.extend(m.strip() for m in FENCE_RE.findall(text))
    for cand in candidates:
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            pass
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(text):
        if ch in "[{":
            try:
                value, _ = decoder.raw_decode(text[idx:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON found in model output")


def parse_tool_call(item: Any) -> ToolCall | None:
    """One entry of a reply's `tool_calls`. Arguments that are not a JSON object keep their raw string and
    set `error`; the call itself is kept so the caller can answer it with that error."""
    if not isinstance(item, dict):
        return None
    function = item.get("function")
    if not isinstance(function, dict) or not isinstance(function.get("name"), str):
        return None
    call_id = item.get("id") if isinstance(item.get("id"), str) else ""
    raw = function.get("arguments", "")
    if isinstance(raw, dict):
        return ToolCall(call_id, function["name"], raw, json.dumps(raw))
    if not isinstance(raw, str):
        return ToolCall(call_id, function["name"], None, "", "arguments are not a string or object")
    text = raw.strip() or "{}"
    try:
        value = json.loads(text)
    except ValueError:
        return ToolCall(call_id, function["name"], None, raw, "arguments are not valid JSON")
    if not isinstance(value, dict):
        return ToolCall(call_id, function["name"], None, raw, "arguments are not a JSON object")
    return ToolCall(call_id, function["name"], value, raw)


class LLMClient:
    def __init__(
        self,
        cfg: Config,
        transport: httpx.AsyncBaseTransport | None = None,
        db: Database | None = None,
    ):
        self.cfg = cfg
        self.usage = Usage(db)
        self.features = FeatureStore(cfg, db)
        self.user_usage = PerUserUsage(db)
        self.routes = RouteUsage(db)
        self._limiters: dict[str, PriorityLimiter] = {}
        self._http = httpx.AsyncClient(timeout=cfg.llm.timeout_s, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    def route_priority(self, task: LLMTask, priority: int) -> int:
        """A routed call runs at its route's queue class. An `interactive` route promotes the caller's
        priority; a `background` route keeps the caller's priority unchanged, never demoting it (the cut
        engine passes INTERACTIVE when nobody paused it and the viewer is waiting)."""
        route = self.cfg.llm.tasks.get(task.route) if task.route else None
        if route is None or route.priority != "interactive":
            return priority
        return INTERACTIVE

    def limiter(self, provider: str) -> PriorityLimiter:
        if provider == USER_PROVIDER:
            # one slot pool per user: one person's own upstream never queues behind another's
            provider = f"{USER_PROVIDER}:{current_user()}"
        lim = self._limiters.get(provider)
        if lim is None:
            pc = self.cfg.llm.providers.get(provider)
            if pc is not None:
                # A slot kept for prime only makes sense with the class system; without `[classes]`
                # the route model is used exactly as before, so no slot is reserved.
                reserved_prime = pc.reserved_prime if self.cfg.classes_configured else 0
                lim = self._limiters[provider] = PriorityLimiter(
                    pc.max_concurrent, pc.reserved_interactive, reserved_prime
                )
            else:
                # A user's own upstream is not in `[llm.providers]` (or the active identity is the
                # synthetic USER_PROVIDER key); slot sizes come from [llm] config, no prime reservation.
                lim = self._limiters[provider] = PriorityLimiter(
                    self.cfg.llm.upstream_max_concurrent,
                    self.cfg.llm.upstream_reserved_interactive,
                    0,
                )
        return lim

    def resolve(self, task: LLMTask, model: str | None) -> tuple[str, str]:
        up = current_user_provider()
        if up is not None:
            # The caller's own upstream is the endpoint (its base url and key are bound separately).
            # A pinned name is the exact id that upstream serves, so it is sent whole (ids may carry
            # a colon, as in `llama3.1:8b`) and collapses every fallback to a single try. Otherwise
            # the requested name is used with any `provider:` prefix dropped, the endpoint being fixed.
            if up.model:
                return USER_PROVIDER, up.model
            name = model or task.model
            _, sep, rest = name.partition(":")
            return USER_PROVIDER, (rest if sep else name)
        providers = self.cfg.llm.providers
        provider = task.provider or self.cfg.llm.default_provider
        name = model or task.model
        prefix, sep, rest = name.partition(":")
        if sep and prefix in providers:
            provider, name = prefix, rest
        if provider not in providers:
            raise LLMError(f"unknown llm provider {provider}")
        return provider, name

    def effective_model(self, task: LLMTask, model: str | None, feature: str | None) -> str:
        """The model a run starts with: an explicit one (a prompt or per-user choice) wins, else the
        admin's per-feature override, else the config.toml model. The override only replaces the
        default, so a caller that names a model is routed exactly as before."""
        if model:
            return model
        if feature:
            override = self.features.override_for(feature)
            if override:
                return override
        if task.model or task.feature != "summary":
            return task.model
        # No model named for this summary and none configured on the task: the owner's default
        # summary model (a bare model or `provider:model`), else the task's configured model.
        return self.cfg.models.default_summary_model or task.model

    def chain(
        self, task: LLMTask, model: str | None, feature: str | None = None
    ) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for name in [self.effective_model(task, model, feature), *task.fallback]:
            target = self.resolve(task, name)
            if target not in out:
                out.append(target)
        return self._private(task, out)

    def _private(self, task: LLMTask, chain: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """A routed task keeps only the aliases it may use: a `personal` route or one without `cloud_ok`
        never reaches a cloud alias, even as a fallback. The config load already refuses such a route;
        this is the runtime guard for a per-request `model=` that names a cloud alias."""
        route = self.cfg.llm.tasks.get(task.route) if task.route else None
        if route is None or (not route.personal and route.cloud_ok):
            return chain
        return [t for t in chain if not self.cfg.llm.is_cloud(*t)]

    @staticmethod
    def alias_value(provider: str, name: str) -> str:
        """The alias the admin sees and picks (what `GET /v1/models` shows): the bare model on the
        default provider, `provider:model` otherwise."""
        return name if provider == DEFAULT_PROVIDER else f"{provider}:{name}"

    def headroom(self, task: LLMTask) -> int:
        override = task.reasoning_headroom_tokens
        return self.cfg.llm.reasoning_headroom_tokens if override is None else override

    def deadline_for(self, priority: int, deadline_s: float | None) -> float:
        if deadline_s is not None:
            return deadline_s
        llm = self.cfg.llm
        return llm.deadline_interactive_s if priority == INTERACTIVE else llm.deadline_background_s

    def _route_deadline(self, task: LLMTask, deadline_s: float | None) -> float | None:
        """A routed call's own `timeout_s` when the caller gave no deadline of its own; null keeps the
        priority default (`deadline_for`)."""
        route = self.cfg.llm.tasks.get(task.route) if task.route else None
        if deadline_s is not None or route is None:
            return deadline_s
        return route.timeout_s

    def _record_route(
        self,
        task: LLMTask,
        alias: str,
        idx: int,
        priority: int,
        *,
        ok: bool,
        elapsed_ms: int,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        ttft_ms: int | None = None,
        queue_ms: int = 0,
    ) -> None:
        """One measurement row per routed call attempt; an unrouted call records nothing."""
        if task.route is None or self.routes is None:
            return
        self.routes.record(
            task.route,
            alias,
            fallback_used=idx > 0,
            ok=ok,
            priority="interactive" if priority == INTERACTIVE else "background",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            ttft_ms=ttft_ms,
            total_ms=elapsed_ms,
            queue_ms=queue_ms,
        )

    @staticmethod
    def _prompt_chars(messages: list[dict[str, Any]]) -> int:
        """Text characters of a prompt; image parts are not counted (they are not text tokens)."""
        total = 0
        for message in messages:
            content = message.get("content")
            if isinstance(content, str):
                total += len(content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        total += len(str(part.get("text") or ""))
        return total

    def _check_prompt(self, task: LLMTask, messages: list[dict[str, Any]]) -> None:
        """A routed call with `max_prompt_tokens` is refused before any send when its prompt (chars /
        PROMPT_CHARS_PER_TOKEN) is larger. No fallback or retry: the same prompt on another alias is the
        same size, so it fails once, loudly."""
        route = self.cfg.llm.tasks.get(task.route) if task.route else None
        if route is None or route.max_prompt_tokens is None:
            return
        tokens = self._prompt_chars(messages) // PROMPT_CHARS_PER_TOKEN
        if tokens > route.max_prompt_tokens:
            raise LLMError(
                f"prompt of about {tokens} tokens exceeds the {task.route} route's "
                f"max_prompt_tokens ({route.max_prompt_tokens})"
            )

    def _endpoint(self, provider: str) -> tuple[str, str | None]:
        """Where one call goes and which key authenticates it: the caller's own upstream when one is
        bound, else the configured provider's base url and its env-var key."""
        up = current_user_provider()
        if up is not None:
            return up.base_url, up.api_key
        pc = self.cfg.llm.providers[provider]
        return pc.base_url, self.cfg.api_key(provider)

    def _headers(self, provider: str, session_id: str | None = None) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key = self._endpoint(provider)[1]
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if session_id:
            headers["x-session-id"] = session_id
        return headers

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        llm = self.cfg.llm
        delay = min(llm.retry_max_s, llm.retry_base_s * 2**attempt)
        delay *= random.uniform(JITTER_LOW, 1.0)
        return max(delay, retry_after or 0.0)

    async def _call(
        self,
        provider: str,
        body: dict[str, Any],
        priority: int,
        deadline_at: float,
        klass: str | None = None,
        session_id: str | None = None,
        read_timeout_s: float | None = None,
    ) -> httpx.Response:
        klass = normalize_class(klass if klass is not None else current_class())
        loop = asyncio.get_running_loop()
        llm = self.cfg.llm
        url = self._endpoint(provider)[0].rstrip("/") + "/chat/completions"
        limiter = self.limiter(provider)
        attempt = 0
        queue_ms = 0
        while True:
            queued_at = loop.time()
            try:
                await asyncio.wait_for(
                    limiter.acquire(priority, klass), timeout=max(0.0, deadline_at - loop.time())
                )
            except TimeoutError as exc:
                raise LLMBusyError(
                    "llm slot wait exceeded deadline",
                    queue_ms=max(0, int((deadline_at - queued_at) * 1000)),
                ) from exc
            queue_ms = max(0, int((loop.time() - queued_at) * 1000))
            retry_after: float | None = None
            try:
                resp = await self._http.post(
                    url,
                    json=body,
                    headers=self._headers(provider, session_id),
                    timeout=max(
                        MIN_HTTP_TIMEOUT_S,
                        min(read_timeout_s or llm.timeout_s, deadline_at - loop.time()),
                    ),
                )
            except RETRYABLE_TRANSPORT as exc:
                reason = f"connection error {type(exc).__name__}"
            except httpx.HTTPError as exc:
                raise LLMError(
                    f"llm request failed: {type(exc).__name__}", failover=True, queue_ms=queue_ms
                ) from exc
            else:
                if resp.status_code in RETRYABLE_STATUS:
                    reason = f"http {resp.status_code}"
                    retry_after = parse_retry_after(resp.headers.get("retry-after"))
                elif resp.status_code >= HTTP_ERROR_FLOOR:
                    raise LLMError(
                        f"llm http {resp.status_code}{error_code_suffix(resp)}",
                        failover=resp.status_code >= HTTP_SERVER_ERROR_FLOOR,
                        queue_ms=queue_ms,
                    )
                else:
                    resp.extensions["queue_ms"] = queue_ms
                    return resp
            finally:
                limiter.release()
            attempt += 1
            delay = self._backoff(attempt - 1, retry_after)
            if attempt >= llm.retry_max_attempts or loop.time() + delay > deadline_at:
                raise LLMBusyError(
                    f"llm busy after {attempt} attempts ({reason})", queue_ms=queue_ms
                )
            log.info("llm %s %s, retry %d in %.1fs", provider, reason, attempt, delay)
            await asyncio.sleep(delay)

    async def complete(
        self,
        task: LLMTask,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        priority: int = BACKGROUND,
        json_mode: bool = False,
        deadline_s: float | None = None,
        deadline_at: float | None = None,
        klass: str | None = None,
        feature: str | None = None,
        read_timeout_s: float | None = None,
        session_id: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any = None,
    ) -> Completion:
        klass = normalize_class(klass if klass is not None else current_class())
        self._check_prompt(task, messages)
        loop = asyncio.get_running_loop()
        started = loop.time()
        priority = self.route_priority(task, priority)
        if deadline_at is None:
            deadline_at = loop.time() + self.deadline_for(
                priority, self._route_deadline(task, deadline_s)
            )
        chain = self.chain(task, model, feature)
        if not chain:
            raise LLMError(f"no alias this route may use: {task.route}")
        last: LLMError | None = None
        caller = current_user()
        budget = self.cfg.per_user_budget(caller)
        for idx, (provider, name) in enumerate(chain):
            body: dict[str, Any] = {
                "model": name,
                "messages": messages,
                "max_tokens": (max_tokens or task.max_tokens) + self.headroom(task),
                "temperature": task.temperature,
            }
            if task.reasoning_effort:
                body["reasoning_effort"] = task.reasoning_effort
            if tools:
                body["tools"] = tools
                if tool_choice is not None:
                    body["tool_choice"] = tool_choice
            # A user's own upstream runs on their daily budget (the owner pays for the server
            # default): refuse before the send once it is hit. A call on the server default does not.
            if caller is not None and budget > 0 and own_upstream_active():
                spent, _ = self.user_usage.daily(caller)
                if spent >= budget:
                    raise UserBudgetError(f"{caller} reached their daily budget of ${budget:.2f}")
            pc = self.cfg.llm.providers.get(provider)
            if json_mode and pc is not None and pc.json_mode:
                body["response_format"] = {"type": "json_object"}
            share = (deadline_at - loop.time()) / (len(chain) - idx)
            try:
                extra = {"read_timeout_s": read_timeout_s} if read_timeout_s else {}
                resp = await self._call(
                    provider, body, priority, loop.time() + share, klass, session_id, **extra
                )
            except LLMError as exc:
                self.usage.add(METRIC_LLM_ERRORS)
                last = exc
                self._record_route(
                    task,
                    self.alias_value(provider, name),
                    idx,
                    priority,
                    ok=False,
                    # Measured from the call's start: on a fallback this is "time until failure",
                    # including the earlier attempts (review r0 finding 3).
                    elapsed_ms=max(0, int((loop.time() - started) * 1000)),
                    queue_ms=exc.queue_ms,
                )
                recorder = STUDIO_RECORDER.get()
                if recorder is not None:
                    recorder.call(
                        alias=self.alias_value(provider, name),
                        model=name,
                        effort=task.reasoning_effort or None,
                        messages=messages,
                        reasoning="",
                        answer="",
                        prompt_tokens=0,
                        completion_tokens=0,
                        elapsed_ms=max(0, int((loop.time() - started) * 1000)),
                        error=str(exc)[:300],
                    )
                if not exc.failover or idx == len(chain) - 1:
                    raise
                log.warning("llm %s:%s failed (%s), trying fallback", provider, name, exc)
                continue
            prompt_tokens, completion_tokens = self._count(resp)
            alias = self.alias_value(provider, name)
            elapsed_ms = max(0, int((loop.time() - started) * 1000))
            cost = (
                own_upstream_cost(self.cfg, prompt_tokens, completion_tokens)
                if own_upstream_active()
                else cost_for(self.cfg, alias, prompt_tokens, completion_tokens)
            )
            self.features.usage.record(
                feature, alias, elapsed_ms, prompt_tokens, completion_tokens, cost
            )
            run_accumulate(cost)
            # A user is billed only for their own upstream (the owner pays for the server default),
            # so the per-user budget and the admin page see own-upstream spending alone.
            if caller is not None and own_upstream_active():
                self.user_usage.add(caller, cost)
            try:
                done = self._parse(resp)
            except LLMError:
                # The call was sent and answered; a malformed answer is still a measurement row,
                # counted as an error (review r0 finding 2).
                self._record_route(
                    task,
                    alias,
                    idx,
                    priority,
                    ok=False,
                    elapsed_ms=elapsed_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    queue_ms=int(resp.extensions.get("queue_ms", 0)),
                )
                raise
            self._record_route(
                task,
                alias,
                idx,
                priority,
                ok=True,
                elapsed_ms=elapsed_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                queue_ms=int(resp.extensions.get("queue_ms", 0)),
            )
            self._record_call(
                alias, name, task, messages, done, prompt_tokens, completion_tokens, elapsed_ms
            )
            return done
        raise last or LLMError("no llm model configured")

    @staticmethod
    def _record_call(
        alias: str,
        name: str,
        task: LLMTask,
        messages: list[dict[str, Any]],
        done: Completion,
        prompt_tokens: int,
        completion_tokens: int,
        elapsed_ms: int,
    ) -> None:
        """Hand the call to the cut studio's recorder when a build bound one (see `studio.py`)."""
        recorder = STUDIO_RECORDER.get()
        if recorder is not None:
            recorder.call(
                alias=alias,
                model=name,
                effort=task.reasoning_effort or None,
                messages=messages,
                reasoning=done.reasoning_text,
                answer=done.raw_text or done.text,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                elapsed_ms=elapsed_ms,
            )

    def _count(self, resp: httpx.Response) -> tuple[int, int]:
        self.usage.add(METRIC_LLM_CALLS)
        try:
            usage = resp.json().get("usage") or {}
            prompt = int(usage.get("prompt_tokens") or 0)
            completion = int(usage.get("completion_tokens") or 0)
        except (ValueError, TypeError, AttributeError):
            return 0, 0
        self.usage.add(METRIC_LLM_PROMPT_TOKENS, prompt)
        self.usage.add(METRIC_LLM_COMPLETION_TOKENS, completion)
        return prompt, completion

    async def list_models(self, provider: str, timeout_s: float) -> list[str]:
        """Model ids a provider's `GET <base_url>/models` lists; errors carry no URL or key."""
        url = self.cfg.llm.providers[provider].base_url.rstrip("/") + "/models"
        try:
            resp = await self._http.get(url, headers=self._headers(provider), timeout=timeout_s)
        except httpx.HTTPError as exc:
            raise LLMError(f"unreachable ({type(exc).__name__})") from None
        if resp.status_code >= HTTP_ERROR_FLOOR:
            raise LLMError(f"http {resp.status_code}")
        try:
            data = resp.json()
            items = data["data"] if isinstance(data, dict) and "data" in data else data
            ids = [i["id"] if isinstance(i, dict) else i for i in items]
        except (ValueError, KeyError, TypeError):
            raise LLMError("unreadable model list") from None
        return [i for i in ids if isinstance(i, str) and i]

    async def list_upstream_models(self, up: UserProvider, timeout_s: float) -> list[str]:
        """Model ids a user's own upstream lists at GET <base_url>/models; errors carry no URL or key."""
        url = up.base_url.rstrip("/") + "/models"
        headers = {"Content-Type": "application/json"}
        if up.api_key:
            headers["Authorization"] = f"Bearer {up.api_key}"
        try:
            resp = await self._http.get(url, headers=headers, timeout=timeout_s)
        except httpx.HTTPError as exc:
            raise LLMError(f"unreachable ({type(exc).__name__})") from None
        if resp.status_code >= HTTP_ERROR_FLOOR:
            raise LLMError(f"http {resp.status_code}")
        try:
            data = resp.json()
            items = data["data"] if isinstance(data, dict) and "data" in data else data
            ids = [i["id"] if isinstance(i, dict) else i for i in items]
        except (ValueError, KeyError, TypeError):
            raise LLMError("unreadable model list") from None
        return [i for i in ids if isinstance(i, str) and i]

    async def list_model_classes(self, provider: str, timeout_s: float) -> dict[str, str]:
        """Model id -> engine class (`local` or `cloud`) for the entries of the gateway's model list that name one."""
        url = self.cfg.llm.providers[provider].base_url.rstrip("/") + "/models"
        try:
            resp = await self._http.get(url, headers=self._headers(provider), timeout=timeout_s)
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            raise LLMError("model classes are not available") from None
        if resp.status_code >= HTTP_ERROR_FLOOR:
            raise LLMError(f"http {resp.status_code}")
        items = data.get("data") if isinstance(data, dict) else data
        out: dict[str, str] = {}
        for item in items if isinstance(items, list) else []:
            if (
                isinstance(item, dict)
                and isinstance(item.get("id"), str)
                and item.get("class") in ("local", "cloud")
            ):
                out[item["id"]] = item["class"]
        return out

    @staticmethod
    def _parse(resp: httpx.Response) -> Completion:
        try:
            choice = resp.json()["choices"][0]
            message = choice["message"]
            content = message.get("content") or ""
            raw_calls = message.get("tool_calls") or []
        except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
            raise LLMError("malformed llm response") from exc
        if not isinstance(raw_calls, list):
            raise LLMError("malformed llm response")
        thought = message.get("reasoning_content") or message.get("reasoning") or ""
        if not isinstance(thought, str):
            thought = ""
        finish = choice.get("finish_reason")
        calls = [call for call in (parse_tool_call(item) for item in raw_calls) if call is not None]
        return Completion(strip_thinking(content), bool(thought), finish, thought, content, calls)

    async def stream_complete(
        self,
        task: LLMTask,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        priority: int = BACKGROUND,
        deadline_s: float | None = None,
        klass: str | None = None,
        feature: str | None = None,
        session_id: str | None = None,
        json_mode: bool = False,
    ) -> Measured:
        """One streamed call on the first model of the chain, measured. A busy answer is not retried and
        never fails over: the caller backs off (watch along never moves to another engine because one is busy)."""
        klass = normalize_class(klass if klass is not None else current_class())
        self._check_prompt(task, messages)
        loop = asyncio.get_running_loop()
        started = loop.time()
        priority = self.route_priority(task, priority)
        deadline_at = started + self.deadline_for(priority, self._route_deadline(task, deadline_s))
        chain = self.chain(task, model, feature)
        if not chain:
            raise LLMError(f"no alias this route may use: {task.route}")
        provider, name = chain[0]
        caller = current_user()
        budget = self.cfg.per_user_budget(caller)
        # A user's own upstream runs on their daily budget (the owner pays for the server
        # default): refuse before the send once it is hit. A call on the server default does not.
        if caller is not None and budget > 0 and own_upstream_active():
            spent, _ = self.user_usage.daily(caller)
            if spent >= budget:
                raise UserBudgetError(f"{caller} reached their daily budget of ${budget:.2f}")
        body: dict[str, Any] = {
            "model": name,
            "messages": messages,
            "max_tokens": (max_tokens or task.max_tokens) + self.headroom(task),
            "temperature": task.temperature,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if task.reasoning_effort:
            body["reasoning_effort"] = task.reasoning_effort
        pc = self.cfg.llm.providers.get(provider)
        if json_mode and pc is not None and pc.json_mode:
            body["response_format"] = {"type": "json_object"}
        limiter = self.limiter(provider)
        try:
            await asyncio.wait_for(
                limiter.acquire(priority, klass), timeout=max(0.0, deadline_at - loop.time())
            )
        except TimeoutError as exc:
            waited_ms = max(0, int((loop.time() - started) * 1000))
            self._record_route(
                task,
                self.alias_value(provider, name),
                0,
                priority,
                ok=False,
                elapsed_ms=waited_ms,
                queue_ms=waited_ms,
            )
            raise LLMBusyError("llm slot wait exceeded deadline") from exc
        queue_ms = max(0, int((loop.time() - started) * 1000))
        sent = loop.time()
        parts: list[str] = []
        ttft_ms: int | None = None
        usage: dict[str, Any] = {}
        finish: str | None = None
        url = self._endpoint(provider)[0].rstrip("/") + "/chat/completions"
        streamed = False
        try:
            async with asyncio.timeout(max(MIN_HTTP_TIMEOUT_S, deadline_at - loop.time())):
                async with self._http.stream(
                    "POST",
                    url,
                    json=body,
                    headers=self._headers(provider, session_id),
                    timeout=max(MIN_HTTP_TIMEOUT_S, deadline_at - loop.time()),
                ) as resp:
                    if resp.status_code in RETRYABLE_STATUS:
                        raise LLMBusyError(f"http {resp.status_code}")
                    if resp.status_code >= HTTP_ERROR_FLOOR:
                        raise LLMError(
                            f"llm http {resp.status_code}",
                            failover=resp.status_code >= HTTP_SERVER_ERROR_FLOOR,
                        )
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            continue
                        if isinstance(chunk.get("usage"), dict):
                            usage = chunk["usage"]
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            piece = delta.get("content") or ""
                            thought = delta.get("reasoning_content") or delta.get("reasoning") or ""
                            if (piece or thought) and ttft_ms is None:
                                ttft_ms = max(0, int((loop.time() - sent) * 1000))
                            if piece:
                                parts.append(piece)
                            finish = choice.get("finish_reason") or finish
                streamed = True
        except TimeoutError:
            raise LLMBusyError("llm call exceeded its deadline") from None
        except RETRYABLE_TRANSPORT as exc:
            raise LLMBusyError(f"connection error {type(exc).__name__}") from None
        except httpx.HTTPError as exc:
            raise LLMError(f"llm request failed: {type(exc).__name__}", failover=True) from None
        finally:
            limiter.release()
            if not streamed:
                # The call was sent, so every failure after the send leaves a row too: a 429/500
                # answer, a deadline hit mid-stream or a dropped connection (review r0 finding 1).
                self._record_route(
                    task,
                    self.alias_value(provider, name),
                    0,
                    priority,
                    ok=False,
                    elapsed_ms=max(0, int((loop.time() - started) * 1000)),
                    ttft_ms=ttft_ms,
                    queue_ms=queue_ms,
                )
        total_ms = max(0, int((loop.time() - started) * 1000))
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        details = usage.get("prompt_tokens_details")
        cached = int(details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
        self.usage.add(METRIC_LLM_CALLS)
        self.usage.add(METRIC_LLM_PROMPT_TOKENS, prompt_tokens)
        self.usage.add(METRIC_LLM_COMPLETION_TOKENS, completion_tokens)
        alias = self.alias_value(provider, name)
        cost = (
            own_upstream_cost(self.cfg, prompt_tokens, completion_tokens)
            if own_upstream_active()
            else cost_for(self.cfg, alias, prompt_tokens, completion_tokens)
        )
        self.features.usage.record(feature, alias, total_ms, prompt_tokens, completion_tokens, cost)
        run_accumulate(cost)
        # A user is billed only for their own upstream (the owner pays for the server default),
        # so the per-user budget and the admin page see own-upstream spending alone.
        if caller is not None and own_upstream_active():
            self.user_usage.add(caller, cost)
        self._record_route(
            task,
            alias,
            0,
            priority,
            ok=True,
            elapsed_ms=total_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            ttft_ms=ttft_ms,
            queue_ms=queue_ms,
        )
        return Measured(
            strip_thinking("".join(parts)),
            alias,
            ttft_ms,
            total_ms,
            queue_ms,
            prompt_tokens,
            cached,
            completion_tokens,
            finish,
            cost,
        )

    async def chat_result(
        self,
        task: LLMTask,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        priority: int = BACKGROUND,
        deadline_s: float | None = None,
        klass: str | None = None,
        feature: str | None = None,
        session_id: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any = None,
    ) -> ChatResult:
        klass = normalize_class(klass if klass is not None else current_class())
        answer_budget = max_tokens or task.max_tokens
        priority = self.route_priority(task, priority)
        deadline_at = asyncio.get_running_loop().time() + self.deadline_for(
            priority, self._route_deadline(task, deadline_s)
        )
        done = await self.complete(
            task,
            messages,
            model=model,
            max_tokens=answer_budget,
            priority=priority,
            deadline_at=deadline_at,
            klass=klass,
            feature=feature,
            session_id=session_id,
            tools=tools,
            tool_choice=tool_choice,
        )
        if done.finish_reason == "length":
            log.warning("llm output kind=truncated retry=1 reasoning=%s", done.reasoning)
            try:
                done = await self.complete(
                    task,
                    messages,
                    model=model,
                    max_tokens=answer_budget * TRUNCATION_RETRY_FACTOR,
                    priority=priority,
                    deadline_at=deadline_at,
                    klass=klass,
                    feature=feature,
                    session_id=session_id,
                    tools=tools,
                    tool_choice=tool_choice,
                )
            except LLMError as exc:
                if not done.text and not done.tool_calls:
                    raise
                log.warning("llm truncation retry failed (%s), keeping first answer", exc)
        truncated = done.finish_reason == "length"
        if not done.text and not done.tool_calls:
            kind = "truncated" if truncated else "empty"
            log.warning("llm output unusable kind=%s reasoning_only=%s", kind, done.reasoning)
            raise LLMError(f"model returned no answer ({kind})")
        if truncated:
            log.warning("llm output kind=truncated retry=exhausted")
        return ChatResult(done.text, truncated, done.tool_calls)

    async def chat(
        self,
        task: LLMTask,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        priority: int = BACKGROUND,
        deadline_s: float | None = None,
        klass: str | None = None,
        feature: str | None = None,
        session_id: str | None = None,
    ) -> str:
        result = await self.chat_result(
            task,
            messages,
            model=model,
            max_tokens=max_tokens,
            priority=priority,
            deadline_s=deadline_s,
            klass=klass,
            feature=feature,
            session_id=session_id,
        )
        return result.text + CUT_MARK if result.truncated else result.text

    async def chat_json(
        self,
        task: LLMTask,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        priority: int = BACKGROUND,
        deadline_s: float | None = None,
        klass: str | None = None,
        feature: str | None = None,
        read_timeout_s: float | None = None,
        session_id: str | None = None,
    ) -> Any:
        klass = normalize_class(klass if klass is not None else current_class())
        llm = self.cfg.llm
        attempts = 1 + llm.retries_on_bad_json
        convo = list(messages)
        max_tokens: int | None = None
        last = "unknown"
        priority = self.route_priority(task, priority)
        deadline_at = asyncio.get_running_loop().time() + self.deadline_for(
            priority, self._route_deadline(task, deadline_s)
        )
        for _ in range(attempts):
            done = await self.complete(
                task,
                convo,
                model=model,
                max_tokens=max_tokens,
                priority=priority,
                json_mode=True,
                deadline_at=deadline_at,
                klass=klass,
                feature=feature,
                read_timeout_s=read_timeout_s,
                session_id=session_id,
            )
            try:
                return extract_json(done.text)
            except ValueError:
                pass
            truncated = done.finish_reason == "length"
            last = "truncated" if truncated else ("empty" if not done.text else "no-json")
            log.warning(
                "llm json failure kind=%s finish_reason=%s reasoning_only=%s",
                last,
                done.finish_reason,
                done.reasoning and not done.text,
            )
            max_tokens = max(llm.json_retry_max_tokens, task.max_tokens)
            convo = [*messages]
            if done.text and not truncated:
                convo.append({"role": "assistant", "content": done.text})
            convo.append({"role": "user", "content": JSON_NUDGE})
        raise LLMBadJSONError(f"invalid JSON from model: {last}")
