/**
 * The panel body of the u·tubot host, drawn from plain data: `render(root, viewState, handlers)`. The Summary view of
 * the page and the popup's are the same function, so this module holds no state, makes no request and knows nothing
 * of the page; it only reads the state objects of `shared/panelmodel.js` and the words of `shared/statetext.js`.
 *
 * The view state has two blocks, one per slot of the model, so the short summary can be ready while the long one
 * still works:
 *
 *     { short: <state>, long: <state> }
 *
 * Each is the state the model published for its slot — `phase` plus the fields of that phase (`text`, `source`,
 * `promptLabel`, `message`, `error`, `reason`, `canRetry`, `canTranscribe`, `estimateMinutes`, `progressPercent`,
 * `retryInSec`, `code`, `status`). The long block also carries the prompt list: `prompts` (`[{ key, label }]`),
 * `selectedKey` and `keptKey`.
 *
 * Each block draws its own text or its own state words; the three working phases (loading, pending, transcribing) are
 * the state line's, with its three-dot indicator. The handlers are the viewer's way out — `onRetry`,
 * `onTranscribe`, `onOpenSettings`, `onReload`, `onCopy(text)` and `onPrompt(key)`; every one of them is called only
 * for a real event (`isTrusted`), so a script of the page cannot drive the panel. The DOM is built with
 * `textContent` only.
 */
import { Phase } from "../../shared/panelmodel.js";
import { delayedWithCountdown, noCaptionsLong, noCaptionsShort, retryIn, transcribeAction, transcribing } from "../../shared/statetext.js";
import { t } from "../../shared/strings.js";

/** The mark of a first line that answers the question of the title, drawn stronger (the TV's `UtubotPanelText`) */
export const LEAD_MARK = "→ ";
/** The phases whose state line carries the three-dot working indicator */
const WORKING_PHASES = [Phase.LOADING, Phase.PENDING, Phase.TRANSCRIBING];
/** The problem codes the viewer can ask again after, the ones that need the settings, and the one that needs a reload */
const RETRY_CODES = ["unreachable", "timeout", "server", "http", "rate_limited"];
const SETTINGS_CODES = ["not_configured", "not_paired", "no_permission", "refused"];
const RELOAD_CODES = ["reloaded"];
/** The words of a typed error, by the code the background gave it */
const PROBLEM_WORDS = {
  not_configured: "utubot_error_not_configured",
  not_paired: "utubot_error_not_paired",
  no_permission: "utubot_error_server_permission",
  refused: "utubot_error_refused",
  unreachable: "utubot_error_connect",
  timeout: "utubot_error_timeout",
  rate_limited: "utubot_error_rate_limited",
  server: "utubot_error_server",
  http: "utubot_error_http",
  bad_request: "utubot_error_bad_request",
  reloaded: "utubot_error_reloaded",
};
/** The button of an action to the handler that spends it */
const HANDLER_OF = {
  retry: "onRetry",
  transcribe: "onTranscribe",
  settings: "onOpenSettings",
  reload: "onReload",
};
/** The words of a video problem the backend names by a code (`reason`), and the ones Retry can help */
const REASON_WORDS = {
  unavailable: "utubot_reason_unavailable",
  forbidden: "utubot_reason_forbidden",
  no_audio_format: "utubot_reason_no_audio_format",
  private: "utubot_reason_private",
  members_only: "utubot_reason_members_only",
  age_restricted: "utubot_reason_age_restricted",
  too_long: "utubot_reason_too_long",
  live: "utubot_reason_live",
  offline: "utubot_reason_offline",
};
const NO_SOURCE = "-";

function element(name, className, text) {
  const node = document.createElement(name);

  if (className) {
    node.className = className;
  }

  if (text !== undefined) {
    node.textContent = text;
  }

  return node;
}

/** A first line that starts with "→ " is the answer to the question of the title: it is drawn on its own, stronger */
export function splitLead(text) {
  if (typeof text !== "string") {
    return { lead: null, rest: "" };
  }

  const trimmed = text.replace(/^\s+/, "");

  if (!trimmed.startsWith(LEAD_MARK)) {
    return { lead: null, rest: text };
  }

  const lineEnd = trimmed.indexOf("\n");

  if (lineEnd < 0) {
    return { lead: trimmed.trim(), rest: "" };
  }

  return { lead: trimmed.slice(0, lineEnd).trim(), rest: trimmed.slice(lineEnd + 1).replace(/^\s+/, "") };
}

/** What the backend said about this state, when it said anything */
function serverWords(state) {
  for (const value of [state?.message, state?.error, state?.reason]) {
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }

  return null;
}

/**
 * The words of a typed error, with the countdown of a rate limit that is still running behind them. Only the rate
 * limit counts down (step e12, row 7 of the devlog entry of preview 0.0.13); every other typed error shows its words alone.
 */
function problemWords(state) {
  const key = PROBLEM_WORDS[state?.code];
  const words = !key
    ? t("utubot_panel_failed", serverWords(state) ?? state?.code ?? NO_SOURCE)
    : serverWords(state) ?? t(key, state?.status ?? NO_SOURCE);
  const countdown = retryIn(state);

  return countdown ? `${words} ${countdown}` : words;
}

/**
 * The words of one block: what the backend said wins over the client's own (`statetext.js`). The three working phases
 * are the state line's, so a block that is working says nothing of its own.
 */
function failedWords(state) {
  const key = REASON_WORDS[state?.reason];

  if (key) {
    return t(key);
  }

  return state?.reason ?? t("utubot_panel_failed", state?.error ?? NO_SOURCE);
}

function blockWords(state, isLong) {
  switch (state?.phase) {
    case Phase.NEEDS_TRANSCRIPT:
      return isLong ? noCaptionsLong(state) : noCaptionsShort(state);
    case Phase.DELAYED:
      return delayedWithCountdown(state);
    case Phase.FAILED:
      return failedWords(state);
    case Phase.PROBLEM:
      return problemWords(state);
    default:
      return "";
  }
}

function stateWords(state) {
  switch (state?.phase) {
    case Phase.LOADING:
      return t("utubot_panel_loading");
    case Phase.PENDING:
      return t("utubot_panel_pending");
    case Phase.TRANSCRIBING:
      return transcribing(state);
    default:
      return "";
  }
}

function sourceLine(state) {
  const source = state?.source ?? NO_SOURCE;

  return state?.promptLabel ? t("utubot_view_source_line", state.promptLabel, source) : t("utubot_panel_ready", source);
}

/**
 * The buttons of one state, in the order they are drawn: the transcription of a video without captions wins over a
 * Retry (the TV's `State.action()`), a problem of the video itself offers nothing, and a typed error offers what the
 * viewer can do about it — except while its rate-limit countdown is still running.
 */
export function actionsFor(state) {
  const list = [];
  const phase = state?.phase;

  if (!phase || phase === Phase.IDLE || phase === Phase.READY) {
    return list;
  }

  if (state.canTranscribe && (phase === Phase.NEEDS_TRANSCRIPT || phase === Phase.FAILED)) {
    return [{ kind: "transcribe", label: transcribeAction(state) }];
  }

  if (phase === Phase.FAILED && state.reason != null && !state.canRetry) {
    return list;
  }

  const counting = phase === Phase.PROBLEM && Number(state.retryInSec) > 0;

  if (phase === Phase.PENDING || phase === Phase.DELAYED || (phase === Phase.FAILED && state.canRetry)) {
    list.push({ kind: "retry", label: t("utubot_view_retry") });
  } else if (phase === Phase.PROBLEM && RETRY_CODES.includes(state.code) && !counting) {
    list.push({ kind: "retry", label: t("utubot_view_retry") });
  }

  if (phase === Phase.PROBLEM && SETTINGS_CODES.includes(state.code)) {
    list.push({ kind: "settings", label: t("utubot_view_open_settings") });
  }

  if (phase === Phase.PROBLEM && RELOAD_CODES.includes(state.code)) {
    list.push({ kind: "reload", label: t("utubot_view_reload_page") });
  }

  return list;
}

/**
 * The block the state line and the action row speak for: a block in a working phase first (the long one, then the
 * short one) — a working block draws nothing of its own, so this is the only place its state can appear — then a
 * block that offers an action, else the long one, then the short one.
 */
function speakingState(state) {
  const blocks = [state.long, state.short];
  const working = blocks.find((block) => WORKING_PHASES.includes(block?.phase));

  if (working) {
    return working;
  }

  const acting = blocks.find((block) => actionsFor(block).length > 0);

  return acting ?? state.long ?? state.short;
}

/**
 * One click that only a real event may spend: a script of the page cannot drive the panel
 */
function listen(node, handlers, name, argument) {
  node.addEventListener("click", (event) => {
    if (event?.isTrusted === false || typeof handlers?.[name] !== "function") {
      return;
    }

    handlers[name](argument);
  });
}

function copyLong(text, handlers) {
  if (typeof handlers?.onCopy === "function") {
    handlers.onCopy(text);
    return;
  }

  globalThis.navigator?.clipboard?.writeText?.(text)?.catch?.(() => {});
}

function promptButton(prompt, state, handlers) {
  const key = prompt?.key ?? null;
  const label = prompt?.label ?? key ?? "";
  const button = element("button", "prompt", label);

  button.type = "button";

  if (state?.selectedKey != null && key === state.selectedKey) {
    button.className = "prompt selected";
    button.setAttribute("aria-current", "true");
  }

  if (state?.keptKey != null && key === state.keptKey) {
    button.append(element("span", "kept", t("utubot_view_kept")));
    button.setAttribute("aria-label", `${label} ${t("utubot_view_kept")}`);
  }

  listen(button, handlers, "onPrompt", key);

  return button;
}

function textBlock(state, isLong) {
  const body = element("div", "block-body");
  const ready = state?.phase === Phase.READY;
  const text = ready ? state.text ?? "" : "";
  const { lead, rest } = splitLead(text);

  if (ready && !text.trim()) {
    body.append(element("p", "block-words", t("utubot_panel_empty")));
    return body;
  }

  if (lead) {
    body.append(element("p", "block-lead", lead));
  }

  if (rest) {
    body.append(element("p", "block-text", rest));
  }

  const said = blockWords(state, isLong);

  if (said) {
    body.append(element("p", "block-words", said));
  }

  return body;
}

function promptRow(state, handlers) {
  const prompts = state?.prompts ?? [];

  if (!prompts.length) {
    return null;
  }

  const row = element("div", "prompts");

  row.setAttribute("role", "group");
  row.setAttribute("aria-label", t("utubot_view_prompts"));

  for (const prompt of prompts) {
    row.append(promptButton(prompt, state, handlers));
  }

  return row;
}

function block(state, name, isLong, handlers) {
  const card = element("div", `block block-${name}`);

  if (isLong) {
    card.append(element("div", "block-heading", t("utubot_summary")));
  } else if (state?.promptLabel) {
    card.append(element("div", "block-label", state.promptLabel));
  }

  const prompts = isLong ? promptRow(state, handlers) : null;

  if (prompts) {
    card.append(prompts);
  }

  card.append(textBlock(state, isLong));

  if (isLong && state?.phase === Phase.READY) {
    const foot = element("div", "block-foot");
    const copy = element("button", "action action-copy", t("utubot_view_copy"));

    copy.type = "button";
    copy.addEventListener("click", (event) => {
      if (event?.isTrusted === false) {
        return;
      }

      copyLong(state.text ?? "", handlers);
    });
    foot.append(element("div", "block-source", sourceLine(state)), copy);
    card.append(foot);
  }

  return card;
}

function stateLine(state) {
  const text = stateWords(state);

  if (!text) {
    return null;
  }

  const line = element("div", "state-line");

  if (WORKING_PHASES.includes(state?.phase)) {
    const dots = element("span", "dots");

    dots.setAttribute("aria-hidden", "true");
    dots.append(element("span", "dot"), element("span", "dot"), element("span", "dot"));
    line.append(dots);
  }

  line.append(element("span", "state-text", text));

  return line;
}

function actionButton(action, handlers) {
  const button = element("button", `action action-${action.kind}`, action.label);

  button.type = "button";
  listen(button, handlers, HANDLER_OF[action.kind]);

  return button;
}

/**
 * Draws the whole panel body into `root`, replacing what is in it. Returns the root.
 *
 * @param root the element to draw into: the host's body, or the popup's
 * @param viewState `{ short, long }`, two state objects of `panelmodel.js`
 * @param handlers the viewer's way out, called only for a real event
 */
export function render(root, viewState, handlers = {}) {
  const state = viewState ?? {};

  while (root.firstChild) {
    root.removeChild(root.firstChild);
  }

  // A short block that is still working has nothing to draw: the one state line below speaks for it, so no empty
  // block (an empty label above the heading) stands in front of the summary meanwhile
  if (state.short && !WORKING_PHASES.includes(state.short.phase)) {
    root.append(block(state.short, "short", false, handlers));
  }

  if (state.long) {
    root.append(block(state.long, "long", true, handlers));
  }

  const speaking = speakingState(state);

  const line = stateLine(speaking);

  if (line) {
    root.append(line);
  }

  const wanted = actionsFor(speaking);

  if (wanted.length) {
    const actions = element("div", "actions");

    for (const action of wanted) {
      actions.append(actionButton(action, handlers));
    }

    root.append(actions);
  }

  return root;
}