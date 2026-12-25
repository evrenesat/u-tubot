/**
 * The words of the transcript states, ported from the TV's `UtubotStateText`: what the backend said wins over the client's
 * own words, which are the fallback for a backend that sent none. No DOM, no extension API: a plain module the panel, the
 * popup and the tests all read.
 *
 * A state is the panel model's state (`UtubotPanelModel.State` on the TV): `message`, `error`, `canTranscribe`,
 * `estimateMinutes`, `progressPercent` (`-1` when unknown) and `retryInSec`.
 */
import { t } from "./strings.js";

const SECONDS_PER_MINUTE = 60;

function serverWords(state) {
  for (const value of [state?.message, state?.error]) {
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }

  return null;
}

function minutes(state) {
  const value = Number(state?.estimateMinutes);
  return Number.isFinite(value) && value > 0 ? Math.round(value) : 0;
}

function percent(state) {
  const value = Number(state?.progressPercent);
  return Number.isFinite(value) ? Math.round(value) : -1;
}

function seconds(state) {
  const value = Number(state?.retryInSec);
  return Number.isFinite(value) ? Math.round(value) : 0;
}

/**
 * The panel's text for a video without captions: what the backend says, else the way to the transcription or why there is none
 */
export function noCaptionsShort(state) {
  return serverWords(state) ?? t(state?.canTranscribe ? "utubot_panel_no_captions" : "utubot_panel_no_transcript");
}

/**
 * The Summary view's text for a video without captions
 */
export function noCaptionsLong(state) {
  return serverWords(state) ?? t(state?.canTranscribe ? "utubot_view_no_captions" : "utubot_panel_no_transcript");
}

/**
 * Why the backend is waiting: what it said (its error), else the client's own words
 */
export function delayed(state) {
  return serverWords(state) ?? t("utubot_panel_delayed");
}

/**
 * The time left before the delayed request is asked again: "Retrying in 42 s", "Retrying in 2:05", empty when not counting
 */
export function retryIn(state) {
  const left = seconds(state);

  if (left <= 0) {
    return "";
  }

  if (left < SECONDS_PER_MINUTE) {
    return t("utubot_panel_retry_in_seconds", left);
  }

  const minutesLeft = Math.floor(left / SECONDS_PER_MINUTE);
  const rest = String(left % SECONDS_PER_MINUTE).padStart(2, "0");
  return t("utubot_panel_retry_in_minutes", minutesLeft, rest);
}

/**
 * The panel's text for a delayed request: the backend's words, then the countdown
 */
export function delayedWithCountdown(state) {
  const countdown = retryIn(state);
  const reason = delayed(state);

  return countdown ? `${reason}\n${countdown}` : reason;
}

/**
 * "Transcribing… 40% (~4 min)": the progress when it is known, the backend's estimate when it gave one
 */
export function transcribing(state) {
  const known = percent(state);
  const estimate = minutes(state);

  if (known >= 0 && estimate > 0) {
    return t("utubot_panel_transcribing_percent_estimate", known, estimate);
  }

  if (known >= 0) {
    return t("utubot_panel_transcribing_percent", known);
  }

  if (estimate > 0) {
    return t("utubot_panel_transcribing_estimate", estimate);
  }

  return t("utubot_panel_transcribing");
}

/**
 * The label of the button that starts the transcription: "Transcribe in background (~4 min)"
 */
export function transcribeAction(state) {
  const estimate = minutes(state);

  return estimate > 0 ? t("utubot_view_transcribe_minutes", estimate) : t("utubot_view_transcribe");
}