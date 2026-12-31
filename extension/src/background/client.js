/**
 * Blocking calls to the u-tubot backend over ai/CONTRACT.md. Every request carries `credentials: "omit"` and
 * `cache: "no-store"`; the bearer header and the manifest version header are added only to a URL under the stored
 * backend. Caption files are fetched here and handed to the page as text.
 */
import { authorizationFor, isUnderBackend, stripTrailingSlash } from "./auth.js";
import { addLiveFlag, addMeta, videoToJson } from "../shared/meta.js";
import {
  parseAssess,
  parseCaptions,
  parseCutRequest,
  parseCuts,
  parseFilmSearch,
  parseInsight,
  parseMe,
  parseProcessed,
  parsePromptSet,
  parsePrompts,
  parseSummary,
  parseTranscript,
} from "../shared/models.js";

const API_PREFIX = "/v1";
const MAX_ASSESS_VIDEOS = 50;
const MAX_CAPTION_BYTES = 4 * 1024 * 1024;
const DEFAULT_TIMEOUT_MS = 15000;
const LONG_POLL_SLACK_MS = 10000;
const IMPORT_TIMEOUT_MS = 30000;
const MAX_ERROR_CHARS = 120;
const CAPTION_FORMATS = new Set(["json3", "srv3", "vtt"]);
const CAPTION_NAME_MAX_CHARS = 100;
const LEDGER_PATH = "/ledger";
const VIDEO_ID_LENGTH = 11;
const REQUEST_ID_LENGTH = 12;
const ROUTE_WORDS = new Set(["cut-presets", "transcripts"]);
const REPORT_WINDOW_MS = 60000;
const MAX_REPORTS_PER_WINDOW = 10;
const MAX_SEARCH_CHARS = 200;
/** How the server learns which extension version this browser runs (ai/CONTRACT.md, "Extension version"). */
export const VERSION_HEADER = "X-Utubot-Extension-Version";

export class HttpError extends Error {
  /**
   * `carriedToken` says the request went out with the bearer header: a 401 or 403 to a request that carried it is the
   * server refusing this browser, not a browser that never paired (step e12, row 3 of the devlog entry of preview 0.0.13).
   */
  constructor(code, message, retryAfterSec = null, carriedToken = false) {
    super(message);
    this.name = "HttpError";
    this.code = code;
    this.retryAfterSec = retryAfterSec;
    this.carriedToken = Boolean(carriedToken);
  }

  isUnauthorized() {
    return this.code === 401;
  }

  isPromptRejected() {
    return this.code === 400 || this.code === 404;
  }
}

function retryAfterSeconds(response) {
  const header = response.headers?.get?.("Retry-After");

  if (header === null || header === undefined) {
    return null;
  }

  const seconds = Number(String(header).trim());
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
}

function abbreviate(value) {
  return value.length > MAX_ERROR_CHARS ? value.slice(0, MAX_ERROR_CHARS) : value;
}

/** One uploaded track, with only the fields the contract takes: the text and its language, never page data. */
function captionTrackToJson(track) {
  const format = CAPTION_FORMATS.has(track?.format) ? track.format : "json3";
  const name = typeof track?.name === "string" ? track.name.slice(0, CAPTION_NAME_MAX_CHARS) : "";

  return {
    lang: String(track?.lang ?? ""),
    kind: track?.kind === "manual" ? "manual" : "auto",
    name,
    format,
    body: String(track?.body ?? ""),
    original: Boolean(track?.original),
  };
}

function backendUrl(baseUrl, path) {
  const base = stripTrailingSlash(baseUrl);

  if (!base) {
    throw new Error("Bad backend address");
  }

  let url;

  try {
    url = new URL(base + API_PREFIX + path);
  } catch {
    throw new Error(`Bad backend address: ${base}`);
  }

  return url;
}

/**
 * The failures worth telling the backend's error ledger about: one report per distinct operation and message per
 * window and a fixed number per window overall, so a dead backend never floods the ledger.
 */
export function createFailureThrottle(now = () => Date.now()) {
  let windowStart = -Infinity;
  let sent = 0;
  const seen = new Set();

  return (operation, message) => {
    const at = now();

    if (at - windowStart >= REPORT_WINDOW_MS) {
      windowStart = at;
      sent = 0;
      seen.clear();
    }

    const key = `${operation}|${message}`;

    if (seen.has(key) || sent >= MAX_REPORTS_PER_WINDOW) {
      return false;
    }

    seen.add(key);
    sent += 1;
    return true;
  };
}

/**
 * The path of a ledger report with the ids it may carry hidden: a whole segment that is a video id (11 characters) or a
 * request id (12 lowercase hex characters) becomes `{id}`, and a route word stays as it is, so the admin page can tell one
 * route from another. A word that only looks like an id is masked as well, which is the safe side: no id reaches the ledger.
 * Only whole segments are masked, never a run inside a longer token. It never throws: an empty path gives an empty string.
 */
export function maskPath(path) {
  return path
    .split("/")
    .map((segment) => {
      if (ROUTE_WORDS.has(segment)) {
        return segment;
      }

      const videoId = segment.length === VIDEO_ID_LENGTH && /^[0-9A-Za-z_-]+$/.test(segment);
      const requestId = segment.length === REQUEST_ID_LENGTH && /^[0-9a-f]+$/.test(segment);

      return videoId || requestId ? "{id}" : segment;
    })
    .join("/");
}

export function createClient(baseUrl, token, fetchImpl = globalThis.fetch, { reportFailures = false, version = "", maxTimeoutMs = null } = {}) {
  const base = stripTrailingSlash(baseUrl);
  const bearer = (token ?? "").trim();
  const reported = String(version ?? "").trim();
  const shouldReport = createFailureThrottle();
  /** A ceiling every request keeps under, so a test build can watch a timeout without waiting for the real one. */
  const ceiling = Number.isFinite(maxTimeoutMs) && maxTimeoutMs > 0 ? maxTimeoutMs : null;

  /** Fire and forget: the ledger is best effort and the report call is never itself reported. */
  function reportFailure(url, method, error) {
    const clientSide = !(error instanceof HttpError) || error.code >= 500;
    const path = url.pathname.replace(API_PREFIX, "");

    if (!reportFailures || !bearer || !clientSide || path === LEDGER_PATH) {
      return;
    }

    const operation = `${method} ${maskPath(path)}`;
    const message = abbreviate(String(error?.message ?? error?.name ?? "error"));

    if (!shouldReport(operation, message)) {
      return;
    }

    json(backendUrl(base, LEDGER_PATH), {
      method: "POST",
      body: { component: "client", operation, message, detail: String(error?.name ?? "") },
    }).catch(() => {});
  }

  async function send(url, options = {}) {
    const headers = {};
    const underBackend = isUnderBackend(base, url.href);
    const authorization = options.auth === false ? null : authorizationFor(base, bearer, url.href);

    if (options.auth !== false && underBackend && !authorization) {
      throw new Error("No token");
    }

    if (authorization) {
      headers.Authorization = authorization;
    }

    // The server keeps the version each paired browser last reported, so every call to the backend carries it.
    if (reported && underBackend) {
      headers[VERSION_HEADER] = reported;
    }

    if (options.sessionId) {
      headers["x-session-id"] = options.sessionId;
    }

    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json; charset=utf-8";
    }

    const controller = new AbortController();
    const wanted = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    const timeoutMs = ceiling === null ? wanted : Math.min(wanted, ceiling);
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    try {
      const response = await fetchImpl(url.href, {
        method: options.method ?? "GET",
        headers,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        credentials: "omit",
        cache: "no-store",
        redirect: "follow",
        signal: controller.signal,
      });

      if (!response.ok) {
        const body = await response.text();
        let detail = body;

        try {
          detail = JSON.parse(body).error ?? body;
        } catch {
          // keep the plain body
        }

        throw new HttpError(response.status, `HTTP ${response.status}: ${abbreviate(String(detail))}`, retryAfterSeconds(response), Boolean(authorization));
      }

      return response;
    } catch (error) {
      const failure = error?.name === "AbortError" ? new Error("Timeout") : error;
      reportFailure(url, options.method ?? "GET", failure);
      throw failure;
    } finally {
      clearTimeout(timer);
    }
  }

  async function json(url, options) {
    const response = await send(url, options);
    const body = await response.text();

    if (!body) {
      return {};
    }

    try {
      return JSON.parse(body);
    } catch {
      throw new Error("Bad answer");
    }
  }

  function withQuery(url, fields) {
    for (const [key, value] of Object.entries(fields)) {
      if (value !== null && value !== undefined && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }

    return url;
  }

  return {
    baseUrl: base,

    async health() {
      const answer = await json(backendUrl(base, "/health"), { auth: false });
      return Boolean(answer.ok);
    },

    async pair(code, device) {
      const answer = await json(backendUrl(base, "/pair"), {
        method: "POST",
        auth: false,
        body: { code: String(code ?? ""), device: String(device ?? "") },
      });
      return { token: answer.token ?? "", user: answer.user ?? "" };
    },

    async me() {
      return parseMe(await json(backendUrl(base, "/me")));
    },

    async assess(videos, section, waitMs = 1200, hardTimeoutMs = waitMs + 500) {
      if (videos.length > MAX_ASSESS_VIDEOS) {
        throw new Error(`Too many videos in one assess call: ${videos.length}`);
      }

      const body = { videos: videos.map((video) => videoToJson(video, video.video_id ?? video.videoId)), section, wait_ms: waitMs };
      const answer = await json(backendUrl(base, "/assess"), { method: "POST", body, timeoutMs: hardTimeoutMs || DEFAULT_TIMEOUT_MS });
      return parseAssess(answer);
    },

    async insight(videoId, meta, waitMs = 20000) {
      const url = withQuery(backendUrl(base, `/videos/${videoId}/insight`), { wait_ms: waitMs });
      addMeta(url.searchParams, meta);
      return parseInsight(await json(url, { timeoutMs: waitMs + LONG_POLL_SLACK_MS }));
    },

    async summary(videoId, promptKey, meta, waitMs = 20000) {
      const url = withQuery(backendUrl(base, `/videos/${videoId}/summary`), { wait_ms: waitMs, prompt: promptKey });
      addMeta(url.searchParams, meta);
      return parseSummary(await json(url, { timeoutMs: waitMs + LONG_POLL_SLACK_MS }));
    },

    async retry(videoId) {
      return json(backendUrl(base, `/videos/${videoId}/retry`), { method: "POST", body: {} });
    },

    async transcribe(videoId, meta) {
      const url = backendUrl(base, `/videos/${videoId}/transcribe`);
      addMeta(url.searchParams, meta);
      return parseTranscript(await json(url, { method: "POST", body: {} }));
    },

    async transcript(videoId) {
      return parseTranscript(await json(backendUrl(base, `/videos/${videoId}/transcript`)));
    },

    async prompts() {
      return parsePrompts(await json(backendUrl(base, "/prompts")));
    },

    async importPrompts(sourceUrl) {
      const answer = await json(backendUrl(base, "/prompts/import"), {
        method: "POST",
        body: { url: sourceUrl },
        timeoutMs: IMPORT_TIMEOUT_MS,
      });
      return parsePromptSet(answer);
    },

    async refreshPrompts() {
      return json(backendUrl(base, "/prompts/refresh"), { method: "POST", body: {}, timeoutMs: IMPORT_TIMEOUT_MS });
    },

    async setDefaultPrompt(key) {
      return json(backendUrl(base, "/prompts/default"), { method: "PUT", body: { key } });
    },

    async captions(videoId) {
      return parseCaptions(await json(backendUrl(base, `/videos/${videoId}/captions`)));
    },

    async prepareCaptions(videoId) {
      const answer = await json(backendUrl(base, `/videos/${videoId}/captions`), {
        method: "POST",
        body: { lang: "auto", translate_to: null },
      });
      return answer.status ?? "queued";
    },

    /** The caption tracks the page already holds, stored like a fetch so the server skips its YouTube request. */
    async uploadCaptions(videoId, tracks, meta, none = false) {
      const url = backendUrl(base, `/videos/${videoId}/captions/client`);
      addMeta(url.searchParams, meta);
      addLiveFlag(url.searchParams, meta);
      const list = (Array.isArray(tracks) ? tracks : []).map(captionTrackToJson);
      const body = { tracks: list };

      if (none === true) {
        body.none = true;
      }

      return json(url, { method: "POST", body });
    },

    async captionFile(trackUrl) {
      const absolute = trackUrl.startsWith("http") ? trackUrl : base + trackUrl;
      let url;

      try {
        url = new URL(absolute);
      } catch {
        throw new Error(`Bad caption address: ${absolute}`);
      }

      const response = await send(url, { timeoutMs: DEFAULT_TIMEOUT_MS });
      const bytes = await response.arrayBuffer();

      if (bytes.byteLength > MAX_CAPTION_BYTES) {
        throw new Error("The caption file is too large");
      }

      return new TextDecoder().decode(bytes);
    },

    async cuts(videoId) {
      return parseCuts(await json(backendUrl(base, `/videos/${videoId}/cuts`)));
    },

    async requestCut(videoId, presetId, prompt, awaitPrompt, meta, model = null, sessionId = null) {
      const url = backendUrl(base, `/videos/${videoId}/cuts`);
      addMeta(url.searchParams, meta);
      addLiveFlag(url.searchParams, meta);
      const body = {};

      if (awaitPrompt) {
        body.await_prompt = true;
      } else if (presetId) {
        body.preset = presetId;
      } else if (prompt) {
        body.prompt = prompt;
      } else {
        throw new Error("A cut needs a preset, a prompt or a waiting request");
      }

      // The model names one choosable alias for this request only (400 unless the server lists it);
      // null lets the server use the viewer's cuts_model setting or its [llm.cuts].model.
      if (model) {
        body.model = model;
      }

      return parseCutRequest(await json(url, { method: "POST", body, sessionId }));
    },

    async cut(requestId, waitMs = 0) {
      const url = withQuery(backendUrl(base, `/cuts/${requestId}`), { wait_ms: waitMs > 0 ? waitMs : null });
      return parseCutRequest(await json(url, { timeoutMs: waitMs + LONG_POLL_SLACK_MS }));
    },

    async processed(limit = 0) {
      const url = withQuery(backendUrl(base, "/processed"), { limit: limit > 0 ? limit : null });
      return parseProcessed(await json(url));
    },

    async filmsSearch(query) {
      const trimmed = String(query ?? "").trim();

      if (!trimmed) {
        throw new Error("Empty search");
      }

      const url = withQuery(backendUrl(base, "/films/search"), { q: trimmed.slice(0, MAX_SEARCH_CHARS) });
      return parseFilmSearch(await json(url));
    },

    cutRequestUrl(requestId) {
      return base + `/cuts/${requestId}`;
    },

    captionUrl(trackUrl) {
      return trackUrl.startsWith("http") ? trackUrl : base + trackUrl;
    },

    authorizationFor(absoluteUrl) {
      return authorizationFor(base, bearer, absoluteUrl);
    },
  };
}
