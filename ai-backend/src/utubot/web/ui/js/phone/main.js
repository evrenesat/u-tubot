import { ApiError, api, loadSession } from "../api.js";
import { fmtAgo } from "../components.js";
import { clear, h, icon, mount } from "../dom.js";
import { createStallDetector, reportStall } from "./stalls.js";
import { createToast } from "./toast.js";
import { cancelVoice, currentVoiceState, duckLevel, hasPlaybackBridge, hasVoice, install, playback, speak, spoke, startVoice, standExit, stopSpeaking, trackTextFocus, wakeMode, wakePhrase } from "./bridge.js";
import { createStand } from "./stand.js";
import { createFollowUp } from "./followup.js";
import { aboutLine, createOnsetTracker } from "./onset.js";
import { answerPageSections, galleryImages, inlineImages, renderArticle, renderGallery, renderSources, sourceId } from "./article.js";
import { linksOf, renderBlocks } from "./blocks.js";
import { applyPhoneTheme } from "./theme.js";
import { watchVisibility } from "./visibility.js";
import { createVoiceControls } from "./voiceui.js";
import { TVS_MIN_GAP_MS, TVS_REFRESH_MS, askDevice as askDeviceOf, createTurnDevice, deviceQuery, followText, pickerModel, quietLine, readChoice, resolveChoice, saveChoice } from "./tvlogic.js";
import { createTvPicker } from "./tvpicker.js";
import { createWatchAlong } from "./watchalong.js";
import { renderTasteView } from "./taste.js";
import { createSegmentPlayer, segmentsUrl } from "./segments.js";
import { WATCH_HASH } from "./watchlogic.js";
import { ACCURATE, CANCELLED_NOTICE, CANCEL_FAILED_NOTICE, CANCELLING_NOTICE, DEFAULT_QUESTION, HEAR_HELP, HEAR_LABELS, HOLD_MAX_MS, NO_WORDS_NOTICE, NOTHING_TO_CANCEL_NOTICE, NOTICE_MS, QUICK, REPLACE_NOTICE, SEND_AFTER_DEFAULT_S, SPOILER_TOAST, SPOILER_TOAST_MS, SPOKEN_DETAILS, addHeld, answerTitle, askBody, createGrace, dismissHeld, docHash, hasSpoiler, heardNotice, ignoredNotice, isCancelWord, isFinished, isHeld, micAction, sendAfterOf, speaksAnswers, turnCheck, turnView, userHasTurn, wakeLabel, wakeStateLabel, wakeStopText, plural, sessionHash, mayReload, modeReasonText, createAnswerModeStore, modeToSend, onScreenTitle, rememberSpokenDetail, startSpokenDetail, spokenDetailOf, spokenLanguage, voiceMode, parseRoute, progress, stateLine, stepLabel, stripContent, suggestions, playerFraction } from "./logic.js";
import { heldCards } from "./held.js";

const LONG_POLL_MS = 25_000;
const RETRY_MS = 3_000;
const FRAME_STEP_S = 5;
const HISTORY_LIMIT = 20;
const HOLD_POLL_MS = 300;
const GRACE_TICK_MS = 500;

const strip = document.getElementById("strip");
const stage = document.getElementById("stage");
const askbar = document.getElementById("askbar");
const graceSlot = document.getElementById("grace");
const shell = document.getElementById("phone");

function browserStorage() {
  try {
    return globalThis.localStorage;
  } catch {
    return null;
  }
}

const app = {
  tv: null,
  toggle: createAnswerModeStore(browserStorage()).load(),
  spokenDetail: startSpokenDetail(location.search, browserStorage()),
  current: null,
  sessions: [],
  sessionsNext: null,
  session: null,
  collapsed: new Set(),
  speech: {},
  speechReason: {},
  audioId: null,
  speechToken: 0,
  voice: "idle",
  level: 0,
  elapsed: 0,
  signedOut: false,
  token: 0,
  broken: new Set(),
  route: parseRoute(""),
  inApp: false,
  features: {},
  choice: readChoice(pageStorage()),
  tvs: [],
  tvsAt: 0,
  tvsLoaded: false,
  tvsBusy: false,
  tvsTried: 0,
  loop: 0,
  held: [],
  spoken: null,
  sendAfter: SEND_AFTER_DEFAULT_S,
};

const SPEECH_POLL_MS = 1_000;
const SPEECH_POLLS = 45;
// The reason a player is manual: the spoken-answer level is off, so the phone's own voice reads the answer on a tap.
const SPEECH_OFF = "off";
const SESSION_REFRESH_MS = 3_000;
const audio = new Audio();
// No `playback.track` for the answer: it runs sentence by sentence (segments.js), and the shell hears one start and one end
// per answer, never one per sentence, or the microphone would reopen between them. The queue and the player below say so.
const onsets = createOnsetTracker();
const wakeTextLine = () => wakeLabel(wakePhrase(), wakeMode());
const wakeStateLine = () => wakeStateLabel(wakeMode());
// The TV an ask is about: the choice, else the TV the strip shows. The screen poll stays unpinned under Auto.
const askDevice = () => askDeviceOf(app.choice, app.tv);
const turnDevice = createTurnDevice(askDevice);
const followUp = createFollowUp();
playback.listen(() => refreshVoice());
let duck = 1;
const along = createWatchAlong({ spoken: recordSpoken, voiceControls: () => watchControls, canPlay: () => !userHasTurn(currentView()), getTv: () => app.tv, getDevice: () => askDevice(), toast: (message) => toast(message), notice: (message) => showNotice(message), back: () => home(), changed: () => renderStrip() });
const picker = createTvPicker({ host: strip, onChoose: (device) => chooseTv(device), onOpen: () => loadTvs(true) });
const asked = (question) => (String(question || "").trim() ? String(question).trim() : DEFAULT_QUESTION);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const grace = createGrace({ send: (item) => sendGraced(item) });
let posting = 0;
let cancelOnAccept = false;
let graceBar = null;
let graceTick = null;

// The stand view: one block on a black screen; `standAt` is when the screen poll last answered, `doneAt` when the
// research loop last saw its answer done or failed (the hold of a finished answer starts there).
let standAt = 0;
let doneAt = 0;
const stand = createStand({ root: document.getElementById("stand"), getTv: () => app.tv, getReceivedAt: () => standAt, getCurrent: () => app.current, getDoneAt: () => doneAt, getVoice: () => app.voice, exit: () => { standExit(); setStand(false); }, now: () => Date.now(), setTimer: (fn, ms) => setInterval(fn, ms), clearTimer: (id) => clearInterval(id), screenSize: () => ({ w: window.innerWidth, h: window.innerHeight }) });
function setStand(on) {
  document.body.classList.toggle("stand", on);
  if (on) stand.show();
  else stand.hide();
}

// localStorage can be missing or throw (a private window, blocked site data): the choice then lasts for this visit only.
function pageStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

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

// The frame is the picture of the state shown, so it names that TV (the choice, or the TV the poll answered for under Auto).
function frameSrc(tv) {
  const state = tv && tv.state;
  if (!state) return null;
  const key = [tv.device, state.video_id || (state.focused && state.focused.video_id) || state.screen, Math.floor((state.position_s || 0) / FRAME_STEP_S)].join("|");
  return { key, url: "/v1/me/screen/frame?device=" + encodeURIComponent(askDeviceOf(app.choice, tv)) + "&r=" + encodeURIComponent(key) };
}

function currentModel() {
  return pickerModel({ tvs: app.tvs, choice: app.choice, followed: app.tv && app.tv.device, fetchedAt: app.tvsAt, now: Date.now() });
}

function renderStrip() {
  const state = app.tv && app.tv.state;
  const frame = frameSrc(app.tv);
  const filmFrame = state && state.screen === "film" && state.film && state.film.name && frame ? frame.url : null;
  const content = stripContent(state, { frameUrl: filmFrame, broken: app.broken });
  let thumb = strip.querySelector(".thumb");
  if (!thumb) {
    const poster = h("img", { class: "poster", alt: "", decoding: "async", referrerpolicy: "no-referrer" });
    const img = h("img", { class: "frame", alt: "", decoding: "async", referrerpolicy: "no-referrer" });
    const card = h("div", { class: "card" }, h("span", { class: "card-icon" }), h("span", { class: "card-title" }));
    poster.addEventListener("error", () => markBroken(poster));
    img.addEventListener("error", () => markBroken(img));
    thumb = h("div", { class: "thumb" }, card, poster, img, h("span", { class: "bar" }, h("span", { class: "fill" })));
    strip.appendChild(thumb);
    strip.appendChild(h("div", { class: "now" }, picker.root, h("strong", { class: "now-title" }), h("span", { class: "now-line" }), picker.hint, h("button", { class: "wa-pill", type: "button", hidden: true, onclick: openWatch })));
  }
  const poster = thumb.querySelector(".poster");
  const img = thumb.querySelector(".frame");
  const cardIcon = thumb.querySelector(".card-icon");
  if (!cardIcon.firstChild || cardIcon.dataset.name !== (content.icon || "")) {
    clear(cardIcon);
    if (content.icon) cardIcon.appendChild(icon(content.icon));
    cardIcon.dataset.name = content.icon || "";
  }
  thumb.querySelector(".card-title").textContent = content.title;
  thumb.hidden = content.kind === "none";
  thumb.dataset.kind = content.kind;
  setImage(poster, content.kind === "poster" ? content.image : null);
  setImage(img, content.kind === "frame" ? content.image : null);
  const fill = thumb.querySelector(".fill");
  const fraction = progress(state);
  if (fill.style && fill.style.setProperty) fill.style.setProperty("--p", String(fraction));
  const model = currentModel();
  picker.update(model);
  strip.classList.toggle("idle", !state);
  strip.classList.toggle("paused", !!(state && state.paused) && !model.quiet);
  strip.classList.toggle("bare", content.kind === "none");
  strip.classList.toggle("quiet", !!model.quiet);
  const title = !state && !app.tv ? "Waiting for the TV" : content.title;
  strip.querySelector(".now-title").textContent = title;
  strip.querySelector(".now-line").textContent = model.quiet ? quietLine(model.quiet) : content.kind === "none" ? "" : content.line;
  const pill = strip.querySelector(".wa-pill");
  const live = along.state.session;
  pill.hidden = !(live && app.route.view !== "watch");
  if (live) pill.textContent = "Watching along with " + live.persona.name;
}

// An image has an address only while it should show: the card under it shows otherwise. The old picture stays
// until the new one has loaded, so a frame refreshed every few seconds does not flash the card.
function setImage(el, url) {
  if (!url) el.removeAttribute("src");
  else if (el.getAttribute("src") !== url) el.setAttribute("src", url);
}

function markBroken(el) {
  const url = el.getAttribute("src");
  if (!url) return;
  if (app.broken.size > 50) app.broken.clear();
  app.broken.add(url);
  el.removeAttribute("src");
  renderStrip();
}

function openWatch() {
  app.inApp = true;
  location.hash = WATCH_HASH;
}

// One loop per choice: a new choice starts a new loop and the old one ends when its pending call returns.
function startScreenLoop() {
  app.loop += 1;
  screenLoop(app.loop);
}

async function screenLoop(mine) {
  let have;
  let haveDevice;
  while (!app.signedOut && mine === app.loop) {
    try {
      const query = { wait_ms: LONG_POLL_MS, ...deviceQuery(app.choice) };
      // a revision counts per device: naming the device lets the server answer at once when Auto moved to another TV
      if (have !== undefined) Object.assign(query, { have, have_device: haveDevice });
      const reply = await api("/v1/me/screen", { query });
      if (mine !== app.loop) return;
      app.tv = reply.state ? reply : null;
      standAt = Date.now();
      stand.update();
      have = reply.rev;
      haveDevice = reply.device;
      if (reply.device && !app.tvs.some((tv) => tv.device === reply.device)) loadTvs();
      renderStrip();
      renderChips();
      if (!app.current && app.route.view === "home") renderStage();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      if (mine !== app.loop) return;
      // "no such device": the chosen TV was removed; the list shows it and the choice falls back to Auto
      if (err instanceof ApiError && err.status === 404 && app.choice) await loadTvs(true);
      if (mine === app.loop) await sleep(RETRY_MS);
    }
  }
}

// ---- which TV ------------------------------------------------------------------------------------

async function loadTvs(force = false) {
  const now = Date.now();
  if (app.tvsBusy || app.signedOut || (!force && now - app.tvsTried < TVS_MIN_GAP_MS)) return;
  app.tvsBusy = true;
  app.tvsTried = now;
  try {
    const reply = await api("/v1/me/screen/tvs");
    app.tvs = Array.isArray(reply.tvs) ? reply.tvs : [];
    app.tvsAt = Date.now();
    app.tvsLoaded = true;
  } catch {
    return;
  } finally {
    app.tvsBusy = false;
  }
  if (resolveChoice(app.choice, app.tvs, app.tvsLoaded).dropped) {
    chooseTv(null, "That TV is not available any more. Following the most recently active TV.");
    return;
  }
  renderStrip();
}

// Applies a choice at once: stored, the strip cleared until the chosen TV answers, a new screen loop. `device` null is Auto.
function chooseTv(device, message) {
  const next = device || null;
  if (next === app.choice) return;
  const name = next ? (currentModel().items.find((item) => item.id === next) || {}).name : "";
  app.choice = next;
  saveChoice(pageStorage(), next);
  app.tv = null;
  renderStrip();
  renderChips();
  if (!app.current && app.route.view === "home") renderStage();
  startScreenLoop();
  const kept = along.state.session ? " Watch along keeps the TV it started on." : "";
  toast((message || followText(name)) + kept);
}

// ---- asking --------------------------------------------------------------------------------------

// The text-field focus tracker from bridge.js, installed in `start()`; its `release` gives the microphone back when a question is sent.
let textFocus = null;

// `typedOnset` is the onset of a question typed in the ask field; `snapshotOf` retries a task about the screen it already used.
// A voice question the intent gate held: a quiet card on the home view, nothing spoken and no navigation.
function holdQuestion(text, reason, parentId = null, language = null) {
  app.held = addHeld(app.held, text, Date.now(), parentId, language);
  showNotice(ignoredNotice(text, reason));
  if (["home", "doc", "session"].includes(app.route.view)) renderStage();
}

function heldSection() {
  return heldCards(app.held, { now: Date.now(), onAsk: askAnyway, onDismiss: dismissHeldCard });
}

function askAnyway(card) {
  app.held = dismissHeld(app.held, card.id);
  const meta = card.language ? { language: card.language } : null;
  ask(card.text, modeToSend(app.toggle, card.text), true, card.parent, meta, { force: true });
}

function dismissHeldCard(card) {
  app.held = dismissHeld(app.held, card.id);
  renderStage();
}

// A spoken or typed question waits its "Send after" time in the dock's grace slot, so the owner can still cancel it.
// Everything else goes straight out: chips, "Ask anyway", "Try again", the default question and a question the intent gate holds.
function queueAsk(text, mode, fromVoice, parentId, meta, opts = {}) {
  const value = String(text || "").trim();
  if (fromVoice && isCancelWord(value)) {
    onsets.take({ fromVoice, meta });
    cancelByVoice();
    return;
  }
  const check = turnCheck(value, { fromVoice, defaultQuestion: opts.defaultQuestion, force: opts.force, spoken: app.spoken, now: Date.now() });
  const waits = check.action === "send" && (fromVoice || opts.fromField) && !opts.defaultQuestion && !opts.force && !opts.snapshotOf && sendAfterOf(app.sendAfter) > 0;
  if (!waits) {
    ask(value, mode, fromVoice, parentId, meta, { ...opts, checked: check });
    return;
  }
  const replacing = grace.current();
  grace.cancel();
  const presetOnset = onsets.take({ fromVoice, meta }) || opts.typedOnset || {};
  grace.begin({ text: value, mode, parentId, fromVoice, meta, opts: { ...opts, presetOnset, checked: check } }, sendAfterOf(app.sendAfter));
  renderGrace();
  if (replacing && replacing.text !== value) showNotice(REPLACE_NOTICE);
}

function sendGraced(item) {
  renderGrace();
  ask(item.text, item.mode, item.fromVoice, item.parentId, item.meta, item.opts);
}

// The held question's bar: what was heard, how long until it goes, and a Cancel. It lives in the dock, never in the ask bar.
function renderGrace() {
  if (!graceSlot) return;
  const item = grace.current();
  if (!item) {
    mount(graceSlot);
    delete shell.dataset.grace;
    graceBar = null;
    clearInterval(graceTick);
    graceTick = null;
    return;
  }
  if (!graceBar) {
    // The heard question is the live region, announced once; the countdown ticks outside it, so a screen reader is
    // not re-read every tick.
    graceBar = { text: h("span", { class: "grace-text", role: "status" }), left: h("span", { class: "muted small", "aria-hidden": "true" }) };
    mount(graceSlot, h("div", { class: "grace-bar rise" }, graceBar.text, graceBar.left, h("button", { class: "linklike", type: "button", onclick: cancelAnswer }, "Cancel")));
  }
  shell.dataset.grace = "1";
  // The text is set only when it changed, so the live region fires one mutation per hold, not one per tick.
  const heard = heardNotice(item.text);
  if (graceBar.text.textContent !== heard) graceBar.text.textContent = heard;
  graceBar.left.textContent = "Sending in " + grace.left() + " s";
  if (graceTick === null) graceTick = setInterval(renderGrace, GRACE_TICK_MS);
}

// One Cancel: it drops a question waiting its "Send after" time and cancels a running answer, and returns whether it did anything.
function cancelAnswer() {
  const held = grace.cancel();
  renderGrace();
  const cur = app.current;
  const running = cur && !isFinished(cur.status) ? cur : null;
  if (!held && !running) {
    // the question is still on its way to the server: cancel it the moment its id comes back
    if (posting > 0) {
      cancelOnAccept = true;
      showNotice(CANCELLING_NOTICE);
      return true;
    }
    return false;
  }
  if (running) {
    app.token += 1;
    silenceAll();
    app.current = null;
    if (running.id) cancelTask(running.id);
    if (app.route.view === "doc") home();
    else renderStage();
    return true;
  }
  showNotice(CANCELLED_NOTICE);
  return true;
}

// A spoken "cancel" or "stop": stops whatever there is, and says so when nothing was there to stop.
function cancelByVoice() {
  const stopped = cancelAnswer();
  const speaking = playback.active();
  if (speaking) silenceAll();
  if (!stopped && !speaking) showNotice(NOTHING_TO_CANCEL_NOTICE);
}

// Cancels a task on the server and says so only when the server agreed.
function cancelTask(id) {
  api("/v1/me/research/" + encodeURIComponent(id) + "/cancel", { method: "POST" }).then(
    () => showNotice(CANCELLED_NOTICE),
    () => showNotice(CANCEL_FAILED_NOTICE),
  );
}

// `presetOnset` is the onset taken while the question waited its "Send after" time; `checked` the turn check it already passed.
async function ask(question, mode = "auto", fromVoice = false, parentId = null, meta = null, { typedOnset = null, snapshotOf = null, force = false, defaultQuestion = false, presetOnset = null, checked = null } = {}) {
  const text = String(question || "").trim();
  if (app.signedOut) return;
  textFocus.release();
  // a spoken question carries the language the recogniser heard, so the answer comes in that language, also when
  // the question is held first and sent again by "Ask anyway"
  const language = fromVoice ? spokenLanguage(meta) : null;
  const check = checked || turnCheck(text, { fromVoice, defaultQuestion, force, spoken: app.spoken, now: Date.now() });
  if (check.action !== "send") {
    onsets.take({ fromVoice, meta });
    if (check.action === "blank") showNotice(NO_WORDS_NOTICE);
    else if (app.route.view === "watch" && along.active()) along.heldAsk(text, check.reason);
    else holdQuestion(text, check.reason, parentId, language);
    return;
  }
  if (fromVoice && !presetOnset) showNotice(heardNotice(text));
  const onset = snapshotOf ? {} : presetOnset || (fromVoice ? onsets.take({ fromVoice, meta }) || {} : typedOnset || {});
  const device = fromVoice ? turnDevice.take() : askDevice();
  if (app.route.view === "watch" && along.active()) {
    along.ask(text, onset);
    return;
  }
  stopAudio();
  const previous = parentId && app.current && app.current.id === parentId ? app.current : null;
  const thread = previous ? { id: previous.id, question: asked(previous.question), line: previous.answer ? previous.answer.spoken || "" : "" } : null;
  if (app.route.view !== "home") {
    app.route = parseRoute("");
    shell.dataset.view = "home";
    location.hash = "";
  }
  let accepted;
  posting += 1;
  try {
    accepted = await api("/v1/me/research", { method: "POST", body: askBody(text, mode, app.spokenDetail, { device, parent_id: parentId || undefined, utc_offset_min: -new Date().getTimezoneOffset(), snapshot_of: snapshotOf || undefined, source: fromVoice ? "voice" : "text", question_language: language || undefined, force: force || undefined, default_question: defaultQuestion || undefined, ...onset }) });
    if (isHeld(accepted)) {
      cancelOnAccept = false;
      holdQuestion(text, accepted.reason, parentId, language);
      return;
    }
  } catch (err) {
    cancelOnAccept = false;
    if (err instanceof ApiError && err.status === 401) return;
    app.current = { id: null, question: text || "What am I seeing?", mode: "accurate", status: "failed", error: err.message, steps: [], answer: null, speak: false };
    renderStage();
    return;
  } finally {
    posting -= 1;
  }
  if (cancelOnAccept) {
    cancelOnAccept = false;
    cancelTask(accepted.id);
    return;
  }
  app.current = { id: accepted.id, question: text || "What am I seeing?", mode: accepted.mode, status: accepted.status, steps: [], answer: null, error: null, seconds: 0, speak: true, voice: fromVoice, thread };
  renderStage();
  watch(accepted.id, true, true);
}

async function watch(id, speakWhenDone, openWhenDone = false, startAfter = 0) {
  const mine = ++app.token;
  let after = startAfter;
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
    Object.assign(cur, { status: view.status, mode: view.mode, mode_reason: view.mode_reason, answer: view.answer, error: view.error, seconds: view.seconds, frame_url: view.frame_url, cached: view.cached, about: view.about, created_at: view.created_at, speech: view.speech, speech_reason: view.speech_reason, session_id: view.session_id, parent_id: view.parent_id });
    renderStage();
    if (isFinished(view.status)) {
      if (view.status === "done" || view.status === "failed") doneAt = Date.now();
      if (view.status === "done" && speakWhenDone && view.answer) {
        speakAnswer(id, view.answer.spoken, view.speech, view.speech_reason);
      }
      loadHistory();
      if (view.status === "done" && openWhenDone && app.route.view === "home") openDocument(id);
      return;
    }
  }
}

function openDocument(id) {
  app.inApp = true;
  location.hash = docHash(id);
}

async function showDocument(id) {
  if (app.current && app.current.id === id) {
    renderStage();
    return;
  }
  app.token += 1;
  app.current = { id, loading: true, question: "", mode: ACCURATE, status: "working", steps: [], answer: null, error: null };
  renderStage();
  window.scrollTo(0, 0);
  try {
    const view = await api("/v1/me/research/" + encodeURIComponent(id));
    if (!app.current || app.current.id !== id) return;
    app.current = { ...view, speak: false };
    renderStage();
    if (view.parent_id) {
      const thread = await threadOf(view.parent_id);
      if (app.current && app.current.id === id && thread) {
        app.current.thread = thread;
        renderStage();
      }
    }
    if (!isFinished(view.status)) watch(id, false, false, Math.max(0, ...view.steps.map((s) => s.seq)));
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return;
    const gone = err instanceof ApiError && err.status === 404;
    Object.assign(app.current, { loading: false, status: "failed", error: gone ? "This research was not found. It may have expired." : "The research could not be loaded." });
    renderStage();
  }
}

async function threadOf(parentId) {
  try {
    const parent = await api("/v1/me/research/" + encodeURIComponent(parentId));
    return { id: parent.id, question: asked(parent.question), line: parent.answer ? parent.answer.spoken || "" : "" };
  } catch {
    return null;
  }
}

async function showSession(id) {
  app.token += 1;
  if (!app.session || app.session.id !== id) {
    app.session = null;
    renderStage();
  }
  try {
    app.session = await api("/v1/me/research/sessions/" + encodeURIComponent(id));
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return;
    app.session = { id, missing: true, title: "Conversation", tasks: [], count: 0 };
  }
  if (app.route.view !== "session" || app.route.id !== id) return;
  renderStage();
  if (JSON.stringify(app.session.tasks).includes('"status":"working"') || JSON.stringify(app.session.tasks).includes('"status":"queued"')) {
    setTimeout(() => app.route.view === "session" && app.route.id === id && showSession(id), SESSION_REFRESH_MS);
  }
}

function applyRoute() {
  followUp.clear();
  app.route = parseRoute(location.hash);
  shell.dataset.view = app.route.view;
  if (app.route.view === "watch") {
    along.enter();
    renderStage();
    renderStrip();
    window.scrollTo(0, 0);
    return;
  }
  along.leave();
  if (app.route.view === "doc") {
    showDocument(app.route.id);
    return;
  }
  if (app.route.view === "session") {
    showSession(app.route.id);
    return;
  }
  app.inApp = false;
  if (app.current && app.current.status === "done") {
    app.token += 1;
    app.current = null;
  }
  renderStage();
  window.scrollTo(0, 0);
}

function dismissAnswer() {
  app.token += 1;
  app.current = null;
  renderStage();
  window.scrollTo(0, 0);
}

function home() {
  if (app.inApp) {
    app.inApp = false;
    history.back();
    return;
  }
  history.replaceState(null, "", location.pathname + location.search);
  applyRoute();
}

async function loadHistory(more = false) {
  try {
    const query = { limit: HISTORY_LIMIT };
    if (more && app.sessionsNext) query.before = app.sessionsNext;
    const page = await api("/v1/me/research/sessions", { query });
    app.sessions = more ? [...app.sessions, ...page.items] : page.items;
    app.sessionsNext = page.next;
  } catch {
    return;
  }
  if (!app.current && app.route.view === "home") renderStage();
}

// ---- the spoken answer -----------------------------------------------------------------------------

const speechUrl = (id) => "/v1/me/research/" + encodeURIComponent(id) + "/speech";
// The sentences of the answer being played, or null: one answer at a time, and the shell hears its start and its end from here.
let segmentRun = null;

function stopAudio() {
  app.speechToken += 1;
  if (segmentRun) segmentRun.stop();
  segmentRun = null;
  audio.pause();
  playback.end("answer");
  app.audioId = null;
  stopSpeaking();
  updatePlayers();
}

// The spoken text is recorded only once the audio has really started, so its echo is caught as the page's own voice.
function playSpeech(id, spoken) {
  if (app.audioId !== id) {
    audio.src = speechUrl(id);
    app.audioId = id;
  }
  playback.start("answer");
  return audio.play().then(
    () => recordSpoken(spoken),
    (err) => {
      playback.end("answer");
      throw err;
    },
  );
}

// Nothing of ours plays while the user has the turn (recording, or waiting for the transcript). True when the voice is still wanted.
async function untilUserDone(mine) {
  const since = Date.now();
  while (mine === app.speechToken && userHasTurn(currentView())) {
    if (Date.now() - since > HOLD_MAX_MS) return false;
    await sleep(HOLD_POLL_MS);
  }
  return mine === app.speechToken;
}

// What the page has just said aloud, for the own-voice check: only audio that started playing counts.
function recordSpoken(text) {
  app.spoken = { text, at: Date.now() };
}

// The answer's audio is over, whatever ended it: the shell hears one end, and the player is no longer "this answer".
function endSegments(id) {
  segmentRun = null;
  playback.end("answer");
  if (app.audioId === id) app.audioId = null;
  updatePlayers();
}

// The answer, sentence by sentence. The shell is told at the first sentence and at the last, and the spoken text is recorded
// at that first start, so its echo is caught as the page's own voice. A sentence that cannot play at all leaves the whole
// answer to the phone's voice; one that fails after the first was heard ends the answer quietly, no second voice on top.
function startSegments(id, spoken) {
  segmentRun = createSegmentPlayer({
    audio,
    id,
    prefetch: (url) => {
      fetch(url).catch(() => {});
    },
    onStart: () => {
      app.audioId = id;
      playback.start("answer");
      spoke(spoken);
      recordSpoken(spoken);
    },
    onEnd: () => endSegments(id),
    onFail: () => {
      app.speech[id] = "failed";
      endSegments(id);
      speak(spoken);
      recordSpoken(spoken);
    },
  });
  return segmentRun;
}

// The server keeps each sentence of the voice as its own file while it makes it (UTB-671-1), so the answer starts after its
// first sentence and not after the whole of it. `false` when the joined file has to be played instead: a server with no
// segments route, or a voice that is not there at all. `SPEECH_POLLS` polls without a new sentence end the wait.
async function speakSegments(id, spoken, mine) {
  let run = null;
  let seen = -1;
  let idle = 0;
  while (mine === app.speechToken && idle < SPEECH_POLLS) {
    let view = null;
    try {
      view = await api(segmentsUrl(id));
    } catch {
      if (!run) return false;
    }
    if (view) {
      const ready = Array.isArray(view.ready) ? view.ready : [];
      idle = ready.length > seen ? 0 : idle + 1;
      seen = Math.max(seen, ready.length);
      if (view.state === "failed") {
        if (run) run.stop();
        else {
          app.speech[id] = "failed";
          return false;
        }
        return true;
      }
      if (!run && ready.length) {
        updatePlayers();
        if (!(await untilUserDone(mine))) return true;
        run = startSegments(id, spoken);
      } else if (!run && view.done) {
        return false;
      }
      if (run) {
        run.load(view);
        app.speech[id] = view.done ? "ready" : "pending";
        updatePlayers();
        if (run.finished() || view.done) return true;
      }
    } else {
      idle += 1;
    }
    if (run && run.finished()) return true;
    await sleep(SPEECH_POLL_MS);
  }
  if (mine !== app.speechToken) return true;
  if (run) {
    run.stop();
    return true;
  }
  updatePlayers();
  if (await untilUserDone(mine)) {
    speak(spoken);
    recordSpoken(spoken);
  }
  return true;
}

// The server makes the voice a moment after the answer; play it sentence by sentence as it is made, the joined file when
// this server has no segments, the phone's own voice when there is no voice at all.
// Nothing of ours plays while the user has the turn (recording, or waiting for the transcript).
async function speakAnswer(id, spoken, state, reason) {
  if (!speaksAnswers(app.spokenDetail)) {
    app.speech[id] = "none";
    app.speechReason[id] = SPEECH_OFF;
    updatePlayers();
    return;
  }
  if (reason) {
    app.speech[id] = "none";
    app.speechReason[id] = reason;
    updatePlayers();
    return;
  }
  const mine = ++app.speechToken;
  app.speech[id] = state || "none";
  if (app.speech[id] === "pending" || app.speech[id] === "ready") {
    if (await speakSegments(id, spoken, mine)) return;
  }
  for (let i = 0; i < SPEECH_POLLS && mine === app.speechToken; i += 1) {
    if (app.speech[id] === "ready") {
      updatePlayers();
      if (!(await untilUserDone(mine))) return;
      try {
        spoke(spoken);
        await playSpeech(id, spoken);
      } catch {
        if (mine === app.speechToken) {
          speak(spoken);
          recordSpoken(spoken);
        }
      }
      return;
    }
    if (app.speech[id] !== "pending") break;
    updatePlayers();
    await sleep(SPEECH_POLL_MS);
    try {
      app.speech[id] = (await api("/v1/me/research/" + encodeURIComponent(id))).speech;
    } catch {
      break;
    }
  }
  if (mine === app.speechToken) {
    updatePlayers();
    if (await untilUserDone(mine)) {
      speak(spoken);
      recordSpoken(spoken);
    }
  }
}

audio.addEventListener("play", () => updatePlayers());
audio.addEventListener("pause", () => updatePlayers());
// The end of a sentence is the queue's to carry on with; only the end of the answer is the shell's to hear. The player is
// left alone while the answer runs: the element is neither playing nor paused yet between two sentences.
audio.addEventListener("ended", () => {
  if (segmentRun) segmentRun.ended();
  else {
    playback.end("answer");
    updatePlayers();
  }
});
// A stall of the audio element (waiting for data mid-answer) is a log line, not a change on screen.
const stalls = createStallDetector(reportStall);
for (const type of ["waiting", "stalled", "playing", "pause", "ended", "emptied", "error"]) {
  audio.addEventListener(type, () => stalls.event(type, { id: app.audioId, currentTime: audio.currentTime }));
}
audio.addEventListener("timeupdate", () => updatePlayers());
audio.addEventListener("error", () => {
  if (segmentRun) {
    segmentRun.fail();
    updatePlayers();
    return;
  }
  playback.end("answer");
  const id = app.audioId;
  if (id) {
    app.speech[id] = "failed";
    app.audioId = null;
    updatePlayers();
  }
});

function updatePlayers() {
  for (const node of document.querySelectorAll(".player")) {
    const id = node.dataset.id;
    const state = app.speech[id] || "none";
    const active = app.audioId === id;
    const playing = active && !audio.paused && !audio.ended;
    node.classList.toggle("pending", state === "pending" && !active);
    const manual = app.speechReason[id] === SPEECH_OFF;
    node.hidden = !(state === "pending" || state === "ready" || app.speechReason[id]);
    const button = node.querySelector("button");
    button.disabled = !manual && state !== "ready" && !active;
    button.setAttribute("aria-label", playing ? "Pause" : "Play the answer");
    button.replaceChildren(icon(playing ? "pause" : "play"));
    const reason = app.speechReason[id];
    const text = manual ? "Listen to the answer" : reason ? reason : active ? (playing ? "Playing" : "Listen to the answer") : state === "pending" ? "Preparing the voice" : "Listen to the answer";
    node.querySelector(".player-text").textContent = text;
    node.querySelector(".fill").style.setProperty("--p", String(playerFraction(audio, active)));
  }
}

// A tap on the player: with the spoken answer off the phone's own voice reads it, once, on the user's word.
function listen(cur) {
  if (userHasTurn(currentView())) return;
  if (app.speechReason[cur.id] === SPEECH_OFF) {
    speak(cur.answer && cur.answer.spoken);
    recordSpoken(cur.answer && cur.answer.spoken);
    return;
  }
  if (app.audioId === cur.id && !audio.paused) {
    audio.pause();
    playback.end("answer");
  } else playSpeech(cur.id, cur.answer && cur.answer.spoken).catch(() => {});
}

function renderPlayer(cur) {
  const node = h(
    "div",
    { class: "player", dataset: { id: cur.id } },
    h("button", { type: "button", class: "play-btn", onclick: () => listen(cur) }),
    h("div", { class: "player-body" }, h("span", { class: "player-text" }), h("span", { class: "bar" }, h("span", { class: "fill" }))),
  );
  if (cur.speech && !(cur.id in app.speech)) app.speech[cur.id] = cur.speech;
  return node;
}

// ---- stage ---------------------------------------------------------------------------------------

function modePill(mode) {
  return h("span", { class: "pill " + mode, text: mode === QUICK ? "Quick" : "Accurate" });
}

function openSession(id) {
  app.inApp = true;
  location.hash = sessionHash(id);
}

function renderHistory() {
  if (!app.sessions.length) return null;
  return h(
    "section",
    { class: "history" },
    h("h2", { class: "eyebrow", text: "Conversations" }),
    h(
      "ul",
      null,
      app.sessions.map((item) =>
        h(
          "li",
          null,
          h(
            "button",
            { class: "hist", type: "button", onclick: () => openSession(item.id) },
            item.thumbnail ? h("img", { src: item.thumbnail, alt: "", loading: "lazy", decoding: "async" }) : h("span", { class: "hist-ph" }, icon("tv")),
            h(
              "span",
              { class: "hist-text" },
              h("strong", { text: item.title || asked(item.last_question) }),
              h("span", { class: "muted clamp", text: asked(item.last_question) }),
              h("span", { class: "meta" }, h("span", { class: "pill", text: plural(item.count, "question", "questions") }), h("span", { class: "muted", text: fmtAgo(item.updated_at) })),
            ),
          ),
        ),
      ),
    ),
    app.sessionsNext ? h("button", { class: "linklike more", type: "button", onclick: () => loadHistory(true) }, "Show more") : null,
  );
}

function renderIdle() {
  const state = app.tv && app.tv.state;
  return h(
    "div",
    { class: "idle-view rise" },
    heldSection(),
    h("h1", { text: state ? "Ask about what you see" : "Waiting for your TV" }),
    h("p", { class: "muted", text: state ? "Who is that, where is this, is it true. Answers come with sources." : "Open u·tubot on the TV and it shows up here." }),
    app.features.watchalong
      ? h("button", { class: "wa-entry", type: "button", onclick: openWatch }, icon("eye"), h("span", { class: "wa-entry-text" }, h("strong", { text: along.state.session ? "Watching along with " + along.state.session.persona.name : "Watch along" }), h("span", { class: "muted", text: "A persona watches with you and speaks up when it matters" })), icon("chevron"))
      : null,
    h("button", { class: "linklike", type: "button", onclick: () => { location.hash = "#/t"; } }, "What the server knows about your taste"),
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

// "Context: <what the TV showed when the question started>", collapsed under the question; nothing when it is not known.
function aboutNode(about) {
  const text = aboutLine(about);
  return text ? h("details", { class: "about muted" }, h("summary", { text })) : null;
}

// An answer with a hidden spoiler says so once when it opens; the toast leaves by itself and blocks nothing.
const spoilerNoted = new Set();
function noteSpoiler(cur) {
  if (cur.status !== "done" || !hasSpoiler(cur.answer) || spoilerNoted.has(cur.id)) return;
  spoilerNoted.add(cur.id);
  toast(SPOILER_TOAST, SPOILER_TOAST_MS);
}

function renderAnswer(cur) {
  const failed = cur.status === "failed";
  const cancelled = cur.status === "cancelled";
  const done = cur.status === "done";
  const ctx = { links: linksOf(cur.answer && cur.answer.blocks) };
  noteSpoiler(cur);
  const meta = [modePill(cur.mode)];
  if (done) meta.push(h("span", { class: "muted", text: (cur.cached ? "From cache" : Math.round(cur.seconds || 0) + " s") }));
  if (!done && !failed && !cancelled) meta.push(h("span", { class: "muted busy", text: "Working" }));
  return h(
    "article",
    { class: "answer" },
    h("div", { class: "answer-head rise" }, h("button", { class: "back", type: "button", "aria-label": "Back", onclick: dismissAnswer }, icon("back")), h("div", { class: "answer-title" }, h("h1", { class: "q", text: answerTitle(cur.question, cur.answer) }), asked(cur.question) !== answerTitle(cur.question, cur.answer) ? h("p", { class: "doc-q", text: asked(cur.question) }) : null, aboutNode(cur.about), h("div", { class: "meta" }, meta))),
    heldSection(),
    failed ? h("div", { class: "fail rise" }, h("strong", { text: "That did not work" }), h("p", { class: "muted", text: cur.error || "The research could not be completed." }), h("button", { class: "btn", type: "button", onclick: () => ask(cur.question, cur.mode, false, null, null, { snapshotOf: cur.id }) }, icon("refresh"), "Try again")) : null,
    cancelled ? h("p", { class: "muted rise", text: "Cancelled" }) : null,
    !isFinished(cur.status) ? renderSteps(cur) : null,
    !isFinished(cur.status) ? h("button", { class: "btn cancel-run", type: "button", onclick: cancelAnswer }, icon("back"), "Cancel") : null,
    done ? h("div", { class: "blocks" }, renderBlocks(cur.answer && cur.answer.blocks, ctx)) : null,
  );
}

// ---- the document --------------------------------------------------------------------------------

const FLASH_MS = 1600;
const TOAST_MS = 2400;

function scrollToSource(n) {
  const el = document.getElementById(sourceId(n));
  if (!el) return;
  const box = el.closest("details");
  if (box) box.open = true;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("flash");
  setTimeout(() => el.classList.remove("flash"), FLASH_MS);
}

function citeChip(n) {
  const go = (event) => {
    event.preventDefault();
    scrollToSource(n);
  };
  return h("sup", { class: "cite-sup" }, h("a", { class: "cite", role: "button", tabindex: "0", "aria-label": "Source " + n, text: String(n), onclick: go, onkeydown: (e) => (e.key === "Enter" || e.key === " " ? go(e) : null) }));
}

function shareUrl(id) {
  return location.origin + location.pathname + docHash(id);
}

const showToast = createToast(() => {
  const el = h("div", { id: "toast", class: "toast", role: "status" });
  document.body.appendChild(el);
  return el;
});

function toast(message, ms = TOAST_MS) {
  showToast(message, ms);
}

// A voice message (nothing heard, no words, an error) stays on screen at least this long.
function showNotice(message) {
  toast(message, NOTICE_MS);
}

async function share(cur, title) {
  const url = shareUrl(cur.id);
  try {
    if (navigator.share) {
      await navigator.share({ title, url });
      return;
    }
    await navigator.clipboard.writeText(url);
    toast("Link copied");
  } catch (err) {
    if (err && err.name === "AbortError") return;
    toast(url);
  }
}

function timeText(createdAt) {
  if (!createdAt) return "";
  return new Date(createdAt * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function docMeta(cur) {
  const done = cur.status === "done";
  const parts = [modePill(cur.mode), h("span", { class: "reason", text: modeReasonText(cur.mode, cur.mode_reason) })];
  if (done) parts.push(h("span", { class: "muted", text: cur.cached ? "From cache" : Math.round(cur.seconds || 0) + " s" }));
  const when = timeText(cur.created_at);
  if (when) parts.push(h("time", { class: "muted", text: when }));
  return h("div", { class: "doc-meta" }, parts);
}

function renderDocument(cur) {
  const answer = cur.answer || {};
  const doc = answer.document;
  const links = linksOf(answer.blocks);
  const title = answerTitle(cur.question, answer);
  const hero = doc && doc.hero_image;
  const bar = h(
    "div",
    { class: "doc-bar" },
    h("button", { class: "back", type: "button", "aria-label": "Back", onclick: home }, icon("back"), h("span", { text: "Back" })),
    cur.status === "done" ? h("button", { class: "share", type: "button", onclick: () => share(cur, title) }, icon("external"), h("span", { text: "Share link" })) : null,
  );
  const heroBox = h(
    "header",
    { class: "doc-hero" + (hero ? "" : " plain") },
    hero ? h("img", { src: hero, alt: "", decoding: "async", referrerpolicy: "no-referrer" }) : null,
    h("div", { class: "doc-hero-text" }, h("h1", { text: title }), doc && doc.subtitle ? h("p", { class: "subtitle", text: doc.subtitle }) : null, asked(cur.question) !== title ? h("p", { class: "doc-q", text: asked(cur.question) }) : null, aboutNode(cur.about)),
  );
  heroBox.querySelector("img") && heroBox.querySelector("img").addEventListener("error", () => heroBox.classList.add("plain"));
  const body = [];
  noteSpoiler(cur);
  let sources = null;
  if (cur.status === "failed") {
    body.push(h("div", { class: "fail" }, h("strong", { text: "That did not work" }), h("p", { class: "muted", text: cur.error || "The research could not be completed." }), h("button", { class: "btn", type: "button", onclick: () => ask(cur.question, cur.mode, false, null, null, { snapshotOf: cur.id }) }, icon("refresh"), "Try again")));
  } else if (cur.status === "cancelled") {
    body.push(h("p", { class: "muted", text: "Cancelled" }));
  } else if (cur.status !== "done") {
    body.push(renderSteps(cur));
  } else if (doc) {
    const shown = [hero, ...inlineImages(doc.markdown)];
    body.push(h("div", { class: "doc-body" }, renderArticle(doc.markdown, { links, cite: citeChip })), renderGallery(galleryImages(answer, shown)));
    sources = renderSources(links);
    if (hasSpoiler(answer)) body.push(h("div", { class: "blocks" }, renderBlocks(answer.blocks.filter((b) => b.type === "spoiler"), { links })));
  } else {
    body.push(h("div", { class: "blocks" }, renderBlocks(answer.blocks, { links })));
  }
  if (cur.speech_reason) app.speechReason[cur.id] = cur.speech_reason;
  const off = cur.status === "done" && !speaksAnswers(app.spokenDetail);
  if (off) app.speechReason[cur.id] = SPEECH_OFF;
  const player = cur.status === "done" && (off || (cur.speech && (cur.speech !== "none" || cur.speech_reason))) ? renderPlayer(cur) : null;
  const out = h("article", { class: "doc" }, ...answerPageSections({ bar, thread: cur.thread ? renderThread(cur.thread) : null, heroBox, meta: docMeta(cur), player, held: heldSection(), body, followUp: cur.status === "done" ? renderFollowUp(cur) : null, sources }));
  if (player) setTimeout(updatePlayers, 0);
  return out;
}

function renderNode(node, depth) {
  const kids = node.children || [];
  const folded = app.collapsed.has(node.id);
  const final = isFinished(node.status);
  const line = node.status === "failed" ? node.error || "Failed" : node.status === "cancelled" ? "Cancelled" : final ? node.spoken || "" : "Working";
  const row = h(
    "div",
    { class: "node-row" },
    kids.length
      ? h("button", { class: "fold", type: "button", "aria-label": folded ? "Show follow-ups" : "Hide follow-ups", "aria-expanded": String(!folded), onclick: () => { if (folded) app.collapsed.delete(node.id); else app.collapsed.add(node.id); renderStage(); } }, icon(folded ? "chevron" : "branch"))
      : h("span", { class: "fold none" }),
    h(
      "button",
      { class: "node" + (node.status === "failed" ? " failed" : ""), type: "button", onclick: () => openDocument(node.id) },
      h("strong", { text: node.document_title || asked(node.question) }),
      node.document_title && node.document_title !== node.question ? h("span", { class: "muted clamp", text: asked(node.question) }) : null,
      node.about ? h("span", { class: "about muted clamp", text: aboutLine(node.about) }) : null,
      h("span", { class: "muted clamp", text: line }),
      h("span", { class: "meta" }, modePill(node.mode), final ? null : h("span", { class: "muted busy", text: "Working" }), h("span", { class: "muted", text: fmtAgo(node.created_at) }), kids.length ? h("span", { class: "muted", text: plural(kids.length, "follow-up", "follow-ups") }) : null),
    ),
  );
  return h("li", { class: "tree-item", dataset: { depth: String(Math.min(depth, 4)) } }, row, kids.length && !folded ? h("ul", { class: "tree" }, kids.map((k) => renderNode(k, depth + 1))) : null);
}

function renderSession(session) {
  const bar = h("div", { class: "doc-bar" }, h("button", { class: "back", type: "button", "aria-label": "Back", onclick: home }, icon("back"), h("span", { text: "Back" })));
  const body = !session
    ? h("div", { class: "skeleton pad" }, h("span", { class: "sk w90" }), h("span", { class: "sk w70" }))
    : session.missing
      ? h("div", { class: "fail" }, h("strong", { text: "This conversation was not found" }), h("p", { class: "muted", text: "It may have expired." }))
      : h("section", { class: "thread" }, h("h1", { class: "q", text: session.title }), h("p", { class: "muted", text: plural(session.count, "question", "questions") }), h("ul", { class: "tree root" }, session.tasks.map((t) => renderNode(t, 0))));
  return h("article", { class: "session" }, bar, heldSection(), body);
}

function renderThread(thread) {
  return h(
    "button",
    { class: "thread-so-far", type: "button", onclick: () => openDocument(thread.id) },
    h("span", { class: "muted", text: "Earlier in this thread" }),
    h("strong", { text: thread.question }),
    thread.line ? h("span", { class: "muted clamp", text: thread.line }) : null,
  );
}

function renderFollowUp(cur) {
  const field = h("textarea", { class: "field", rows: 1, placeholder: "Ask about this", "aria-label": "Ask a follow-up" });
  const send = () => {
    const value = field.value.trim();
    if (value) queueAsk(value, modeToSend(app.toggle, value), false, cur.id, null, { fromField: true });
  };
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  });
  const mic = hasVoice() ? createVoiceControls({ onMic: () => onFollowUpMic(cur), onCancel: () => { followUp.clear(); cancelVoice(); }, wakeText: wakeTextLine, wakeStateText: wakeStateLine, wakeStop: () => wakeStopText(wakePhrase()) }) : null;
  followUpControls = mic;
  return h("section", { class: "followup" }, h("h2", { text: "Ask a follow-up" }), h("div", { class: "compose" }, field, mic ? mic.mic : null, h("button", { type: "button", class: "send", "aria-label": "Send follow-up", onclick: send }, icon("chevron"))), cur.session_id ? h("button", { class: "linklike", type: "button", onclick: () => openSession(cur.session_id) }, icon("branch"), "See the whole conversation") : null);
}

const tasteRoot = h("div", { class: "taste-view" });

async function renderTaste() {
  await renderTasteView(tasteRoot, { onExpired: () => app.route.view === "taste" && renderStage(), onBack: home });
}

function renderStage() {
  drawStage();
  refreshVoice();
}

function drawStage() {
  if (app.route.view === "watch" && !app.signedOut) {
    mount(stage, along.root);
    along.render();
    return;
  }
  if (app.route.view === "session" && !app.signedOut) {
    mount(stage, renderSession(app.session));
    return;
  }
  if (app.route.view === "taste" && !app.signedOut) {
    mount(stage, tasteRoot);
    renderTaste();
    return;
  }
  if (app.route.view === "doc" && app.current && !app.signedOut) {
    mount(stage, app.current.loading ? h("article", { class: "doc" }, h("div", { class: "doc-bar" }, h("button", { class: "back", type: "button", "aria-label": "Back", onclick: home }, icon("back"), h("span", { text: "Back" }))), h("div", { class: "skeleton pad" }, h("span", { class: "sk w90" }), h("span", { class: "sk w70" }), h("span", { class: "sk w80" }))) : renderDocument(app.current));
    return;
  }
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
let askControls = null;
let watchControls = null;
let followUpControls = null;
let hearButtons = [];
let hearHelp = null;

// `fromField` is a question typed in the ask field: its text, mark and field go; a chip leaves a draft in the field alone.
function submit(text, fromVoice = false, fromField = false, defaultQuestion = false) {
  const value = String(text || "").trim();
  const typedOnset = fromField ? onsets.take({ fromVoice: false }) : null;
  if (fromField) {
    input.value = "";
    autosize();
  }
  queueAsk(value, modeToSend(app.toggle, value), fromVoice, null, null, { typedOnset, defaultQuestion, fromField });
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
  mount(chipRow, list.map((text) => h("button", { class: "chip-btn", type: "button", onclick: () => submit(text, false, false, text === DEFAULT_QUESTION) }, text)));
}

const answerModes = createAnswerModeStore(browserStorage());

function setToggle(mode) {
  app.toggle = mode;
  answerModes.save(mode);
  for (const [value, button] of modeButtons) {
    button.setAttribute("aria-pressed", String(value === mode));
    button.classList.toggle("on", value === mode);
  }
}

function currentView() {
  const run = app.current;
  const thinking = !!(run && run.speak && !isFinished(run.status));
  return turnView({ native: app.voice, playing: playback.active(), thinking, playbackAware: hasPlaybackBridge() });
}

function setVoice(state) {
  app.voice = state;
  onsets.voiceState(state);
  if (state === "recording") turnDevice.mark();
  else if (state === "idle" || state === "listening" || state === "error") turnDevice.drop();
  if (state !== "recording") Object.assign(app, { level: 0, elapsed: 0 });
  if (state === "recording" || state === "transcribing") pauseSound();
  if (state === "transcribing") followUp.renew();
  refreshVoice();
}

function setLevel(level, elapsed) {
  app.level = level;
  app.elapsed = elapsed;
  refreshVoice();
}

// The mic button and the label always show whose turn it is, in the ask bar and in the watch view.
function refreshVoice() {
  const view = currentView();
  askbar.dataset.voice = view;
  const wakeStarted = view === "recording" && onsets.startedByWake();
  for (const controls of [askControls, watchControls, followUpControls]) if (controls) controls.update(view, app.elapsed, app.level, wakeStarted);
}

// Everything the page plays stops, and what was waiting is dropped (a new turn, a tap to interrupt).
function silenceAll() {
  stopAudio();
  along.silence();
  playback.clear();
}

// The spoken-answer level the shell sends or the stored setting gives; off silences what is playing.
function setSpokenDetail(level) {
  app.spokenDetail = level;
  rememberSpokenDetail(browserStorage(), level);
  if (!speaksAnswers(level)) stopAudio();
  paintHear();
}

// The user has the turn: sound stops now; an answer or remark that is waiting stays waiting and plays after the turn.
// The shell lowers (about 0.7) or restores (1) the page's audio while it listens for a barge-in.
function setDuck(level) {
  duck = duckLevel(level);
  audio.volume = duck;
  along.setDuck(duck);
}

function pauseSound() {
  audio.pause();
  playback.end("answer");
  along.pause();
  stopSpeaking();
}

// The id of the answer on screen, or null on any other page.
function openAnswerId() {
  return app.route.view === "doc" && app.current && app.current.status === "done" ? app.current.id : null;
}

function onMic() {
  const action = micAction(currentView());
  if (action === "none") return;
  if (action !== "send") {
    silenceAll();
    onsets.markTap();
    turnDevice.mark();
  }
  startVoice();
}

// The follow-up mic marks the answer on screen before it starts listening; its transcript becomes that answer's follow-up.
function onFollowUpMic(cur) {
  const action = micAction(currentView());
  if (action === "none") return;
  if (action !== "send" && cur.id) followUp.mark(cur.id);
  onMic();
}

// How much is read aloud, chosen on the page itself: a plain browser tab (and the extension's tab) has no app around it,
// so with the phone app the app's Settings stays the only selector and nothing is built here.
function buildHear() {
  if (hasVoice()) return null;
  hearButtons = SPOKEN_DETAILS.map((level) => [level, h("button", { type: "button", class: "seg", "aria-pressed": "false", onclick: () => setSpokenDetail(level) }, HEAR_LABELS[level])]);
  hearHelp = h("p", { class: "muted small" });
  return h("div", { class: "toggle wide", role: "group", "aria-label": "Read answers aloud" }, hearButtons.map(([, button]) => button));
}

// The marked level is the one the next question sends, so a level the page does not know is never shown as chosen.
function paintHear() {
  if (!hearHelp) return;
  const level = spokenDetailOf(app.spokenDetail);
  for (const [value, button] of hearButtons) {
    button.setAttribute("aria-pressed", String(value === level));
    button.classList.toggle("on", value === level);
  }
  hearHelp.textContent = HEAR_HELP[level];
}

function buildAskbar() {
  input = h("textarea", { class: "field", rows: 1, placeholder: "Ask about the TV", enterkeyhint: "send", "aria-label": "Question", autocomplete: "off" });
  input.addEventListener("input", () => {
    onsets.typing(input.value);
    autosize();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit(input.value, false, true);
    }
  });
  chipRow = h("div", { class: "chips-row", role: "group", "aria-label": "Suggestions" });
  modeButtons = [
    [QUICK, h("button", { type: "button", class: "seg", onclick: () => setToggle(QUICK) }, "Quick")],
    [ACCURATE, h("button", { type: "button", class: "seg", onclick: () => setToggle(ACCURATE) }, "Accurate")],
  ];
  const toggle = h("div", { class: "toggle", role: "group", "aria-label": "Default answer mode" }, modeButtons.map(([, b]) => b));
  const hear = buildHear();
  if (hasVoice()) {
    const wakeText = wakeTextLine;
    const wakeStateText = wakeStateLine;
    const wakeStop = () => wakeStopText(wakePhrase());
    askControls = createVoiceControls({ onMic, onCancel: () => cancelVoice(), wakeText, wakeStateText, wakeStop });
    watchControls = createVoiceControls({ onMic, onCancel: () => cancelVoice(), wakeText, wakeStateText, wakeStop });
  }
  const send = h("button", { type: "button", class: "send", "aria-label": "Send", onclick: () => submit(input.value, false, true) }, icon("chevron"));
  mount(askbar, chipRow, h("div", { class: "row" }, toggle), hear, hearHelp, askControls ? askControls.row : null, h("div", { class: "compose" }, input, askControls ? askControls.mic : null, send));
  setToggle(app.toggle);
  paintHear();
  renderChips();
  refreshVoice();
}

// ---- start ---------------------------------------------------------------------------------------

async function start() {
  applyPhoneTheme();
  clear(strip);
  buildAskbar();
  textFocus = trackTextFocus(document);
  watchVisibility(document, { onHidden: () => { app.loop += 1; }, onVisible: () => { if (!app.signedOut) startScreenLoop(); } });
  renderStrip();
  renderStage();
  const bridge = install({ ask: (text, mode, meta) => queueAsk(text, voiceMode(mode, app.toggle, text), true, followUp.take(openAnswerId()), meta), voice: setVoice, level: setLevel, stopPlayback: silenceAll, duck: setDuck, spokenDetail: setSpokenDetail, sendAfter: (seconds) => { app.sendAfter = sendAfterOf(seconds); }, cancel: cancelAnswer, stand: (on) => setStand(on) });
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
  try {
    app.features = (await api("/v1/me")).features || {};
  } catch {
    app.features = {};
  }
  if (app.features.watchalong) await along.boot();
  window.addEventListener("hashchange", applyRoute);
  window.addEventListener("pagehide", (event) => {
    if (!event.persisted) along.endOnLeave();
  });
  applyRoute();
  loadHistory();
  loadTvs(true);
  startScreenLoop();
  setInterval(() => !document.hidden && loadTvs(true), TVS_REFRESH_MS);
  document.addEventListener("visibilitychange", () => !document.hidden && loadTvs(true));
}

start();
