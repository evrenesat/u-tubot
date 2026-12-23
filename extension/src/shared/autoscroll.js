/**
 * Slowly crawls a text box at the reading pace while the text is longer than the box. It pauses on any key or
 * pointer/wheel action and resumes after a moment; manual scrolling still moves the text.
 */
export const PAUSE_MS = 1500;

export function createAutoScroll({
  element,
  speedPxPerSec,
  isAlive,
  requestFrame = globalThis.requestAnimationFrame?.bind(globalThis),
  cancelFrame = globalThis.cancelAnimationFrame?.bind(globalThis),
  now = () => (globalThis.performance?.now?.() ?? Date.now()),
  pauseMs = PAUSE_MS,
  document = globalThis.document,
}) {
  let running = false;
  let frame = null;
  let lastAt = null;
  let pausedUntil = 0;
  const listeners = [];

  function schedule() {
    if (requestFrame) {
      frame = requestFrame(tick);
    }
  }

  function tick(at) {
    if (!running) {
      return;
    }

    if (!isAlive()) {
      stop();
      return;
    }

    if (lastAt !== null && at >= pausedUntil) {
      const deltaMs = Math.max(0, Math.min(at - lastAt, 1000));
      element.scrollTop += (speedPxPerSec * deltaMs) / 1000;
      if (element.scrollTop + element.clientHeight >= element.scrollHeight) {
        stop();
        return;
      }
    }

    lastAt = at;
    schedule();
  }

  function pause() {
    pausedUntil = now() + pauseMs;
    lastAt = null;
  }

  function listen(target, type, handler) {
    if (!target?.addEventListener) {
      return;
    }
    target.addEventListener(type, handler);
    listeners.push({ target, type, handler });
  }

  function start() {
    if (running || element.scrollHeight <= element.clientHeight) {
      return;
    }

    running = true;
    lastAt = null;
    listen(document, "keydown", pause);
    listen(element, "pointerdown", pause);
    listen(element, "wheel", pause);
    listen(element, "touchstart", pause);
    schedule();
  }

  function stop() {
    running = false;
    if (frame !== null && cancelFrame) {
      cancelFrame(frame);
      frame = null;
    }
    for (const { target, type, handler } of listeners) {
      target.removeEventListener(type, handler);
    }
    listeners.length = 0;
  }

  return { start, stop, pause, isRunning: () => running };
}
