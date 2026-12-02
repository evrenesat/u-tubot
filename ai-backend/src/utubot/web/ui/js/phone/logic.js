// Pure helpers of the phone page: the speed cue, the suggestion chips, the clock. No DOM, no network.

export const QUICK = "quick";
export const ACCURATE = "accurate";
export const AUTO = "auto";
export const NO_SPEECH_HINT = "I didn't catch that";
export const NO_QUESTION_HINT = "What do you want to know?";
export const NO_SPEECH_HINT_MS = 3000;

// The same cues as the backend (`research.detect_mode`); the backend is the judge, this only decides which toggle
// value to send so a typed cue wins over the toggle. Several-word cues count anywhere; a bare word only at the start
// or end of the question or set off by punctuation, and not before a conjunction ("Fast and Furious").
const MULTI_CUE = /(^|[^\p{L}\p{N}_])(be\s+quick|short\s+answer|in\s+one\s+line|k[ıiIİ]saca\s+anlat)(?![\p{L}\p{N}_])/iu;
const SINGLE_CUE = /(^|[^\p{L}\p{N}_])(quickly|quick|fast|briefly|h[ıiIİ]zl[ıiIİ]|k[ıiIİ]saca)(?![\p{L}\p{N}_])/giu;
const TITLE_JOINERS = new Set(["and", "ve", "the", "&", "or", "of", "a", "an", "ile"]);

export function hasSpeedCue(text) {
  const value = String(text || "").replace(/\s+/g, " ").trim();
  if (MULTI_CUE.test(value)) return true;
  for (const m of value.matchAll(SINGLE_CUE)) {
    const start = m.index + m[1].length;
    const before = value.slice(0, start).trimEnd();
    const after = value.slice(start + m[2].length).trimStart();
    const next = (after.split(" ")[0] || "").toLowerCase().replace(/[,;:!?.)-]+$/, "");
    const setOff = /[,;:!?.(-]$/.test(before) || /^[,;:!?.)-]/.test(after);
    const atEnd = after.replace(/[ .!?]+/g, "") === "";
    const atStart = before === "" && !TITLE_JOINERS.has(next);
    if (setOff || atEnd || atStart) return true;
  }
  return false;
}

// What to send as `mode`: a typed cue or a quick toggle is quick; the accurate toggle is "auto" so a cue still counts.
export function modeToSend(toggle, text) {
  if (hasSpeedCue(text)) return AUTO;
  return toggle === QUICK ? QUICK : AUTO;
}

export function clock(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

export function onScreenTitle(state) {
  if (!state) return "";
  return state.title || (state.film && state.film.name) || (state.focused && state.focused.title) || "";
}

const PLAYING = ["player", "film"];

export function suggestions(state) {
  if (!state) return ["What can I ask?"];
  if (PLAYING.includes(state.screen)) {
    return ["Who is this?", "Where is this?", "What's happening?", "Is this true?", "More like this"];
  }
  if (state.focused && state.focused.title) return ["What is this about?", "Is this worth watching?", "More like this"];
  if (state.screen === "search") return ["What should I watch?", "Which is best?"];
  return ["What am I seeing?", "What should I watch?"];
}

export function stateLine(state) {
  if (!state) return "Nothing on the TV yet";
  const where = { player: "Watching", film: "Watching", browse: "Browsing", search: "Searching", channel: "Channel", settings: "Settings" }[state.screen] || "On the TV";
  if (PLAYING.includes(state.screen) && state.position_s != null) {
    const total = state.duration_s ? " / " + clock(state.duration_s) : "";
    return `${state.paused ? "Paused" : where} · ${clock(state.position_s)}${total}`;
  }
  return where;
}

export function progress(state) {
  if (!state || !state.duration_s || state.position_s == null) return 0;
  return Math.max(0, Math.min(1, state.position_s / state.duration_s));
}

export function stepLabel(kind) {
  return { context: "Screen", vision: "Picture", search: "Search", read: "Reading", write: "Writing" }[kind] || kind;
}

export function youtubeUrl(id, start) {
  if (!/^[A-Za-z0-9_-]{11}$/.test(id || "")) return null;
  const t = Number(start) > 0 ? "&t=" + Math.floor(Number(start)) + "s" : "";
  return "https://www.youtube.com/watch?v=" + id + t;
}

export const IMAGE_PREFIX = "/v1/me/research/image?u=";

export function isProxyImage(url) {
  return typeof url === "string" && url.startsWith(IMAGE_PREFIX);
}

export function externalHref(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

const RELOAD_KEY = "utubot_phone_reload";
export const RELOAD_GAP_MS = 60_000;

// Reload once after a 401, never more than once a minute (the native shell re-signs only on a failed navigation).
export function mayReload(storage, now) {
  try {
    const last = Number(storage.getItem(RELOAD_KEY) || 0);
    if (now - last < RELOAD_GAP_MS) return false;
    storage.setItem(RELOAD_KEY, String(now));
    return true;
  } catch {
    return false;
  }
}

// ---- routes, theme, document meta -------------------------------------------------------------------

export const THEMES = ["auto", "light", "dark"];

// `?theme=auto|light|dark` of the page address; anything else is auto.
export function themeFromSearch(search) {
  try {
    const value = new URLSearchParams(search || "").get("theme");
    return THEMES.includes(value) ? value : "auto";
  } catch {
    return "auto";
  }
}

// The scheme the page shows for a theme choice and the device's current preference.
export function effectiveTheme(theme, prefersDark) {
  if (theme === "light" || theme === "dark") return theme;
  return prefersDark ? "dark" : "light";
}

export const THEME_COLOR = { dark: "#090b10", light: "#f4f6fb" };

// `#/r/<id>` is a research document, `#/s/<id>` a session (the thread of one video); anything else is home.
export function parseRoute(hash) {
  if (/^#\/w\/?$/.test(String(hash || ""))) return { view: "watch", id: null };
  const m = /^#\/([rs])\/(\d{1,12})\/?$/.exec(String(hash || ""));
  if (!m) return { view: "home", id: null };
  return { view: m[1] === "r" ? "doc" : "session", id: m[2] };
}

export function sessionHash(id) {
  return "#/s/" + encodeURIComponent(id);
}

export function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

export function docHash(id) {
  return "#/r/" + encodeURIComponent(id);
}

// "Quick, because you said 'be quick'" from the mode and the backend's `mode_reason`.
export function modeReasonText(mode, reason) {
  const name = mode === QUICK ? "Quick" : "Accurate";
  const value = String(reason || "default");
  if (value.startsWith("cue:")) return `${name}, because you said '${value.slice(4)}'`;
  if (value === "toggle") return `${name}, because you chose ${name}`;
  return `${name} by default`;
}

export function initials(site) {
  const word = String(site || "").replace(/^www\./, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  return (word.slice(0, 1) || "?").toUpperCase();
}

// ---- the push-to-talk turn -----------------------------------------------------------------------------
// One look tells whose turn it is: idle (tap to ask), recording (you speak), transcribing, thinking, speaking.

export const HOLD_MAX_MS = 30_000;

export const VOICE_VIEWS = {
  idle: { label: "Tap the mic to ask", icon: "mic", disabled: false, cancel: false },
  wake: { label: "Say R2T4 or tap the mic", icon: "mic", disabled: false, cancel: false },
  recording: { label: "Listening… tap to send", icon: "stop", disabled: false, cancel: true },
  transcribing: { label: "Got it, transcribing…", icon: "spinner", disabled: true, cancel: false },
  thinking: { label: "Thinking…", icon: "mic", disabled: false, cancel: false },
  speaking: { label: "Speaking… tap to stop", icon: "stop", disabled: false, cancel: false },
  error: { label: "Voice error", icon: "mic", disabled: false, cancel: false },
};

// The label of the wake view: names the phrase when the shell tells it, else the generic text.
export function wakeLabel(phrase) {
  const text = typeof phrase === "string" ? phrase.trim() : "";
  return text ? `Say ${text} or tap the mic` : VOICE_VIEWS.wake.label;
}

// The view of the turn from what the shell reports (`native`: idle, listening = wake word on, recording, transcribing,
// asking, speaking, error), whether the page's own audio plays and whether an answer is being worked out.
// `playbackAware` is false for a shell without the playback calls: it reports `listening` without a wake word, so that is not shown.
export function turnView({ native = "idle", playing = false, thinking = false, playbackAware = true } = {}) {
  if (native === "error") return "error";
  if (native === "recording") return "recording";
  if (native === "transcribing" || native === "asking") return "transcribing";
  if (playing || native === "speaking") return "speaking";
  if (thinking) return "thinking";
  return native === "listening" && playbackAware ? "wake" : "idle";
}

// What the mic button does in a view. `interrupt` stops all playback first, then asks the shell to record.
export function micAction(view) {
  if (view === "recording") return "send";
  if (view === "speaking") return "interrupt";
  if (view === "transcribing") return "none";
  return "start";
}

// While the user records or waits for the transcript, nothing of ours may play.
export function userHasTurn(view) {
  return view === "recording" || view === "transcribing";
}

export function recordingText(elapsedS) {
  const s = Math.max(0, Math.floor(Number(elapsedS) || 0));
  return `${s}s`;
}

// A level from 0 to 1 as a count of lit meter bars.
export function meterBars(level, bars = 5) {
  const value = Math.min(1, Math.max(0, Number(level) || 0));
  return Math.round(value * bars);
}

// A spoken item that became ready while the user had the turn: play it after (`play`), or only show it (`text`) when it waited too long.
export function heldSpeechPlan(heldMs, maxMs = HOLD_MAX_MS) {
  return heldMs > maxMs ? "text" : "play";
}

// The hint for a refused research request: the server's `no_question` code.
export function refusalHint(code) {
  if (code === "no_question") return NO_QUESTION_HINT;
  return null;
}

// The question as it is sent: trimmed, and "" when there is nothing to ask (no request, no navigation).
export function questionText(question) {
  return String(question || "").trim();
}

// A recording the page does not upload: shorter than MIN_RECORDING_MS by the recorder's own clock, or with
// no voice in it. The same rule as the server (`speech.is_silent_or_short`), measured in float samples (-1..1).
export const MIN_RECORDING_MS = 400;
export const VOICE_FRAME_S = 0.05;
export const VOICE_FRAME_RMS = 0.0015;
export const MIN_VOICE_FRAMES = 3;

export function recordingTooShort(elapsedMs) {
  return !(Number(elapsedMs) >= MIN_RECORDING_MS);
}

// The count of VOICE_FRAME_S frames whose RMS, with the mean removed, is above VOICE_FRAME_RMS.
export function voiceFrames(samples, rate) {
  const n = samples ? samples.length : 0;
  const size = Math.max(Math.floor(VOICE_FRAME_S * Number(rate || 0)), 1);
  if (!n || !(rate > 0)) return 0;
  let total = 0;
  for (let i = 0; i < n; i += 1) total += samples[i];
  const mean = total / n;
  let active = 0;
  for (let start = 0; start + size <= n; start += size) {
    let energy = 0;
    for (let i = start; i < start + size; i += 1) energy += (samples[i] - mean) ** 2;
    if (Math.sqrt(energy / size) > VOICE_FRAME_RMS) active += 1;
  }
  return active;
}

export function hasSpokenVoice(samples, rate) {
  return voiceFrames(samples, rate) >= MIN_VOICE_FRAMES;
}
