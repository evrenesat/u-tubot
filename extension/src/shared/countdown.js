/**
 * Counts whole seconds down: the viewer hears every second that is left and the moment it runs out. Ported from the TV's
 * `UtubotCountdown`, with the scheduler replaced by an injected clock and timer, so the panel, the popup and the unit tests
 * all drive the same countdown without a DOM and without the extension API.
 *
 * The seconds left come from the clock against the deadline the countdown started with, not from a count of the ticks: a
 * timer that fires late (a background tab) reports the truth instead of a number that drifted.
 */
const TICK_MS = 1000;

export function createCountdown(listener, timer = {}) {
  const now = timer.now ?? (() => Date.now());
  const setTimer = timer.setTimer ?? ((task, ms) => setTimeout(task, ms));
  const clearTimer = timer.clearTimer ?? ((handle) => clearTimeout(handle));
  const onTick = listener?.onTick ?? (() => {});
  const onDone = listener?.onDone ?? (() => {});

  let deadline = 0;
  let handle = null;

  function cancel() {
    if (handle !== null) {
      clearTimer(handle);
      handle = null;
    }
  }

  function tick() {
    handle = null;
    const remaining = Math.ceil((deadline - now()) / TICK_MS);

    if (remaining <= 0) {
      onDone();
      return;
    }

    onTick(remaining);
    handle = setTimer(tick, TICK_MS);
  }

  return {
    /** Starts counting from the given seconds; a countdown that is running is dropped */
    start(seconds) {
      cancel();
      const left = Math.max(0, Math.round(Number(seconds) || 0));
      deadline = now() + left * TICK_MS;
      handle = setTimer(tick, TICK_MS);
    },

    cancel,

    isRunning() {
      return handle !== null;
    },
  };
}