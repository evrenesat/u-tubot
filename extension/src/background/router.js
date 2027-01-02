/**
 * The message router of the plan's decision 6. The background is a stateless executor: every answer is made from
 * storage and the backend; no state lives in its memory. Page-only and content messages are two separate sets, and
 * only a page of this extension may call the page set. A failed call is one answer to one message.
 */
import { createClient, HttpError } from "./client.js";
import { clearSessionCaches, createCache, cutSessionId, MAX_CAPTIONS, MAX_SUMMARIES, setOpenRequest, takeOpenRequest } from "./cache.js";
import { readSettings, writeSettings, applySetupDefaults, NETWORK_SLACK_MS, MAX_WAIT_MS } from "./settings.js";
import { SetupError, MAX_SETUP_BYTES, parseSetup, requireUrl, originOf } from "./setup.js";
import { checkMessage } from "../shared/messages.js";
import { createStremioHook } from "./stremio-hook.js";
import { isReadySummary } from "../shared/models.js";

const KEYS = {
  backend: "utubot.backend",
  token: "utubot.token",
  user: "utubot.user",
  pending: "utubot.pendingPromptSets",
  sessionPrompt: "utubot.sessionPrompt",
  diagnostics: "utubot.diagnostics",
  keptPrompt: "utubot.keptPrompt",
};

const SUMMARY_WAIT_MS = 20000;
const CUT_WAIT_MS = 10000;
const SETTINGS_CHECK_MS = 60000;
/**
 * The test build's short request ceiling, in the session storage of a test that needs to watch a timeout: the failure
 * walk of step e12 (the devlog entry of preview 0.0.13) stores it for its timeout row, and the router reads it for
 * the summary request only. Every other request keeps its 15 s / 30 s, so a held request of another test or of the
 * Android and Chromium gates is still answered. A release build never reads the key.
 */
const TEST_TIMEOUT_KEY = "utubot.testTimeoutMs";
const RETRY_AFTER_MIN_S = 1;
const RETRY_AFTER_MAX_S = 600;
const RETRY_AFTER_DEFAULT_S = 10;
/**
 * The default key of the last `prompts.list` answer, kept in the session caches (the `utubot.cache.` prefix, cleared
 * with the others on a backend or token change). A summary asked or read without a prompt is the server's default:
 * it is cached and found under this key, not under an empty prompt, so a cache-only read of the page finds it
 * without asking the prompt list.
 */
const DEFAULT_PROMPT_KEY = "utubot.cache.defaultPrompt";

export class RouterError extends Error {
  constructor(code, message, { status = null, retryAfterSec = null } = {}) {
    super(message);
    this.name = "RouterError";
    this.code = code;
    this.status = status;
    this.retryAfterSec = retryAfterSec;
  }
}

function retryAfterOf(error) {
  const seconds = error?.retryAfterSec;

  if (typeof seconds !== "number" || !Number.isFinite(seconds)) {
    return RETRY_AFTER_DEFAULT_S;
  }

  return Math.min(RETRY_AFTER_MAX_S, Math.max(RETRY_AFTER_MIN_S, seconds));
}

function connectionFrom(values) {
  return {
    backend: values?.[KEYS.backend] ?? "",
    token: values?.[KEYS.token] ?? "",
    user: values?.[KEYS.user] ?? "",
  };
}

async function rememberDefaultKey(storage, list) {
  const key = list?.defaultKey;

  if (typeof key === "string" && key) {
    await storage.session.set({ [DEFAULT_PROMPT_KEY]: { key } });
  }
}

async function defaultPromptKey(storage) {
  const stored = await storage.session.get([DEFAULT_PROMPT_KEY]);
  const key = stored?.[DEFAULT_PROMPT_KEY]?.key;

  return typeof key === "string" && key ? key : null;
}

export function createRouter({ storage, fetchImpl = globalThis.fetch, extensionBase, extensionVersion = "", isTest = false, hasOrigin = null, openOptions = null, stremioHook = null }) {
  const hook = stremioHook ?? createStremioHook({ storage, fetchImpl, version: extensionVersion });

  async function connection() {
    return connectionFrom(await storage.local.get([KEYS.backend, KEYS.token, KEYS.user]));
  }

  /**
   * The user's settings changed on the server (the summary model or language, or a prompt): a summary kept under the old
   * settings is asked again. The settings version is read at most once per SETTINGS_CHECK_MS, on a summary request (a hit
   * or a miss), so a re-focus within that window makes no backend call. A failed read keeps the cache: the miss goes on to the backend.
   */
  async function forgetSummariesOnSettingsChange(client) {
    const policy = createCache(storage, "summaryPolicy", 1);
    const state = (await policy.get("settings")) ?? {};

    if (state.checkedAt !== undefined && Date.now() - state.checkedAt < SETTINGS_CHECK_MS) {
      return;
    }

    let version;

    try {
      version = (await client.me()).settingsVersion;
    } catch {
      return;
    }

    if (state.version !== version) {
      await createCache(storage, "summaries", MAX_SUMMARIES).clear();
    }

    await policy.set("settings", { version, checkedAt: Date.now() });
  }

  async function forgetSummariesAfter(answer) {
    try {
      return await answer;
    } finally {
      await createCache(storage, "summaries", MAX_SUMMARIES).clear();
    }
  }

  async function clientFor(connectionValues, maxTimeoutMs = null) {
    if (!connectionValues.backend) {
      throw new RouterError("not_configured", "No backend address is stored");
    }

    return createClient(connectionValues.backend, connectionValues.token, fetchImpl, {
      reportFailures: true,
      version: extensionVersion,
      maxTimeoutMs,
    });
  }

  /**
   * The ceiling a test stored for its summary request, in the test build only (the key of `TEST_TIMEOUT_KEY`): a
   * positive number or null. The failure walk stores it so its held summary ends in `timeout` in a run; nothing else
   * reads it, so no other request of any other test is cut short.
   */
  async function testTimeoutCeiling() {
    if (!isTest) {
      return null;
    }

    const stored = await storage.session.get([TEST_TIMEOUT_KEY]);
    const value = stored?.[TEST_TIMEOUT_KEY];

    return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
  }

  /**
   * Every failure leaves the router as one Error with a code of the closed list (not_configured, not_paired, refused,
   * no_permission, unreachable, timeout, rate_limited, server, http, bad_request); the background answers the page
   * with {error, code, status, retry_after_s}.
   */
  async function typedError(error, backend) {
    if (error instanceof RouterError) {
      return error;
    }

    if (error instanceof HttpError) {
      if (error.code === 401 || error.code === 403) {
        // A request that carried the token and was refused is the server turning this browser away; one that carried
        // no token (the pairing itself) is a browser that has not paired yet.
        return error.carriedToken
          ? new RouterError("refused", error.message, { status: error.code })
          : new RouterError("not_paired", error.message, { status: error.code });
      }

      if (error.code === 429) {
        return new RouterError("rate_limited", error.message, { status: 429, retryAfterSec: retryAfterOf(error) });
      }

      if (error.code >= 500) {
        return new RouterError("server", error.message, { status: error.code });
      }

      return new RouterError("http", error.message, { status: error.code });
    }

    if (!backend) {
      return new RouterError("not_configured", "No backend address is stored");
    }

    if (error?.name === "AbortError" || error?.message === "Timeout") {
      return new RouterError("timeout", "The request timed out");
    }

    if (error?.message === "No token") {
      return new RouterError("not_paired", "Pair with the server first");
    }

    // A fetch that was rejected for another reason: the origin may have been revoked, so the permission is
    // checked (only here, after a network failure) before the failure is called unreachable.
    if (hasOrigin) {
      let origin = null;

      try {
        origin = originOf(backend);
      } catch {
        origin = null;
      }

      if (origin) {
        let granted = true;

        try {
          granted = Boolean(await hasOrigin(origin));
        } catch {
          granted = true;
        }

        if (!granted) {
          return new RouterError("no_permission", "The backend origin is not allowed");
        }
      }
    }

    return new RouterError("unreachable", error?.message ? String(error.message) : "The backend cannot be reached");
  }

  async function setConnection(backend, token, user) {
    const previous = await connection();
    const changed = previous.backend !== backend || previous.token !== (token ?? "");

    await storage.local.set({
      [KEYS.backend]: backend,
      [KEYS.token]: token ?? "",
      [KEYS.user]: user ?? "",
    });

    if (changed) {
      await clearSessionCaches(storage);
    }
  }

  async function fetchSetup(url) {
    let address;

    try {
      address = new URL(url);
    } catch {
      throw new SetupError(`Not a valid address: ${url}`);
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 30000);

    try {
      const response = await fetchImpl(address.href, {
        method: "GET",
        credentials: "omit",
        cache: "no-store",
        redirect: "follow",
        signal: controller.signal,
      });

      if (!response.ok) {
        throw new HttpError(response.status, `HTTP ${response.status}`);
      }

      const bytes = await response.arrayBuffer();
      if (bytes.byteLength > MAX_SETUP_BYTES) {
        throw new SetupError("The setup file is too large");
      }

      return parseSetup(new TextDecoder().decode(bytes));
    } catch (error) {
      if (error?.name === "AbortError") {
        throw new Error("Timeout");
      }

      throw error;
    } finally {
      clearTimeout(timer);
    }
  }

  async function dispatchPage(type, payload) {
    switch (type) {
      case "setup.fetch":
        return fetchSetup(payload.url);

      case "setup.apply": {
        const setup = payload.setup ?? {};
        const backend = requireUrl(setup.backendUrl, "backend_url");
        await setConnection(backend, "", "");
        await applySetupDefaults(storage, setup.defaults ?? {});
        await storage.local.set({ [KEYS.pending]: setup.promptSetUrls ?? [] });
        return { applied: true, backendUrl: backend };
      }

      case "pair": {
        const current = await connection();
        const result = await (await clientFor(current)).pair(payload.code, payload.device);
        await setConnection(current.backend, result.token, result.user);
        return result;
      }

      case "backend.set": {
        const url = requireUrl(payload.url, "backend address");
        const previous = await connection();
        const dropToken = previous.backend && originOf(previous.backend) !== originOf(url);
        await setConnection(url, dropToken ? "" : previous.token, dropToken ? "" : previous.user);
        return { backendUrl: url };
      }

      case "token.set": {
        const current = await connection();
        await setConnection(current.backend, payload.token ?? "", "");
        return { token: Boolean(payload.token) };
      }

      /**
       * What the settings page's Advanced section shows: the stored address and whether a token is stored. The token
       * itself never leaves the background, so no page node can hold it.
       */
      case "connection.read": {
        const current = await connection();
        return { backend: current.backend, token: Boolean(current.token) };
      }

      /**
       * Clearing the address: the stored address, the token and the user go, with the session caches. The page removes
       * the address's host permission with the address this answer names.
       */
      case "backend.clear": {
        const previous = await connection();
        await setConnection("", "", "");
        return { cleared: true, backend: previous.backend };
      }

      case "health":
        return { ok: await (await clientFor(await connection())).health() };

      case "me":
        return (await clientFor(await connection())).me();

      case "prompts.list": {
        const list = await (await clientFor(await connection())).prompts();
        await rememberDefaultKey(storage, list);
        return list;
      }

      case "prompts.import":
        return forgetSummariesAfter((await clientFor(await connection())).importPrompts(payload.url));

      case "prompts.refresh":
        return forgetSummariesAfter((await clientFor(await connection())).refreshPrompts());

      case "prompts.default":
        return forgetSummariesAfter((await clientFor(await connection())).setDefaultPrompt(payload.key));

      case "settings.read":
        return readSettings(storage);

      case "settings.write":
        return writeSettings(storage, payload.settings ?? payload);

      case "processed":
        return (await clientFor(await connection())).processed(payload.limit ?? 50);

      case "films.search":
        return (await clientFor(await connection())).filmsSearch(payload.query);

      case "open.set":
        await setOpenRequest(storage, payload.video_id, payload.request ?? { kind: "captions" });
        return { ok: true };

      case "diagnostics.read": {
        const stored = await storage.session.get([KEYS.diagnostics]);
        return stored?.[KEYS.diagnostics] ?? null;
      }

      default:
        throw new Error(`Unknown page message: ${type}`);
    }
  }

  async function dispatchContent(type, payload) {
    switch (type) {
      case "assess": {
        const settings = await readSettings(storage);
        const wanted = Math.min(MAX_WAIT_MS, payload.wait_ms ?? settings.wait_ms ?? 1200);
        return (await clientFor(await connection())).assess(payload.videos ?? [], payload.section ?? "other", wanted, wanted + NETWORK_SLACK_MS);
      }

      case "summary": {
        // The only request the test build's stored ceiling touches: the failure walk's timeout row holds this one
        const client = await clientFor(await connection(), await testTimeoutCeiling());
        const cache = createCache(storage, "summaries", MAX_SUMMARIES);
        // No prompt in the payload: the server's default stands, and the answer is cached under the default key the
        // last prompts.list left in the session, so a cache-only read without a prompt finds it.
        const prompt = payload.prompt ?? (await defaultPromptKey(storage));
        const key = `${payload.video_id}|${prompt ?? ""}`;

        // The user's Retry: the backend forgets what it remembers about a failure of the video (its outcome is
        // ignored, the request is asked anyway) and the summaries of the video are asked again, not answered
        // from the cache.
        if (payload.retry === true) {
          await cache.deleteWhere((entryKey) => entryKey.startsWith(`${payload.video_id}|`));

          try {
            await client.retry(payload.video_id);
          } catch {
            // The Retry goes on whatever the retry call answered.
          }
        }

        // The user's settings changed on the server (the summary model, language or a prompt): a summary kept under the old
        // settings is asked again. Consult the throttled settings version before drawing a cached answer, so a re-focus after a
        // change does not serve stale text. The read is at most once per SETTINGS_CHECK_MS (a re-focus inside that window makes no
        // backend call); a version move clears the cache, so the entry below is re-read.
        await forgetSummariesOnSettingsChange(client);
        const cached = payload.retry === true ? null : await cache.get(key);

        if (cached?.status === "ready") {
          return cached;
        }

        const answer = await client.summary(payload.video_id, payload.prompt, payload.meta, payload.wait_ms ?? SUMMARY_WAIT_MS);

        // Store only what the TV keeps: a ready answer that is not a transcript state. The TV's SummaryCache rejects a ready
        // answer that carries a transient transcript_status, so both clients cache the same set.
        if (isReadySummary(answer)) {
          await cache.set(key, answer);
        }

        return answer;
      }

      case "summary.cached": {
        const cache = createCache(storage, "summaries", MAX_SUMMARIES);
        const prompt = payload.prompt ?? (await defaultPromptKey(storage));
        const key = `${payload.video_id}|${prompt ?? ""}`;
        const cached = await cache.get(key);
        return cached?.status === "ready" ? cached : null;
      }

      case "insight":
        return (await clientFor(await connection())).insight(payload.video_id, payload.meta, payload.wait_ms ?? SUMMARY_WAIT_MS);

      case "transcribe":
        return (await clientFor(await connection())).transcribe(payload.video_id, payload.meta);

      case "transcript":
        return (await clientFor(await connection())).transcript(payload.video_id);

      case "prompts.list": {
        const list = await (await clientFor(await connection())).prompts();
        await rememberDefaultKey(storage, list);
        return list;
      }

      case "captions.status": {
        const client = await clientFor(await connection());
        const cache = createCache(storage, "captions", MAX_CAPTIONS);
        const cached = await cache.get(payload.video_id);

        if (cached?.status === "ready") {
          return cached;
        }

        const answer = await client.captions(payload.video_id);

        if (answer.status === "ready") {
          await cache.set(payload.video_id, answer);
        }

        return answer;
      }

      case "captions.prepare":
        return { status: await (await clientFor(await connection())).prepareCaptions(payload.video_id) };

      case "captions.file":
        return { text: await (await clientFor(await connection())).captionFile(payload.track_url) };

      case "captions.client":
        return (await clientFor(await connection())).uploadCaptions(payload.video_id, payload.tracks, payload.meta ?? null, payload.none === true);

      case "cuts.list":
        return (await clientFor(await connection())).cuts(payload.video_id);

      case "cuts.request": {
        const settings = await readSettings(storage);
        // The viewer's own default (cuts_model) names the model unless the page picked one for this request;
        // null lets the server use its [llm.cuts].model. The server derives the session id itself and ignores the one sent here.
        const model = payload.model ?? settings.cuts_model ?? null;
        const sessionId = await cutSessionId(storage, payload.video_id);
        return (await clientFor(await connection())).requestCut(
          payload.video_id,
          payload.preset ?? null,
          payload.prompt ?? null,
          Boolean(payload.await_prompt),
          payload.meta ?? null,
          model,
          sessionId,
        );
      }

      case "cuts.follow":
        return (await clientFor(await connection())).cut(payload.request_id, payload.wait_ms ?? CUT_WAIT_MS);

      case "settings.read":
        return readSettings(storage);

      case "prompt.kept.read": {
        const stored = await storage.local.get([KEYS.keptPrompt]);
        const key = stored?.[KEYS.keptPrompt];

        return { key: typeof key === "string" && key ? key : null };
      }

      case "prompt.kept.write":
        if (typeof payload.key === "string" && payload.key) {
          await storage.local.set({ [KEYS.keptPrompt]: payload.key });
        }

        return { ok: true };

      case "options.open":
        if (openOptions) {
          await openOptions();
        }

        return { ok: true };

      case "open.take":
        return takeOpenRequest(storage, payload.video_id);

      case "diagnostics.report":
        await storage.session.set({ [KEYS.diagnostics]: payload.report ?? payload });
        return { ok: true };

      case "stremio.report":
        return await hook.report(payload);

      default:
        throw new Error(`Unknown content message: ${type}`);
    }
  }

  return {
    async handleMessage(message, sender) {
      let type;
      let payload;

      try {
        ({ payload } = checkMessage(message, sender, extensionBase, isTest));
        type = message.type;
      } catch (error) {
        throw new RouterError("bad_request", error?.message ?? "Bad message");
      }

      try {
        if (["setup.fetch", "setup.apply", "pair", "backend.set", "backend.clear", "connection.read", "token.set", "health", "me", "prompts.import", "prompts.refresh",
          "prompts.default", "settings.write", "processed", "open.set", "diagnostics.read", "films.search"].includes(type)) {
          return await dispatchPage(type, payload);
        }

        if (type === "settings.read") {
          return await readSettings(storage);
        }

        return await dispatchContent(type, payload);
      } catch (error) {
        const { backend } = await connection();
        throw await typedError(error, backend);
      }
    },
  };
}
