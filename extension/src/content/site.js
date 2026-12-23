/**
 * All page knowledge of YouTube lives here: the site kind, the video id in the URL, the main player and its video
 * element, the ad marker, the watch page's metadata, where the panel sits above Up next, and the navigation signals.
 * A failure degrades to "nothing shown"; no address, token or title ever enters the diagnostics.
 */
import { isExtensionContextAlive } from "../shared/api.js";

export const SITE_WWW = "www";
export const SITE_M = "m";
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const POLL_MS = 500;
const PLAYER_ID = "movie_player";
const SECONDARY_ID = "secondary";
const AD_CLASS = "ad-showing";

function testEnabled() {
  return typeof __UTUBOT_TEST__ !== "undefined" && Boolean(__UTUBOT_TEST__);
}

export function siteKindFor({ hostname = "", testSite = null } = {}) {
  if (testSite === SITE_WWW || testSite === SITE_M) {
    return testSite;
  }

  return String(hostname).toLowerCase() === "m.youtube.com" ? SITE_M : SITE_WWW;
}

export function currentSiteKind() {
  if (testEnabled()) {
    const meta = document.querySelector('meta[name="utubot-fixture-site"]');
    const testSite = meta?.getAttribute("content") ?? null;
    if (testSite === SITE_WWW || testSite === SITE_M) {
      return testSite;
    }
  }

  return siteKindFor({ hostname: location.hostname });
}

export function videoIdFromUrl(address) {
  let url;

  try {
    url = new URL(address, "https://www.youtube.com");
  } catch {
    return null;
  }

  const path = url.pathname;

  if (/(?:^|\/)watch\/?$/.test(path)) {
    const value = url.searchParams.get("v") ?? "";
    return VIDEO_ID.test(value) ? value : null;
  }

  const shorts = /(?:^|\/)shorts\/([^/]+)/.exec(path);
  if (shorts && VIDEO_ID.test(shorts[1])) {
    return shorts[1];
  }

  const live = /(?:^|\/)live\/([^/]+)/.exec(path);
  if (live && VIDEO_ID.test(live[1])) {
    return live[1];
  }

  return null;
}

export function currentVideoId() {
  return videoIdFromUrl(location.href);
}

export function isVisible(element) {
  if (!element || !element.isConnected) {
    return false;
  }

  const style = element.ownerDocument?.defaultView?.getComputedStyle(element);
  if (style && (style.display === "none" || style.visibility === "hidden" || style.opacity === "0")) {
    return false;
  }

  const rects = element.getClientRects?.();
  return !rects || rects.length > 0;
}

export function findPlayerContainer() {
  return document.getElementById(PLAYER_ID);
}

export function isMainVideoCandidate({ visible, duration }) {
  return Boolean(visible) && Number.isFinite(duration) && duration > 0;
}

export function findMainVideo(container = findPlayerContainer()) {
  if (!container) {
    return null;
  }

  const videos = [...container.querySelectorAll("video")];

  for (const video of videos) {
    if (isMainVideoCandidate({ visible: isVisible(video), duration: video.duration })) {
      return video;
    }
  }

  return null;
}

export function isAdShowing(container = findPlayerContainer()) {
  return Boolean(container?.classList?.contains(AD_CLASS));
}

export function watchMeta(video, videoId, titleText = document.title) {
  const title = String(titleText ?? "").replace(/\s*-\s*YouTube\s*$/i, "").trim() || null;
  const channelNode = document.querySelector("#owner #channel-name a, #owner a, ytd-channel-name a, #channel-name a, #owner-name a");
  const channel = channelNode?.textContent?.trim() || null;
  const finite = Number.isFinite(video?.duration);
  const durationSec = finite && video.duration > 0 ? Math.round(video.duration) : null;
  const isLive = video != null && !finite;

  return {
    videoId,
    title,
    channel,
    durationSec,
    isLive,
    isShort: /(?:^|\/)shorts\//.test(location.pathname),
  };
}

/**
 * Where the panel sits: the first child of the desktop secondary column, above Up next. On the mobile site or an
 * unknown page shape there is no anchor and the panel stays off the page.
 */
export function panelAnchor(site = currentSiteKind()) {
  if (site !== SITE_WWW) {
    return null;
  }

  const secondary = document.getElementById(SECONDARY_ID);
  return secondary ?? null;
}

export function buildDiagnostics({
  site = currentSiteKind(),
  videoId = null,
  mainVideo = false,
  durationSec = null,
  ad = false,
  navigationSignal = null,
  panel = false,
} = {}) {
  return {
    site,
    videoId,
    mainVideo,
    durationSec,
    ad,
    navigationSignal,
    panel,
  };
}

export function diagnosticsLines(report) {
  if (!report) {
    return ["No diagnostics yet"];
  }

  return [
    `Site: ${report.site}`,
    `Video: ${report.videoId ?? "not found"}`,
    `Main video: ${report.mainVideo ? `found (${report.durationSec ?? "unknown"} s)` : "not found"}`,
    `Ad marker: ${report.ad ? "seen" : "not seen"}`,
    `Navigation signal: ${report.navigationSignal ?? "none yet"}`,
    `Panel anchor: ${report.panel ? "found" : "not found"}`,
  ];
}

/**
 * Watches navigation: YouTube's own events where they exist, the Navigation API, popstate and a URL poll. Every
 * signal leads to the same "the video id or path changed" check, so a renamed event costs latency, not function.
 */
export function watchNavigation({ onChange, onSignal, isAlive = isExtensionContextAlive } = {}) {
  let lastPath = location.pathname;
  let lastVideoId = currentVideoId();
  let lastSignal = null;
  let stopped = false;
  let pollTimer = null;
  const listeners = [];

  function signal(name) {
    lastSignal = name;
    onSignal?.(name);
    check();
  }

  function check() {
    if (stopped) {
      return;
    }

    if (!isAlive()) {
      stop();
      return;
    }

    const path = location.pathname;
    const videoId = currentVideoId();

    if (path !== lastPath || videoId !== lastVideoId) {
      lastPath = path;
      lastVideoId = videoId;
      onChange?.({ videoId, path, signal: lastSignal });
    }
  }

  function listen(target, type, name) {
    if (!target?.addEventListener) {
      return;
    }

    const handler = () => signal(name);
    target.addEventListener(type, handler);
    listeners.push({ target, type, handler });
  }

  const site = currentSiteKind();
  if (site === SITE_M) {
    listen(window, "state-navigateend", "state-navigateend");
  } else {
    listen(document, "yt-navigate-start", "yt-navigate-start");
    listen(document, "yt-navigate-finish", "yt-navigate-finish");
  }
  listen(window, "popstate", "popstate");

  if (window.navigation?.addEventListener) {
    listen(window.navigation, "navigate", "navigation");
  }

  pollTimer = setInterval(() => {
    if (stopped) {
      return;
    }

    if (!isAlive()) {
      stop();
      return;
    }

    const path = location.pathname;
    const videoId = currentVideoId();
    if (path !== lastPath || videoId !== lastVideoId) {
      signal("poll");
    }
  }, POLL_MS);

  function stop() {
    stopped = true;
    if (pollTimer !== null) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    for (const { target, type, handler } of listeners) {
      target.removeEventListener(type, handler);
    }
    listeners.length = 0;
  }

  return {
    stop,
    getLastSignal: () => lastSignal,
    check,
  };
}
