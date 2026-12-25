// What the stand view shows: where the TV playback stands now, the minute line, the open answer and the next place of the card.
// Pure functions and named constants only — no DOM, no timer, no network.

import { stepLabel, stripContent } from "./logic.js";

// How often the stand redraws and moves its card, how far a move must carry it, and the share of the screen the card may take
// (so a drift always has room to move).
export const STAND_TICK_MS = 1_000;
export const STAND_DRIFT_MS = 10_000;
export const STAND_DRIFT_MIN_PX = 24;
export const STAND_BLOCK_MAX = 0.7;
// How long a finished answer stays on the stand, and how much of the question, the answer and the next title is read.
export const STAND_ANSWER_HOLD_MS = 120_000;
export const STAND_ANSWER_MAX_CHARS = 600;
export const STAND_QUESTION_MAX_CHARS = 120;
export const STAND_NEXT_MAX_CHARS = 80;

const MS_PER_S = 1000;
const SECONDS_PER_MINUTE = 60;
const CLOCK_DIGITS = 2;
const DEFAULT_SPEED = 1;
const PLAYING_SCREENS = ["player", "film"];
const PAUSED_LINE = "Paused · ";
const LISTENING_LINE = "Listening";
const UNDERSTANDING_LINE = "Understanding";
const NO_ANSWER_LINE = "No answer";
const NEXT_LINE = "Next: ";
const SPOILER_HIDDEN_LINE = "Spoiler hidden: ";
const ELLIPSIS = "…";

// The position of the TV now: the reported `position_s`, plus the speed times the seconds since the sample while it plays.
// `tv` is the reply of `GET /v1/me/screen` (`{age_s, state}`), `receivedAtMs` and `nowMs` the page's clock in ms. Never below 0,
// never past `duration_s` when the TV knows one.
export function livePosition(tv, receivedAtMs, nowMs) {
  const state = tv && tv.state;
  if (!state || state.position_s == null) return null;
  let position = Number(state.position_s) || 0;
  if (!state.paused) {
    const speed = Number(state.speed) || DEFAULT_SPEED;
    const sampled = (Number(state.sampled_ago_ms) || 0) / MS_PER_S;
    const age = Number(tv.age_s) || 0;
    const since = (Number(nowMs) - Number(receivedAtMs)) / MS_PER_S;
    position += speed * (sampled + age + since);
  }
  position = Math.max(0, position);
  const duration = Number(state.duration_s);
  if (duration > 0) position = Math.min(position, duration);
  return position;
}

// "47 min of 112" in whole minutes rounded down, "47 min" without a duration, "Paused · …" while the TV is paused,
// "" when there is no position.
export function minuteLine(state, positionS) {
  if (positionS == null) return "";
  const minutes = Math.floor(Math.max(0, Number(positionS)) / SECONDS_PER_MINUTE);
  const duration = Number(state && state.duration_s);
  const total = duration > 0 ? ` of ${Math.floor(duration / SECONDS_PER_MINUTE)}` : "";
  const line = `${minutes} min${total}`;
  return state && state.paused ? PAUSED_LINE + line : line;
}

// What the stand shows for the TV: the title of the "Now on TV" strip and the minute line, only while a video or a film is on.
export function nowPlaying(tv, receivedAtMs, nowMs) {
  const state = tv && tv.state;
  if (!state || !PLAYING_SCREENS.includes(state.screen)) return null;
  return { title: stripContent(state).title, line: minuteLine(state, livePosition(tv, receivedAtMs, nowMs)) };
}

// "HH:MM" in the phone's own time.
export function clockText(date) {
  const hours = String(date.getHours()).padStart(CLOCK_DIGITS, "0");
  const minutes = String(date.getMinutes()).padStart(CLOCK_DIGITS, "0");
  return `${hours}:${minutes}`;
}

// "Next: S2 E5" for the next episode — never its name, which can be a spoiler — else the next title cut short, else nothing.
export function nextUpLine(state) {
  const next = state && state.next;
  if (!next) return null;
  const season = episodeNumber(next.season);
  const episode = episodeNumber(next.episode);
  if (season !== null && episode !== null) return `${NEXT_LINE}S${season} E${episode}`;
  const title = typeof next.title === "string" ? next.title.trim() : "";
  return title ? NEXT_LINE + cutAtWord(title, STAND_NEXT_MAX_CHARS) : null;
}

// What the stand says while the owner talks: a word only for the two states that are not a question of theirs.
export function voiceLine(voiceState) {
  if (voiceState === "recording") return LISTENING_LINE;
  if (voiceState === "transcribing") return UNDERSTANDING_LINE;
  return "";
}

// The open research on the stand: the question, what it is doing, its spoken answer cut short and a spoiler's warning.
// Null when nothing is open, and when a done or a failed answer has stood for longer than STAND_ANSWER_HOLD_MS.
export function answerView(current, nowMs, doneAtMs) {
  if (!current) return null;
  if ((current.status === "done" || current.status === "failed") && nowMs - doneAtMs > STAND_ANSWER_HOLD_MS) return null;
  return {
    question: cutAtWord(current.question, STAND_QUESTION_MAX_CHARS),
    status: answerStatus(current),
    text: current.answer ? cutAtWord(current.answer.spoken, STAND_ANSWER_MAX_CHARS) : "",
    spoiler: spoilerWarning(current.answer),
  };
}

// The next place of the card, inside the screen and at least STAND_DRIFT_MIN_PX from the last place on at least one axis
// whenever that axis has room for such a move. A block wider or taller than the screen sits at 0 on that axis.
export function driftStep(prev, block, screen, rand) {
  const maxX = Math.max(0, screen.w - block.w);
  const maxY = Math.max(0, screen.h - block.h);
  const x = clampTo(prev && prev.x, maxX);
  const y = clampTo(prev && prev.y, maxY);
  const moves = [
    { axis: "x", sides: sidesOf(x, maxX) },
    { axis: "y", sides: sidesOf(y, maxY) },
  ].filter((move) => move.sides.length > 0);
  if (!moves.length) return { x, y };
  const move = pickOf(moves, rand);
  const [low, high] = pickOf(move.sides, rand);
  const place = placeIn([low, high], rand);
  return move.axis === "x" ? { x: place, y } : { x, y: place };
}

function episodeNumber(value) {
  const n = Number(value);
  return value != null && Number.isFinite(n) ? n : null;
}

// A text cut to `max` characters at the last word end before it, with an ellipsis; the whole text when it fits.
function cutAtWord(text, max) {
  const value = String(text == null ? "" : text);
  if (value.length <= max) return value;
  const head = value.slice(0, max);
  const end = head.lastIndexOf(" ");
  return (end > 0 ? head.slice(0, end) : head).trimEnd() + ELLIPSIS;
}

function answerStatus(current) {
  if (current.status === "failed") return NO_ANSWER_LINE;
  if (current.status !== "queued" && current.status !== "working") return "";
  const steps = current.steps || [];
  const last = steps[steps.length - 1];
  return last ? stepLabel(last.kind) : "";
}

// Only the warning of the first spoiler block: its markdown is never read, so no spoiler word can reach the stand.
function spoilerWarning(answer) {
  const blocks = (answer && answer.blocks) || [];
  const block = blocks.find((b) => b && b.type === "spoiler");
  return block ? SPOILER_HIDDEN_LINE + String(block.warning == null ? "" : block.warning) : null;
}

function clampTo(value, max) {
  const n = Math.floor(Number(value));
  if (!Number.isFinite(n)) return 0;
  return Math.min(max, Math.max(0, n));
}

// The two places a move of at least STAND_DRIFT_MIN_PX can land on one axis: below and above the current place.
function sidesOf(at, max) {
  const sides = [];
  if (at >= STAND_DRIFT_MIN_PX) sides.push([0, at - STAND_DRIFT_MIN_PX]);
  if (at + STAND_DRIFT_MIN_PX <= max) sides.push([at + STAND_DRIFT_MIN_PX, max]);
  return sides;
}

function pickOf(list, rand) {
  return list[Math.min(list.length - 1, Math.floor(rand() * list.length))];
}

function placeIn([low, high], rand) {
  return Math.min(high, low + Math.floor(rand() * (high - low + 1)));
}