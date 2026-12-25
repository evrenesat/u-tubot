// The stand view: one block on a black screen that holds the clock, the now playing line, the next
// place, the voice line and the open answer, and drifts slowly so the picture never burns in.
// What to show is decided by standlogic.js; this file only draws, times and moves.

import { h } from "../dom.js";
import { STAND_BLOCK_MAX, STAND_DRIFT_MS, STAND_TICK_MS, answerView, clockText, driftStep, nowPlaying, nextUpLine, voiceLine } from "./standlogic.js";

export function createStand({ root, getTv, getReceivedAt, getCurrent, getDoneAt, getVoice, exit, now, setTimer, clearTimer, screenSize }) {
  let block = null;
  let parts = null;
  let tick = null;
  let drift = null;
  let place = { x: 0, y: 0 };

  function build() {
    const clock = h("div", { class: "stand-clock" });
    const title = h("div", { class: "stand-title" });
    const minute = h("div", { class: "stand-minute" });
    const next = h("div", { class: "stand-next" });
    const voice = h("div", { class: "stand-voice" });
    const question = h("div", { class: "stand-question" });
    const status = h("div", { class: "stand-status" });
    const text = h("div", { class: "stand-text" });
    const spoiler = h("div", { class: "stand-spoiler" });
    const answer = h("div", { class: "stand-answer" }, question, status, text, spoiler);
    answer.hidden = true;
    const lines = h("div", { class: "stand-lines" }, title, minute, next, voice, answer);
    block = h("div", { class: "stand-block" }, clock, lines);
    parts = { clock, title, minute, next, voice, answer, question, status, text, spoiler };
    root.appendChild(block);
    root.addEventListener("click", () => exit());
  }

  function setLine(node, value) {
    node.textContent = value || "";
    node.hidden = !value;
  }

  function update() {
    if (!block) return;
    const nowMs = now();
    parts.clock.textContent = clockText(new Date(nowMs));
    const tv = getTv();
    const playing = nowPlaying(tv, getReceivedAt(), nowMs);
    setLine(parts.title, playing && playing.title);
    setLine(parts.minute, playing && playing.line);
    setLine(parts.next, nextUpLine(tv && tv.state));
    setLine(parts.voice, voiceLine(getVoice()));
    const answer = answerView(getCurrent(), nowMs, getDoneAt());
    parts.answer.hidden = !answer;
    if (answer) {
      parts.question.textContent = answer.question;
      parts.status.textContent = answer.status;
      parts.text.textContent = answer.text;
      setLine(parts.spoiler, answer.spoiler);
    } else {
      for (const node of [parts.question, parts.status, parts.text, parts.spoiler]) node.textContent = "";
    }
    if (answer) block.classList.add("has-answer");
    else block.classList.remove("has-answer");
  }

  // The block may take at most STAND_BLOCK_MAX of the screen, so the drift always has room to move.
  function driftMove() {
    if (!block) return;
    const screen = screenSize();
    const size = { w: Math.round(screen.w * STAND_BLOCK_MAX), h: Math.round(screen.h * STAND_BLOCK_MAX) };
    place = driftStep(place, size, screen, Math.random);
    block.style.transform = "translate(" + place.x + "px, " + place.y + "px)";
  }

  function show() {
    if (tick !== null) return;
    if (!block) build();
    root.hidden = false;
    update();
    tick = setTimer(update, STAND_TICK_MS);
    drift = setTimer(driftMove, STAND_DRIFT_MS);
  }

  function hide() {
    clearTimer(tick);
    clearTimer(drift);
    tick = null;
    drift = null;
    root.hidden = true;
  }

  return { show, hide, update };
}