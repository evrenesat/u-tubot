// The native shell's side of the page, all optional: `window.UtubotNative` (speak, stopSpeaking, startVoice, cancelVoice,
// voiceState, playbackStarted, playbackEnded) is feature-detected; the shell calls `window.utubotPhone.ask(text, mode)`,
// `.setVoiceState(state)` and `.setVoiceLevel(level, elapsedS)`.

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

export function cancelVoice() {
  const n = native();
  if (n && typeof n.cancelVoice === "function") n.cancelVoice();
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
    ask(question, mode) {
      const args = [String(question || ""), mode || "auto"];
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
    stopPlayback() {
      if (live && live.stopPlayback) live.stopPlayback();
    },
    pendingVoice: null,
    ready() {
      live = handlers;
      if (api.pendingVoice) live.voice(api.pendingVoice);
      for (const args of waiting.splice(0)) live.ask(...args);
    },
  };
  window.utubotPhone = api;
  return api;
}
