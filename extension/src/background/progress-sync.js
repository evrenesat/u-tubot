/**
 * Writes a finished Stremio episode to the u-tubot server's existing watch progress endpoint
 * (`PUT /v1/films/progress`, ai/CONTRACT.md "Films progress"). The background holds the backend address and token;
 * the Stremio hook only reports the completion. A failed write is retried once and then logged, never thrown: the
 * extension must keep working when the server is unreachable.
 */
import { authorizationFor, stripTrailingSlash } from "./auth.js";
import { VERSION_HEADER } from "./client.js";

export const PROGRESS_PATH = "/v1/films/progress";
export const PROGRESS_TIMEOUT_MS = 15000;
export const DEFAULT_DEVICE = "Stremio";
export const WATCHED_SHARE = 0.9;
export const RETRY_ATTEMPTS = 2;

const KEYS = {
  backend: "utubot.backend",
  token: "utubot.token",
};

function whole(value) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? Math.round(number) : 0;
}

function text(value) {
  return typeof value === "string" ? value : "";
}

/** The item of `PUT /v1/films/progress` for a finished episode report. */
export function progressItemForEpisode(completion) {
  const titleId = text(completion?.titleId ?? completion?.title_id);
  const season = whole(completion?.season);
  const episode = whole(completion?.episode);
  const durationMs = whole(completion?.durationMs ?? completion?.duration_ms);
  const reportedPosition = whole(completion?.positionMs ?? completion?.position_ms);
  const finished = completion?.finished !== false && completion?.finished !== undefined
    ? Boolean(completion.finished)
    : reportedPosition >= durationMs * WATCHED_SHARE;
  const positionMs = finished
    ? (reportedPosition >= durationMs * WATCHED_SHARE ? reportedPosition : durationMs)
    : reportedPosition;
  const updatedMs = whole(completion?.updatedMs ?? completion?.updated_ms) || Date.now();

  return {
    id: `${titleId}:${season}:${episode}`,
    title_id: titleId,
    type: "series",
    name: text(completion?.name),
    poster: text(completion?.poster),
    season,
    episode,
    position_ms: positionMs,
    duration_ms: durationMs,
    updated_ms: updatedMs,
    device: text(completion?.device) || DEFAULT_DEVICE,
  };
}

async function requestOnce(url, headers, body, fetchImpl, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetchImpl(url, {
      method: "PUT",
      headers,
      body: JSON.stringify(body),
      credentials: "omit",
      cache: "no-store",
      redirect: "follow",
      signal: controller.signal,
    });

    if (!response.ok) {
      const raw = await response.text();
      let detail = raw;

      try {
        detail = JSON.parse(raw).error ?? raw;
      } catch {
        // keep the plain body
      }

      const error = new Error(`HTTP ${response.status}: ${detail}`);
      error.status = response.status;
      throw error;
    }

    const raw = await response.text();

    if (!raw) {
      return {};
    }

    try {
      return JSON.parse(raw);
    } catch {
      throw new Error("Bad answer");
    }
  } catch (error) {
    throw error?.name === "AbortError" ? new Error("Timeout") : error;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Sends one progress item to `PUT /v1/films/progress`. The first failure is retried once; a second failure is logged
 * and answered `{ok:false}` instead of throwing. Missing setup is logged once and sends nothing.
 */
export function createProgressSync({
  storage,
  fetchImpl = globalThis.fetch,
  log = console.warn,
  now = () => Date.now(),
  timeoutMs = PROGRESS_TIMEOUT_MS,
  version = "",
}) {
  async function send(item) {
    const values = await storage.local.get([KEYS.backend, KEYS.token]);
    const backend = stripTrailingSlash(values?.[KEYS.backend] ?? "");
    const token = (values?.[KEYS.token] ?? "").trim();

    if (!backend || !token) {
      log("stremio progress write skipped: not paired");
      return { ok: false, attempts: 0, error: "not paired" };
    }

    let url;

    try {
      url = new URL(backend + PROGRESS_PATH);
    } catch {
      log("stremio progress write skipped: bad backend address");
      return { ok: false, attempts: 0, error: "bad backend address" };
    }

    const authorization = authorizationFor(backend, token, url.href);
    const headers = {
      Authorization: authorization,
      "Content-Type": "application/json; charset=utf-8",
    };

    if (version) {
      headers[VERSION_HEADER] = version;
    }

    const sentMs = now();
    const body = { items: [item], sent_ms: sentMs };
    let lastError = null;

    for (let attempt = 1; attempt <= RETRY_ATTEMPTS; attempt += 1) {
      try {
        const answer = await requestOnce(url.href, headers, body, fetchImpl, timeoutMs);
        return { ...answer, ok: answer.ok !== false, attempts: attempt };
      } catch (error) {
        lastError = error;
      }
    }

    const message = String(lastError?.message ?? lastError ?? "unknown error");
    log(`stremio progress write failed after retry: ${message}`);
    return { ok: false, attempts: RETRY_ATTEMPTS, error: message };
  }

  return { send };
}
