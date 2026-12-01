// The native shell's side of the page, all optional: `window.UtubotNative` (speak, stopSpeaking, startVoice,
// voiceState) is feature-detected; the shell calls `window.utubotPhone.ask(text, mode)` and `.setVoiceState(state)`.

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
