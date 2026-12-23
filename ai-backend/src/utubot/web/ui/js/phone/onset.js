// When the owner started to talk or type, as an elapsed offset ("onset_ago_ms"): no wall clock is compared between devices,
// the server subtracts it from its own clock. The best source wins: the shell's own onset, then the page's marks.

export const ONSET_MAX_MS = 600_000;
// A typed question is an onset only while it was typed in one go: past this age (or after a pause this long) the mark is dropped.
export const TYPED_MAX_MS = 60_000;
export const TYPED_IDLE_MS = 30_000;

function usable(ms) {
  return typeof ms === "number" && Number.isFinite(ms) && ms >= 0 && ms <= ONSET_MAX_MS;
}

// The shell's onset for the turn it just handed over (`UtubotNative.lastOnsetAgoMs()`), in ms ago, or null (absent, negative, odd).
export function nativeOnsetAgoMs(native) {
  if (!native || typeof native.lastOnsetAgoMs !== "function") return null;
  try {
    const value = native.lastOnsetAgoMs();
    return usable(value) ? value : null;
  } catch {
    return null;
  }
}

// The marks the page keeps itself, all on the page's monotonic clock `now()` (performance.now).
// A voice turn starts at the mic tap, or when the shell's state changes to recording (a wake word); a typed question starts when
// the field first got a character. A turn that ends without an ask (idle, listening, error) drops its marks.
export function createOnsetTracker({ now = () => performance.now(), native = () => (typeof window !== "undefined" ? window.UtubotNative : null) } = {}) {
  let tapAt = null;
  let recordingAt = null;
  let typedAt = null;
  let lastTypedAt = null;

  const fresh = (at) => at !== null && usable(now() - at);

  return {
    markTap() {
      tapAt = now();
    },
    // True when the recording on screen was started by the wake word (no tap marked its start).
    startedByWake() {
      return recordingAt !== null && tapAt === null;
    },
    voiceState(state) {
      if (state === "recording") {
        if (recordingAt === null) recordingAt = now();
      } else if (state === "idle" || state === "listening" || state === "error") {
        tapAt = null;
        recordingAt = null;
      }
    },
    // Call on every change of the question field with its text.
    typing(value) {
      if (!String(value || "").trim()) {
        typedAt = null;
        lastTypedAt = null;
        return;
      }
      // the first character starts the mark; a long pause means a new thought, so it starts again
      if (typedAt === null || now() - lastTypedAt > TYPED_IDLE_MS) typedAt = now();
      lastTypedAt = now();
    },
    // The onset to send with an ask: { onset_ago_ms, onset_source } or null. `meta` is what the shell passed with the transcript
    // ({ onset_ago_ms, source }, with `received` the page time it arrived); `fromVoice` tells a spoken ask from a typed one.
    take({ fromVoice = false, meta = null } = {}) {
      const asked = { tap: tapAt, recording: recordingAt, typed: typedAt };
      if (fromVoice) {
        tapAt = null;
        recordingAt = null;
      } else {
        typedAt = null;
      }
      if (meta && usable(meta.onset_ago_ms)) {
        const ago = meta.onset_ago_ms + (typeof meta.received === "number" ? Math.max(0, now() - meta.received) : 0);
        if (usable(ago)) return { onset_ago_ms: Math.round(ago), onset_source: meta.source || "voice" };
      }
      if (!fromVoice) return asked.typed !== null && now() - asked.typed <= TYPED_MAX_MS ? { onset_ago_ms: Math.round(now() - asked.typed), onset_source: "typed" } : null;
      const shell = nativeOnsetAgoMs(native());
      if (shell !== null) return { onset_ago_ms: Math.round(shell), onset_source: "voice" };
      if (fresh(asked.tap)) return { onset_ago_ms: Math.round(now() - asked.tap), onset_source: "tap" };
      if (fresh(asked.recording)) return { onset_ago_ms: Math.round(now() - asked.recording), onset_source: "page" };
      return null;
    },
  };
}

// "Context: <screen at the start of the question>" for the answer, with an honest note when it may be wrong; "" when unknown.
export function aboutLine(about) {
  const text = about && typeof about.text === "string" ? about.text.trim() : "";
  if (!text) return "";
  if (about.kind === "stale") return `Context: ${text} (the TV had not reported for a while)`;
  if (about.kind === "latest") return `Context: ${text} (latest the TV reported)`;
  return `Context: ${text}`;
}
