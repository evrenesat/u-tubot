/**
 * Counts whole seconds down: every second reports what is left and the last tick calls done. Used for the wait
 * before a delayed summary request is asked again ("Retrying in 42 s"). The scheduler is injected so tests use a
 * fake clock.
 */

export const TICK_MS = 1000;

export function createCountdown({ schedule, cancel, onTick, onDone, tickMs = TICK_MS }) {
  let handle = null;
  let remainingSec = 0;

  function stop() {
    if (handle !== null) {
      cancel(handle);
      handle = null;
    }
  }

  function tick() {
    remainingSec -= 1;
    handle = null;

    if (remainingSec <= 0) {
      onDone();
      return;
    }

    onTick(remainingSec);
    handle = schedule(tick, tickMs);
  }

  return {
    start(seconds) {
      stop();
      remainingSec = seconds;
      handle = schedule(tick, tickMs);
    },
    cancel: stop,
  };
}
