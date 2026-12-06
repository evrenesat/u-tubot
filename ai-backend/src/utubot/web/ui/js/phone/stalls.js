// The stall detector of the spoken answer: when the page's audio element waits for data mid-answer, the
// stall's start and length are reported. Pure: the events and the clock come in, the report goes out.

export const STALL_EVENTS = ["waiting", "stalled", "suspend"];
export const STALL_MIN_MS = 200;

export function createStallDetector(report, now = () => Date.now()) {
  let since = null;
  let id = null;
  return {
    event(type, state = {}) {
      const at = now();
      if (type === "playing" || type === "ended" || type === "pause" || type === "emptied" || type === "error") {
        return finish(at, state);
      }
      if (!STALL_EVENTS.includes(type) || since !== null) return false;
      since = at;
      id = state.id ?? id;
      return false;
    },
  };

  function finish(at, state) {
    if (since === null) return false;
    const length = at - since;
    const start = since;
    since = null;
    if (length < STALL_MIN_MS) return false;
    report({ id: state.id ?? id, at_ms: start, stalled_ms: length, currentTime: state.currentTime ?? null });
    return true;
  }
}

export function reportVoiceStall(line) {
  const native = typeof window !== "undefined" ? window.UtubotNative : null;
  if (native && typeof native.logVoice === "function") {
    try {
      native.logVoice(JSON.stringify({ kind: "speech_stall", ...line }));
      return;
    } catch {
      // the shell's log is optional; the console keeps the line
    }
  }
  console.info("speech_stall", line);
}
