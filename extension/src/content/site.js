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
