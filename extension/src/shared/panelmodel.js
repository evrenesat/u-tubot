/**
 * What the summary of one video shows, ported from the TV's `UtubotPanelModel`: a state machine over an injected
 * source, with no DOM and no extension API. One model is made per video and per slot.
 *
 * The slots (`Slot`):
 * - `glance`: the passive panel. It asks the backend's `panel` prompt, and a backend that refuses that prompt
 *   (HTTP 400 or 404) gets the first prompt of its list instead.
 * - `long`: the Summary view. It asks the prompt kept for the session, else the backend's default.
 *
 * The source is five promise-returning functions over `ai/CONTRACT.md`, in the parsed shapes of `shared/models.js`:
 * - `summary(videoId, promptKey, { retry })`: one long poll of the backend (its `wait_ms`); the user's Retry first
 *   calls the backend's retry route and then asks, whatever that route answered;
 * - `summaryCached(videoId, promptKey)`: a ready summary the session already holds, or null, with no request;
 * - `prompts()`: the prompt list;
 * - `transcribe(videoId)`: starts the background transcription of a video without captions;
 * - `transcript(videoId)`: where the transcript of a video stands.
 *
 * The clock and the timer are injected too (`{ now, setTimer, clearTimer }`, as `countdown.js` takes them), so the
 * countdown of a delay and the follow-up of a transcription run on the test's fake clock.
 *
 * Only the latest request counts: a new start, a Retry, a prompt change or `dispose()` drops the request under way
 * and its late answer is never drawn. Nothing that is not ready is kept: a cached answer is drawn only when it is
 * ready, and every state that is not `ready` is the answer of the moment.
 *
 * `start({ cacheOnly: true })` reads the cache only: a ready summary the session holds is drawn, anything else
 * leaves the model idle and sends no request at all — not even the prompt list. The long slot then reads the cache
 * without a prompt, and the background falls back to the default key it kept from the last prompt list.
 */
import { createCountdown } from "./countdown.js";
import { isReadySummary } from "./models.js";

export const PANEL_PROMPT = "panel";
/** How often the progress of a running transcription is asked for while the viewer watches it */
export const TRANSCRIPT_POLL_VIEW_MS = 4000;
/** The wait before asking again when the backend didn't say, and the bounds of what it says */
export const DEFAULT_RETRY_MS = 10000;
export const MIN_RETRY_MS = 1000;
export const MAX_RETRY_MS = 600000;
/** At most this many long polls of one summary request, then the answer is `pending` with a Retry */
export const MAX_POLLS = 6;

/** The video problems a later try can clear: the others (private, members only, ...) stay as they are */
const RETRY_REASONS = ["unavailable", "forbidden", "no_audio_format", "offline"];
const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
const UNKNOWN = -1;

export const Slot = {
  GLANCE: "glance",
  LONG: "long",
};

export const Phase = {
  IDLE: "idle",
  LOADING: "loading",
  READY: "ready",
  PENDING: "pending",
  NEEDS_TRANSCRIPT: "needs_transcript",
  TRANSCRIBING: "transcribing",
  DELAYED: "delayed",
  FAILED: "failed",
  PROBLEM: "problem",
};

/**
 * The seconds to wait before asking again: what the backend said, within bounds
 */
export function retrySeconds(retryAfterSec) {
  const said = Number(retryAfterSec);
  const delayMs = Number.isFinite(said) && said >= 0 ? said * MS_PER_SECOND : DEFAULT_RETRY_MS;

  return Math.trunc(Math.max(MIN_RETRY_MS, Math.min(MAX_RETRY_MS, delayMs)) / MS_PER_SECOND);
}

/**
 * The estimated time of a transcription in whole minutes, 0 when the backend didn't say
 */
export function minutesOf(seconds) {
  const said = Number(seconds);

  if (!Number.isFinite(said) || said < 0) {
    return 0;
  }

  return Math.max(1, Math.ceil(said / SECONDS_PER_MINUTE));
}

function flatPrompts(list) {
  return (list?.sets ?? []).flatMap((set) => set?.prompts ?? []);
}

function isPromptRejected(error) {
  const status = typeof error?.status === "number" ? error.status : typeof error?.code === "number" ? error.code : null;

  return status === 400 || status === 404;
}

function errorStatus(error) {
  return typeof error?.status === "number" ? error.status : typeof error?.code === "number" ? error.code : null;
}

function errorRetryAfter(error) {
  const said = Number(error?.retry_after_s ?? error?.retryAfterSec);

  return Number.isFinite(said) && said >= 0 ? said : null;
}

function transcriptRunning(transcript) {
  return ["transcribing", "queued", "running"].includes(transcript?.status);
}

/**
 * @param options.source the five calls of the header, each a promise
 * @param options.slot `Slot.GLANCE` (the passive panel) or `Slot.LONG` (the Summary view)
 * @param options.videoId the video of this model
 * @param options.prompt the prompt kept for the session, when one was kept (`Slot.LONG` only)
 * @param options.onState called with every state, and never again after `dispose()`
 * @param options.timer `{ now, setTimer, clearTimer }`, the real ones by default
 */
export function createPanelModel(options = {}) {
  const source = options.source ?? {};
  const slot = options.slot === Slot.LONG ? Slot.LONG : Slot.GLANCE;
  const videoId = options.videoId ?? null;
  const keptPrompt = options.prompt ?? null;
  const onState = typeof options.onState === "function" ? options.onState : () => {};
  const injected = options.timer ?? {};
  const now = injected.now ?? (() => Date.now());
  const setTimer = injected.setTimer ?? ((task, ms) => setTimeout(task, ms));
  const clearTimer = injected.clearTimer ?? ((handle) => clearTimeout(handle));

  let disposed = false;
  let generation = 0;
  let current = { phase: Phase.IDLE };
  let prompts = [];
  let promptKey = null;
  let fallbackKey = null;
  let polls = 0;
  let askedAfterRateLimit = false;
  let pollHandle = null;
  let countdownToken = 0;
  let countdownAction = null;

  const countdown = createCountdown({ onTick: showRetryIn, onDone: runCountdown }, { now, setTimer, clearTimer });

  function isCurrent(token) {
    return !disposed && token === generation;
  }

  /**
   * A new request chain: the late answer of the old one is dropped, and its polls, timers and rate-limit wait start again
   */
  function begin() {
    generation += 1;
    stopTimers();
    polls = 1;
    askedAfterRateLimit = false;
    return generation;
  }

  function stopTimers() {
    countdown.cancel();
    countdownToken = 0;
    countdownAction = null;

    if (pollHandle !== null) {
      clearTimer(pollHandle);
      pollHandle = null;
    }
  }

  function publish(state) {
    if (disposed) {
      return;
    }

    current = state;
    onState(state);
  }

  function labelOf(key) {
    return key == null ? null : prompts.find((prompt) => prompt.key === key)?.label ?? null;
  }

  function readyState(answer, key) {
    return { phase: Phase.READY, text: answer?.text ?? null, source: answer?.source ?? null, promptLabel: labelOf(key) };
  }

  function startCountdown(token, seconds, action) {
    countdownToken = token;
    countdownAction = action;
    countdown.start(seconds);
  }

  function showRetryIn(remainingSec) {
    if (isCurrent(countdownToken)) {
      publish({ ...current, retryInSec: remainingSec });
    }
  }

  function runCountdown() {
    const token = countdownToken;
    const action = countdownAction;
    countdownToken = 0;
    countdownAction = null;

    if (isCurrent(token) && action) {
      action();
    }
  }

  async function readPrompts(token) {
    if (typeof source.prompts !== "function") {
      return null;
    }

    try {
      const list = await source.prompts();

      if (!isCurrent(token)) {
        return null;
      }

      prompts = flatPrompts(list);
      return list;
    } catch {
      return null;
    }
  }

  /**
   * A ready summary the session already holds is drawn without a request; anything else is not kept
   */
  async function readCached(token, key) {
    if (typeof source.summaryCached !== "function") {
      return null;
    }

    try {
      const cached = await source.summaryCached(videoId, key);
      return isReadySummary(cached) ? cached : null;
    } catch {
      return null;
    }
  }

  /**
   * The prompt this model asks for: the panel prompt of the glance (or the first prompt of the list once the backend
   * refused the panel one), the prompt kept for the session, else the backend's default from its list
   */
  async function resolveKey(token) {
    if (slot === Slot.GLANCE) {
      return fallbackKey ?? PANEL_PROMPT;
    }

    if (keptPrompt != null) {
      return keptPrompt;
    }

    const list = await readPrompts(token);
    return list?.defaultKey ?? null;
  }

  async function ask(token, key, { retry }) {
    try {
      const answer = await source.summary(videoId, key, { retry });

      if (isCurrent(token)) {
        onSummary(token, key, answer);
      }
    } catch (error) {
      if (isCurrent(token)) {
        await onSummaryError(token, key, error);
      }
    }
  }

  /**
   * Asks again with the loading indicator up: the wait of a delay, the end of a transcription, the user's Retry
   */
  async function askAgain(token, key, { retry }) {
    if (!isCurrent(token)) {
      return;
    }

    polls = 1;
    publish({ phase: Phase.LOADING, promptLabel: labelOf(key) });
    await ask(token, key, { retry });
  }

  function onSummary(token, key, answer) {
    if (answer?.status === "failed") {
      publish({
        phase: Phase.FAILED,
        error: answer.error ?? null,
        reason: answer.reason ?? null,
        canRetry: answer.reason == null || RETRY_REASONS.includes(answer.reason),
        canTranscribe: Boolean(answer.canTranscribe),
        estimateMinutes: minutesOf(answer.estimateSec),
      });
      return;
    }

    if (answer?.status === "needs_transcript" || answer?.transcriptStatus === "none") {
      publish({
        phase: Phase.NEEDS_TRANSCRIPT,
        message: answer.message ?? null,
        canTranscribe: Boolean(answer.canTranscribe),
        estimateMinutes: minutesOf(answer.estimateSec),
      });
      return;
    }

    if (answer?.transcriptStatus === "delayed") {
      const retryInSec = retrySeconds(answer.retryAfterSec);
      publish({ phase: Phase.DELAYED, error: answer.error ?? answer.message ?? null, retryInSec });
      startCountdown(token, retryInSec, () => askAgain(token, key, { retry: false }));
      return;
    }

    if (answer?.transcriptStatus === "transcribing") {
      publishTranscribing(answer.progressPercent, minutesOf(answer.estimateSec));
      schedulePoll(token);
      return;
    }

    if (answer?.status === "pending") {
      // One long poll of the backend per ask, at most MAX_POLLS of them, then the viewer decides
      if (polls < MAX_POLLS) {
        polls += 1;
        ask(token, key, { retry: false });
        return;
      }

      publish({ phase: Phase.PENDING, promptLabel: labelOf(key) });
      return;
    }

    publish(readyState(answer, key));
  }

  async function onSummaryError(token, key, error) {
    if (slot === Slot.GLANCE && key === PANEL_PROMPT && isPromptRejected(error)) {
      const list = await readPrompts(token);
      const first = flatPrompts(list)[0] ?? null;

      if (first) {
        fallbackKey = first.key;
        await askAgain(token, first.key, { retry: false });
        return;
      }
    }

    publishProblem(token, key, error);
  }

  function publishProblem(token, key, error) {
    const code = error?.code ?? null;
    const status = errorStatus(error);

    // The backend is rate limiting us: count what it said down, ask once more, then wait for the viewer
    if (code === "rate_limited" && !askedAfterRateLimit) {
      askedAfterRateLimit = true;
      const retryInSec = retrySeconds(errorRetryAfter(error));
      publish({ phase: Phase.PROBLEM, code, status, retryInSec });
      startCountdown(token, retryInSec, () => askAgain(token, key, { retry: false }));
      return;
    }

    publish({ phase: Phase.PROBLEM, code, status, retryInSec: 0 });
  }

  function publishTranscribing(progressPercent, estimateMinutes) {
    publish({ phase: Phase.TRANSCRIBING, progressPercent: progressPercent ?? UNKNOWN, estimateMinutes });
  }

  function schedulePoll(token) {
    if (pollHandle !== null) {
      clearTimer(pollHandle);
    }

    pollHandle = setTimer(() => {
      pollHandle = null;
      pollTranscript(token);
    }, TRANSCRIPT_POLL_VIEW_MS);
  }

  async function pollTranscript(token) {
    if (!isCurrent(token)) {
      return;
    }

    let transcript;

    try {
      transcript = await source.transcript(videoId);
    } catch (error) {
      if (isCurrent(token)) {
        publishProblem(token, promptKey, error);
      }

      return;
    }

    if (isCurrent(token)) {
      await onTranscript(token, transcript);
    }
  }

  /**
   * Done means the summary can be asked for, failed ends it, a running one is followed. Any other state (the backend
   * forgot the job) goes back to the summary, which says where things stand.
   */
  async function onTranscript(token, transcript) {
    if (transcript?.status === "failed") {
      publish({
        phase: Phase.FAILED,
        error: transcript.error ?? null,
        reason: null,
        canRetry: true,
        canTranscribe: false,
        estimateMinutes: 0,
      });
      return;
    }

    if (transcriptRunning(transcript)) {
      publishTranscribing(transcript.progressPercent, minutesOf(transcript.estimateSec));
      schedulePoll(token);
      return;
    }

    await askAgain(token, promptKey, { retry: false });
  }

  /**
   * The request chain. `start({ cacheOnly: true })` reads the cache only: a ready summary is drawn, anything else
   * leaves the model where it is (idle when fresh) and sends no request, not even the prompt list.
   */
  async function start(options = {}) {
    if (disposed || !videoId) {
      return;
    }

    const cacheOnly = options.cacheOnly === true;
    const token = begin();

    if (!cacheOnly) {
      publish({ phase: Phase.LOADING, promptLabel: labelOf(promptKey) });
    }

    const key = cacheOnly
      ? slot === Slot.GLANCE
        ? fallbackKey ?? PANEL_PROMPT
        : keptPrompt ?? promptKey
      : await resolveKey(token);

    if (!isCurrent(token)) {
      return;
    }

    promptKey = key;
    const cached = await readCached(token, key);

    if (!isCurrent(token)) {
      return;
    }

    if (cached) {
      publish(readyState(cached, key));
      return;
    }

    if (cacheOnly) {
      return;
    }

    await ask(token, key, { retry: false });
  }

  /**
   * The user's Retry: the backend forgets the failure of the video (its outcome is ignored) and the request goes
   * again with `retry: true`
   */
  async function retry() {
    if (disposed || !videoId) {
      return;
    }

    const token = begin();
    await askAgain(token, promptKey, { retry: true });
  }

  /**
   * Has the audio of the video transcribed in the background; the progress shows while the model is up
   */
  async function transcribe() {
    if (disposed || !videoId) {
      return;
    }

    const token = begin();
    publishTranscribing(UNKNOWN, 0);

    let transcript;

    try {
      transcript = await source.transcribe(videoId);
    } catch (error) {
      if (isCurrent(token)) {
        publishProblem(token, promptKey, error);
      }

      return;
    }

    if (isCurrent(token)) {
      await onTranscript(token, transcript);
    }
  }

  function dispose() {
    disposed = true;
    generation += 1;
    stopTimers();
    current = { phase: Phase.IDLE };
  }

  return {
    start,
    retry,
    transcribe,
    dispose,
    getState: () => current,
    getPromptKey: () => promptKey,
  };
}