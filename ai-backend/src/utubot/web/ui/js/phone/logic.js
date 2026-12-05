// Pure helpers of the phone page: the speed cue, the suggestion chips, the clock. No DOM, no network.

export const QUICK = "quick";
export const ACCURATE = "accurate";
export const AUTO = "auto";
export const DEFAULT_QUESTION = "What am I seeing?";
// Shown when the server understood no words in a voice turn; such a turn asks nothing.
export const NO_WORDS_NOTICE = "I didn't catch any words";
// What the voice turn understood, shown before its answer arrives.
export function heardNotice(text) {
  return `Heard: ${String(text || "").trim()}`;
}
// How much of a spoken answer is read aloud: off, short (the direct answer), medium (the answer and the key facts), full (all of it).
export const SPOKEN_DETAILS = ["off", "short", "medium", "full"];
export const DEFAULT_SPOKEN_DETAIL = "medium";
export const SPOKEN_AUTO = "auto";

// The same cues as the backend: the speed cues are fixed here, the spoken-level cues come from `/v1/me` (`spoken_cues`,
// the server's `research_spoken.spoken_cues`), so the page and the server read one table. The backend is the judge; this
// only decides which toggle value to send and which level a typed cue picks. Several-word cues count anywhere; a bare
// word only at the start or end of the question or set off by punctuation, and not before a conjunction ("Fast and Furious").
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

// The level the shell or the stored setting names; anything else is the default.
export function spokenDetailOf(value) {
  return SPOKEN_DETAILS.includes(value) ? value : DEFAULT_SPOKEN_DETAIL;
}

export function speaksAnswers(level) {
  return spokenDetailOf(level) !== "off";
}

// The body of `POST /v1/me/research`: the level the user set goes with every question; `auto` (no level set on this
// page) lets the server use the stored setting.
export function askBody(question, mode, spokenDetail, extra = {}) {
  const level = SPOKEN_DETAILS.includes(spokenDetail) ? spokenDetail : SPOKEN_AUTO;
  return { question, mode, spoken_detail: level, ...extra };
}

// The spoken-level cues of the server, `{ short: [...], full: [...] }`; the built-in ones until `/v1/me` has answered.
export let spokenCues = { short: ["briefly", "in short", "quickly"], full: ["in detail", "tell me everything", "read it all"] };
export function setSpokenCues(cues) {
  if (cues && Array.isArray(cues.short) && Array.isArray(cues.full)) spokenCues = cues;
}

// A cue's words, joined by any spaces, as a regular expression source.
function cueSource(phrase) {
  return phrase.split(/\s+/).map(escapeRegex).join("\\s+");
}

function escapeRegex(word) {
  return word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// The level a typed cue picks, the rule of `research_spoken.resolve_spoken`: a cue at the start or the end of the question
// (the longest cue of both lists wins), for this question only; the setting stands otherwise.
export function spokenDetailFor(setting, text) {
  const value = String(text || "").replace(/\s+/g, " ").trim();
  const cues = [...spokenCues.short.map((p) => [p, "short"]), ...spokenCues.full.map((p) => [p, "full"])].sort((a, b) => b[0].length - a[0].length);
  for (const [phrase, level] of cues) {
    const body = cueSource(phrase);
    const head = new RegExp(`^${body}(?![\\p{L}\\p{N}_])`, "iu").test(value);
    const tail = new RegExp(`(?<![\\p{L}\\p{N}_])${body}[\\s.!?]*$`, "iu").test(value);
    if (head || tail) return level;
  }
  return SPOKEN_DETAILS.includes(setting) ? setting : SPOKEN_AUTO;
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

// `#/r/<id>` is a research document, `#/s/<id>` a session (the thread of one video); anything else is home.
export function parseRoute(hash) {
  if (/^#\/w\/?$/.test(String(hash || ""))) return { view: "watch", id: null };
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
  draft: { label: "The recording hit its limit. Tap to send.", icon: "chevron", disabled: false, cancel: true },
  transcribing: { label: "Understanding...", icon: "spinner", disabled: true, cancel: false },
  thinking: { label: "Thinking…", icon: "mic", disabled: false, cancel: false },
  speaking: { label: "Speaking… tap to stop", icon: "stop", disabled: false, cancel: false },
  error: { label: "Voice error", icon: "mic", disabled: false, cancel: false },
};

// The label of the wake view: names the phrase when the shell tells it, else the generic text.
export function wakeLabel(phrase) {
  const text = typeof phrase === "string" ? phrase.trim() : "";
  return text ? `Say ${text} or tap the mic` : VOICE_VIEWS.wake.label;
}

// The view of the turn from what the shell reports (`native`: idle, listening = wake word on, recording, transcribing,
// asking, speaking, error), whether the page's own audio plays and whether an answer is being worked out.
// `playbackAware` is false for a shell without the playback calls: it reports `listening` without a wake word, so that is not shown.
export function turnView({ native = "idle", playing = false, thinking = false, playbackAware = true } = {}) {
  if (native === "error") return "error";
  if (native === "recording") return "recording";
  if (native === "draft") return "draft";
  if (native === "transcribing" || native === "asking") return "transcribing";
  if (playing || native === "speaking") return "speaking";
  if (thinking) return "thinking";
  return native === "listening" && playbackAware ? "wake" : "idle";
}

// What the mic button does in a view. `interrupt` stops all playback first, then asks the shell to record.
export function micAction(view) {
  if (view === "recording" || view === "draft") return "send";
  if (view === "speaking") return "interrupt";
  if (view === "transcribing") return "none";
  return "start";
}

// While the user records or waits for the transcript, nothing of ours may play.
export function userHasTurn(view) {
  return view === "recording" || view === "draft" || view === "transcribing";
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

export function addHeld(list, text, now) {
  const card = { id: now + ":" + text, text: String(text || ""), at: now };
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
export const BLANK_NOTICE = NO_WORDS_NOTICE;
const IGNORED_REASON = {
  filler: "sounds like background noise",
  "judge-unclear": "not a question",
  short: "not a question",
  empty: "empty",
  wake: "empty",
  "own-voice": "my own voice",
};

export function ignoredNotice(text, code) {
  return `Heard "${String(text || "").trim()}" and ignored it (${IGNORED_REASON[code] || "not a question"})`;
}

export function normalizeSpeech(text) {
  return String(text || "").toLowerCase().replace(/[^\p{L}\p{N}\s]+/gu, " ").replace(/\s+/g, " ").trim();
}

export const OWN_VOICE_MIN_WORDS = 4;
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

// The page's own spoken answer, heard back as a turn: at least 4 words, the heard words in order, and at least 80% of
// them inside a nearby window of 1.5 x the heard words of what it said, while the speech and its tail last
// (`ownVoiceWindowMs`, counted from when the audio started). Whole words only. A question (ends with "?" or starts with a
// question word) is own voice only when every word matches.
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
