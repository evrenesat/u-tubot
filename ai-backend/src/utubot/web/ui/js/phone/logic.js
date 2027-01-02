// Pure helpers of the phone page: the speed cue, the suggestion chips, the clock. No DOM, no network.

export const QUICK = "quick";
export const ACCURATE = "accurate";
export const AUTO = "auto";
export const DEFAULT_QUESTION = "What am I seeing?";
// Shown when the server understood no words in a voice turn; such a turn asks nothing.
export const NO_WORDS_NOTICE = "I didn't catch any words";
// Shown when the owner cancels a held question before its "Send after" time.
export const CANCELLED_NOTICE = "Cancelled";
// Shown when a second question arrives while one is still waiting its "Send after" time: the new one is the one sent.
export const REPLACE_NOTICE = "The held question was replaced";
// Shown while a question that is already on its way to the server is being cancelled.
export const CANCELLING_NOTICE = "Cancelling";
// Shown when the server would not cancel the answer.
export const CANCEL_FAILED_NOTICE = "Could not cancel";
// Shown when a spoken cancel or stop finds nothing to cancel: no held question, no running answer, nothing playing.
export const NOTHING_TO_CANCEL_NOTICE = "Nothing to cancel";
// What the voice turn understood, shown before its answer arrives.
export const HEARD_MAX_CHARS = 140;
export function heardNotice(text) {
  const said = String(text || "").trim();
  return `Heard: ${said.length > HEARD_MAX_CHARS ? said.slice(0, HEARD_MAX_CHARS).trimEnd() + "…" : said}`;
}
// The "Send after" hold: how long a question waits before it is sent, in whole seconds.
export const SEND_AFTER_MIN_S = 0;
export const SEND_AFTER_DEFAULT_S = 3;
export const SEND_AFTER_MAX_S = 10;
export const MS_PER_S = 1000;
// The "Send after" setting: empty or bad is the default, anything else whole seconds clamped to the range.
export function sendAfterOf(value) {
  if (value === null || value === undefined || value === "") return SEND_AFTER_DEFAULT_S;
  const n = Math.round(Number(value));
  if (!Number.isFinite(n)) return SEND_AFTER_DEFAULT_S;
  return Math.min(SEND_AFTER_MAX_S, Math.max(SEND_AFTER_MIN_S, n));
}
// The words a spoken turn may use to cancel: the whole text is "cancel" or "stop", any case, trailing spaces or . ! ? allowed.
const CANCEL_WORD = /^(cancel|stop)[\s.!?]*$/i;
export function isCancelWord(text) {
  return CANCEL_WORD.test(String(text || "").trim());
}
// The statuses a research has reached its end: done, failed or cancelled.
export function isFinished(status) {
  return status === "done" || status === "failed" || status === "cancelled";
}
// The hold timer of the phone page: `begin` holds an item for `seconds` (0 sends at once), `cancel` takes it back,
// and when the timer fires the hold is cleared before `send` runs, so a throwing send leaves nothing held.
export function createGrace({ send, now = () => Date.now(), timer = setTimeout, clear = clearTimeout }) {
  let held = null;
  let handle = null;
  return {
    begin(item, seconds) {
      if (handle !== null) clear(handle);
      handle = null;
      held = null;
      const ms = sendAfterOf(seconds) * MS_PER_S;
      if (ms <= 0) return false;
      held = { item, due: now() + ms };
      handle = timer(() => {
        const got = held;
        held = null;
        handle = null;
        if (got) send(got.item);
      }, ms);
      return true;
    },
    cancel() {
      if (handle !== null) clear(handle);
      handle = null;
      const got = held;
      held = null;
      return got ? got.item : null;
    },
    current() {
      return held ? held.item : null;
    },
    left() {
      return held ? Math.max(0, Math.ceil((held.due - now()) / MS_PER_S)) : 0;
    },
  };
}
// How much of a spoken answer is read aloud: off, short (the direct answer), medium (the answer and the key facts), full (all of it).
export const SPOKEN_DETAILS = ["off", "short", "medium", "full"];
export const DEFAULT_SPOKEN_DETAIL = "medium";

// The page's own selector, for a plain browser tab where the phone app's Settings is not around: the short label of each
// level and the one line that explains it, the same words as the phone app's Settings screen.
export const HEAR_LABELS = { off: "Off", short: "Short", medium: "Medium", full: "Full" };
export const HEAR_HELP = {
  off: "Nothing is read aloud.",
  short: "The direct answer.",
  medium: "The answer and the key facts.",
  full: "Reads the whole answer.",
};

// The same cues as the backend (`research.detect_mode`); the backend is the judge, this only decides which toggle
// value to send so a typed cue wins over the toggle. Several-word cues count anywhere; a bare word only at the start
// or end of the question or set off by punctuation, and not before a conjunction ("Fast and Furious").
const MULTI_CUE = /(^|[^\p{L}\p{N}_])(be\s+quick|short\s+answer|in\s+one\s+line|k[ıiIİ]saca\s+anlat)(?![\p{L}\p{N}_])/iu;
const SINGLE_CUE = /(^|[^\p{L}\p{N}_])(quickly|quick|fast|briefly|h[ıiIİ]zl[ıiIİ]|k[ıiIİ]saca)(?![\p{L}\p{N}_])/giu;
const TITLE_JOINERS = new Set(["and", "ve", "the", "&", "or", "of", "a", "an", "ile"]);

export function hasSpeedCue(text) {
  const value = String(text || "").replace(/\s+/g, " ").trim();
  if (MULTI_CUE.test(value)) return true;
  for (const m of value.matchAll(SINGLE_CUE)) {
    const start = m.index + m[1].length;
    const before = value.slice(0, start).trimEnd();
    const after = value.slice(start + m[2].length).trimStart();
    const next = (after.split(" ")[0] || "").toLowerCase().replace(/[,;:!?.)-]+$/, "");
    const setOff = /[,;:!?.(-]$/.test(before) || /^[,;:!?.)-]/.test(after);
    const atEnd = after.replace(/[ .!?]+/g, "") === "";
    const atStart = before === "" && !TITLE_JOINERS.has(next);
    if (setOff || atEnd || atStart) return true;
  }
  return false;
}

// What to send as `mode`: a typed cue or a quick toggle is quick; the accurate toggle is "auto" so a cue still counts.
export function modeToSend(toggle, text) {
  if (hasSpeedCue(text)) return AUTO;
  return toggle === QUICK ? QUICK : AUTO;
}

// The mode a voice turn sends: the shell's named mode (quick or accurate) when it gives one, else the chosen default; a typed cue still wins.
export function voiceMode(requested, toggle, text) {
  return modeToSend(requested === QUICK || requested === ACCURATE ? requested : toggle, text);
}

export const ANSWER_MODE_KEY = "utubot_answer_mode";

// The chosen default answer mode (Quick or Accurate), kept per device in the page's storage; anything else is Accurate.
export function answerModeOf(value) {
  return value === QUICK ? QUICK : ACCURATE;
}

// Reads and writes the default answer mode. A storage that refuses (private mode, full) keeps the choice for this page only.
export function createAnswerModeStore(storage) {
  return {
    load() {
      try {
        return answerModeOf(storage && storage.getItem(ANSWER_MODE_KEY));
      } catch {
        return ACCURATE;
      }
    },
    save(mode) {
      try {
        if (storage) storage.setItem(ANSWER_MODE_KEY, answerModeOf(mode));
      } catch {
        /* the choice lasts until reload */
      }
    },
  };
}

export const SPOKEN_DETAIL_KEY = "utubot_spoken_detail";

// The level the shell or the stored setting names. An unknown value keeps `last` (the level the page knew before, or the
// default when it never knew one): a shell message that is garbled or arrives late never turns speech on.
export function spokenDetailOf(value, last = DEFAULT_SPOKEN_DETAIL) {
  if (SPOKEN_DETAILS.includes(value)) return value;
  return SPOKEN_DETAILS.includes(last) ? last : DEFAULT_SPOKEN_DETAIL;
}

// `?spoken=off|short|medium|full` of the page address; anything else is not a level.
export function spokenFromSearch(search) {
  try {
    const value = new URLSearchParams(search || "").get("spoken");
    return SPOKEN_DETAILS.includes(value) ? value : null;
  } catch {
    return null;
  }
}

// The level the page starts with: the address (the shell passes it on every load), else the level it saved last time.
export function startSpokenDetail(search, storage) {
  const fromAddress = spokenFromSearch(search);
  if (fromAddress) return fromAddress;
  let saved = null;
  try {
    saved = storage && storage.getItem(SPOKEN_DETAIL_KEY);
  } catch {
    saved = null;
  }
  return spokenDetailOf(saved);
}

// Keeps the last known level in the page's storage; a storage that refuses keeps it for this page only.
export function rememberSpokenDetail(storage, level) {
  try {
    if (storage && SPOKEN_DETAILS.includes(level)) storage.setItem(SPOKEN_DETAIL_KEY, level);
  } catch {
    /* the level lasts until reload */
  }
}

export function speaksAnswers(level) {
  return spokenDetailOf(level) !== "off";
}

// The body of `POST /v1/me/research`: the spoken-answer level goes with every question.
export function askBody(question, mode, spokenDetail, extra = {}) {
  return { question, mode, spoken_detail: spokenDetailOf(spokenDetail), ...extra };
}

// The language the recogniser heard a spoken question in (`meta.language`, what the shell hands over with the
// transcript), as the plain code the server answers in (`tr-TR` is `tr`), or null when the shell said none. It rides
// as `question_language`, so the server answers in the language the question was spoken in instead of guessing from
// the transcribed words.
const LANGUAGE_CODE = /^[a-z]{2,3}(-[a-z0-9]{2,8})*$/;

export function spokenLanguage(meta) {
  const value = meta && typeof meta.language === "string" ? meta.language.trim().toLowerCase() : "";
  return LANGUAGE_CODE.test(value) ? value.split("-")[0] : null;
}

export function clock(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

// The title of an answer: the document's title, else the question (a short acknowledgement has no document). Never the screen.
export function answerTitle(question, answer) {
  const doc = answer && answer.document;
  const title = doc && typeof doc.title === "string" ? doc.title.trim() : "";
  const asked = String(question || "").trim();
  return title || asked || DEFAULT_QUESTION;
}

export function onScreenTitle(state) {
  if (!state) return "";
  return state.title || (state.film && state.film.name) || (state.focused && state.focused.title) || "";
}

const PLAYING = ["player", "film"];

export function suggestions(state) {
  if (!state) return ["What can I ask?"];
  if (PLAYING.includes(state.screen)) {
    return ["Who is this?", "Where is this?", "What's happening?", "Is this true?", "More like this"];
  }
  if (state.focused && state.focused.title) return ["What is this about?", "Is this worth watching?", "More like this"];
  if (state.screen === "search") return ["What should I watch?", "Which is best?"];
  return ["What am I seeing?", "What should I watch?"];
}

export function stateLine(state) {
  if (!state) return "Nothing on the TV yet";
  const where = { player: "Watching", film: "Watching", browse: "Browsing", search: "Searching", channel: "Channel", settings: "Settings" }[state.screen] || "On the TV";
  if (PLAYING.includes(state.screen) && state.position_s != null) {
    const total = state.duration_s ? " / " + clock(state.duration_s) : "";
    return `${state.paused ? "Paused" : where} · ${clock(state.position_s)}${total}`;
  }
  return where;
}

const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const SCREEN_ICON = { browse: "films", search: "tv", channel: "tv", player: "play", film: "films", settings: "settings", other: "tv" };
const SCREEN_NAME = { browse: "Browsing", search: "Searching", channel: "Channel", player: "Watching", film: "Watching", settings: "Settings", other: "On the TV" };
const NOTHING = { kind: "none", title: "Nothing playing", line: "", icon: null, image: null };

// What the "Now on TV" strip shows. "none": no box, one text line. "card": the icon and a title on a dark card.
// "poster": a YouTube video's poster. "frame": the live frame of a film. `frameUrl` is the film frame's address;
// an address in `broken` did not load, so the card shows instead.
export function stripContent(state, { frameUrl = null, broken = new Set() } = {}) {
  if (!state || state.screen === "away") return NOTHING;
  const line = stateLine(state);
  if (state.screen === "film" && state.film && state.film.name) {
    if (frameUrl && !broken.has(frameUrl)) return { kind: "frame", title: state.film.name, line, icon: "films", image: frameUrl };
    return { kind: "card", title: state.film.name, line, icon: "films", image: null };
  }
  if (state.screen === "player" && VIDEO_ID.test(state.video_id || "")) {
    const title = state.title || "Video";
    const image = "https://i.ytimg.com/vi/" + state.video_id + "/mqdefault.jpg";
    if (broken.has(image)) return { kind: "card", title, line, icon: "play", image: null };
    return { kind: "poster", title, line, icon: "play", image };
  }
  const title = state.screen === "player" || state.screen === "film" ? onScreenTitle(state) || "Playing" : SCREEN_NAME[state.screen] || "On the TV";
  return { kind: "card", title, line, icon: SCREEN_ICON[state.screen] || "tv", image: null };
}

export function progress(state) {
  if (!state || !state.duration_s || state.position_s == null) return 0;
  return Math.max(0, Math.min(1, state.position_s / state.duration_s));
}

// The answer player's bar: the real audio time over its length, and only for the player that owns the audio element.
// A paused or ended element keeps its position, so the bar stops with the sound.
export function playerFraction(audio, active) {
  if (!active || !audio || !audio.duration) return 0;
  return Math.max(0, Math.min(1, audio.currentTime / audio.duration));
}

export function stepLabel(kind) {
  return { context: "Screen", vision: "Picture", search: "Search", read: "Reading", write: "Writing" }[kind] || kind;
}

export function youtubeUrl(id, start) {
  if (!/^[A-Za-z0-9_-]{11}$/.test(id || "")) return null;
  const t = Number(start) > 0 ? "&t=" + Math.floor(Number(start)) + "s" : "";
  return "https://www.youtube.com/watch?v=" + id + t;
}

export const IMAGE_PREFIX = "/v1/me/research/image?u=";

export function isProxyImage(url) {
  return typeof url === "string" && url.startsWith(IMAGE_PREFIX);
}

export function externalHref(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

const RELOAD_KEY = "utubot_phone_reload";
export const RELOAD_GAP_MS = 60_000;

// Reload once after a 401, never more than once a minute (the native shell re-signs only on a failed navigation).
export function mayReload(storage, now) {
  try {
    const last = Number(storage.getItem(RELOAD_KEY) || 0);
    if (now - last < RELOAD_GAP_MS) return false;
    storage.setItem(RELOAD_KEY, String(now));
    return true;
  } catch {
    return false;
  }
}

// ---- routes, theme, document meta -------------------------------------------------------------------

export const THEMES = ["auto", "light", "dark"];

// `?theme=auto|light|dark` of the page address; anything else is auto.
export function themeFromSearch(search) {
  try {
    const value = new URLSearchParams(search || "").get("theme");
    return THEMES.includes(value) ? value : "auto";
  } catch {
    return "auto";
  }
}

// The scheme the page shows for a theme choice and the device's current preference.
export function effectiveTheme(theme, prefersDark) {
  if (theme === "light" || theme === "dark") return theme;
  return prefersDark ? "dark" : "light";
}

export const THEME_COLOR = { dark: "#090b10", light: "#f4f6fb" };

// `#/w` is watching along, `#/t` the taste profile, `#/r/<id>` a research document, `#/s/<id>` a session (the thread of
// one video); anything else is home.
export function parseRoute(hash) {
  if (/^#\/w\/?$/.test(String(hash || ""))) return { view: "watch", id: null };
  if (/^#\/t\/?$/.test(String(hash || ""))) return { view: "taste", id: null };
  const m = /^#\/([rs])\/(\d{1,12})\/?$/.exec(String(hash || ""));
  if (!m) return { view: "home", id: null };
  return { view: m[1] === "r" ? "doc" : "session", id: m[2] };
}

export function sessionHash(id) {
  return "#/s/" + encodeURIComponent(id);
}

export function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

export function docHash(id) {
  return "#/r/" + encodeURIComponent(id);
}

// "Quick, because you said 'be quick'" from the mode and the backend's `mode_reason`.
export function modeReasonText(mode, reason) {
  const name = mode === QUICK ? "Quick" : "Accurate";
  const value = String(reason || "default");
  if (value.startsWith("cue:")) return `${name}, because you said '${value.slice(4)}'`;
  if (value === "toggle") return `${name}, because you chose ${name}`;
  return `${name} by default`;
}

export function initials(site) {
  const word = String(site || "").replace(/^www\./, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  return (word.slice(0, 1) || "?").toUpperCase();
}

// ---- the push-to-talk turn -----------------------------------------------------------------------------
// One look tells whose turn it is: idle (tap to ask), recording (you speak), transcribing, thinking, speaking.

export const HOLD_MAX_MS = 30_000;

export const VOICE_VIEWS = {
  idle: { label: "Tap the mic to ask", icon: "mic", disabled: false, cancel: false },
  wake: { label: "Say R2T4 or tap the mic", icon: "mic", disabled: false, cancel: false },
  recording: { label: "Listening. Tap to send.", icon: "stop", disabled: false, cancel: true },
  transcribing: { label: "Understanding...", icon: "spinner", disabled: true, cancel: false },
  thinking: { label: "Thinking…", icon: "mic", disabled: false, cancel: false },
  speaking: { label: "Speaking… tap to stop", icon: "stop", disabled: false, cancel: false },
  error: { label: "Voice error", icon: "mic", disabled: false, cancel: false },
};

function pausedUntilMs(mode) {
  const text = typeof mode === "string" ? mode.trim() : "";
  const match = /^paused:(\d+)$/.exec(text);
  if (!match) return null;
  const until = Number(match[1]);
  return Number.isFinite(until) ? until : null;
}

function localClock(ms) {
  const when = new Date(ms);
  const hours = String(when.getHours()).padStart(2, "0");
  const minutes = String(when.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

// The wake-word state line for paused or off, or null when the wake word is on (or an older shell does not tell it).
export function wakeStateLabel(mode, now = Date.now()) {
  const text = typeof mode === "string" ? mode.trim() : "";
  if (text === "off") return "Wake word off";
  const until = pausedUntilMs(text);
  if (until === null || until <= now) return null;
  return `Wake word paused until ${localClock(until)}`;
}

// The label of the wake view: paused or off wins, else names the phrase when the shell tells it, else the generic text.
export function wakeLabel(phrase, mode = null, now = Date.now()) {
  const state = wakeStateLabel(mode, now);
  if (state) return state;
  const text = typeof phrase === "string" ? phrase.trim() : "";
  return text ? `Say ${text} or tap the mic` : VOICE_VIEWS.wake.label;
}

// The view of the turn from what the shell reports (`native`: idle, listening = wake word on, recording, transcribing,
// asking, speaking, error), whether the page's own audio plays and whether an answer is being worked out.
// `playbackAware` is false for a shell without the playback calls: it reports `listening` without a wake word, so that is not shown.
export function turnView({ native = "idle", playing = false, thinking = false, playbackAware = true } = {}) {
  if (native === "error") return "error";
  if (native === "recording") return "recording";
  if (native === "transcribing" || native === "asking") return "transcribing";
  if (playing || native === "speaking") return "speaking";
  if (thinking) return "thinking";
  return native === "listening" && playbackAware ? "wake" : "idle";
}

// What the mic button does in a view. `interrupt` stops all playback first, then asks the shell to record.
export function micAction(view) {
  if (view === "recording") return "send";
  if (view === "speaking") return "interrupt";
  if (view === "transcribing") return "none";
  return "start";
}

// While the user records or waits for the transcript, nothing of ours may play.
export function userHasTurn(view) {
  return view === "recording" || view === "transcribing";
}

// The running time of a recording as mm:ss (a recording can run for the whole cap).
export function recordingText(elapsedS) {
  const s = Math.max(0, Math.floor(Number(elapsedS) || 0));
  const minutes = Math.floor(s / 60);
  return `${String(minutes).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

// What a wake-started recording shows under its timer: the wake phrase ends it too, as well as a tap.
export function wakeStopText(phrase) {
  const text = typeof phrase === "string" ? phrase.trim() : "";
  return text ? `Say ${text} again or tap to send` : "Say the wake phrase again or tap to send";
}


// A level from 0 to 1 as a count of lit meter bars.
export function meterBars(level, bars = 5) {
  const value = Math.min(1, Math.max(0, Number(level) || 0));
  return Math.round(value * bars);
}

// A spoken item that became ready while the user had the turn: play it after (`play`), or only show it (`text`) when it waited too long.
export function heldSpeechPlan(heldMs, maxMs = HOLD_MAX_MS) {
  return heldMs > maxMs ? "text" : "play";
}

// A question the intent gate held (`{held, text, reason}` from the server): the card's state, kept for the page.
export const HELD_TTL_MS = 24 * 60 * 60 * 1000;
export const HELD_KEEP = 5;

export function addHeld(list, text, now, parentId = null, language = null) {
  const card = {
    id: now + ":" + text,
    text: String(text || ""),
    at: now,
    parent: parentId || null,
    // the language the recogniser heard, kept so "Ask anyway" sends the question the way it was asked
    language: language || null,
  };
  return [card, ...list.filter((c) => c.text !== card.text)].slice(0, HELD_KEEP);
}

export function liveHeld(list, now) {
  return list.filter((c) => now - c.at < HELD_TTL_MS);
}

export function dismissHeld(list, id) {
  return list.filter((c) => c.id !== id);
}

export function isHeld(reply) {
  return Boolean(reply && reply.held === true);
}

// Input the page ignored (a held reason from the server, or the page's own voice): a notice that stays NOTICE_MS, never silence.
export const NOTICE_MS = 6_000;
// The spoiler toast of an answer with a hidden spoiler: it leaves by itself, no button, and blocks nothing.
export const SPOILER_TOAST = "This answer has a hidden spoiler";
export const SPOILER_TOAST_MS = 4_000;
export const SPOILER_SHOW = "Spoiler: tap to show";
export const SPOILER_HIDE = "Spoiler: tap to hide";
export function hasSpoiler(answer) {
  return (answer && answer.blocks || []).some((b) => b && b.type === "spoiler");
}
export const BLANK_NOTICE = NO_WORDS_NOTICE;
const IGNORED_REASON = {
  filler: "sounds like background noise",
  "judge-unclear": "didn't sound like a finished question",
  short: "not a question",
  empty: "empty",
  wake: "empty",
  tv_audio_suspect: "sounded like the show",
  tv_audio_subtitles: "sounded like the show",
  "own-voice": "my own voice",
};

export function ignoredNotice(text, code) {
  return `Heard "${String(text || "").trim()}" and ignored it (${IGNORED_REASON[code] || "not a question"})`;
}

export function normalizeSpeech(text) {
  return String(text || "").toLowerCase().replace(/[^\p{L}\p{N}\s]+/gu, " ").replace(/\s+/g, " ").trim();
}

export const OWN_VOICE_MIN_WORDS = 3;
export const OWN_VOICE_SHARE = 0.8;
export const OWN_VOICE_WINDOW = 1.5;
const QUESTION_WORDS = new Set([
  "what", "who", "whom", "whose", "where", "when", "why", "how", "which", "is", "are", "was", "were", "do", "does", "did",
  "can", "could", "will", "would", "should", "shall", "may", "might", "have", "has", "had",
]);
// The speaking rate the echo window is estimated from, and the tail added after the estimated end of the speech.
export const SPEECH_WORDS_PER_MIN = 160;
export const OWN_VOICE_TAIL_MS = 15_000;

function wordsOf(text) {
  return normalizeSpeech(text).split(" ").filter(Boolean);
}

// The longest run of words that appear in order (not necessarily next to each other) in both lists.
function inOrderCount(a, b) {
  let prev = new Array(b.length + 1).fill(0);
  for (const x of a) {
    const row = [0];
    for (let j = 0; j < b.length; j += 1) row.push(x === b[j] ? prev[j] + 1 : Math.max(prev[j + 1], row[j]));
    prev = row;
  }
  return prev[b.length];
}

// How long the spoken text takes to say, plus the tail: the window in which its echo can still come back.
export function ownVoiceWindowMs(text) {
  return Math.ceil((wordsOf(text).length / SPEECH_WORDS_PER_MIN) * 60_000) + OWN_VOICE_TAIL_MS;
}

// The page's own spoken answer, heard back as a turn: at least 3 words, the heard words in order, and at least 80% of
// them inside a nearby stretch of 1.5 x the heard words of what it said, while the speech and its tail last
// (`ownVoiceWindowMs`, counted from when the audio started). Whole words only. A question (ends with "?" or starts with
// a question word) is own voice only when every heard word is found in that stretch.
export function isOwnVoice(heard, spoken, now) {
  if (!spoken || now - spoken.at > ownVoiceWindowMs(spoken.text)) return false;
  const words = wordsOf(heard);
  if (words.length < OWN_VOICE_MIN_WORDS) return false;
  const said = wordsOf(spoken.text);
  const question = isQuestion(heard);
  const need = question ? words.length : OWN_VOICE_SHARE * words.length;
  const span = Math.ceil(OWN_VOICE_WINDOW * words.length);
  for (let start = 0; start < Math.max(1, said.length); start += 1) {
    if (inOrderCount(words, said.slice(start, start + span)) >= need) return true;
  }
  return false;
}

function isQuestion(text) {
  return /\?\s*$/.test(String(text || "").trim()) || QUESTION_WORDS.has(wordsOf(text)[0]);
}

// What the page does with a question before it asks: "blank" (nothing sent, the chip says so), "own-voice" (the page's own
// answer heard back: nothing sent), or "send". Only a chip asks for the default question, and it sends that text.
export function turnCheck(text, { fromVoice = false, defaultQuestion = false, force = false, spoken = null, now = 0 } = {}) {
  const value = String(text || "").trim();
  if (!value && !defaultQuestion) return { action: "blank", reason: "empty" };
  if (!force && fromVoice && isOwnVoice(value, spoken, now)) return { action: "ignored", reason: "own-voice" };
  return { action: "send", reason: null };
}
