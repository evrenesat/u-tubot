/**
 * The per-video controller of the Summary panel: it joins the view (`ui/view.js`), the two panel models
 * (`shared/panelmodel.js`) and the background messages. Nothing is asked of the server until the viewer clicks
 * Summarize; then the short summary (the glance slot, prompt `panel`) and the long one (the kept prompt, else the
 * server's default) are asked together.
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

/** The phases a block can be asked again from by the Summarize button: it has no answer and is not working */
const RESTART_PHASES = [Phase.IDLE, Phase.PROBLEM, Phase.FAILED, Phase.NEEDS_TRANSCRIPT, Phase.PENDING, Phase.DELAYED];
/** The phases the Retry button asks again from */
const RETRY_PHASES = [Phase.PENDING, Phase.DELAYED, Phase.FAILED, Phase.PROBLEM];
/** Two blocks in the same unfinished phase say the same thing: only the long one speaks */
const SHARED_PHASES = [Phase.PROBLEM, Phase.NEEDS_TRANSCRIPT, Phase.FAILED, Phase.DELAYED, Phase.PENDING];

function flatPrompts(list) {
  return (list?.sets ?? []).flatMap((set) => set?.prompts ?? []).map((prompt) => ({ key: prompt.key, label: prompt.label }));
}

/**
 * @param deps.send `sendMessage` of the extension API: resolves with the answer, rejects with an error that carries
 *   `code`, `status` and `retry_after_s`
 * @param deps.meta the video facts of the page now (`site.videoMeta()`)
 * @param deps.draw `(viewState | null, handlers)`: draws a view state; null means nothing was asked yet
 * @param deps.openSettings opens the settings page
 * @param deps.reload reloads the page
 * @param deps.timer `{ now, setTimer, clearTimer }` for the models, the real ones by default
 */
export function createController(deps) {
  const { send, draw } = deps;
  const meta = typeof deps.meta === "function" ? deps.meta : () => ({});

  let videoId = null;
  let generation = 0;
  let started = false;
  let models = { short: null, long: null };
  let states = { short: { phase: Phase.IDLE }, long: { phase: Phase.IDLE } };
  let promptsPromise = null;
  let promptList = [];
  let defaultKey = null;
  let keptKey = null;
  let keptRestored = false;
  let transcribing = false;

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

  function redraw() {
    if (!started) {
      draw(null, handlers);
      return;
    }

    draw(viewState(), handlers);
  }

  function track(slot, token, state) {
    if (token !== generation) {
      return;
    }

    const before = states[slot].phase;

    states = { ...states, [slot]: state };

    // A transcription ends in the long block asking its summary again: the short block asks again with it
    if (slot === "long" && transcribing && before === Phase.TRANSCRIBING && state.phase !== Phase.TRANSCRIBING) {
      transcribing = false;

      if (state.phase === Phase.LOADING) {
        models.short?.start();
      }
    }

    redraw();
  }

  function createModels() {
    const token = generation;
    const source = sourceFor(videoId);

    models.short?.dispose();
    models.long?.dispose();
    states = { short: { phase: Phase.LOADING }, long: { phase: Phase.LOADING } };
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

  /** The prompt the viewer chose last, kept across page loads; one that this server does not list is dropped */
  async function restoreKept() {
    if (keptRestored) {
      return;
    }

    keptRestored = true;

    try {
      const stored = await send({ type: "prompt.kept.read", payload: {} });

      if (typeof stored?.key !== "string" || !stored.key) {
        return;
      }

      await ensurePrompts();

      if (keptKey == null && promptList.some((prompt) => prompt.key === stored.key)) {
        keptKey = stored.key;
      }
    } catch {
      // The kept choice is a convenience: the default prompt stands in
    }
  }

  async function summarize() {
    if (!videoId) {
      return;
    }

    if (!started) {
      started = true;

      const token = generation;

      await restoreKept();

      if (token !== generation || !started) {
        return;
      }

      createModels();
      models.short.start();
      models.long.start();
      ensurePrompts().then(redraw, () => {});
      redraw();
      return;
    }

    for (const slot of ["short", "long"]) {
      if (RESTART_PHASES.includes(states[slot].phase)) {
        startSlot(slot);
      }
    }

    redraw();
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
   * The panel shows this video. The same video keeps what it has (the host was only mounted again), another one starts
   * from nothing: its models are fresh and nothing is asked until the viewer clicks Summarize.
   */
  function show(id) {
    if (id !== videoId) {
      dispose();
      videoId = id;
    }

    redraw();
  }

  function dispose() {
    generation += 1;
    models.short?.dispose();
    models.long?.dispose();
    models = { short: null, long: null };
    states = { short: { phase: Phase.IDLE }, long: { phase: Phase.IDLE } };
    started = false;
    transcribing = false;
    promptList = [];
    defaultKey = null;
    promptsPromise = null;
    videoId = null;
  }

  return {
    show,
    summarize,
    dispose,
    handlers,
    hint: () => t("utubot_view_idle_hint"),
    getVideoId: () => videoId,
    getViewState: () => (started ? viewState() : null),
  };
}
