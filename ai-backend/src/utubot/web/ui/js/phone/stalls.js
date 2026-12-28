// The stall detector of the spoken answer: when the page's audio element waits for data mid-answer, the stall's start,
// length and position are reported once, so a phone logcat line says whether the answer really underran.
// Pure: the events and the clock come in, the report goes out. Nothing of the page is touched here.

export const STALL_EVENTS = ["waiting", "stalled"];
export const STALL_MIN_MS = 200;

export function createStallDetector(report, now = () => Date.now()) {
  let since = null;
  let openId = null;
  let openTime = null;

  const close = (state) => {
    if (since === null) return;
    const stalledMs = now() - since;
    const at = since;
    const id = openId ?? state.id ?? null;
    const currentTime = state.currentTime ?? openTime ?? null;
    since = null;
    openId = null;
    openTime = null;
    if (stalledMs >= STALL_MIN_MS) report({ id, at_ms: at, stalled_ms: stalledMs, currentTime });
  };

  return {
    event(type, state = {}) {
      if (STALL_EVENTS.includes(type)) {
        if (since === null) {
          since = now();
          openId = state.id ?? null;
          openTime = state.currentTime ?? null;
        }
        return;
      }
      if (type === "playing" || type === "ended" || type === "pause" || type === "emptied" || type === "error") close(state);
    },
  };
}

export function reportStall(line) {
  console.info("speech_stall " + JSON.stringify(line));
}