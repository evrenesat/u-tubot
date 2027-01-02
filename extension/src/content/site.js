/**
 * The site layer: the only content module that knows YouTube's page. It recognises the site kind, reads the video
 * id and the playing video's facts, watches navigation (YouTube's own events, the Navigation API, popstate and a
 * 500 ms URL poll), picks the anchor the host goes into, and reports diagnostics. Every timer and listener checks
 * that the extension context is alive first and tears everything down when it is not, then calls its onOrphaned
 * listeners. A thrown error turns the panel off for the page, logs once under the u-tubot prefix and changes
 * nothing in the page.
 */
import { api } from "../shared/api.js";

const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const YOUTUBE_SUFFIX = " - YouTube";
const POLL_MS = 500;
const ANCHOR_WAIT_MS = 5000;
const ANCHOR_POLL_MS = 100;
const FALLBACK_ID = "utubot-fallback-anchor";
/** How long the page's own caption track may take to come before today's path is kept (a few seconds) */
export const CAPTIONS_READ_TIMEOUT_MS = 4000;
/** The backend refuses a track over this (its `[transcripts] client_max_track_bytes` default) */
export const MAX_CAPTION_TRACK_BYTES = 2 * 1024 * 1024;
const CAPTION_LANG_RE = /^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8}){0,3}$/;
const CAPTION_NAME_MAX_CHARS = 100;
const YOUTUBE_CAPTION_HOSTS = new Set(["www.youtube.com", "m.youtube.com"]);

function captionBaseOf(language) {
  if (typeof language !== "string") {
    return "";
  }

  const lower = language.toLowerCase().replace("_", "-");
  const dash = lower.indexOf("-");
  return dash < 0 ? lower : lower.slice(0, dash);
}

function captionTrackName(track) {
  const name = track?.name;

  if (typeof name === "string") {
    return name;
  }

  if (typeof name?.simpleText === "string") {
    return name.simpleText;
  }

  if (Array.isArray(name?.runs)) {
    const runs = name.runs;
    let text = "";

    for (let index = 0; index < runs.length; index += 1) {
      const run = runs[index];
      text += typeof run?.text === "string" ? run.text : "";
    }

    return text;
  }

  return "";
}

function captionTrackIsAuto(track) {
  return track?.kind === "asr" || String(track?.vssId ?? "").startsWith("a.");
}

function captionTrackRank(track, originalLanguage) {
  const base = captionBaseOf(track?.languageCode);
  const own = (originalLanguage && base === captionBaseOf(originalLanguage))
    || String(track?.languageCode ?? "").toLowerCase().endsWith("-orig");
  const manual = !captionTrackIsAuto(track);
  // Original language first, manual before auto
  return (own ? 0 : 2) + (manual ? 0 : 1);
}

export function pickCaptionTrack(tracks, originalLanguage) {
  if (!Array.isArray(tracks)) {
    return null;
  }

  const usable = tracks.filter((track) => {
    const url = typeof track?.baseUrl === "string" ? track.baseUrl : "";
    const lang = typeof track?.languageCode === "string" ? track.languageCode : "";

    if (!url || !CAPTION_LANG_RE.test(lang)) {
      return false;
    }

    if (url.includes("tlang=") || url.includes("variant=timing-optimized")) {
      return false;
    }

    return true;
  });

  if (usable.length === 0) {
    return null;
  }

  return usable
    .map((track, index) => ({ track, index, rank: captionTrackRank(track, originalLanguage) }))
    .sort((a, b) => a.rank - b.rank || a.index - b.index)[0].track;
}

function pageOrigin(location) {
  if (typeof location?.origin === "string" && location.origin) {
    return location.origin;
  }

  if (typeof location?.href === "string") {
    try {
      return new URL(location.href).origin;
    } catch {
      return "";
    }
  }

  if (typeof location?.hostname === "string" && location.hostname) {
    return `https://${location.hostname}`;
  }

  return "";
}

function allowedCaptionOrigin(url, origin) {
  if (origin && url.origin === origin) {
    return true;
  }

  return url.protocol === "https:" && YOUTUBE_CAPTION_HOSTS.has(url.hostname);
}

function isTestBuild() {
  return typeof __UTUBOT_TEST__ !== "undefined" && __UTUBOT_TEST__;
}

export function videoId(location) {
  let pathname = "";
  let search = "";

  if (typeof location === "string") {
    try {
      const url = new URL(location, "https://www.youtube.com");
      pathname = url.pathname;
      search = url.search;
    } catch (error) {
      return null;
    }
  } else if (location && typeof location === "object") {
    if (typeof location.pathname === "string") {
      pathname = location.pathname;
      search = typeof location.search === "string" ? location.search : "";
    } else if (typeof location.href === "string") {
      try {
        const url = new URL(location.href);
        pathname = url.pathname;
        search = url.search;
      } catch (error) {
        return null;
      }
    } else {
      return null;
    }
  } else {
    return null;
  }

  let id = null;

  if (/^\/watch\/?$/.test(pathname)) {
    id = new URLSearchParams(search).get("v");
  } else {
    const match = pathname.match(/^\/(shorts|live)\/([^/]+)\/?$/);

    if (match) {
      id = match[2];
    }
  }

  return typeof id === "string" && VIDEO_ID.test(id) ? id : null;
}

export function createSite(environment = {}) {
  const env = {
    document: environment.document ?? globalThis.document,
    window: environment.window ?? globalThis.window,
    location: environment.location ?? globalThis.location ?? globalThis.window?.location,
    api: environment.api ?? api,
    console: environment.console ?? globalThis.console,
    setTimeout: environment.setTimeout ?? ((callback, ms) => globalThis.setTimeout(callback, ms)),
    clearTimeout: environment.clearTimeout ?? ((handle) => globalThis.clearTimeout(handle)),
    now: environment.now ?? (() => Date.now()),
    getComputedStyle: environment.getComputedStyle ?? globalThis.getComputedStyle,
    fetch: environment.fetch ?? ((...args) => globalThis.fetch(...args)),
    AbortController: environment.AbortController ?? globalThis.AbortController,
    test: environment.test ?? isTestBuild(),
  };

  let failed = false;
  let orphaned = false;
  let listeners = [];
  let orphanListeners = [];
  let disabledListeners = [];
  let diagnosticsListeners = [];
  let watchersStarted = false;
  let lastVideoSignature = null;
  let snapshot = null;
  let navigationSignal = null;
  let lastAnchorKind = null;
  let pollTimer = null;
  let navigateTimer = null;
  let pendingAnchor = null;
  let fallbackAnchor = null;

  const onNavigateStart = () => signal("yt-navigate-start");
  const onNavigateFinish = () => signal("yt-navigate-finish");
  const onPopState = () => signal("popstate");
  const onNavigationApi = () => navigationNavigate();
  const onStateNavigateEnd = () => signal("state-navigateend");

  function alive() {
    if (failed || orphaned) {
      return false;
    }

    try {
      return Boolean(env.api?.runtime?.id);
    } catch (error) {
      return false;
    }
  }

  function schedule(callback, ms) {
    return env.setTimeout(() => {
      try {
        callback();
      } catch (error) {
        fail(error);
      }
    }, ms);
  }

  function clearScheduled(handle) {
    if (handle !== null && handle !== undefined) {
      env.clearTimeout(handle);
    }
  }

  function cancelPendingAnchor() {
    if (!pendingAnchor) {
      return;
    }

    const entry = pendingAnchor;
    pendingAnchor = null;
    clearScheduled(entry.timer);
    entry.settle(null);
  }

  function teardown(removeFallback) {
    if (pollTimer !== null) {
      clearScheduled(pollTimer);
      pollTimer = null;
    }

    if (navigateTimer !== null) {
      clearScheduled(navigateTimer);
      navigateTimer = null;
    }

    cancelPendingAnchor();

    if (watchersStarted) {
      watchersStarted = false;
      env.document?.removeEventListener?.("yt-navigate-start", onNavigateStart);
      env.document?.removeEventListener?.("yt-navigate-finish", onNavigateFinish);
      env.window?.removeEventListener?.("popstate", onPopState);
      env.window?.navigation?.removeEventListener?.("navigate", onNavigationApi);
      env.window?.removeEventListener?.("state-navigateend", onStateNavigateEnd);
    }

    if (removeFallback) {
      dropFallback();
    }
  }

  function orphan() {
    if (orphaned || failed) {
      return;
    }

    orphaned = true;
    teardown(true);

    for (const listener of orphanListeners.slice()) {
      try {
        listener();
      } catch (error) {
        // The orphan listener is the caller's; a failure there must not restart anything.
      }
    }
  }

  function fail(error) {
    if (failed) {
      return;
    }

    failed = true;
    const message = error?.message ?? String(error);
    env.console?.warn?.(`u-tubot: ${message}`);
    teardown(false);

    for (const listener of disabledListeners.slice()) {
      try {
        listener(error);
      } catch (caught) {
        // Turning the panel off must stay inside the content script.
      }
    }
  }

  function checkAlive() {
    if (failed) {
      return false;
    }

    if (alive()) {
      return true;
    }

    orphan();
    return false;
  }

  function guard(fn, fallback) {
    if (failed) {
      return fallback;
    }

    try {
      return fn();
    } catch (error) {
      fail(error);
      return fallback;
    }
  }

  async function guardAsync(fn, fallback) {
    if (failed) {
      return fallback;
    }

    try {
      return await fn();
    } catch (error) {
      fail(error);
      return fallback;
    }
  }

  function siteKindNow() {
    if (env.test) {
      const meta = env.document?.querySelector?.('meta[name="utubot-fixture-site"]');
      const content = meta?.getAttribute?.("content")?.trim();

      if (content === "m" || content === "www") {
        return content;
      }
    }

    const hostname = env.location?.hostname ?? "";
    return hostname === "m.youtube.com" ? "m" : "www";
  }

  function siteKind() {
    return guard(siteKindNow, "www");
  }

  function snapshotNow() {
    return {
      path: env.location?.pathname ?? "",
      videoId: videoId(env.location),
    };
  }

  function compareAndUpdate() {
    const next = snapshotNow();

    if (!snapshot) {
      snapshot = next;
      return false;
    }

    if (next.path === snapshot.path && next.videoId === snapshot.videoId) {
      return false;
    }

    snapshot = next;
    return true;
  }

  function notifyListeners() {
    for (const listener of listeners.slice()) {
      try {
        listener({ path: snapshot.path, videoId: snapshot.videoId });
      } catch (error) {
        fail(error);
      }
    }
  }

  function signal(name) {
    try {
      if (!checkAlive()) {
        return;
      }

      navigationSignal = name;

      if (compareAndUpdate()) {
        notifyListeners();
      }
    } catch (error) {
      fail(error);
    }
  }

  function navigationNavigate() {
    try {
      if (!checkAlive()) {
        return;
      }

      navigationSignal = "navigation";

      if (navigateTimer !== null) {
        clearScheduled(navigateTimer);
        navigateTimer = null;
      }

      navigateTimer = schedule(() => {
        navigateTimer = null;

        if (!checkAlive()) {
          return;
        }

        if (compareAndUpdate()) {
          notifyListeners();
        }
      }, 0);
    } catch (error) {
      fail(error);
    }
  }

  function videoSignature() {
    const video = mainVideo();

    if (!video) {
      return "none";
    }

    return `${typeof video.duration}:${String(video.duration)}:${Number.isFinite(video.duration)}`;
  }

  function notifyDiagnosticsIfChanged() {
    const signature = videoSignature();

    if (lastVideoSignature === null) {
      lastVideoSignature = signature;
      return;
    }

    if (signature === lastVideoSignature) {
      return;
    }

    lastVideoSignature = signature;

    for (const listener of diagnosticsListeners.slice()) {
      try {
        listener();
      } catch (error) {
        fail(error);
      }
    }
  }

  function pollTick() {
    pollTimer = null;

    if (!checkAlive()) {
      return;
    }

    if (compareAndUpdate()) {
      navigationSignal = "poll";
      notifyListeners();
    }

    notifyDiagnosticsIfChanged();
    pollTimer = schedule(pollTick, POLL_MS);
  }

  function startWatchers() {
    if (watchersStarted) {
      return;
    }

    if (!checkAlive()) {
      return;
    }

    watchersStarted = true;
    snapshot = snapshotNow();
    navigationSignal = null;
    lastVideoSignature = videoSignature();

    env.document?.addEventListener?.("yt-navigate-start", onNavigateStart);
    env.document?.addEventListener?.("yt-navigate-finish", onNavigateFinish);
    env.window?.addEventListener?.("popstate", onPopState);
    env.window?.navigation?.addEventListener?.("navigate", onNavigationApi);
    env.window?.addEventListener?.("state-navigateend", onStateNavigateEnd);

    pollTimer = schedule(pollTick, POLL_MS);
  }

  function stopWatchers() {
    teardown(false);
  }

  function onVideoChange(listener) {
    return guard(() => {
      if (typeof listener !== "function") {
        throw new Error("the navigation listener is not a function");
      }

      listeners.push(listener);
      startWatchers();

      return () => {
        const index = listeners.indexOf(listener);

        if (index >= 0) {
          listeners.splice(index, 1);
        }

        if (listeners.length === 0) {
          stopWatchers();
        }
      };
    }, () => {});
  }

  function isVisible(video) {
    if (!video || video.isConnected === false) {
      return false;
    }

    let style = null;

    try {
      style = env.getComputedStyle?.(video) ?? null;
    } catch (error) {
      style = null;
    }

    if (style && (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse")) {
      return false;
    }

    const rect = typeof video.getBoundingClientRect === "function" ? video.getBoundingClientRect() : null;

    if (rect && rect.width <= 0 && rect.height <= 0) {
      return false;
    }

    return true;
  }

  function hasDuration(video) {
    return typeof video?.duration === "number" && !Number.isNaN(video.duration);
  }

  function mainVideo() {
    const player = env.document?.querySelector?.("#movie_player");

    if (!player) {
      return null;
    }

    const videos = typeof player.querySelectorAll === "function" ? [...player.querySelectorAll("video")] : [];

    for (const video of videos) {
      if (isVisible(video) && hasDuration(video)) {
        return video;
      }
    }

    return null;
  }

  function titleOf() {
    const raw = typeof env.document?.title === "string" ? env.document.title.trim() : "";

    if (raw) {
      const title = raw.endsWith(YOUTUBE_SUFFIX) ? raw.slice(0, -YOUTUBE_SUFFIX.length).trim() : raw;

      if (title) {
        return title;
      }
    }

    const heading = env.document?.querySelector?.("h1");
    const text = typeof heading?.textContent === "string" ? heading.textContent.trim() : "";

    return text || null;
  }

  function channelOf() {
    const owner = env.document?.querySelector?.("#owner");

    if (!owner) {
      return null;
    }

    const link =
      owner.querySelector?.(".channel") ??
      owner.querySelector?.("ytd-channel-name a") ??
      owner.querySelector?.("a");
    const text = typeof link?.textContent === "string" ? link.textContent.trim() : "";

    return text || null;
  }

  function videoMeta() {
    return guard(() => {
      const meta = {};
      const id = videoId(env.location);

      if (id) {
        meta.video_id = id;
      }

      const title = titleOf();

      if (title) {
        meta.title = title;
      }

      const channel = channelOf();

      if (channel) {
        meta.channel = channel;
      }

      const video = mainVideo();

      if (video) {
        const duration = video.duration;

        if (Number.isFinite(duration)) {
          meta.duration_s = duration;
        } else {
          meta.is_live = true;
        }
      }

      return meta;
    }, {});
  }

  function findRealAnchor() {
    const secondaryInner = env.document?.querySelector?.("#secondary-inner");

    if (secondaryInner) {
      return { element: secondaryInner, kind: "secondary-inner" };
    }

    const below = env.document?.querySelector?.("#below");

    if (below) {
      return { element: below, kind: "below" };
    }

    return null;
  }

  function dropFallback() {
    if (fallbackAnchor) {
      if (fallbackAnchor.isConnected !== false) {
        fallbackAnchor.remove?.();
      }

      fallbackAnchor = null;
    }
  }

  function createFallback() {
    if (fallbackAnchor && fallbackAnchor.isConnected !== false) {
      return fallbackAnchor;
    }

    const doc = env.document;
    const box = doc.createElement("div");

    box.setAttribute("id", FALLBACK_ID);
    box.style.position = "fixed";
    box.style.right = "16px";
    box.style.bottom = "16px";
    box.style.width = "360px";
    box.style.maxWidth = "calc(100vw - 32px)";
    box.style.zIndex = "2147483647";

    const parent = doc.body ?? doc.documentElement;
    parent.append(box);
    fallbackAnchor = box;
    return box;
  }

  function panelAnchor() {
    return guardAsync(async () => {
      if (failed || orphaned) {
        return null;
      }

      if (!checkAlive()) {
        return null;
      }

      cancelPendingAnchor();

      const real = findRealAnchor();

      if (real) {
        dropFallback();
        lastAnchorKind = real.kind;
        return real.element;
      }

      if (fallbackAnchor && fallbackAnchor.isConnected !== false) {
        lastAnchorKind = "fallback";
        return fallbackAnchor;
      }

      cancelPendingAnchor();
      const deadline = env.now() + ANCHOR_WAIT_MS;

      return new Promise((resolve) => {
        let entry;
        const settle = (value) => {
          if (entry.timer !== null) {
            clearScheduled(entry.timer);
            entry.timer = null;
          }

          if (pendingAnchor === entry) {
            pendingAnchor = null;
          }

          resolve(value);
        };

        const attempt = () => {
          if (pendingAnchor !== entry) {
            return;
          }

          entry.timer = null;

          if (failed || orphaned) {
            settle(null);
            return;
          }

          if (!checkAlive()) {
            if (pendingAnchor === entry) {
              settle(null);
            }

            return;
          }

          try {
            const found = findRealAnchor();

            if (found) {
              dropFallback();
              lastAnchorKind = found.kind;
              settle(found.element);
              return;
            }
          } catch (error) {
            fail(error);
            settle(null);
            return;
          }

          if (env.now() >= deadline) {
            try {
              const box = createFallback();
              lastAnchorKind = "fallback";
              settle(box);
            } catch (error) {
              fail(error);
              settle(null);
            }

            return;
          }

          entry.timer = schedule(attempt, ANCHOR_POLL_MS);
        };

        entry = { timer: null, settle };
        pendingAnchor = entry;
        entry.timer = schedule(attempt, ANCHOR_POLL_MS);
      });
    }, null);
  }

  function diagnostics() {
    return guard(() => {
      const video = mainVideo();
      const duration = video?.duration;

      return {
        siteKind: siteKindNow(),
        navigationSignal,
        anchor: lastAnchorKind,
        videoFound: Boolean(video),
        durationKnown: Boolean(video && Number.isFinite(duration)),
      };
    }, {});
  }

  function onOrphaned(listener) {
    if (typeof listener !== "function") {
      return () => {};
    }

    orphanListeners.push(listener);

    if (orphaned) {
      try {
        listener();
      } catch (error) {
        // Already torn down; the listener's failure stays inside the content script.
      }
    }

    return () => {
      orphanListeners = orphanListeners.filter((entry) => entry !== listener);
    };
  }

  function onDisabled(listener) {
    if (typeof listener !== "function") {
      return () => {};
    }

    disabledListeners.push(listener);
    return () => {
      disabledListeners = disabledListeners.filter((entry) => entry !== listener);
    };
  }

  function onDiagnostics(listener) {
    if (typeof listener !== "function") {
      return () => {};
    }

    diagnosticsListeners.push(listener);
    return () => {
      diagnosticsListeners = diagnosticsListeners.filter((entry) => entry !== listener);
    };
  }

  function clearFallback() {
    cancelPendingAnchor();
    dropFallback();
    lastAnchorKind = null;
  }

  /**
   * A page response belongs to the expected video when it names that video in `videoDetails.videoId`; a response
   * without the field is left to the timedtext URL's own `v` check.
   */
  function captionResponseMatches(response, expectedId) {
    if (!expectedId) {
      return true;
    }

    const id = response?.videoDetails?.videoId;
    return typeof id !== "string" || id === expectedId;
  }

  /**
   * The watch page's own caption track, as the page's player response lists it. The content script reads the page
   * world's response (Firefox `window.wrappedJSObject`); a browser that does not expose it reads nothing and today's
   * path stays. Never throws and never changes what the page shows. A stale response of another video is never picked.
   */
  function captionResponseNow(expectedId = null) {
    try {
      const win = env.window;
      const page = win?.wrappedJSObject ?? win;

      if (!page) {
        return null;
      }

      const players = [];

      const addPlayer = (node) => {
        if (!node) {
          return;
        }

        try {
          const unwrapped = node.wrappedJSObject;

          if (unwrapped && unwrapped !== node) {
            players.push(unwrapped);
          }
        } catch {
          // An unwrappable node that refuses its page object still leaves the node itself to try
        }

        players.push(node);
      };

      for (const document of [page.document, env.document]) {
        try {
          addPlayer(document?.querySelector?.("#movie_player"));
        } catch {
          // The page shape is not always there: the initial response stands in
        }
      }

      for (const player of players) {
        let answer = null;

        try {
          answer = typeof player?.getPlayerResponse === "function" ? player.getPlayerResponse() : null;
        } catch {
          answer = null;
        }

        if (answer?.captions && captionResponseMatches(answer, expectedId)) {
          return answer;
        }
      }

      const initial = page.ytInitialPlayerResponse;
      return initial?.captions && captionResponseMatches(initial, expectedId) ? initial : null;
    } catch {
      return null;
    }
  }

  /**
   * Copies the page world's track list into plain content-script objects field by field: Firefox Xray wrappers deny
   * calling array methods on page arrays, while reading each element directly works. The copied objects carry only the
   * fields the picker and the upload need.
   */
  function captionTrackInfo(response) {
    const renderer = response?.captions?.playerCaptionsTracklistRenderer ?? {};
    const rawTracks = renderer.captionTracks;
    const tracks = [];

    if (Array.isArray(rawTracks)) {
      for (let index = 0; index < rawTracks.length; index += 1) {
        const track = rawTracks[index];

        if (!track) {
          continue;
        }

        tracks.push({
          baseUrl: typeof track.baseUrl === "string" ? track.baseUrl : "",
          languageCode: typeof track.languageCode === "string" ? track.languageCode : "",
          name: captionTrackName(track),
          kind: typeof track.kind === "string" ? track.kind : "",
          vssId: typeof track.vssId === "string" ? track.vssId : "",
        });
      }
    }

    const originalLanguage = renderer.defaultAudioLanguage ?? response?.videoDetails?.defaultAudioLanguage ?? null;
    return { tracks, originalLanguage };
  }

  async function readTrackBody(baseUrl, deadline, expectedId) {
    const origin = pageOrigin(env.location);
    let url;

    try {
      url = new URL(baseUrl, origin ? origin + "/" : undefined);
    } catch {
      return null;
    }

    if (!allowedCaptionOrigin(url, origin)) {
      return null;
    }

    if (expectedId && url.searchParams.get("v") !== expectedId) {
      return null;
    }

    url.searchParams.set("fmt", "json3");
    const remaining = deadline - env.now();

    if (remaining <= 0) {
      return null;
    }

    const controller = typeof env.AbortController === "function" ? new env.AbortController() : null;
    const timer = env.setTimeout(() => {
      try {
        controller?.abort();
      } catch {
        // Aborting is best effort: a fetch that never settles still runs out at the deadline
      }
    }, remaining);

    try {
      const response = await env.fetch(url.href, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        signal: controller?.signal,
      });

      if (!response?.ok) {
        return null;
      }

      const body = await response.text();

      if (typeof body !== "string" || !body.trim()) {
        return null;
      }

      if (new TextEncoder().encode(body).byteLength > MAX_CAPTION_TRACK_BYTES) {
        return null;
      }

      if (expectedId && videoId(env.location) !== expectedId) {
        return null;
      }

      return body;
    } catch {
      return null;
    } finally {
      env.clearTimeout(timer);
    }
  }

  /**
   * Reads the page's own caption track through the page's session (the timed text URL the player lists, cookies kept
   * inside the browser) and returns the upload body, or null when the page lists no usable track or it cannot be read
   * within CAPTIONS_READ_TIMEOUT_MS. Only the text and its language leave the page, to the backend.
   */
  async function readCaptionTrack(expectedId = null) {
    try {
      if (!alive()) {
        return null;
      }

      if (expectedId && videoId(env.location) !== expectedId) {
        return null;
      }

      const response = captionResponseNow(expectedId);

      if (!response) {
        return null;
      }

      const { tracks, originalLanguage } = captionTrackInfo(response);
      const picked = pickCaptionTrack(tracks, originalLanguage);

      if (!picked) {
        return null;
      }

      const deadline = env.now() + CAPTIONS_READ_TIMEOUT_MS;
      const body = await readTrackBody(picked.baseUrl, deadline, expectedId);

      if (!body) {
        return null;
      }

      const lang = String(picked.languageCode);
      const auto = captionTrackIsAuto(picked);
      const base = captionBaseOf(lang);
      const original = (originalLanguage && base === captionBaseOf(originalLanguage))
        || lang.toLowerCase().endsWith("-orig");

      return {
        tracks: [
          {
            lang,
            kind: auto ? "auto" : "manual",
            name: captionTrackName(picked).slice(0, CAPTION_NAME_MAX_CHARS),
            format: "json3",
            body,
            original,
          },
        ],
      };
    } catch {
      return null;
    }
  }

  return {
    siteKind,
    videoId,
    onVideoChange,
    videoMeta,
    panelAnchor,
    diagnostics,
    onOrphaned,
    onDisabled,
    onDiagnostics,
    isAlive: alive,
    stop: stopWatchers,
    clearFallback,
    readCaptionTrack,
  };
}

let moduleSite = null;

function getSite() {
  if (!moduleSite) {
    moduleSite = createSite({ test: isTestBuild() });
  }

  return moduleSite;
}

export function siteKind() {
  return getSite().siteKind();
}

export function onVideoChange(listener) {
  return getSite().onVideoChange(listener);
}

export function videoMeta() {
  return getSite().videoMeta();
}

export function panelAnchor() {
  return getSite().panelAnchor();
}

export function diagnostics() {
  return getSite().diagnostics();
}

export function onOrphaned(listener) {
  return getSite().onOrphaned(listener);
}

export function onDisabled(listener) {
  return getSite().onDisabled(listener);
}

export function onDiagnostics(listener) {
  return getSite().onDiagnostics(listener);
}

export function isAlive() {
  return getSite().isAlive();
}

export function stop() {
  getSite().stop();
}

export function clearFallback() {
  getSite().clearFallback();
}

export function readPageCaptions(video = null) {
  return getSite().readCaptionTrack(video);
}


const STREMIO_EPISODE_IN_URL = /tt\d{5,10}:\d{1,3}:\d{1,4}/;
export const STREMIO_WATCHED_SHARE = 0.9;

/** The Stremio episode a page address names (`tt...:season:episode` in its route, query or hash), or null. */
export function stremioEpisodeFromUrl(location) {
  const href = typeof location === "string"
    ? location
    : location?.href ?? `${location?.pathname ?? ""}${location?.search ?? ""}${location?.hash ?? ""}`;
  let text = href;

  try {
    text = decodeURIComponent(href);
  } catch {
    // keep the plain address
  }

  const match = STREMIO_EPISODE_IN_URL.exec(text);

  if (!match) {
    return null;
  }

  const [titleId, season, episode] = match[0].split(":");

  return { titleId, season: Number(season), episode: Number(episode), videoId: match[0] };
}

/**
 * Watches the playing `<video>` elements of a Stremio web page and reports the episode when its playback reaches the
 * watched share or ends. One report per episode; a page without an episode address sends nothing.
 */
export function createStremioWatcher({ document, location, send, now = () => Date.now() }) {
  const bound = new WeakSet();
  const sent = new Set();
  let observer = null;
  let started = false;
  let stopped = false;

  function emit(video, ended) {
    if (stopped) {
      return;
    }

    const episode = stremioEpisodeFromUrl(location);

    if (!episode) {
      return;
    }

    const durationSeconds = Number(video?.duration);

    if (!Number.isFinite(durationSeconds) || durationSeconds <= 0) {
      return;
    }

    const durationMs = Math.round(durationSeconds * 1000);
    const currentSeconds = ended ? durationSeconds : Number(video?.currentTime);
    const positionMs = Number.isFinite(currentSeconds) ? Math.max(0, Math.round(currentSeconds * 1000)) : 0;
    const watched = ended || positionMs >= durationMs * STREMIO_WATCHED_SHARE;

    if (!watched) {
      return;
    }

    const key = `${episode.titleId}:${episode.season}:${episode.episode}`;

    if (sent.has(key)) {
      return;
    }

    sent.add(key);

    const report = {
      title_id: episode.titleId,
      video_id: episode.videoId,
      season: episode.season,
      episode: episode.episode,
      duration_ms: durationMs,
      position_ms: positionMs >= durationMs * STREMIO_WATCHED_SHARE ? positionMs : durationMs,
      finished: true,
      updated_ms: now(),
    };

    Promise.resolve(send({ type: "stremio.report", payload: report })).catch(() => {});
  }

  function bind(video) {
    if (!video || bound.has(video) || typeof video.addEventListener !== "function") {
      return;
    }

    bound.add(video);
    video.addEventListener("ended", () => emit(video, true));
    video.addEventListener("timeupdate", () => emit(video, false));
  }

  function scan() {
    if (stopped || typeof document?.querySelectorAll !== "function") {
      return;
    }

    for (const video of document.querySelectorAll("video")) {
      bind(video);
    }
  }

  function observe() {
    if (stopped || typeof MutationObserver !== "function") {
      return;
    }

    const root = document.documentElement ?? document.body;

    if (!root) {
      return;
    }

    observer = new MutationObserver(() => scan());
    observer.observe(root, { childList: true, subtree: true });
  }

  function start() {
    if (started || stopped) {
      return;
    }

    started = true;
    scan();

    if (document?.documentElement || document?.body) {
      observe();
    } else if (typeof document?.addEventListener === "function") {
      document.addEventListener("DOMContentLoaded", () => {
        scan();
        observe();
      }, { once: true });
    }
  }

  function stop() {
    stopped = true;

    if (observer) {
      observer.disconnect();
    }
  }

  return { start, stop, scan };
}
