// The Watch along view: pick who watches with you, start, quiet or more, ask, read and hear the remarks, see which
// engine does each job. All text goes in through `h()` (textContent), never as markup.

import { ApiError, api, session } from "../api.js";
import { clear, h, icon, mount } from "../dom.js";
import { createOnsetTracker } from "./onset.js";
import { hasVoice, playback, speak, spoke, stopSpeaking } from "./bridge.js";
import { addHeld, dismissHeld, heldSpeechPlan, ignoredNotice, isHeld } from "./logic.js";
import { heldCards } from "./held.js";
import {
  DEPTHS,
  FRAME_CHOICES,
  FOLLOW_DEFAULT_LABEL,
  HELD_LABEL,
  QUIET_SECONDS,
  ROLE_LABELS,
  STRATEGIES,
  TRAIT_KEYS,
  budgetShare,
  budgetText,
  classMark,
  clockText,
  confirmText,
  depthText,
  dropText,
  emptyForm,
  feedbackChoices,
  feedbackToast,
  formErrors,
  followingText,
  formFromPersona,
  mergeItems,
  moneyText,
  msText,
  percentText,
  gateText,
  heardText,
  rulesText,
  NO_GAP_MODES,
  noGapLabel,
  personaFromForm,
  personaHeader,
  playingSubject,
  playPlan,
  prewatchShare,
  reloadNotice,
  splitItems,
  stateLabel,
  strategyText,
  tokensText,
  versionLine,
} from "./watchlogic.js";

const LONG_POLL_MS = 25_000;
const RETRY_MS = 3_000;
const STATUS_MS = 10_000;
const TOAST_MS = 2_400;
const WATCH_API = "/v1/me/watch";
const HOLD_POLL_MS = 300;

// A progress bar; the width goes through the CSS object model (the page's policy has no inline style).
function bar(share, thin) {
  const fill = h("span", { class: "fill" });
  if (fill.style && fill.style.setProperty) fill.style.setProperty("--p", String(share));
  return h("span", { class: "bar" + (thin ? " thin" : "") }, fill);
}

// `canPlay` says whether the phone may make a sound now (false while the user records or waits for the transcript).
// `voiceControls` gives the page's mic (the same turn logic as the ask bar); the ask bar is hidden in this view.
export function createWatchAlong({ getTv, getDevice = () => (getTv() || {}).device, toast, notice = toast, back, changed, spoken = () => {}, canPlay = () => true, voiceControls = () => null }) {
  const state = {
    entered: false,
    enabled: false,
    held: [],
    personas: [],
    voices: [],
    voiceOn: false,
    pick: null,
    options: { depth: "", strategy: "", frame_s: 0 },
    settings: { depth: "glance", strategy: "auto", frame_s: 30 },
    session: null,
    items: [],
    after: 0,
    rev: undefined,
    primed: false,
    roles: null,
    form: null,
    formErrors: [],
    versions: [],
    draft: null,
    heldOpen: false,
    soundBlocked: false,
    loop: 0,
    looping: null,
    timer: null,
    busy: false,
    error: "",
  };
  const audio = new Audio();
  playback.track(audio, "watch");
  let duck = 1;
  const queue = [];
  let holdTimer = null;
  let playing = null;
  const root = h("div", { class: "wa" });
  const askField = h("textarea", { class: "field", rows: 1, placeholder: "Ask them something", "aria-label": "Ask the persona", enterkeyhint: "send", autocomplete: "off" });
  const typed = createOnsetTracker();
  askField.addEventListener("input", () => typed.typing(askField.value));
  askField.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendAsk();
    }
  });

  // A running session reports on its own TV (`tv`, `video`): the strip may show another one by now. Before a session starts,
  // the TV it would start on is the one the strip shows.
  const playingVideo = () => {
    const live = state.session;
    if (live) return !!(live.tv && live.video && live.video.id);
    return !!playingSubject(getTv()?.state);
  };

  // ---- calls -------------------------------------------------------------------------------------------------

  async function guarded(work, fallback) {
    try {
      return await work();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return undefined;
      const message = err instanceof ApiError ? err.message : "The server is not reachable";
      toast(message || fallback);
      return undefined;
    }
  }

  async function loadPersonas() {
    const reply = await api("/v1/me/personas");
    state.personas = reply.items;
    state.voices = reply.voices;
    if (!state.pick || !state.personas.some((p) => p.id === state.pick)) state.pick = state.personas.length ? state.personas[0].id : null;
  }

  async function loadStatus() {
    const reply = await api(WATCH_API);
    state.enabled = reply.enabled !== false;
    if (!state.enabled) return;
    const before = state.session && state.session.id;
    state.session = reply.session;
    state.settings = reply.settings || state.settings;
    if ((state.session && state.session.id) !== before) resetThread();
  }

  async function loadRoles() {
    try {
      state.roles = await api(WATCH_API + "/roles");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      state.roles = null;
    }
  }

  async function loadVoiceFlag() {
    try {
      state.voiceOn = !!(await api("/v1/me/voices")).available;
    } catch {
      state.voiceOn = false;
    }
  }

  function resetThread() {
    state.items = [];
    state.after = 0;
    state.rev = undefined;
    state.primed = false;
    queue.length = 0;
    stopAudio();
  }

  // ---- the event loop: remarks and answers as they come ----------------------------------------------------

  async function eventLoop(mine) {
    while (mine === state.loop && state.session) {
      let reply;
      try {
        const query = { after: state.after, wait_ms: LONG_POLL_MS };
        if (state.rev !== undefined) query.have = state.rev;
        reply = await api(WATCH_API + "/events", { query });
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return;
        await sleep(RETRY_MS);
        continue;
      }
      if (mine !== state.loop) return;
      state.rev = reply.rev;
      state.session = reply.session;
      if (!reply.session) {
        state.looping = null;
        render();
        return;
      }
      if (reply.items.length) {
        const fresh = state.primed ? reply.items : [];
        state.items = mergeItems(state.items, reply.items);
        state.after = reply.last;
        for (const item of fresh) enqueue(item);
      }
      state.primed = true;
      render();
    }
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function startLoop() {
    state.loop += 1;
    state.looping = state.session ? state.session.id : null;
    if (state.session) eventLoop(state.loop);
  }

  function startTimer() {
    stopTimer();
    state.timer = setInterval(async () => {
      if (!state.entered || state.form) return;
      await guarded(async () => {
        await loadStatus();
        await loadRoles();
      });
      if (!state.form) render();
    }, STATUS_MS);
  }

  function stopTimer() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }

  // ---- speech ------------------------------------------------------------------------------------------------

  function enqueue(item) {
    const plan = playPlan(item, hasVoice());
    if (plan === "none") return;
    queue.push({ id: item.id, plan, text: item.text, priority: item.kind === "answer", at: Date.now() });
    queue.sort((a, b) => Number(b.priority) - Number(a.priority));
    if (!playing) playNext();
  }

  // A remark that is ready while the user has the turn waits; one that waited too long is only shown as text.
  function hold() {
    if (holdTimer) return;
    holdTimer = setTimeout(() => {
      holdTimer = null;
      if (!playing) playNext();
    }, HOLD_POLL_MS);
  }

  function playNext() {
    while (queue.length && heldSpeechPlan(Date.now() - queue[0].at) === "text") queue.shift();
    if (queue.length && !canPlay()) {
      hold();
      return;
    }
    const next = queue.shift();
    playing = next || null;
    if (!next) return;
    if (next.plan === "native") {
      speak(next.text);
      spoken(next.text);
      playing = null;
      playNext();
      return;
    }
    audio.src = `${WATCH_API}/utterances/${encodeURIComponent(next.id)}/speech`;
    audio.volume = duck;
    spoke(next.text);
    playback.start("watch");
    audio.play().then(
      () => {
        state.soundBlocked = false;
        spoken(next.text);
      },
      (err) => {
        playback.end("watch");
        if (err && err.name === "NotAllowedError") {
          state.soundBlocked = true;
          queue.unshift(next);
          playing = null;
          render();
        } else playNext();
      },
    );
  }

  audio.addEventListener("ended", () => {
    playing = null;
    playNext();
  });
  audio.addEventListener("error", () => {
    playing = null;
    playNext();
  });

  function stopAudio() {
    queue.length = 0;
    playing = null;
    if (holdTimer) clearTimeout(holdTimer);
    holdTimer = null;
    audio.pause();
    playback.end("watch");
    stopSpeaking();
  }

  // The user has the turn: stop the sound now, keep what waits (it plays after the turn or shows as text).
  function pauseSound() {
    if (playing) queue.unshift(playing);
    playing = null;
    audio.pause();
    playback.end("watch");
    stopSpeaking();
    if (queue.length) hold();
  }

  function allowSound() {
    state.soundBlocked = false;
    if (!playing) playNext();
    render();
  }

  // ---- actions -----------------------------------------------------------------------------------------------

  async function begin() {
    const persona = state.personas.find((p) => p.id === state.pick);
    if (!persona || state.busy) return;
    state.busy = true;
    render();
    const body = { persona: persona.id };
    const device = getDevice();
    if (device) body.device = device;
    for (const key of ["depth", "strategy"]) if (state.options[key]) body[key] = state.options[key];
    if (state.options.frame_s) body.frame_s = state.options.frame_s;
    const view = await guarded(() => api(WATCH_API, { method: "POST", body }), "Could not start");
    state.busy = false;
    if (view) {
      state.session = view;
      resetThread();
      await guarded(loadRoles);
      startLoop();
    }
    render();
  }

  async function finish() {
    await guarded(() => api(WATCH_API, { method: "DELETE" }));
    state.session = null;
    state.loop += 1;
    state.looping = null;
    stopAudio();
    render();
  }

  async function change(patch, message) {
    const view = await guarded(() => api(WATCH_API, { method: "PUT", body: patch }));
    if (view) {
      state.session = view;
      if (message) toast(message);
    }
    render();
  }

  function quiet() {
    if (!state.session) return;
    if (state.session.state === "quiet") return change({ state: "watching" }, "Back to watching");
    stopAudio();
    return change({ state: "quiet", quiet_s: QUIET_SECONDS }, "Quiet for ten minutes");
  }

  const more = () => change({ talk: "more" }, "Talking more");
  const less = () => change({ talk: "less" }, "Talking less");

  async function sendAsk(text, onset = {}) {
    const value = String(text === undefined ? askField.value : text).trim();
    if (!value || !state.session) return;
    if (text === undefined) onset = typed.take({ fromVoice: false }) || {};
    askField.value = "";
    const reply = await guarded(() => api(WATCH_API + "/ask", { method: "POST", body: { text: value, source: text === undefined ? "text" : "voice", ...onset } }));
    if (isHeld(reply)) {
      holdAsk(value, reply.reason);
      return;
    }
    if (reply && reply.command) {
      await loadStatus().catch(() => {});
      render();
    }
  }

  // A voice question the intent gate held: a card here, nothing spoken, the view stays where it is.
  function holdAsk(text, reason) {
    state.held = addHeld(state.held, text, Date.now());
    notice(ignoredNotice(text, reason));
    render();
  }

  async function askAnyway(card) {
    state.held = dismissHeld(state.held, card.id);
    await sendForced(card.text);
  }

  async function sendForced(text) {
    const reply = await guarded(() => api(WATCH_API + "/ask", { method: "POST", body: { text, source: "voice", force: true } }));
    if (reply && reply.command) await loadStatus().catch(() => {});
    render();
  }

  function dismissHeldCard(card) {
    state.held = dismissHeld(state.held, card.id);
    render();
  }

  async function feedback(item, value) {
    const ok = await guarded(() => api(`${WATCH_API}/utterances/${encodeURIComponent(item.id)}`, { method: "PUT", body: { feedback: value } }));
    if (ok) {
      item.feedback = value;
      toast(feedbackToast(value));
      render();
    }
  }

  async function applyRole() {
    const d = state.draft;
    if (!d) return;
    const view = await guarded(() => api(`${WATCH_API}/roles/${encodeURIComponent(d.role)}`, { method: "PUT", body: { alias: d.alias, scope: d.scope, confirm: true } }));
    state.draft = null;
    if (view) {
      state.roles = view;
      toast("Engine changed");
    }
    render();
  }

  async function measure() {
    const reply = await guarded(() => api(WATCH_API + "/probe", { method: "POST" }));
    if (reply) toast("Measuring " + reply.alias);
  }

  // ---- the persona form --------------------------------------------------------------------------------------

  async function editPersona(persona) {
    state.form = persona ? formFromPersona(persona) : emptyForm(state.voices);
    state.formErrors = [];
    state.versions = [];
    render();
    if (persona) {
      const reply = await guarded(() => api(`/v1/me/personas/${encodeURIComponent(persona.id)}/versions`));
      if (reply && state.form && state.form.id === persona.id) {
        state.versions = reply.items;
        render();
      }
    }
  }

  async function savePersona() {
    const form = state.form;
    state.formErrors = formErrors(form);
    if (state.formErrors.length) return render();
    const body = personaFromForm(form);
    const path = form.id ? `/v1/me/personas/${encodeURIComponent(form.id)}` : "/v1/me/personas";
    try {
      const saved = await api(path, { method: form.id ? "PUT" : "POST", body });
      state.form = null;
      await loadPersonas();
      state.pick = saved.id;
      toast("Saved");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      state.formErrors = [err instanceof ApiError ? err.message : "The server is not reachable"];
    }
    render();
  }

  async function restoreVersion(version) {
    const saved = await guarded(() => api(`/v1/me/personas/${encodeURIComponent(state.form.id)}/versions/${version}/restore`, { method: "POST" }));
    if (saved) {
      await loadPersonas();
      state.form = formFromPersona(saved);
      const reply = await guarded(() => api(`/v1/me/personas/${encodeURIComponent(saved.id)}/versions`));
      state.versions = reply ? reply.items : [];
      toast("Went back to version " + version);
    }
    render();
  }

  async function archivePersona() {
    const id = state.form.id;
    await guarded(() => api(`/v1/me/personas/${encodeURIComponent(id)}`, { method: "DELETE" }));
    state.form = null;
    await guarded(loadPersonas);
    render();
  }

  // ---- views -------------------------------------------------------------------------------------------------

  function seg(options, current, onPick, label) {
    return h(
      "div",
      { class: "toggle wide", role: "group", "aria-label": label },
      options.map((o) => h("button", { type: "button", class: "seg" + (o.id === current ? " on" : ""), "aria-pressed": String(o.id === current), title: o.hint, onclick: () => onPick(o.id) }, o.label)),
    );
  }

  function personaCard(p) {
    const picked = p.id === state.pick;
    return h(
      "div",
      { class: "persona" + (picked ? " on" : ""), role: "group" },
      h(
        "button",
        { type: "button", class: "persona-pick", "aria-pressed": String(picked), onclick: () => ((state.pick = p.id), render()) },
        h("span", { class: "avatar", text: p.name.slice(0, 1).toUpperCase() }),
        h("strong", { text: p.name }),
        h("span", { class: "muted clamp", text: p.description || p.category }),
        h("span", { class: "meta" }, p.category ? h("span", { class: "pill", text: p.category }) : null, p.voice_id ? h("span", { class: "muted", text: p.voice_id }) : null),
      ),
      h("button", { type: "button", class: "mini", "aria-label": "Edit " + p.name, onclick: () => editPersona(p) }, icon("edit")),
    );
  }

  function pickerView() {
    const persona = state.personas.find((p) => p.id === state.pick);
    const depth = state.options.depth || (persona && persona.depth) || state.settings.depth;
    const strategy = state.options.strategy || (persona && persona.strategy) || "auto";
    const frames = state.options.frame_s || (persona && persona.frame_s) || state.settings.frame_s;
    const waiting = !playingVideo();
    return h(
      "section",
      { class: "wa-card rise" },
      h("h2", { text: "Who should watch with you?" }),
      h(
        "div",
        { class: "personas" },
        state.personas.map(personaCard),
        h("button", { type: "button", class: "persona new", onclick: () => editPersona(null) }, icon("plus"), h("strong", { text: "New persona" }), h("span", { class: "muted", text: "Prompt, traits, voice" })),
      ),
      h("div", { class: "field-row" }, h("span", { class: "label", text: "How closely" }), seg(DEPTHS, depth, (id) => ((state.options.depth = id), render()), "Depth")),
      depth === "glance"
        ? h(
            "div",
            { class: "field-row" },
            h("span", { class: "label", text: "A picture about every" }),
            h("div", { class: "toggle wide", role: "group", "aria-label": "Picture interval" }, FRAME_CHOICES.map((s) => h("button", { type: "button", class: "seg" + (s === frames ? " on" : ""), onclick: () => ((state.options.frame_s = s), render()) }, s >= 60 ? s / 60 + " min" : s + " s"))),
          )
        : null,
      h("div", { class: "field-row" }, h("span", { class: "label", text: "How it keeps up" }), seg(STRATEGIES, strategy, (id) => ((state.options.strategy = id), render()), "Strategy")),
      h("button", { type: "button", class: "btn big", disabled: !persona || state.busy, onclick: begin }, icon("eye"), persona ? `Watch along with ${persona.name}` : "Pick a persona"),
      waiting ? h("p", { class: "muted small", text: "Nothing is playing on the TV yet. The persona starts when something plays on it." }) : null,
      state.error ? h("p", { class: "muted small", text: state.error }) : null,
    );
  }

  function sessionView() {
    const s = state.session;
    const quietNow = s.state === "quiet";
    return h(
      "section",
      { class: "wa-card rise" },
      h(
        "div",
        { class: "wa-head" },
        h("span", { class: "avatar", text: s.persona.name.slice(0, 1).toUpperCase() }),
        h("div", { class: "wa-who" }, h("strong", { text: personaHeader(s) }), h("span", { class: "muted", text: stateLabel(s, playingVideo()) }), s.video && s.video.title ? h("span", { class: "muted small", text: followingText(s.video.title, s.video.position_s) }) : null, s.note && s.note !== heardText(s) ? h("span", { class: "muted small", text: s.note }) : null),
        h("button", { type: "button", class: "mini danger", "aria-label": "Stop watching along", onclick: finish }, icon("close")),
      ),
      reloadNotice(s) ? h("p", { class: "muted small", text: reloadNotice(s) }) : null,
      heardText(s) ? h("p", { class: "muted small", text: heardText(s) }) : null,
      gateText(s) ? h("p", { class: "muted small", text: gateText(s) }) : null,
      rulesText(s) ? h("p", { class: "muted small", text: rulesText(s) }) : null,
      h(
        "div",
        { class: "wa-controls" },
        h("button", { type: "button", class: "ctl" + (quietNow ? " on" : ""), "aria-pressed": String(quietNow), onclick: quiet }, icon("moon"), quietNow ? "Quiet · tap to resume" : "Quiet"),
        h("button", { type: "button", class: "ctl", onclick: less }, "Less"),
        h("button", { type: "button", class: "ctl", onclick: more }, icon("plus"), "More"),
      ),
      h("div", { class: "field-row" }, h("span", { class: "label", text: "Depth" }), seg(DEPTHS, s.depth.setting, (id) => change({ depth: id }), "Depth")),
      s.depth.setting === "glance"
        ? h("div", { class: "field-row" }, h("span", { class: "label", text: "Picture every" }), h("div", { class: "toggle wide", role: "group", "aria-label": "Picture interval" }, FRAME_CHOICES.map((f) => h("button", { type: "button", class: "seg" + (f === s.depth.frame_s ? " on" : ""), onclick: () => change({ frame_s: f }) }, f >= 60 ? f / 60 + " min" : f + " s"))))
        : null,
      h("p", { class: "muted small", text: depthText(s) }),
      h("div", { class: "field-row" }, h("span", { class: "label", text: "Keeping up" }), seg(STRATEGIES, s.strategy.setting, (id) => change({ strategy: id }), "Strategy")),
      h("p", { class: "muted small", text: strategyText(s) + (s.strategy.why ? ". " + s.strategy.why : "") }),
      s.strategy.used === "prewatch" && s.prewatch ? bar(prewatchShare(s), true) : null,
      state.soundBlocked ? h("button", { type: "button", class: "btn", onclick: allowSound }, icon("sound"), "Tap to allow sound") : null,
      !s.speech ? h("p", { class: "muted small", text: "The server has no voice on: remarks are read out by this phone when it can." }) : null,
    );
  }

  function itemView(item) {
    if (item.role === "viewer") return h("li", { class: "bubble you rise" }, h("span", { text: item.text }));
    const meta = [h("time", { class: "muted", text: clockText(item.position_s) })];
    const note = dropText(item);
    if (note) meta.push(h("span", { class: "pill", text: note }));
    if (item.kind === "research") meta.push(h("span", { class: "pill accurate", text: "Checked" }));
    const hear = playPlan(item, hasVoice());
    const actions = [];
    if (hear === "audio") actions.push(h("button", { type: "button", class: "mini", "aria-label": "Play again", onclick: () => (canPlay() ? ((queue.unshift({ id: item.id, plan: "audio", text: item.text, at: Date.now() })), !playing && playNext()) : null) }, icon("play")));
    if (item.kind === "remark" && item.state !== "dropped" && !item.feedback) {
      for (const choice of feedbackChoices()) {
        actions.push(h("button", { type: "button", class: "mini text", onclick: () => feedback(item, choice.value) }, choice.label));
      }
    }
    if (item.research_task_id) actions.push(h("a", { class: "mini text", href: `#/r/${encodeURIComponent(item.research_task_id)}` }, "Sources"));
    return h("li", { class: "bubble them rise" + (item.state === "dropped" ? " held" : "") }, h("span", { class: "said", text: item.text }), h("div", { class: "meta" }, meta, actions));
  }

  function threadView() {
    if (!state.session && !state.items.length) return null;
    const { thread, held } = splitItems(state.items);
    return h(
      "section",
      { class: "wa-card" },
      h("h2", { text: "Conversation" }),
      thread.length ? h("ul", { class: "thread-list" }, thread.map(itemView)) : h("p", { class: "muted", text: state.session ? "Quiet so far. They speak up when something is worth saying, and you can ask them anything." : "No remarks yet." }),
      held.length
        ? h(
            "div",
            { class: "held-box" },
            h("button", { type: "button", class: "linklike", "aria-expanded": String(state.heldOpen), onclick: () => ((state.heldOpen = !state.heldOpen), render()) }, icon(state.heldOpen ? "up" : "chevron"), `${HELD_LABEL} (${held.length})`),
            state.heldOpen ? h("ul", { class: "thread-list" }, held.map(itemView)) : null,
          )
        : null,
    );
  }

  function askView() {
    return h(
      "section",
      { class: "wa-ask" },
      voiceControls() ? voiceControls().row : null,
      h(
        "div",
        { class: "wa-compose" },
        askField,
        voiceControls() ? voiceControls().mic : null,
        h("button", { type: "button", class: "send", "aria-label": "Ask", onclick: () => sendAsk() }, icon("chevron")),
      ),
    );
  }

  function roleRow(r) {
    const mark = classMark(r.class);
    const editing = state.draft && state.draft.role === r.role;
    return h(
      "li",
      { class: "role" },
      h("div", { class: "role-head" }, h("strong", { text: ROLE_LABELS[r.role] || r.role }), h("span", { class: "alias", text: r.alias }), h("span", { class: "pill" + (mark.cloud ? " cloud" : ""), text: mark.text })),
      h(
        "dl",
        { class: "stats" },
        stat("Calls", String(r.calls)),
        stat("Median", msText(r.median_ms)),
        stat("p90", msText(r.p90_ms)),
        stat("First token", msText(r.ttft_ms)),
        stat("Queue", msText(r.queue_ms)),
        stat("Cached", percentText(r.cache_share)),
        stat("Tokens", tokensText(r.tokens)),
        stat("Cost / h", moneyText(r.cost_hour)),
      ),
      r.probe ? h("p", { class: "muted small", text: r.probe.cache_capable ? "Remembers prompts" : "Does not remember prompts" }) : null,
      editing ? roleDraftView(r) : h("button", { type: "button", class: "linklike", onclick: () => ((state.draft = { role: r.role, alias: r.alias, scope: "session", confirm: false }), render()) }, icon("refresh"), "Change model"),
    );
  }

  const stat = (label, value) => h("div", { class: "stat" }, h("dt", { text: label }), h("dd", { text: value }));

  function roleDraftView(r) {
    const d = state.draft;
    const input = h("input", { class: "field small-field", type: "text", value: d.alias, "aria-label": "Model name for " + r.role, autocomplete: "off", spellcheck: "false" });
    input.addEventListener("input", () => (d.alias = input.value.trim()));
    const scope = h("select", { class: "field small-field", "aria-label": "Apply to" }, [
      h("option", { value: "session", selected: d.scope === "session" }, "This session"),
      h("option", { value: "persona", selected: d.scope === "persona" }, "This persona"),
    ]);
    scope.addEventListener("change", () => (d.scope = scope.value));
    if (d.confirm) {
      return h("div", { class: "confirm" }, h("p", { text: confirmText(d.role, d.alias, d.scope) }), h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: applyRole }, "Confirm"), h("button", { type: "button", class: "linklike", onclick: () => ((state.draft = null), render()) }, "Cancel")));
    }
    return h("div", { class: "draft" }, input, scope, h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: () => ((d.confirm = true), render()) }, "Switch"), h("button", { type: "button", class: "linklike", onclick: () => ((state.draft = null), render()) }, "Cancel")), h("p", { class: "muted small", text: "Local models only: a cloud model is refused." }));
  }

  function enginesView() {
    const roles = state.roles;
    if (!roles) return null;
    const share = budgetShare(roles.budget);
    return h(
      "section",
      { class: "wa-card" },
      h("h2", { text: "Engines" }),
      h("div", { class: "budget" }, bar(share, false), h("span", { class: "muted small", text: budgetText(roles.budget) })),
      h("ul", { class: "roles" }, roles.roles.map(roleRow)),
      h("p", { class: "muted small", text: roles.tts.available ? "Voice: the server speaks (" + (roles.tts.model || "built-in") + ")" : "Voice: this phone reads remarks out" }),
      h("button", { type: "button", class: "linklike", onclick: measure }, icon("refresh"), "Measure prompt memory of the talking model"),
    );
  }

  function field(label, control, hint) {
    return h("label", { class: "form-row" }, h("span", { class: "label", text: label }), control, hint ? h("span", { class: "muted small", text: hint }) : null);
  }

  function formView() {
    const f = state.form;
    const text = (key, props = {}) => {
      const el = h("input", { class: "field", type: "text", value: f[key], ...props });
      el.addEventListener("input", () => (f[key] = el.value));
      return el;
    };
    const number = (key, min, max) => {
      const el = h("input", { class: "field", type: "number", value: f[key], min, max });
      el.addEventListener("input", () => (f[key] = el.value === "" ? "" : Number(el.value)));
      return el;
    };
    const area = h("textarea", { class: "field tall", rows: 5, value: f.system_prompt, "aria-label": "What the persona is like" });
    area.addEventListener("input", () => (f.system_prompt = area.value));
    const slider = (get, set) => {
      const out = h("span", { class: "muted small", text: String(get()) });
      const el = h("input", { type: "range", min: 0, max: 100, step: 5, value: get(), class: "range" });
      el.addEventListener("input", () => {
        set(Number(el.value));
        out.textContent = el.value;
      });
      return h("div", { class: "range-row" }, el, out);
    };
    const voice = h("select", { class: "field", "aria-label": "Voice" }, [h("option", { value: "" }, "Default voice"), ...state.voices.map((v) => h("option", { value: v, selected: v === f.voice_id }, v))]);
    voice.addEventListener("change", () => (f.voice_id = voice.value));
    let previewAudio = null;
    const hearBtn = h("button", { type: "button", class: "btn small", disabled: !state.voiceOn, title: state.voiceOn ? "" : "The server has no voice on" }, "Hear it");
    hearBtn.addEventListener("click", async () => {
      if (!state.voiceOn) return;
      const vid = voice.value || (state.voices.length ? state.voices[0] : "");
      if (!vid) return;
      try {
        const res = await fetch("/v1/me/voices/" + encodeURIComponent(vid) + "/preview", { method: "POST", credentials: "same-origin", headers: session.csrf ? { "X-CSRF-Token": session.csrf } : {} });
        if (!res.ok) return;
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        if (previewAudio) { previewAudio.pause(); URL.revokeObjectURL(previewAudio.src); }
        previewAudio = new Audio(url);
        previewAudio.addEventListener("ended", () => URL.revokeObjectURL(url));
        await previewAudio.play();
      } catch { /* ignore */ }
    });
    const choice = (key, options, label) => {
      const el = h("select", { class: "field", "aria-label": label }, [h("option", { value: "" }, FOLLOW_DEFAULT_LABEL), ...options.map((o) => h("option", { value: o.id, selected: o.id === f[key] }, o.label))]);
      el.addEventListener("change", () => (f[key] = el.value));
      return el;
    };
    const noGapChoice = () => {
      const el = h("select", { class: "field", "aria-label": noGapLabel() }, NO_GAP_MODES.map((o) => h("option", { value: o.id, selected: o.id === f.no_gap_mode }, o.label)));
      el.addEventListener("change", () => (f.no_gap_mode = el.value));
      return el;
    };
    const fact = h("input", { type: "checkbox", checked: f.fact_check, "aria-label": "Fact-check claims" });
    fact.addEventListener("change", () => (f.fact_check = fact.checked));
    return h(
      "section",
      { class: "wa-card wa-form rise" },
      h("div", { class: "doc-bar inline" }, h("button", { class: "back", type: "button", onclick: () => ((state.form = null), render()) }, icon("back"), h("span", { text: "Back" })), h("strong", { text: f.id ? "Edit " + f.name : "New persona" })),
      state.formErrors.length ? h("div", { class: "fail" }, state.formErrors.map((e) => h("p", { text: e }))) : null,
      field("Name", text("name", { maxlength: 40 })),
      field("Kind", text("category", { maxlength: 30, placeholder: "friend, critic, coach" })),
      field("In a line", text("description", { maxlength: 200 })),
      field("What they are like", area, "Voice, manner, what they care about. They never say what happens later in the video."),
      h("div", { class: "form-group" }, h("h3", { text: "Manner" }), TRAIT_KEYS.map(([key, label]) => field(label, slider(() => f.traits[key], (v) => (f.traits[key] = v))))),
      field("Knows about", text("expertise", { placeholder: "film, science" }), "Up to five, comma separated"),
      field("Phrases", text("catchphrases", { placeholder: "Well, well; Now then" }), "Up to five, separated by semicolons"),
      field("Voice", h("div", { class: "inline-field" }, voice, hearBtn)),
      field("How much they talk", slider(() => f.talkativeness, (v) => (f.talkativeness = v)), "Low: only the best remarks"),
      field("Pause between remarks (s)", number("cooldown_s", 0, 3600)),
      h("div", { class: "form-group" }, h("h3", { text: "Web checks" }), field("Checks a hour", number("per_hour", 0, 60), "0 keeps them offline"), h("label", { class: "check" }, fact, h("span", { text: "Fact-check claims they hear" }))),
      field("How closely", choice("depth", DEPTHS, "Depth")),
      field("How it keeps up", choice("strategy", STRATEGIES, "Strategy")),
      field(noGapLabel(), noGapChoice(), "Used only when the captions are known but no quiet gap is found"),
      field("Language", text("language", { maxlength: 12 }), "A code such as en"),
      h("div", { class: "row end" }, f.id ? h("button", { type: "button", class: "linklike danger", onclick: archivePersona }, icon("trash"), "Remove") : null, h("button", { type: "button", class: "btn", onclick: savePersona }, icon("check"), "Save")),
      state.versions.length > 1
        ? h("div", { class: "form-group" }, h("h3", { text: "Earlier versions" }), h("ul", { class: "versions" }, state.versions.slice(1).map((v) => h("li", null, h("span", { class: "muted", text: versionLine(v) }), h("button", { type: "button", class: "linklike", onclick: () => restoreVersion(v.version) }, "Restore")))))
        : null,
    );
  }

  function render() {
    if (changed) changed();
    if (!state.entered) return;
    if (!state.enabled) {
      mount(root, h("section", { class: "wa-card" }, h("h2", { text: "Watch along is off" }), h("p", { class: "muted", text: "Ask the owner of this server to switch it on." })));
      return;
    }
    if (state.form) {
      mount(root, formView());
      return;
    }
    mount(
      root,
      h("div", { class: "doc-bar inline" }, h("button", { class: "back", type: "button", "aria-label": "Back", onclick: back }, icon("back"), h("span", { text: "Back" })), h("strong", { text: "Watch along" })),
      state.session ? sessionView() : pickerView(),
      state.session ? askView() : null,
      heldCards(state.held, { now: Date.now(), onAsk: askAnyway, onDismiss: dismissHeldCard }),
      threadView(),
      enginesView(),
    );
  }

  // ---- the controller the page uses --------------------------------------------------------------------------

  async function boot() {
    try {
      await loadStatus();
      if (state.enabled) {
        await loadPersonas();
        await loadVoiceFlag();
        if (state.session && state.looping !== state.session.id) startLoop();
      }
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) state.error = "Could not load Watch along";
    }
  }

  return {
    root,
    boot,
    async enter() {
      state.entered = true;
      render();
      await guarded(async () => {
        await loadStatus();
        if (state.enabled) {
          await loadPersonas();
          await loadRoles();
          await loadVoiceFlag();
          if (state.session && state.looping !== state.session.id) startLoop();
        }
      });
      startTimer();
      render();
    },
    leave() {
      state.entered = false;
      state.form = null;
      stopTimer();
      clear(root);
    },
    active: () => !!state.session,
    // Best effort when the page goes away: end the session so it does not keep the engines busy for nobody.
    endOnLeave() {
      if (!state.session || typeof fetch !== "function") return;
      try {
        fetch(WATCH_API, { method: "DELETE", keepalive: true, credentials: "same-origin", headers: session.csrf ? { "X-CSRF-Token": session.csrf } : {} });
      } catch {
        // nothing more can be done while the page is closing
      }
    },
    ask: (text, onset) => sendAsk(text, onset),
    heldAsk: holdAsk,
    // The shell lowers the remark audio while it listens for a barge-in; 1 restores it.
    setDuck(level) {
      duck = level;
      audio.volume = level;
    },
    silence: stopAudio,
    pause: pauseSound,
    render,
    state,
    quiet,
    more,
    less,
  };
}
