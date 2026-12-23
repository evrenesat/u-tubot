/**
 * What the summary views show for a video, ported from the TV's UtubotPanelModel. Mode PANEL asks the backend's
 * panel prompt (prompt=panel); a backend that rejects it with 400 or 404 falls back to the first prompt of the list.
 * Mode VIEW shows the long Summary view: the prompt picked for the session, else the backend's default.
 * Only the latest request counts: a late answer is dropped by a request generation.
 */
import { createCountdown } from "./countdown.js";

export const PANEL_PROMPT = "panel";
export const TRANSCRIPT_POLL_VIEW_MS = 4000;
export const TRANSCRIPT_POLL_PANEL_MS = 20000;
export const DEFAULT_RETRY_MS = 10000;
export const MIN_RETRY_MS = 1000;
export const MAX_RETRY_MS = 600000;
const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;

export const Mode = { PANEL: "panel", VIEW: "view" };
export const Phase = {
  IDLE: "idle",
  WAITING: "waiting",
  LOADING: "loading",
  PENDING: "pending",
  NEEDS_TRANSCRIPT: "needs_transcript",
  DELAYED: "delayed",
  TRANSCRIBING: "transcribing",
  READY: "ready",
  FAILED: "failed",
};
export const Action = { NONE: "none", RETRY: "retry", TRANSCRIBE: "transcribe" };

const UNKNOWN = -1;

function makeState(values) {
  const state = { ...values };
  state.isWorking = () => state.phase === Phase.LOADING || state.phase === Phase.TRANSCRIBING;
  state.canRetry = () => state.phase === Phase.FAILED || state.phase === Phase.PENDING || state.phase === Phase.DELAYED;
  state.action = () => {
    if ((state.phase === Phase.NEEDS_TRANSCRIPT || state.phase === Phase.FAILED) && state.canTranscribe) {
      return Action.TRANSCRIBE;
    }

    if (state.phase === Phase.FAILED && state.reason != null) {
      return Action.NONE;
    }

    return state.canRetry() ? Action.RETRY : Action.NONE;
  };
  return state;
}

export function retrySeconds(retryAfterSec) {
  const delayMs = retryAfterSec === UNKNOWN || retryAfterSec === null || retryAfterSec === undefined
    ? DEFAULT_RETRY_MS
    : retryAfterSec * MS_PER_SECOND;
  return Math.trunc(Math.max(MIN_RETRY_MS, Math.min(MAX_RETRY_MS, delayMs)) / MS_PER_SECOND);
}

export function minutesOf(seconds) {
  if (seconds === UNKNOWN || seconds === null || seconds === undefined) {
    return 0;
  }

  return Math.max(1, Math.floor((seconds + SECONDS_PER_MINUTE - 1) / SECONDS_PER_MINUTE));
}

function allPrompts(list) {
  return (list?.sets ?? []).flatMap((set) => set?.prompts ?? []);
}

function findPrompt(prompts, key) {
  return key == null ? null : prompts.find((prompt) => prompt.key === key) ?? null;
}

function labelOf(prompts, key) {
  return findPrompt(prompts, key)?.label ?? null;
}

function isPromptRejected(error) {
  if (error?.code === 400 || error?.code === 404) {
    return true;
  }

  const message = String(error?.message ?? error ?? "");
  return /HTTP (?:400|404)\b/.test(message);
}

function errorText(error) {
  return String(error?.message ?? error ?? "failed");
}

export function createPanelModel(source, mode, listener, scheduler = null) {
  const timers = scheduler ?? {
    schedule: (fn, ms) => setTimeout(fn, ms),
    cancel: (handle) => clearTimeout(handle),
  };

  let generation = 0;
  let timerToken = 0;
  let pollHandle = null;
  let video = null;
  let prompts = [];
  let panelDefaultKey = null;
  let selectedKey = null;
  let fallbackKey = null;
  let state = null;

  function begin() {
    generation += 1;
    return generation;
  }

  function isCurrent(token) {
    return token === generation;
  }

  function cancelPoll() {
    if (pollHandle !== null) {
      timers.cancel(pollHandle);
      pollHandle = null;
    }
  }

  const countdown = createCountdown({
    schedule: timers.schedule,
    cancel: timers.cancel,
    onTick: showRetryIn,
    onDone: retryDelayed,
  });

  function removeTimers() {
    countdown.cancel();
    cancelPoll();
  }

  function cancel() {
    begin();
    removeTimers();
  }

  function labelKey() {
    if (mode === Mode.VIEW) {
      return selectedKey;
    }

    return fallbackKey != null ? fallbackKey : panelDefaultKey;
  }

  function selectedKeyOf() {
    return mode === Mode.VIEW ? selectedKey : labelKey();
  }

  function publish(phase, text, sourceName, error, extra = {}) {
    const key = labelKey();
    state = makeState({
      video,
      phase,
      prompts,
      selectedKey: mode === Mode.VIEW ? selectedKey : key,
      promptLabel: labelOf(prompts, key),
      text,
      source: sourceName,
      error,
      message: null,
      canTranscribe: false,
      estimateMinutes: 0,
      progressPercent: UNKNOWN,
      reason: null,
      retryInSec: UNKNOWN,
      ...extra,
    });
    listener.onState(state);
  }

  function publishTranscribing(progressPercent, estimateMinutes) {
    state = makeState({
      video,
      phase: Phase.TRANSCRIBING,
      prompts,
      selectedKey: selectedKeyOf(),
      promptLabel: labelOf(prompts, labelKey()),
      text: null,
      source: null,
      error: null,
      message: null,
      canTranscribe: false,
      estimateMinutes,
      progressPercent,
      reason: null,
      retryInSec: UNKNOWN,
    });
    listener.onState(state);
  }

  function requestKey() {
    if (mode === Mode.PANEL) {
      return fallbackKey != null ? fallbackKey : PANEL_PROMPT;
    }

    return selectedKey;
  }

  function loadSummary(key) {
    const currentVideo = video;
    const token = begin();
    const cached = source.getCachedSummary?.(currentVideo.videoId, key) ?? null;

    removeTimers();

    if (cached != null) {
      onSummary(token, cached);
      return;
    }

    publish(Phase.LOADING, null, null, null);
    Promise.resolve()
      .then(() => source.summaryObserve(currentVideo, key))
      .then((summary) => {
        if (isCurrent(token)) {
          onSummary(token, summary);
        }
      })
      .catch((error) => {
        if (isCurrent(token)) {
          onError(key, error);
        }
      });
  }

  function onError(key, error) {
    const fallback = prompts.length ? prompts[0] : null;

    if (mode === Mode.PANEL && key === PANEL_PROMPT && isPromptRejected(error) && fallback) {
      fallbackKey = fallback.key;
      loadSummary(fallbackKey);
      return;
    }

    publish(Phase.FAILED, null, null, errorText(error));
  }

  function onSummary(token, summary) {
    const status = summary?.status;
    const transcriptStatus = summary?.transcriptStatus;
    const sourceName = summary?.source ?? null;

    if (status === "failed") {
      publish(Phase.FAILED, null, sourceName, summary?.error ?? null, {
        canTranscribe: Boolean(summary?.canTranscribe),
        estimateMinutes: minutesOf(summary?.estimateSec),
        reason: summary?.reason ?? null,
      });
      return;
    }

    if (status === "needs_transcript" || transcriptStatus === "none") {
      publish(Phase.NEEDS_TRANSCRIPT, null, sourceName, null, {
        message: summary?.message ?? null,
        canTranscribe: Boolean(summary?.canTranscribe),
        estimateMinutes: minutesOf(summary?.estimateSec),
      });
      return;
    }

    if (transcriptStatus === "delayed") {
      const message = summary?.message != null ? summary.message : summary?.error;
      const retryInSec = retrySeconds(summary?.retryAfterSec);
      publish(Phase.DELAYED, null, sourceName, null, { message, retryInSec });
      timerToken = token;
      countdown.start(retryInSec);
      return;
    }

    if (transcriptStatus === "transcribing") {
      publishTranscribing(summary?.progressPercent ?? UNKNOWN, minutesOf(summary?.estimateSec));
      schedulePoll(token);
      return;
    }

    if (status === "pending") {
      publish(Phase.PENDING, null, sourceName, null);
      return;
    }

    publish(Phase.READY, summary?.text ?? null, sourceName, null);
  }

  function showRetryIn(remainingSec) {
    if (state && state.phase === Phase.DELAYED && isCurrent(timerToken)) {
      state = makeState({ ...state, retryInSec: remainingSec });
      listener.onState(state);
    }
  }

  function retryDelayed() {
    if (video && isCurrent(timerToken)) {
      loadSummary(requestKey());
    }
  }

  function schedulePoll(token) {
    timerToken = token;
    cancelPoll();
    pollHandle = timers.schedule(
      () => pollTranscript(token),
      mode === Mode.PANEL ? TRANSCRIPT_POLL_PANEL_MS : TRANSCRIPT_POLL_VIEW_MS,
    );
  }

  function onTranscript(token, transcript) {
    const status = transcript?.status;

    if (status === "ok" || status === "ready") {
      reload();
    } else if (status === "failed") {
      publish(Phase.FAILED, null, null, transcript?.error ?? null);
    } else if (status === "transcribing" || status === "queued" || status === "running") {
      publishTranscribing(transcript?.progressPercent ?? UNKNOWN, minutesOf(transcript?.estimateSec));
      schedulePoll(token);
    } else {
      reload();
    }
  }

  function pollTranscript(token) {
    const currentVideo = video;

    if (!currentVideo || !isCurrent(token)) {
      return;
    }

    Promise.resolve()
      .then(() => source.transcriptObserve(currentVideo.videoId))
      .then((transcript) => {
        if (isCurrent(token)) {
          onTranscript(token, transcript);
        }
      })
      .catch((error) => {
        if (isCurrent(token)) {
          publish(Phase.FAILED, null, null, errorText(error));
        }
      });
  }

  function reload() {
    if (mode === Mode.VIEW && prompts.length === 0) {
      loadPrompts();
    } else {
      loadSummary(requestKey());
    }
  }

  function onPrompts(list) {
    prompts = allPrompts(list);
    panelDefaultKey = list?.panelDefaultKey ?? null;

    if (mode === Mode.VIEW && (selectedKey == null || !findPrompt(prompts, selectedKey))) {
      selectedKey = list?.defaultKey ?? null;
    }

    loadSummary(requestKey());
  }

  function loadPrompts() {
    const cached = source.getCachedPrompts?.() ?? null;

    if (cached != null) {
      onPrompts(cached);
      return;
    }

    const token = begin();
    publish(Phase.LOADING, null, null, null);
    Promise.resolve()
      .then(() => source.promptsObserve(false))
      .then((list) => {
        if (isCurrent(token)) {
          onPrompts(list);
        }
      })
      .catch(() => {
        if (isCurrent(token)) {
          prompts = [];
          loadSummary(requestKey());
        }
      });
  }

  function show(nextVideo) {
    if (!nextVideo || !nextVideo.videoId) {
      return;
    }

    cancel();
    video = nextVideo;
    selectedKey = mode === Mode.VIEW ? source.getSessionPrompt?.() ?? null : null;
    loadPrompts();
  }

  function waitFor(nextVideo) {
    if (!nextVideo || !nextVideo.videoId) {
      return;
    }

    if (mode === Mode.PANEL && source.getCachedPrompts?.() != null && source.getCachedSummary?.(nextVideo.videoId, requestKey()) != null) {
      show(nextVideo);
      return;
    }

    cancel();
    video = nextVideo;
    publish(Phase.WAITING, null, null, null);
  }

  function preview(key) {
    if (video == null || key == null || key === selectedKey) {
      return;
    }

    selectedKey = key;
    loadSummary(key);
  }

  function pin(key) {
    if (key == null) {
      return;
    }

    source.setSessionPrompt?.(key);
    preview(key);
  }

  function retry() {
    if (video == null) {
      return;
    }

    const token = begin();
    removeTimers();
    publish(Phase.LOADING, null, null, null);

    Promise.resolve()
      .then(() => source.forgetFailuresObserve?.(video.videoId))
      .catch(() => false)
      .then(() => {
        if (video == null || !isCurrent(token)) {
          return;
        }

        if (mode === Mode.VIEW && prompts.length === 0) {
          loadPrompts();
        } else {
          loadSummary(requestKey());
        }
      });
  }

  function transcribe() {
    if (video == null) {
      return;
    }

    const token = begin();
    removeTimers();
    publishTranscribing(UNKNOWN, 0);

    Promise.resolve()
      .then(() => source.transcribeObserve(video))
      .then((transcript) => {
        if (isCurrent(token)) {
          onTranscript(token, transcript);
        }
      })
      .catch((error) => {
        if (isCurrent(token)) {
          publish(Phase.FAILED, null, null, errorText(error));
        }
      });
  }

  function dispose() {
    cancel();
    video = null;
    state = null;
  }

  return {
    show,
    waitFor,
    preview,
    pin,
    retry,
    transcribe,
    dispose,
    getVideo: () => video,
    getSelectedKey: () => selectedKey,
    getState: () => state,
  };
}
