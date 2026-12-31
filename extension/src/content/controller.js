/**
 * The per-video controller of the Summary panel: it joins the view (`ui/view.js`), the two panel models
 * (`shared/panelmodel.js`) and the background messages. When the page opens for a video, the kept key is read with
 * `prompt.kept.read` alone and both models read the session's cache only: a summary the session already holds shows
 * by itself and opens the panel, with no backend call at all. Nothing else is asked of the server until the viewer
 * clicks Summarize; then only the blocks that have no answer are asked (the short summary with prompt `panel`, the
 * long one with the kept prompt, else the server's default). A tab that becomes visible again re-reads the cache for
 * the blocks that are not ready, so a summary made in another tab shows without a click.
 *
 * The answer for another video is never drawn: a video change disposes both models (a disposed model publishes
 * nothing and drops its late answer), raises the generation and every draw checks it. The answer itself still
 * reaches the background, which caches it under its own video.
 *
 * The kept prompt is the one the viewer picked last; it lives as long as the content script (the page is one
 * single-page session of YouTube), not in storage.
 */
import { Phase, Slot, createPanelModel } from "../shared/panelmodel.js";
import { t } from "../shared/strings.js";
import { readPageCaptions } from "./site.js";

/** How long a request must be up before its working indicator is drawn: a fast answer never flashes it */
export const WORKING_DELAY_MS = 300;
/** The phases a block can be asked again from by the Summarize button: it has no answer and is not working */
const RESTART_PHASES = [Phase.IDLE, Phase.PROBLEM, Phase.FAILED, Phase.NEEDS_TRANSCRIPT, Phase.PENDING, Phase.DELAYED];
/** The phases the Retry button asks again from */
const RETRY_PHASES = [Phase.PENDING, Phase.DELAYED, Phase.FAILED, Phase.PROBLEM];
/** Two blocks in the same unfinished phase say the same thing: only the long one speaks */
const SHARED_PHASES = [Phase.PROBLEM, Phase.NEEDS_TRANSCRIPT, Phase.FAILED, Phase.DELAYED, Phase.PENDING];
/** The phases a visibility refresh must not touch: the answer is already there, or work is under way */
const BUSY_PHASES = [Phase.READY, Phase.LOADING, Phase.TRANSCRIBING, Phase.DELAYED];

function flatPrompts(list) {
  return (list?.sets ?? []).flatMap((set) => set?.prompts ?? []).map((prompt) => ({ key: prompt.key, label: prompt.label }));
}

/**
 * @param deps.send `sendMessage` of the extension API: resolves with the answer, rejects with an error that carries
 *   `code`, `status` and `retry_after_s`
 * @param deps.meta the video facts of the page now (`site.videoMeta()`)
 * @param deps.draw `(viewState | null, handlers)`: draws a view state; null means nothing was asked yet
 * @param deps.expand opens the panel body (a cached summary shows without a click); it reports whether it applied —
 *   `false` while the host is not mounted — and the one-shot auto-open is kept until it does
 * @param deps.openSettings opens the settings page
 * @param deps.reload reloads the page
 * @param deps.timer `{ now, setTimer, clearTimer }` for the models and the working delay, the real ones by default
 */
export function createController(deps) {
  const { send, draw } = deps;
  const meta = typeof deps.meta === "function" ? deps.meta : () => ({});
  const readCaptions = typeof deps.captions === "function" ? deps.captions : (video) => readPageCaptions(video);
  const injected = deps.timer ?? {};
  const now = injected.now ?? (() => Date.now());
  const setTimer = injected.setTimer ?? ((task, ms) => setTimeout(task, ms));
  const clearTimer = injected.clearTimer ?? ((handle) => clearTimeout(handle));

  let videoId = null;
  let generation = 0;
  let started = false;
  let models = { short: null, long: null };
  let states = { short: { phase: Phase.IDLE }, long: { phase: Phase.IDLE } };
  let promptsPromise = null;
  let promptList = [];
  let defaultKey = null;
  let keptKey = null;
  let cacheRead = null;
  let initializing = null;
  let transcribing = false;
  let workingHandle = null;
  let panelOpened = false;
  let loadingSince = { short: 0, long: 0 };
  let captionsTried = false;

  function mapMeta() {
    const facts = meta() ?? {};

    return { title: facts.title, channel: facts.channel, durationSec: facts.duration_s, isLive: facts.is_live };
  }

  function ensurePrompts() {
    if (!promptsPromise) {
      promptsPromise = send({ type: "prompts.list", payload: {} }).then(
        (list) => {
          promptList = flatPrompts(list);
          defaultKey = list?.defaultKey ?? null;
          return list;
        },
        (error) => {
          promptsPromise = null;
          throw error;
        },
      );
    }

    return promptsPromise;
  }

  function sourceFor(id) {
    return {
      summary: (video, key, { retry }) =>
        send({ type: "summary", payload: { video_id: video, prompt: key ?? undefined, retry: retry === true, meta: mapMeta() } }),
      summaryCached: (video, key) => send({ type: "summary.cached", payload: { video_id: video, prompt: key ?? undefined } }),
      prompts: () => ensurePrompts(),
      transcribe: (video) => send({ type: "transcribe", payload: { video_id: video, meta: mapMeta() } }),
      transcript: (video) => send({ type: "transcript", payload: { video_id: video } }),
      id,
    };
  }

  function viewState() {
    const long = {
      ...states.long,
      prompts: promptList,
      selectedKey: models.long?.getPromptKey?.() ?? keptKey ?? defaultKey,
      keptKey,
    };
    const showShort = !(states.short.phase === states.long.phase && SHARED_PHASES.includes(states.short.phase));

    return showShort ? { short: states.short, long } : { long };
  }

  function hasAnswer() {
    return states.short.phase === Phase.READY || states.long.phase === Phase.READY;
  }

  function redraw() {
    if (workingHandle !== null) {
      clearTimer(workingHandle);
      workingHandle = null;
    }

    // The working indicator of a request shows only after WORKING_DELAY_MS: a fast answer replaces the loading state
    // before the timer runs, so nothing flashes
    const fresh = ["short", "long"].some(
      (slot) => states[slot].phase === Phase.LOADING && now() - loadingSince[slot] < WORKING_DELAY_MS,
    );

    if (fresh) {
      workingHandle = setTimer(() => {
        workingHandle = null;
        redraw();
      }, WORKING_DELAY_MS);
      return;
    }

    if (!started && !hasAnswer()) {
      draw(null, handlers);
      return;
    }

    draw(viewState(), handlers);
  }

  /**
   * A summary that shows by itself opens the panel: the answer is in view without a click. `expand` reports whether
   * it applied — while the host is not mounted it does not — and the one-shot is spent only then, so an answer that
   * arrives before the mount still opens the panel: `expandIfAnswer` runs again once the host is mounted.
   */
  function expandIfAnswer() {
    if (started || panelOpened || !hasAnswer() || typeof deps.expand !== "function") {
      return;
    }

    if (deps.expand() !== false) {
      panelOpened = true;
    }
  }

  function track(slot, token, state) {
    if (token !== generation) {
      return;
    }

    const before = states[slot].phase;

    states = { ...states, [slot]: state };
    loadingSince[slot] = state.phase === Phase.LOADING ? now() : 0;

    // A transcription ends in the long block asking its summary again: the short block asks again with it
    if (slot === "long" && transcribing && before === Phase.TRANSCRIBING && state.phase !== Phase.TRANSCRIBING) {
      transcribing = false;

      if (state.phase === Phase.LOADING) {
        models.short?.start();
      }
    }

    // A summary that shows by itself opens the panel: the answer is in view without a click
    if (state.phase === Phase.READY) {
      expandIfAnswer();
    }

    redraw();
  }

  function createModels(phase = Phase.LOADING) {
    const token = generation;
    const source = sourceFor(videoId);

    models.short?.dispose();
    models.long?.dispose();
    states = { short: { phase }, long: { phase } };
    models = {
      short: createPanelModel({ source, slot: Slot.GLANCE, videoId, onState: (state) => track("short", token, state), timer: deps.timer }),
      long: createPanelModel({
        source,
        slot: Slot.LONG,
        videoId,
        prompt: keptKey,
        onState: (state) => track("long", token, state),
        timer: deps.timer,
      }),
    };
  }

  function startSlot(slot) {
    const token = generation;
    const source = sourceFor(videoId);
    const options = { source, videoId, onState: (state) => track(slot, token, state), timer: deps.timer };

    models[slot]?.dispose();
    states = { ...states, [slot]: { phase: Phase.LOADING } };
    models[slot] = createPanelModel(
      slot === "short" ? { ...options, slot: Slot.GLANCE } : { ...options, slot: Slot.LONG, prompt: keptKey },
    );
    models[slot].start();
  }

  /**
   * On the first Summarize of a video, the caption track the watch page holds is read through the page's session and
   * uploaded BEFORE any summary is asked. A page with no track, or a read that fails or runs out its few seconds,
   * sends nothing and today's path stays. Only the track text and its language are sent; a failed upload is ignored.
   */
  async function uploadCaptions(token) {
    if (captionsTried || !videoId) {
      return;
    }

    captionsTried = true;

    try {
      const found = await readCaptions(videoId);

      if (token !== generation || !started) {
        return;
      }

      if (!found || !Array.isArray(found.tracks) || found.tracks.length === 0) {
        return;
      }

      await send({
        type: "captions.client",
        payload: { video_id: videoId, tracks: found.tracks, meta: mapMeta() },
      });
    } catch {
      // The page lists no readable track or the upload was refused: the server fetches as it did before
    }
  }

  /**
   * The page opened for this video: the kept key is read with `prompt.kept.read` alone — no backend call, no prompt
   * list — and both models read the session's cache only. A cached summary shows by itself; with nothing cached the
   * idle hint stays and nothing is asked until the viewer clicks Summarize.
   */
  async function readCache() {
    const token = generation;

    try {
      const stored = await send({ type: "prompt.kept.read", payload: {} });

      if (token !== generation) {
        return;
      }

      if (typeof stored?.key === "string" && stored.key) {
        keptKey = stored.key;
      }
    } catch {
      // The kept choice is a convenience: the server's default key stands in
    }

    if (token !== generation || started) {
      return;
    }

    createModels(Phase.IDLE);
    models.short.start({ cacheOnly: true });
    models.long.start({ cacheOnly: true });
  }

  async function summarize() {
    if (!videoId) {
      return;
    }

    if (!started) {
      started = true;

      const token = generation;
      initializing = (async () => {
        const captions = uploadCaptions(token);

        await Promise.all([cacheRead, ensurePrompts().catch(() => {}), captions]);

        if (token !== generation || !started) {
          return;
        }

        // A kept prompt the server does not list any more is dropped; the default stands in
        if (keptKey != null && !promptList.some((prompt) => prompt.key === keptKey)) {
          keptKey = null;
        }

        // Only the blocks that have no answer are asked: a cached summary that already shows stays
        for (const slot of ["short", "long"]) {
          if (states[slot].phase !== Phase.READY) {
            startSlot(slot);
          }
        }

        redraw();
      })();

      await initializing;
      return;
    }

    const token = generation;

    // A second Summarize while the caption read or upload is still pending waits for it: no summary is asked before
    // the caption attempt settles, so the server always uses the page's captions when it has them
    if (initializing) {
      await initializing;

      if (token !== generation || !started) {
        return;
      }
    }

    for (const slot of ["short", "long"]) {
      if (RESTART_PHASES.includes(states[slot].phase)) {
        startSlot(slot);
      }
    }

    redraw();
  }

  /**
   * The tab became visible again: the blocks that are not ready read the session's cache once more, so a summary
   * made in another tab shows without a click. A block that is ready, or has work under way (a request, a
   * transcription, a countdown), is never touched.
   */
  function refresh() {
    if (!videoId) {
      return;
    }

    for (const slot of ["short", "long"]) {
      const state = states[slot];

      if (BUSY_PHASES.includes(state.phase) || (state.phase === Phase.PROBLEM && Number(state.retryInSec) > 0)) {
        continue;
      }

      models[slot]?.start({ cacheOnly: true });
    }
  }

  function choosePrompt(key) {
    if (!started || !videoId || key == null) {
      return;
    }

    if (key === (models.long?.getPromptKey?.() ?? keptKey) && states.long.phase !== Phase.PROBLEM && states.long.phase !== Phase.FAILED) {
      return;
    }

    keptKey = key;
    send({ type: "prompt.kept.write", payload: { key } }).catch(() => {});
    startSlot("long");
    redraw();
  }

  function retry() {
    for (const slot of ["short", "long"]) {
      if (RETRY_PHASES.includes(states[slot].phase)) {
        models[slot]?.retry();
      }
    }
  }

  function transcribe() {
    if (!models.long) {
      return;
    }

    transcribing = true;
    models.long.transcribe();
  }

  const handlers = {
    onRetry: retry,
    onTranscribe: transcribe,
    onPrompt: choosePrompt,
    onOpenSettings: () => {
      send({ type: "options.open", payload: {} }).catch(() => {});

      if (typeof deps.openSettings === "function") {
        deps.openSettings();
      }
    },
    onReload: () => {
      if (typeof deps.reload === "function") {
        deps.reload();
      }
    },
  };

  /**
   * The panel shows this video. The same video keeps what it has (the host was only mounted again); another one starts
   * from nothing: its models read the cache only, and nothing is asked of the server until the viewer clicks
   * Summarize — unless a summary is already cached, which then shows by itself.
   */
  function show(id) {
    if (id !== videoId) {
      dispose();
      videoId = id;
      cacheRead = readCache();
    }

    redraw();
  }

  function dispose() {
    generation += 1;

    if (workingHandle !== null) {
      clearTimer(workingHandle);
      workingHandle = null;
    }

    loadingSince = { short: 0, long: 0 };
    models.short?.dispose();
    models.long?.dispose();
    models = { short: null, long: null };
    states = { short: { phase: Phase.IDLE }, long: { phase: Phase.IDLE } };
    started = false;
    initializing = null;
    transcribing = false;
    panelOpened = false;
    captionsTried = false;
    promptList = [];
    defaultKey = null;
    promptsPromise = null;
    cacheRead = null;
    videoId = null;
  }

  return {
    show,
    summarize,
    refresh,
    dispose,
    expandIfAnswer,
    handlers,
    hint: () => t("utubot_view_idle_hint"),
    getVideoId: () => videoId,
    getViewState: () => (started || hasAnswer() ? viewState() : null),
  };
}
