import { ApiError, api, loadSession } from "../api.js";
import { fmtAgo } from "../components.js";
import { clear, h, icon, mount } from "../dom.js";
import { applyTheme } from "../theme.js";
import { currentVoiceState, hasVoice, install, speak, startVoice, stopSpeaking } from "./bridge.js";
import { linksOf, renderBlocks } from "./blocks.js";
import { ACCURATE, QUICK, clock, mayReload, modeToSend, onScreenTitle, progress, stateLine, stepLabel, suggestions } from "./logic.js";

const LONG_POLL_MS = 25_000;
const RETRY_MS = 3_000;
const FRAME_STEP_S = 5;
const HISTORY_LIMIT = 20;
const VOICE_TEXT = { listening: "Listening", recording: "Listening", transcribing: "Transcribing", asking: "Asking", speaking: "Speaking", error: "Voice error" };

const strip = document.getElementById("strip");
const stage = document.getElementById("stage");
const askbar = document.getElementById("askbar");

const app = {
  tv: null,
  toggle: ACCURATE,
  current: null,
  history: [],
  voice: "idle",
  signedOut: false,
  token: 0,
  frameKey: "",
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// ---- session -------------------------------------------------------------------------------------

function onSignedOut() {
  if (app.signedOut) return;
  app.signedOut = true;
  let allowed = false;
  try {
    allowed = mayReload(window.sessionStorage, Date.now());
  } catch {
    allowed = false;
  }
  if (allowed) {
    location.reload();
    return;
  }
  renderStage();
}

window.addEventListener("utubot:signed-out", onSignedOut);

// ---- TV strip ------------------------------------------------------------------------------------

function frameSrc(tv) {
  const state = tv && tv.state;
  if (!state) return null;
  const key = [tv.device, state.video_id || (state.focused && state.focused.video_id) || state.screen, Math.floor((state.position_s || 0) / FRAME_STEP_S)].join("|");
  return { key, url: "/v1/me/screen/frame?device=" + encodeURIComponent(tv.device) + "&r=" + encodeURIComponent(key) };
}

function renderStrip() {
  const state = app.tv && app.tv.state;
  const frame = frameSrc(app.tv);
  const hasPicture = !!(state && (state.video_id || (state.film && state.film.name) || (state.focused && state.focused.video_id)));
  let thumb = strip.querySelector(".thumb");
  if (!thumb) {
    const img = h("img", { class: "frame", alt: "", decoding: "async", referrerpolicy: "no-referrer" });
    img.addEventListener("error", () => thumb.classList.add("nopic"));
    img.addEventListener("load", () => thumb.classList.remove("nopic"));
    thumb = h("div", { class: "thumb nopic" }, img, h("span", { class: "bar" }, h("span", { class: "fill" })));
    strip.appendChild(thumb);
    strip.appendChild(h("div", { class: "now" }, h("span", { class: "eyebrow", text: "Now on TV" }), h("strong", { class: "now-title" }), h("span", { class: "now-line" })));
  }
  const img = thumb.querySelector("img");
  if (frame && hasPicture && frame.key !== app.frameKey) {
    app.frameKey = frame.key;
    img.setAttribute("src", frame.url);
  } else if (!hasPicture) {
    app.frameKey = "";
    thumb.classList.add("nopic");
  }
  const fill = thumb.querySelector(".fill");
  const fraction = progress(state);
  if (fill.style && fill.style.setProperty) fill.style.setProperty("--p", String(fraction));
  strip.classList.toggle("idle", !state);
  strip.classList.toggle("paused", !!(state && state.paused));
  strip.querySelector(".now-title").textContent = onScreenTitle(state) || (app.tv ? "Nothing playing" : "Waiting for the TV");
  strip.querySelector(".now-line").textContent = stateLine(state);
}

async function screenLoop() {
  let have;
  while (!app.signedOut) {
    try {
      const query = { wait_ms: LONG_POLL_MS };
      if (have !== undefined) query.have = have;
      const reply = await api("/v1/me/screen", { query });
      app.tv = reply.state ? reply : null;
      have = reply.rev;
      renderStrip();
      renderChips();
      if (!app.current) renderStage();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      await sleep(RETRY_MS);
    }
  }
}

// ---- asking --------------------------------------------------------------------------------------

async function ask(question, mode = "auto", fromVoice = false) {
  const text = String(question || "").trim();
  if (app.signedOut) return;
  let accepted;
  try {
    accepted = await api("/v1/me/research", { method: "POST", body: { question: text, mode, device: app.tv ? app.tv.device : undefined } });
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return;
    app.current = { id: null, question: text || "What am I seeing?", mode: "accurate", status: "failed", error: err.message, steps: [], answer: null, speak: false };
    renderStage();
    return;
  }
  app.current = { id: accepted.id, question: text || "What am I seeing?", mode: accepted.mode, status: accepted.status, steps: [], answer: null, error: null, seconds: 0, speak: true, voice: fromVoice };
  renderStage();
  watch(accepted.id, true);
}

async function watch(id, speakWhenDone) {
  const mine = ++app.token;
  let after = 0;
  while (mine === app.token && !app.signedOut) {
    let view;
    try {
      view = await api("/v1/me/research/" + encodeURIComponent(id), { query: { after, wait_ms: LONG_POLL_MS } });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      if (err instanceof ApiError && err.status === 404) {
        if (app.current && app.current.id === id) {
          Object.assign(app.current, { status: "failed", error: "This research was not found. It may have expired." });
          renderStage();
        }
        return;
      }
      await sleep(RETRY_MS);
      continue;
    }
    if (mine !== app.token) return;
    const cur = app.current && app.current.id === id ? app.current : null;
    if (!cur) return;
    for (const s of view.steps) {
      cur.steps.push(s);
      after = Math.max(after, s.seq);
    }
    Object.assign(cur, { status: view.status, mode: view.mode, answer: view.answer, error: view.error, seconds: view.seconds, frame_url: view.frame_url, cached: view.cached });
    renderStage();
    if (view.status === "done" || view.status === "failed") {
      if (view.status === "done" && speakWhenDone && view.answer) speak(view.answer.spoken);
      loadHistory();
      return;
    }
  }
}

async function open(id) {
  try {
    const view = await api("/v1/me/research/" + encodeURIComponent(id));
    app.current = { ...view, speak: false };
    renderStage();
    if (view.status !== "done" && view.status !== "failed") watch(id, false);
    stage.scrollTop = 0;
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401)) renderStage();
  }
}

function home() {
  app.token += 1;
  app.current = null;
  renderStage();
  stage.scrollTop = 0;
}

async function loadHistory() {
  try {
    app.history = (await api("/v1/me/research", { query: { limit: HISTORY_LIMIT } })).items;
  } catch {
    return;
  }
  if (!app.current) renderStage();
}

// ---- stage ---------------------------------------------------------------------------------------

function modePill(mode) {
  return h("span", { class: "pill " + mode, text: mode === QUICK ? "Quick" : "Accurate" });
}

function renderHistory() {
  if (!app.history.length) return null;
  return h(
    "section",
    { class: "history" },
    h("h2", { class: "eyebrow", text: "Earlier" }),
    h(
      "ul",
      null,
      app.history.map((item) =>
        h(
          "li",
          null,
          h(
            "button",
            { class: "hist", type: "button", onclick: () => open(item.id) },
            item.image ? h("img", { src: item.image, alt: "", loading: "lazy", decoding: "async" }) : h("span", { class: "hist-ph" }, icon("tv")),
            h(
              "span",
              { class: "hist-text" },
              h("strong", { text: item.question }),
              h("span", { class: "muted clamp", text: item.status === "failed" ? "Failed" : item.spoken || "Working" }),
              h("span", { class: "meta" }, modePill(item.mode), h("span", { class: "muted", text: fmtAgo(item.created_at) })),
            ),
          ),
        ),
      ),
    ),
  );
}

function renderIdle() {
  const state = app.tv && app.tv.state;
  return h(
    "div",
    { class: "idle-view rise" },
    h("div", { class: "orb" }, icon("mic")),
    h("h1", { text: state ? "Ask about what you see" : "Waiting for your TV" }),
    h("p", { class: "muted", text: state ? "Who is that, where is this, is it true. Answers come with sources and pictures." : "Open u·tubot on the TV and it shows up here." }),
    renderHistory(),
  );
}

function renderSteps(cur) {
  const lines = cur.steps.map((s, i) => h("li", { class: "step" + (i === cur.steps.length - 1 ? " live" : "") }, h("span", { class: "kind", text: stepLabel(s.kind) }), h("span", { text: s.text })));
  return h(
    "section",
    { class: "progress" },
    h("ol", { class: "steps" }, lines.length ? lines : h("li", { class: "step live" }, h("span", { class: "kind", text: "Queued" }), h("span", { text: "Waiting for a free slot" }))),
    h("div", { class: "skeleton" }, h("span", { class: "sk w90" }), h("span", { class: "sk w70" }), h("span", { class: "sk w80" })),
  );
}

function renderAnswer(cur) {
  const failed = cur.status === "failed";
  const done = cur.status === "done";
  const ctx = { links: linksOf(cur.answer && cur.answer.blocks) };
  const meta = [modePill(cur.mode)];
  if (done) meta.push(h("span", { class: "muted", text: (cur.cached ? "From cache" : Math.round(cur.seconds || 0) + " s") }));
  if (!done && !failed) meta.push(h("span", { class: "muted busy", text: "Working" }));
  return h(
    "article",
    { class: "answer" },
    h("div", { class: "answer-head rise" }, h("button", { class: "back", type: "button", "aria-label": "Back", onclick: home }, icon("back")), h("div", null, h("h1", { class: "q", text: cur.question }), h("div", { class: "meta" }, meta))),
    failed ? h("div", { class: "fail rise" }, h("strong", { text: "That did not work" }), h("p", { class: "muted", text: cur.error || "The research could not be completed." }), h("button", { class: "btn", type: "button", onclick: () => ask(cur.question, cur.mode) }, icon("refresh"), "Try again")) : null,
    !done && !failed ? renderSteps(cur) : null,
    done ? h("div", { class: "blocks" }, renderBlocks(cur.answer && cur.answer.blocks, ctx)) : null,
  );
}

function renderStage() {
  if (app.signedOut) {
    mount(stage, h("div", { class: "idle-view" }, h("h1", { text: "Signed out" }), h("p", { class: "muted", text: "Sign in again to ask." }), h("a", { class: "btn", href: "/" }, "Sign in")));
    return;
  }
  mount(stage, app.current ? renderAnswer(app.current) : renderIdle());
}

// ---- ask bar -------------------------------------------------------------------------------------

let input;
let chipRow;
let modeButtons;
let micButton;
let voiceLabel;

function submit(text, fromVoice = false) {
  const value = String(text || "").trim();
  input.value = "";
  autosize();
  ask(value, modeToSend(app.toggle, value), fromVoice);
}

function autosize() {
  if (input.style) {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
  }
}

function renderChips() {
  if (!chipRow) return;
  const list = suggestions(app.tv && app.tv.state);
  mount(chipRow, list.map((text) => h("button", { class: "chip-btn", type: "button", onclick: () => submit(text) }, text)));
}

function setToggle(mode) {
  app.toggle = mode;
  for (const [value, button] of modeButtons) {
    button.setAttribute("aria-pressed", String(value === mode));
    button.classList.toggle("on", value === mode);
  }
}

function setVoice(state) {
  app.voice = state;
  if (!micButton) return;
  micButton.className = "mic " + state;
  voiceLabel.textContent = VOICE_TEXT[state] || "";
  voiceLabel.hidden = !VOICE_TEXT[state];
}

function buildAskbar() {
  input = h("textarea", { class: "field", rows: 1, placeholder: "Ask about the TV", enterkeyhint: "send", "aria-label": "Question", autocomplete: "off" });
  input.addEventListener("input", autosize);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit(input.value);
    }
  });
  chipRow = h("div", { class: "chips-row", role: "group", "aria-label": "Suggestions" });
  modeButtons = [
    [QUICK, h("button", { type: "button", class: "seg", onclick: () => setToggle(QUICK) }, "Quick")],
    [ACCURATE, h("button", { type: "button", class: "seg", onclick: () => setToggle(ACCURATE) }, "Accurate")],
  ];
  const toggle = h("div", { class: "toggle", role: "group", "aria-label": "Mode" }, modeButtons.map(([, b]) => b));
  voiceLabel = h("span", { class: "voice-label", hidden: true });
  micButton = hasVoice() ? h("button", { type: "button", class: "mic idle", "aria-label": "Speak", onclick: () => (app.voice === "speaking" ? stopSpeaking() : startVoice()) }, icon("mic")) : null;
  const send = h("button", { type: "button", class: "send", "aria-label": "Send", onclick: () => submit(input.value) }, icon("chevron"));
  mount(askbar, chipRow, h("div", { class: "row" }, toggle, voiceLabel), h("div", { class: "compose" }, input, micButton, send));
  setToggle(ACCURATE);
  renderChips();
}

// ---- start ---------------------------------------------------------------------------------------

async function start() {
  applyTheme();
  clear(strip);
  buildAskbar();
  renderStrip();
  renderStage();
  const bridge = install({ ask: (text, mode) => ask(text, mode, true), voice: setVoice });
  if (hasVoice()) setVoice(currentVoiceState());
  let signedIn = false;
  try {
    signedIn = await loadSession();
  } catch {
    signedIn = true;
  }
  if (!signedIn) {
    onSignedOut();
    return;
  }
  bridge.ready();
  loadHistory();
  screenLoop();
}

start();
