/**
 * The panel of one watch page: the two summary models of `shared/panelmodel.js` — the short one of the panel prompt
 * and the long one of the Summary view — wired to the background's messages, one pair per video. The controller holds
 * no DOM: it publishes the view state `{ short, long }` that `ui/view.js` draws, and spends the viewer's clicks
 * (Summarize, a prompt, Retry, Transcribe, Open settings) as messages.
 *
 * The rules of the checkpoint:
 * - a watch page opens with the panel collapsed and **no backend call**: the kept prompt is read from the session and
 *   `summary.cached` is asked for the panel prompt and for the selected prompt, and a ready cached answer is shown at
 *   once;
 * - the Summarize click asks both at once — the short one with the `panel` prompt, the long one with the prompt kept
 *   for the session, else the server's default — each with the video's title, channel and duration; the prompt list is
 *   asked once per page load;
 * - a prompt click asks the long summary with that prompt and keeps it for the session (`prompt.kept.write`);
 * - every request carries the video and the generation it was made for: an answer of another video or of an older
 *   generation is dropped here, and the background still keeps it under its own video;
 * - a tab that becomes visible again re-reads the cached summaries, so one made in the popup shows without a click;
 * - a request in flight shows the working indicator only after `WORKING_DELAY_MS`, so a fast answer never flashes it.
 */
import { sendMessage } from "../shared/api.js";
import { isReadySummary } from "../shared/models.js";
import { createPanelModel, PANEL_PROMPT, Phase, Slot } from "../shared/panelmodel.js";
import { actionsFor } from "./ui/view.js";
import { videoMeta } from "./site.js";

/** How long a request must be in flight before the working indicator is drawn */
export const WORKING_DELAY_MS = 300;

const WORKING_PHASES = [Phase.LOADING, Phase.PENDING, Phase.TRANSCRIBING];
const SLOTS = ["short", "long"];

function flatPrompts(list) {
  return (list?.sets ?? []).flatMap((set) => set?.prompts ?? []);
}

function isWorking(state) {
  return WORKING_PHASES.includes(state?.phase);
}

/**
 * @param options.send the message sender (`shared/api.js` by default), injected by the tests
 * @param options.meta the video facts of `site.js`, injected by the tests
 * @param options.timer `{ setTimer, clearTimer }` for the working indicator, injected by the tests
 * @param options.document the document whose `visibilitychange` re-reads the cached summaries
 * @param options.onState called with every view state `{ short, long }` that is to be drawn
 */
export function createController(options = {}) {
  const send = options.send ?? ((message) => sendMessage(message));
  const readMeta = options.meta ?? (() => videoMeta());
  const injected = options.timer ?? {};
  const setTimer = injected.setTimer ?? ((task, ms) => setTimeout(task, ms));
  const clearTimer = injected.clearTimer ?? ((handle) => clearTimeout(handle));
  const onState = typeof options.onState === "function" ? options.onState : () => {};
  const view = options.document ?? globalThis.document;
  const createModel = options.createModel ?? createPanelModel;

  let videoId = null;
  let generation = 0;
  let keptPrompt = null;
  let promptList = [];
  let promptsRequest = null;
  const models = { short: null, long: null };
  const states = { short: null, long: null };
  let last = null;
  let pending = null;
  let workingTimer = null;
  let listening = false;

  function tagOf() {
    return { videoId, generation };
  }

  function isCurrent(tag) {
    return videoId !== null && tag.videoId === videoId && tag.generation === generation;
  }

  /**
   * One message, tagged with the video and the generation it was made for. An answer of a video the viewer has left,
   * or of a generation this controller has moved past, is dropped here — the background has already kept a ready
   * summary under the video it was asked for.
   */
  async function request(type, payload) {
    const tag = tagOf();

    try {
      const answer = await send({ type, payload });
      return isCurrent(tag) ? answer ?? null : null;
    } catch (error) {
      if (!isCurrent(tag)) {
        return null;
      }

      throw error;
    }
  }

  /** The video facts the backend is told about: the title, the channel and the duration of `site.videoMeta()` */
  function metaOf() {
    const meta = readMeta() ?? {};
    const out = {};

    if (meta.title) {
      out.title = String(meta.title);
    }

    if (meta.channel) {
      out.channel = String(meta.channel);
    }

    if (Number(meta.duration_s) > 0) {
      out.durationSec = Number(meta.duration_s);
    }

    return out;
  }

  /** The prompt list, asked once per page load and shared by both models and by the view's prompt row */
  function promptsOnce() {
    if (!promptsRequest) {
      promptsRequest = request("prompts.list", {})
        .then((list) => {
          promptList = flatPrompts(list);
          offer();
          return list;
        })
        .catch(() => {
          promptsRequest = null;
          return null;
        });
    }

    return promptsRequest;
  }

  function source() {
    return {
      summary: (id, promptKey, call) =>
        request("summary", {
          video_id: id,
          prompt: promptKey ?? undefined,
          meta: metaOf(),
          retry: Boolean(call?.retry),
        }),
      summaryCached: (id, promptKey) => request("summary.cached", { video_id: id, prompt: promptKey ?? undefined }),
      prompts: () => promptsOnce(),
      transcribe: (id) => request("transcribe", { video_id: id, meta: metaOf() }),
      transcript: (id) => request("transcript", { video_id: id }),
    };
  }

  function labelOf(key) {
    return key == null ? null : promptList.find((prompt) => prompt.key === key)?.label ?? null;
  }

  function readyState(answer, key) {
    return { phase: Phase.READY, text: answer?.text ?? null, source: answer?.source ?? null, promptLabel: labelOf(key) };
  }

  function note(slot, state, tag) {
    if (!isCurrent(tag)) {
      return;
    }

    states[slot] = state;
    offer();
  }

  function makeModel(slot, prompt) {
    const tag = tagOf();
    const model = createModel({
      slot: slot === "long" ? Slot.LONG : Slot.GLANCE,
      videoId,
      prompt: prompt ?? null,
      source: source(),
      timer: { setTimer, clearTimer },
      onState: (state) => note(slot, state, tag),
    });

    models[slot] = model;
    return model;
  }

  function viewState() {
    const long = states.long;

    return {
      short: states.short,
      long: long
        ? { ...long, prompts: promptList, selectedKey: models.long?.getPromptKey() ?? keptPrompt, keptKey: keptPrompt }
        : null,
    };
  }

  function publish(state) {
    last = state;
    onState(state);
  }

  function flush() {
    workingTimer = null;
    const state = pending;
    pending = null;

    if (state) {
      publish(state);
    }
  }

  /**
   * Offers a view state. A state that is working for the first time is held for `WORKING_DELAY_MS`, so a request that
   * answers fast never draws the indicator; every state after that, and every state that is not working, is drawn at
   * once. An empty state is not drawn: the panel keeps what the host put there (its hint) until there is something.
   */
  function offer() {
    const next = viewState();
    const working = isWorking(next.short) || isWorking(next.long);
    const wasWorking = isWorking(last?.short) || isWorking(last?.long);

    if (working && !wasWorking) {
      pending = next;

      if (workingTimer === null) {
        workingTimer = setTimer(flush, WORKING_DELAY_MS);
      }

      return;
    }

    if (workingTimer !== null) {
      clearTimer(workingTimer);
      workingTimer = null;
    }

    pending = null;

    if (!next.short && !next.long) {
      last = null;
      return;
    }

    publish(next);
  }

  function reset() {
    generation += 1;

    for (const slot of SLOTS) {
      models[slot]?.dispose();
      models[slot] = null;
      states[slot] = null;
    }

    if (workingTimer !== null) {
      clearTimer(workingTimer);
      workingTimer = null;
    }

    pending = null;
    last = null;
  }

  /** The prompt kept for the session, read from the background's session storage (no backend call) */
  async function readKept() {
    try {
      const answer = await request("prompt.kept.read", {});
      keptPrompt = typeof answer?.prompt === "string" && answer.prompt ? answer.prompt : null;
    } catch {
      keptPrompt = null;
    }
  }

  /**
   * The ready summaries the session already holds, shown without a request. A slot whose model is working keeps its own
   * state: the answer of the request under way is the one of the moment.
   */
  async function readCached() {
    if (!videoId) {
      return;
    }

    const keys = [PANEL_PROMPT];

    if (keptPrompt && keptPrompt !== PANEL_PROMPT) {
      keys.push(keptPrompt);
    }

    const answers = await Promise.all(
      keys.map((key) => request("summary.cached", { video_id: videoId, prompt: key }).catch(() => null)),
    );
    const [panel, kept] = answers;

    if (!isReadySummary(panel) && !isReadySummary(kept)) {
      return;
    }

    if (isReadySummary(panel) && !isWorking(states.short)) {
      states.short = readyState(panel, PANEL_PROMPT);
    }

    if (keptPrompt && isReadySummary(kept) && !isWorking(states.long)) {
      states.long = readyState(kept, keptPrompt);
    }

    offer();
  }

  /** A watch page opened for this video: the old models are disposed, the generation rises, the caches are read */
  async function open(id) {
    reset();
    videoId = id;
    listen();
    await readKept();
    await readCached();
  }

  /** The panel of a page that is not a watch page, or a content script that is going away */
  function close() {
    reset();
    videoId = null;
  }

  function startModels() {
    const short = models.short ?? makeModel("short");
    const long = models.long ?? makeModel("long", keptPrompt);
    short.start();
    long.start();
  }

  /** The Summarize click: both summaries at once, and the prompt list once per page load */
  function summarize() {
    if (!videoId) {
      return;
    }

    promptsOnce();
    startModels();
  }

  /** A prompt click: kept for the session, and asked for the long summary */
  async function choosePrompt(key) {
    if (!videoId || typeof key !== "string" || !key) {
      return;
    }

    keptPrompt = key;
    await request("prompt.kept.write", { prompt: key }).catch(() => null);

    models.long?.dispose();
    models.long = null;
    states.long = null;
    makeModel("long", key).start();
    offer();
  }

  /** The tab became visible again: a summary made in the popup shows without a click */
  async function visible() {
    if (!videoId) {
      return;
    }

    await readCached();
  }

  function onVisibility() {
    if (view?.visibilityState === "hidden") {
      return;
    }

    visible();
  }

  function listen() {
    if (listening || typeof view?.addEventListener !== "function") {
      return;
    }

    listening = true;
    view.addEventListener("visibilitychange", onVisibility);
  }

  /** The model whose state the action row was drawn for: one that offers an action, else the long one */
  function actingModel() {
    for (const slot of ["long", "short"]) {
      if (models[slot] && actionsFor(states[slot]).length) {
        return models[slot];
      }
    }

    return models.long ?? models.short;
  }

  const handlers = {
    onRetry: () => actingModel()?.retry(),
    onTranscribe: () => actingModel()?.transcribe(),
    onOpenSettings: () => {
      request("options.open", {}).catch(() => {});
    },
    onPrompt: (key) => {
      choosePrompt(key);
    },
  };

  return {
    open,
    close,
    dispose: () => {
      if (listening) {
        listening = false;
        view?.removeEventListener?.("visibilitychange", onVisibility);
      }

      close();
    },
    summarize,
    choosePrompt,
    visible,
    listen,
    handlers,
    getState: () => viewState(),
  };
}