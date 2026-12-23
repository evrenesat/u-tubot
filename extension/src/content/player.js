/**
 * Binds the main video element of the watch page: looks it up, re-binds when YouTube replaces it, re-looks while
 * the duration is not known yet (the mobile site loads it late), and reports duration and the ad marker.
 */
import { findMainVideo, findPlayerContainer, isAdShowing, isVisible } from "./site.js";

const RETRY_LOOKUP_MS = 500;
const VIDEO_EVENTS = ["loadedmetadata", "durationchange", "play", "playing", "emptied"];

export function createPlayerWatcher({ getVideoId, onUpdate, isAlive }) {
  let container = null;
  let video = null;
  let observer = null;
  let retryTimer = null;
  let stopped = false;
  const videoListeners = [];

  function stopRetry() {
    if (retryTimer !== null) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
  }

  function detachVideo() {
    for (const { type, handler } of videoListeners) {
      video?.removeEventListener(type, handler);
    }
    videoListeners.length = 0;
    video = null;
  }

  function detachContainer() {
    observer?.disconnect();
    observer = null;
    container = null;
  }

  function report() {
    if (stopped) {
      return;
    }

    if (!isAlive()) {
      stop();
      return;
    }

    onUpdate?.({
      videoId: getVideoId(),
      mainVideo: Boolean(video),
      durationSec: video && Number.isFinite(video.duration) && video.duration > 0 ? Math.round(video.duration) : null,
      ad: isAdShowing(container),
      preview: [...document.querySelectorAll("#inline-preview-player video")].some(isVisible),
    });
  }

  function scheduleRetry() {
    stopRetry();
    if (stopped || !isAlive()) {
      return;
    }

    retryTimer = setTimeout(() => {
      retryTimer = null;
      if (stopped) {
        return;
      }
      if (!isAlive()) {
        stop();
        return;
      }
      lookup();
    }, RETRY_LOOKUP_MS);
  }

  function lookup() {
    if (stopped) {
      return;
    }

    if (!isAlive()) {
      stop();
      return;
    }

    const nextContainer = findPlayerContainer();

    if (nextContainer !== container) {
      detachContainer();
      container = nextContainer;
      if (container) {
        observer = new MutationObserver(() => {
          if (stopped) {
            return;
          }
          if (!isAlive()) {
            stop();
            return;
          }
          lookup();
        });
        observer.observe(container, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
      }
    }

    const nextVideo = findMainVideo(container);

    if (nextVideo !== video) {
      detachVideo();
      video = nextVideo;
      if (video) {
        for (const type of VIDEO_EVENTS) {
          const handler = () => {
            if (stopped) {
              return;
            }
            if (!isAlive()) {
              stop();
              return;
            }
            report();
          };
          video.addEventListener(type, handler);
          videoListeners.push({ type, handler });
        }
      }
    }

    report();

    if (!video || !Number.isFinite(video.duration)) {
      scheduleRetry();
    } else {
      stopRetry();
    }
  }

  function stop() {
    stopped = true;
    stopRetry();
    detachVideo();
    detachContainer();
  }

  lookup();

  return {
    lookup,
    report,
    stop,
    getVideo: () => video,
    getContainer: () => container,
  };
}
