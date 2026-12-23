/**
 * The watch page content script: marks the fixture/test, watches navigation from document_start, binds the main video
 * element, reports diagnostics to the background, and drives the Summary panel above Up next. Every timer and observer
 * checks that the extension context is alive and tears everything down when it is gone.
 */
import { isExtensionContextAlive, onMessage, sendMessage } from "../shared/api.js";
import { createSummarySource } from "../shared/summarysource.js";
import { createPlayerWatcher } from "./player.js";
import { buildDiagnostics, currentSiteKind, currentVideoId, watchMeta, watchNavigation } from "./site.js";
import { createHost } from "./ui/host.js";
import { createSummaryPanelController } from "./ui/panel.js";

const DEFAULT_SETTINGS = { auto_scroll_speed: 45 };

function mark() {
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.dataset.utubot = "1";
    return true;
  }

  return false;
}

function whenDomReady() {
  if (document.readyState !== "loading") {
    return Promise.resolve();
  }

  return new Promise((resolve) => document.addEventListener("DOMContentLoaded", resolve, { once: true }));
}

function start() {
  if (!mark()) {
    document.addEventListener("DOMContentLoaded", mark, { once: true });
  }

  const isAlive = () => isExtensionContextAlive();
  let ready = false;
  let stopped = false;
  let settings = { ...DEFAULT_SETTINGS };
  let source = null;
  let host = null;
  let player = null;
  let panel = null;
  let currentVideoIdValue = null;
  let currentMeta = null;
  let boundVideo = null;
  let lastSignal = null;

  function disposePanel() {
    panel?.dispose();
    panel = null;
  }

  function report() {
    if (!ready || stopped || !isAlive()) {
      return;
    }

    const reportValue = buildDiagnostics({
      site: currentSiteKind(),
      videoId: currentVideoIdValue,
      mainVideo: Boolean(player?.getVideo()),
      durationSec: player?.getVideo() && Number.isFinite(player.getVideo().duration) ? Math.round(player.getVideo().duration) : null,
      ad: player?.getContainer()?.classList?.contains("ad-showing") ?? false,
      navigationSignal: lastSignal,
      panel: Boolean(panel),
    });

    sendMessage({ type: "diagnostics.report", payload: { report: reportValue } }).catch(() => {});
  }

  function syncPanel() {
    if (stopped || !ready || !isAlive()) {
      return;
    }

    const videoElement = player?.getVideo() ?? null;
    const videoId = currentVideoIdValue;

    if (!videoId || !videoElement) {
      disposePanel();
      boundVideo = null;
      report();
      return;
    }

    if (panel && boundVideo !== videoElement) {
      disposePanel();
    }

    currentMeta = watchMeta(videoElement, videoId);

    if (!panel) {
      boundVideo = videoElement;
      const video = { ...currentMeta, videoId, title: currentMeta?.title ?? "YouTube video" };
      panel = createSummaryPanelController({
        container: host?.root ?? document.createElement("div"),
        video,
        source,
        settings,
        isAlive,
        scheduler: {
          schedule: (fn, ms) => setTimeout(() => {
            if (stopped) {
              return;
            }
            if (!isAlive()) {
              teardown();
              return;
            }
            fn();
          }, ms),
          cancel: (handle) => clearTimeout(handle),
        },
      });
      host?.attach();
      panel.startGlance();
    }

    host?.attach();
    report();
  }

  function onNavigation(navigation) {
    if (stopped) {
      return;
    }

    if (!ready) {
      return;
    }

    if (!isAlive()) {
      teardown();
      return;
    }

    currentVideoIdValue = navigation.videoId;
    lastSignal = navigation.signal;
    disposePanel();
    boundVideo = null;
    player?.lookup();
    syncPanel();
  }

  function teardown() {
    stopped = true;
    disposePanel();
    player?.stop();
    player = null;
    navWatcher.stop();
    host?.destroy();
    host = null;
  }

  let navWatcher = null;
  navWatcher = watchNavigation({
    onChange: (navigation) => onNavigation(navigation),
    onSignal: (signal) => {
      lastSignal = signal;
      report();
    },
    isAlive: () => {
      if (!isExtensionContextAlive()) {
        teardown();
        return false;
      }
      return true;
    },
  });

  onMessage((message) => {
    if (message?.type !== "video.info") {
      return null;
    }

    if (!isAlive()) {
      return { error: "Extension context gone" };
    }

    const videoId = currentVideoIdValue ?? currentVideoId();
    const meta = currentMeta ?? watchMeta(player?.getVideo() ?? null, videoId);
    return {
      videoId,
      meta,
      mainVideo: Boolean(player?.getVideo()),
    };
  });

  whenDomReady().then(async () => {
    if (!isAlive()) {
      teardown();
      return;
    }

    try {
      settings = { ...DEFAULT_SETTINGS, ...(await sendMessage({ type: "settings.read", payload: {} })) };
    } catch {
      settings = { ...DEFAULT_SETTINGS };
    }

    source = createSummarySource({ getMeta: () => currentMeta, isAlive });
    try {
      await source.refreshSessionPrompt();
    } catch {
      // no session prompt yet
    }

    if (!isAlive()) {
      teardown();
      return;
    }

    host = createHost({ isAlive });
    host.attach();

    player = createPlayerWatcher({
      getVideoId: () => currentVideoIdValue ?? currentVideoId(),
      onUpdate: () => {
        if (stopped) {
          return;
        }
        if (!isAlive()) {
          teardown();
          return;
        }
        syncPanel();
      },
      isAlive,
    });

    ready = true;
    currentVideoIdValue = currentVideoId();
    lastSignal = navWatcher.getLastSignal() ?? "initial";
    player.lookup();
    syncPanel();
    report();
  });
}

if (typeof document !== "undefined") {
  start();
}
