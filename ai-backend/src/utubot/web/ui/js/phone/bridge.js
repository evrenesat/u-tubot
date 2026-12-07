// The native shell's side of the page, all optional: `window.UtubotNative` (speak, stopSpeaking, startVoice, cancelVoice,
// voiceState, playbackStarted, playbackEnded, micPause, micResume) is feature-detected; the shell calls `window.utubotPhone.ask(text, mode)`,
// `.setVoiceState(state)`, `.setVoiceLevel(level, elapsedS)` and `.setDuck(level)`. Newer shells also offer `lastOnsetAgoMs()` (see onset.js),
// `wakePhrase()` (the wake phrase to show), `spoke(text)` (what the page's audio is about to say, for the echo filter) and
// `setSpokenDetail(level)` (off, short, medium or full: how much of an answer is read aloud and sent with each question).

import { DEFAULT_SPOKEN_DETAIL, SEND_AFTER_DEFAULT_S, sendAfterOf, spokenDetailOf } from "./logic.js";

export const VOICE_STATES = ["idle", "listening", "recording", "transcribing", "asking", "speaking", "error"];

function native() {
  const n = typeof window !== "undefined" ? window.UtubotNative : null;
  return n && typeof n === "object" ? n : null;
}

export function hasVoice() {
  const n = native();
  return !!(n && typeof n.startVoice === "function");
}

export function speak(text) {
  const n = native();
  if (n && typeof n.speak === "function" && text) n.speak(String(text));
}

export function stopSpeaking() {
  const n = native();
  if (n && typeof n.stopSpeaking === "function") n.stopSpeaking();
}

export function startVoice() {
  const n = native();
  if (n && typeof n.startVoice === "function") n.startVoice();
}

// True for a shell that reports playback and only says `listening` while a wake word is on.
export function hasPlaybackBridge() {
  const n = native();
  return !!(n && typeof n.playbackStarted === "function");
}

const WAKE_PHRASE_MAX = 40;

// The phrase the shell listens for ("hey jarvis"), or null when it has none or is older.
export function wakePhrase() {
  const n = native();
  try {
    const value = n && typeof n.wakePhrase === "function" ? n.wakePhrase() : null;
    const text = typeof value === "string" ? value.trim() : "";
    return text && text.length <= WAKE_PHRASE_MAX ? text : null;
  } catch {
    return null;
  }
}

// Tells the shell what the page's audio is about to say, so its echo filter drops a transcript that matches. Older shells lack it.
export function spoke(text) {
  const n = native();
  const value = String(text || "").trim();
  if (!n || typeof n.spoke !== "function" || !value) return;
  try {
    n.spoke(value);
  } catch {
    // the echo filter is a help, never a reason to stop speaking
  }
}

export function cancelVoice() {
  const n = native();
  if (n && typeof n.cancelVoice === "function") n.cancelVoice();
}

// The microphone is released while a text field has focus (keyboard dictation needs it) and given back this long after focus leaves.
export const MIC_RESUME_MS = 1000;

const TEXT_TYPES = ["", "text", "search", "email", "url", "tel", "password", "number"];

export function micPause() {
  const n = native();
  if (n && typeof n.micPause === "function") n.micPause();
}

export function micResume() {
  const n = native();
  if (n && typeof n.micResume === "function") n.micResume();
}

function isTextField(el) {
  if (!el || typeof el !== "object") return false;
  if (el.tagName === "TEXTAREA") return true;
  return el.tagName === "INPUT" && TEXT_TYPES.includes(String(el.type || "").toLowerCase());
}

// Watches focus on `target` (the document): a text field gaining focus pauses the shell's microphone; losing it resumes after
// `delayMs` unless another text field takes focus first. Returns a function that removes the listeners.
export function trackTextFocus(target, { pause = micPause, resume = micResume, delayMs = MIC_RESUME_MS, timer = setTimeout, cancel = clearTimeout } = {}) {
  let pending = null;
  const onIn = (event) => {
    if (!isTextField(event.target)) return;
    if (pending !== null) cancel(pending);
    pending = null;
    pause();
  };
  const onOut = (event) => {
    if (!isTextField(event.target)) return;
    if (pending !== null) cancel(pending);
    pending = timer(() => {
      pending = null;
      resume();
    }, delayMs);
  };
  target.addEventListener("focusin", onIn);
  target.addEventListener("focusout", onOut);
  return () => {
    target.removeEventListener("focusin", onIn);
    target.removeEventListener("focusout", onOut);
    if (pending !== null) cancel(pending);
    pending = null;
  };
}

// Tells the shell when the page's own audio runs, so its voice loop never records the phone talking.
// An older shell has no such calls; the page then relies on its own state alone.
function tellPlayback(playing) {
  const n = native();
  const name = playing ? "playbackStarted" : "playbackEnded";
  if (n && typeof n[name] === "function") n[name]();
}

// Audio sources that are playing right now; `notify` fires when the first one starts and when the last one stops.
export function createPlayback(notify = tellPlayback) {
  const active = new Set();
  const listeners = [];
  const change = (source, on) => {
    const before = active.size > 0;
    if (on) active.add(source);
    else active.delete(source);
    const after = active.size > 0;
    if (before !== after) {
      notify(after);
      for (const listener of listeners) listener(after);
    }
  };
  return {
    start: (source) => change(source, true),
    end: (source) => change(source, false),
    active: () => active.size > 0,
    listen: (listener) => listeners.push(listener),
    clear() {
      for (const source of [...active]) change(source, false);
    },
    // Wire an <audio> element: playing, paused, ended and failed map to start and end.
    track(audio, source) {
      for (const name of ["play", "playing"]) audio.addEventListener(name, () => change(source, true));
      for (const name of ["pause", "ended", "error"]) audio.addEventListener(name, () => change(source, false));
    },
  };
}

export const playback = createPlayback();

export function currentVoiceState() {
  const n = native();
  try {
    const value = n && typeof n.voiceState === "function" ? n.voiceState() : null;
    return VOICE_STATES.includes(value) ? value : "idle";
  } catch {
    return "idle";
  }
}

// Install `window.utubotPhone`. Asks that arrive before the page is ready are kept and delivered by `ready()`.
export function install(handlers) {
  const waiting = [];
  let live = null;
  const api = {
    // `meta` ({ onset_ago_ms, source }) is the shell's onset of the turn; an older page ignores it, an older shell omits it.
    ask(question, mode, meta) {
      const args = [String(question || ""), mode || "auto", meta && typeof meta === "object" ? { ...meta, received: performance.now() } : null];
      if (live) live.ask(...args);
      else waiting.push(args);
    },
    setVoiceState(state) {
      const value = VOICE_STATES.includes(state) ? state : "idle";
      if (live) live.voice(value);
      else api.pendingVoice = value;
    },
    setVoiceLevel(level, elapsedS) {
      if (live && live.level) live.level(Number(level) || 0, Number(elapsedS) || 0);
    },
    // The shell lowers the page's audio while it listens for a barge-in (about 0.7) and restores it with 1.
    setDuck(level) {
      if (live && live.duck) live.duck(level);
      else api.pendingDuck = level;
    },
    stopPlayback() {
      if (live && live.stopPlayback) live.stopPlayback();
    },
    setSpokenDetail(level) {
      api.spokenDetail = spokenDetailOf(level);
      if (live && live.spokenDetail) live.spokenDetail(api.spokenDetail);
    },
    // The shell sets the "Send after" grace in seconds (0 sends at once); the page's default is SEND_AFTER_DEFAULT_S.
    setSendAfter(seconds) {
      api.sendAfter = sendAfterOf(seconds);
      if (live && live.sendAfter) live.sendAfter(api.sendAfter);
    },
    // Cancels the question in its grace period or the running answer, its voice and its request on the server.
    // Before the page is ready it is kept, like an ask, and delivered by `ready()`.
    cancel() {
      if (live) {
        if (live.cancel) live.cancel();
      } else api.pendingCancel = true;
    },
    spokenDetail: DEFAULT_SPOKEN_DETAIL,
    sendAfter: SEND_AFTER_DEFAULT_S,
    pendingVoice: null,
    pendingDuck: null,
    pendingCancel: false,
    ready() {
      live = handlers;
      if (api.pendingVoice) live.voice(api.pendingVoice);
      if (api.pendingDuck !== null && live.duck) live.duck(api.pendingDuck);
      if (live.sendAfter) live.sendAfter(api.sendAfter);
      for (const args of waiting.splice(0)) live.ask(...args);
      if (api.pendingCancel && live.cancel) live.cancel();
      api.pendingCancel = false;
    },
  };
  window.utubotPhone = api;
  return api;
}

// The volume the shell asks for: `true` lowers the page's audio to the barge-in level (0.7), `false` restores full volume.
// A number from 0 to 1 is taken as it is; anything else restores full volume. A boolean must not go through Number(): false is 0.
export const DUCK_LEVEL = 0.7;

export function duckLevel(level) {
  if (level === true) return DUCK_LEVEL;
  if (typeof level !== "number" || !Number.isFinite(level)) return 1;
  return Math.min(1, Math.max(0, level));
}
