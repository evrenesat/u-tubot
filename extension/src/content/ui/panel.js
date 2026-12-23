/**
 * The Summary panel UI: the short glance on the watch page above Up next and the long Summary view with the prompt
 * list, plus the same renderer reused by the toolbar popup. DOM is built with textContent only; the backend address,
 * token and user name never enter a node.
 */
import { createAutoScroll } from "../../shared/autoscroll.js";
import {
  Action,
  createPanelModel,
  Mode,
  Phase,
} from "../../shared/panelmodel.js";
import {
  delayedWithCountdown,
  emptyText,
  failureLine,
  loadingText,
  noCaptionsLong,
  noCaptionsShort,
  pendingText,
  sourceLine,
  transcribeAction,
  transcribing,
  waitingText,
} from "../../shared/statetext.js";

function element(tag, className = null, text = null) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== null) {
    node.textContent = text;
  }
  return node;
}

function addButton(parent, label, onClick, active = false) {
  const button = element("button", active ? "utubot-button utubot-active" : "utubot-button", label);
  button.type = "button";
  button.addEventListener("click", onClick);
  parent.append(button);
  return button;
}

function bodyText(state, mode) {
  switch (state.phase) {
    case Phase.LOADING:
      return loadingText;
    case Phase.WAITING:
      return waitingText;
    case Phase.PENDING:
      return pendingText;
    case Phase.NEEDS_TRANSCRIPT:
      return mode === Mode.VIEW ? noCaptionsLong(state) : noCaptionsShort(state);
    case Phase.DELAYED:
      return delayedWithCountdown(state);
    case Phase.TRANSCRIBING:
      return transcribing(state);
    case Phase.READY:
      return state.text ?? emptyText;
    case Phase.FAILED:
      return failureLine(state);
    default:
      return emptyText;
  }
}

/**
 * Draws one state into the container and returns the auto-scroll handle (or null) so the caller can stop it on the
 * next render or on dispose.
 */
export function renderSummaryPanel({
  container,
  mode,
  state,
  settings,
  onToggleView,
  onPrompt,
  onRetry,
  onTranscribe,
  isAlive,
  popup = false,
}) {
  const panel = element("div", popup ? "utubot-panel utubot-popup-panel" : "utubot-panel");
  const header = element("div", "utubot-header");
  const brand = element("span", "utubot-brand");
  brand.append(element("span", "utubot-mark"));
  brand.append(element("span", null, "u·tubot"));
  header.append(brand);
  addButton(header, mode === Mode.PANEL ? "Summary" : "Glance", onToggleView);
  panel.append(header);

  if (state?.video?.title) {
    panel.append(element("div", "utubot-title", state.video.title));
  }

  if (mode === Mode.VIEW && state?.prompts?.length) {
    const list = element("div", "utubot-prompts");
    for (const prompt of state.prompts) {
      addButton(list, prompt.label, () => onPrompt(prompt.key), prompt.key === state.selectedKey);
    }
    panel.append(list);
  }

  const text = element("div", "utubot-text");
  text.tabIndex = 0;
  text.textContent = state ? bodyText(state, mode) : emptyText;
  panel.append(text);

  if (state?.isWorking?.()) {
    text.append(element("span", "utubot-dots", "•••"));
  }

  if (state?.phase === Phase.TRANSCRIBING && mode === Mode.VIEW) {
    panel.append(element("div", "utubot-muted", "The transcription runs on the server: you can close this and come back"));
  }

  if (state?.phase === Phase.READY) {
    const line = sourceLine(state);
    if (line) {
      panel.append(element("div", "utubot-muted", line));
    }
  }

  const action = state?.action?.() ?? Action.NONE;
  if (action !== Action.NONE) {
    const actions = element("div", "utubot-actions");
    if (action === Action.RETRY) {
      addButton(actions, "Retry", () => onRetry());
    } else if (action === Action.TRANSCRIBE) {
      addButton(actions, transcribeAction(state), () => onTranscribe());
    }
    panel.append(actions);
  }

  container.replaceChildren(panel);

  let autoScroll = null;
  if (mode === Mode.VIEW && state?.phase === Phase.READY && state.text) {
    const pace = Number(settings?.auto_scroll_speed) || 45;
    autoScroll = createAutoScroll({ element: text, speedPxPerSec: pace, isAlive });
    autoScroll.start();
  }

  text.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "PageDown" || event.key === "PageUp") {
      event.preventDefault();
      const step = event.key === "PageDown" || event.key === "PageUp" ? text.clientHeight : 40;
      const direction = event.key === "ArrowDown" || event.key === "PageDown" ? 1 : -1;
      text.scrollTop += step * direction;
    }
  });

  return autoScroll;
}

/**
 * Drives the Summary panel for one video: the glance first (prompt=panel), then the long Summary view on demand.
 */
export function createSummaryPanelController({
  container,
  video,
  source,
  settings,
  isAlive,
  popup = false,
  scheduler = null,
}) {
  const timers = scheduler ?? {
    schedule: (fn, ms) => setTimeout(() => {
      if (stopped) {
        return;
      }
      if (!isAlive()) {
        dispose();
        return;
      }
      fn();
    }, ms),
    cancel: (handle) => clearTimeout(handle),
  };

  let stopped = false;
  let mode = Mode.PANEL;
  let model = null;
  let autoScroll = null;

  function stopAutoScroll() {
    autoScroll?.stop();
    autoScroll = null;
  }

  function disposeModel() {
    model?.dispose();
    model = null;
    stopAutoScroll();
  }

  function render(state) {
    if (stopped) {
      return;
    }

    stopAutoScroll();
    autoScroll = renderSummaryPanel({
      container,
      mode,
      state,
      settings,
      isAlive,
      popup,
      onToggleView: () => toggle(),
      onPrompt: (key) => model?.pin(key),
      onRetry: () => model?.retry(),
      onTranscribe: () => model?.transcribe(),
    });
  }

  function createModel(nextMode) {
    mode = nextMode;
    model = createPanelModel(source, mode, { onState: render }, timers);
    model.show(video);
  }

  function startGlance() {
    disposeModel();
    createModel(Mode.PANEL);
  }

  async function openSummary() {
    disposeModel();
    mode = Mode.VIEW;
    try {
      await source.refreshSessionPrompt?.();
    } catch {
      // A failed session-prompt read falls back to the backend's default prompt.
    }
    if (stopped) {
      return;
    }
    createModel(Mode.VIEW);
  }

  function backToGlance() {
    disposeModel();
    createModel(Mode.PANEL);
  }

  function toggle() {
    if (mode === Mode.PANEL) {
      openSummary();
    } else {
      backToGlance();
    }
  }

  function dispose() {
    stopped = true;
    disposeModel();
    container.replaceChildren();
  }

  return {
    startGlance,
    openSummary,
    backToGlance,
    dispose,
    getModel: () => model,
    getMode: () => mode,
  };
}
