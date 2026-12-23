/**
 * The words of the summary states, ported from the TV's UtubotStateText. What the backend said wins over the app's
 * own words, which are only the fallback for a backend that sent none.
 */

const SECONDS_PER_MINUTE = 60;

function hasText(text) {
  return typeof text === "string" && text.trim() !== "";
}

export function noCaptionsShort(state) {
  if (hasText(state?.message)) {
    return state.message;
  }

  return state?.canTranscribe ? "No captions — open Summary to transcribe" : "No captions are available for this video";
}

export function noCaptionsLong(state) {
  if (hasText(state?.message)) {
    return state.message;
  }

  return state?.canTranscribe ? "This video has no captions. Its audio can be transcribed in the background." : "No captions are available for this video";
}

export function delayed(state) {
  return hasText(state?.message) ? state.message : "YouTube is slowing us down, trying again shortly";
}

export function retryIn(state) {
  if (!state || state.retryInSec <= 0) {
    return "";
  }

  if (state.retryInSec < SECONDS_PER_MINUTE) {
    return `Retrying in ${state.retryInSec} s`;
  }

  const minutes = Math.floor(state.retryInSec / SECONDS_PER_MINUTE);
  const seconds = String(state.retryInSec % SECONDS_PER_MINUTE).padStart(2, "0");
  return `Retrying in ${minutes}:${seconds}`;
}

export function delayedWithCountdown(state) {
  const countdown = retryIn(state);
  const reason = delayed(state);
  return countdown ? `${reason}\n${countdown}` : reason;
}

export function transcribing(state) {
  const hasProgress = state?.progressPercent >= 0;
  const hasEstimate = state?.estimateMinutes > 0;

  if (hasProgress && hasEstimate) {
    return `Transcribing… ${state.progressPercent}% (~${state.estimateMinutes} min)`;
  }

  if (hasProgress) {
    return `Transcribing… ${state.progressPercent}%`;
  }

  if (hasEstimate) {
    return `Transcribing… (~${state.estimateMinutes} min)`;
  }

  return "Transcribing…";
}

export function transcribeAction(state) {
  return state?.estimateMinutes > 0 ? `Transcribe in background (~${state.estimateMinutes} min)` : "Transcribe in background";
}

export function sourceLine(state) {
  const label = state?.promptLabel;
  const source = state?.source;
  const sourceText = source ? `Source: ${source}` : "";
  return label && sourceText ? `${label} · ${sourceText}` : sourceText || (label ?? "");
}

export function failureLine(state) {
  const error = state?.error ? `Failed: ${state.error}` : "Failed";
  return state?.reason ? `${error} (${state.reason})` : error;
}

export const loadingText = "Summarizing…";
export const waitingText = "Waiting…";
export const pendingText = "The backend is still working on it";
export const emptyText = "No summary yet";
