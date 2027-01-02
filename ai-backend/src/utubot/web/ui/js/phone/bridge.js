// The native shell's side of the page, all optional: `window.UtubotNative` (speak, stopSpeaking, startVoice, cancelVoice,
// voiceState, playbackStarted, playbackEnded, micPause, micResume, standExit) is feature-detected; the shell calls
// `window.utubotPhone.ask(text, mode)`, `.setVoiceState(state)`, `.setVoiceLevel(level, elapsedS)`, `.setDuck(level)` and
// `.setStand(on)` (enter or leave stand mode). Newer shells also offer `lastOnsetAgoMs()` (see onset.js),
// `wakePhrase()` (the wake phrase to show), `wakeMode()` (on, off or paused:<end ms>), `spoke(text)` (what the page's audio is about to say, for the echo filter) and
// `setSpokenDetail(level)` (off, short, medium or full: how much of an answer is read aloud and sent with each question).
// `setSendAfter(seconds)` (how long a question waits before it is sent) and `cancel()` (drop the question that is waiting) reach the page too.
// Asks and cancels that arrive before the page is ready replay in the order they arrived.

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

// The wake-word state the shell reports ("on", "off" or "paused:<end ms>"); null when absent or older, and a pause whose time has passed reads as on.
export function wakeMode() {
  const n = native();
  try {
    const value = n && typeof n.wakeMode === "function" ? n.wakeMode() : null;
    const text = typeof value === "string" ? value.trim() : "";
    if (text === "on" || text === "off") return text;
    const match = /^paused:(\d+)$/.exec(text);
    if (!match) return null;
    const until = Number(match[1]);
    if (!Number.isFinite(until)) return null;
    return until > Date.now() ? `paused:${until}` : "on";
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

export function standExit() {
  const n = native();
  if (n && typeof n.standExit === "function") n.standExit();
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
// `delayMs` unless another text field takes focus first. The page gives the microphone back at once when it sends a question
// (`release()`), and while the page is hidden; coming back re-takes the pause for a field that never lost focus, unless a
// question was sent (then the microphone stays back until the field loses focus). Returns `{ stop, release }`.
export function trackTextFocus(target, { pause = micPause, resume = micResume, delayMs = MIC_RESUME_MS, timer = setTimeout, cancel = clearTimeout } = {}) {
  let pending = null;
  let held = false;
  let sent = false; // a question was sent while the field kept focus: the microphone stays back until the field loses focus
  const dropPending = () => {
    if (pending !== null) cancel(pending);
    pending = null;
  };
  const releaseNow = () => {
    dropPending();
    if (!held) return;
    held = false;
    resume();
  };
  const onIn = (event) => {
    if (!isTextField(event.target)) return;
    dropPending();
    sent = false;
    held = true;
    pause();
  };
  const onOut = (event) => {
    if (!isTextField(event.target)) return;
    dropPending();
    pending = timer(() => {
      pending = null;
      if (!held) return;
      held = false;
      resume();
    }, delayMs);
  };
  const onVisibility = () => {
    if (target.hidden === true) {
      releaseNow();
      return;
    }
    if (sent || !isTextField(target.activeElement)) return;
    dropPending();
    held = true;
    pause();
  };
  target.addEventListener("focusin", onIn);
  target.addEventListener("focusout", onOut);
  target.addEventListener("visibilitychange", onVisibility);
  return {
    // The page sends a question: the microphone comes back at once, whatever the field is doing.
    release() {
      sent = true;
      releaseNow();
    },
    stop() {
      target.removeEventListener("focusin", onIn);
      target.removeEventListener("focusout", onOut);
      target.removeEventListener("visibilitychange", onVisibility);
      dropPending();
    },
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

// Install `window.utubotPhone`. Calls that arrive before the page is ready are kept and delivered by `ready()`,
// asks and cancels in the order they arrived.
export function install(handlers) {
  const waiting = [];
  let live = null;
  let receivedSpoken = false;
  const api = {
    // `meta` ({ onset_ago_ms, source }) is the shell's onset of the turn; an older page ignores it, an older shell omits it.
    ask(question, mode, meta) {
      const args = [String(question || ""), mode || "auto", meta && typeof meta === "object" ? { ...meta, received: performance.now() } : null];
      if (live) live.ask(...args);
      else waiting.push(() => live.ask(...args));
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
      api.spokenDetail = spokenDetailOf(level, api.spokenDetail);
      receivedSpoken = true;
      if (live && live.spokenDetail) live.spokenDetail(api.spokenDetail);
    },
    setSendAfter(seconds) {
      api.sendAfter = sendAfterOf(seconds);
      if (live && live.sendAfter) live.sendAfter(api.sendAfter);
    },
    setStand(on) {
      const value = !!on;
      if (live && live.stand) live.stand(value);
      else api.pendingStand = value;
    },
    cancel() {
      if (!live) waiting.push(() => live.cancel && live.cancel());
      else if (live.cancel) live.cancel();
    },
    spokenDetail: DEFAULT_SPOKEN_DETAIL,
    sendAfter: SEND_AFTER_DEFAULT_S,
    pendingVoice: null,
    pendingDuck: null,
    pendingStand: null,
    ready() {
      live = handlers;
      if (api.pendingVoice) live.voice(api.pendingVoice);
      if (api.pendingDuck !== null && live.duck) live.duck(api.pendingDuck);
      if (api.pendingStand !== null && live.stand) live.stand(api.pendingStand);
      if (live.sendAfter) live.sendAfter(api.sendAfter);
      // A level the shell sent before the page was ready reaches it now, before the waiting questions; the default is never
      // sent as if it were a message, so the level of the page's own address is not overwritten.
      if (receivedSpoken && live.spokenDetail) live.spokenDetail(api.spokenDetail);
      for (const step of waiting.splice(0)) step();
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
