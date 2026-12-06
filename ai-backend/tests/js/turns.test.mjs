// Frontend tests for the push-to-talk turn: which view shows, what the mic does, the hold rule and the playback bridge calls.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { HOLD_MAX_MS, VOICE_VIEWS, heldSpeechPlan, meterBars, micAction, playerFraction, recordingText, turnView, userHasTurn, wakeLabel, wakeStopText } from "../../src/utubot/web/ui/js/phone/logic.js";
import { createPlayback, hasPlaybackBridge, install } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { createVoiceControls } from "../../src/utubot/web/ui/js/phone/voiceui.js";

test("every view has its own label and the five turns read as the owner asked", () => {
  assert.equal(VOICE_VIEWS.idle.label, "Tap the mic to ask");
  assert.equal(VOICE_VIEWS.wake.label, "Say R2T4 or tap the mic");
  assert.equal(VOICE_VIEWS.recording.label, "Listening. Tap to send.");
  assert.equal(VOICE_VIEWS.transcribing.label, "Understanding...");
  assert.equal(VOICE_VIEWS.thinking.label, "Thinking…");
  assert.equal(VOICE_VIEWS.speaking.label, "Speaking… tap to stop");
  assert.equal(new Set(Object.values(VOICE_VIEWS).map((v) => v.label)).size, Object.keys(VOICE_VIEWS).length);
  assert.ok(VOICE_VIEWS.recording.cancel && !VOICE_VIEWS.idle.cancel);
  assert.ok(VOICE_VIEWS.transcribing.disabled && !VOICE_VIEWS.recording.disabled);
});

test("the view follows the turn; only the wake word state looks like ambient listening", () => {
  assert.equal(turnView({}), "idle");
  assert.equal(turnView({ native: "listening" }), "wake");
  assert.equal(turnView({ native: "recording" }), "recording");
  assert.equal(turnView({ native: "recording", playing: true, thinking: true }), "recording");
  assert.equal(turnView({ native: "transcribing" }), "transcribing");
  assert.equal(turnView({ native: "asking" }), "transcribing");
  assert.equal(turnView({ thinking: true }), "thinking");
  assert.equal(turnView({ playing: true, thinking: true }), "speaking");
  assert.equal(turnView({ native: "speaking" }), "speaking");
  assert.equal(turnView({ native: "listening", playing: true }), "speaking");
  assert.equal(turnView({ native: "error" }), "error");
});

test("no draft view: a native draft or an unknown state shows as idle, never as a send prompt", () => {
  assert.equal(turnView({ native: "draft" }), "idle");
  assert.equal(turnView({ native: "draft", playing: true }), "speaking");
  assert.equal(VOICE_VIEWS.draft, undefined);
  assert.equal(micAction("draft"), "start");
  assert.equal(userHasTurn("draft"), false);
});

test("a wake capture that reaches the cap is recording until it is sent, then listens again", () => {
  assert.equal(turnView({ native: "recording" }), "recording");
  assert.equal(turnView({ native: "transcribing" }), "transcribing");
  assert.equal(turnView({ native: "listening" }), "wake");
});

test("the mic sends while recording, interrupts while speaking and is dead while transcribing", () => {
  assert.equal(micAction("idle"), "start");
  assert.equal(micAction("wake"), "start");
  assert.equal(micAction("thinking"), "start");
  assert.equal(micAction("recording"), "send");
  assert.equal(micAction("speaking"), "interrupt");
  assert.equal(micAction("transcribing"), "none");
});

test("nothing plays over the user: recording and transcribing hold speech, a late item is shown as text", () => {
  for (const view of ["recording", "transcribing"]) assert.ok(userHasTurn(view), view);
  for (const view of ["idle", "wake", "thinking", "speaking"]) assert.ok(!userHasTurn(view), view);
  assert.equal(heldSpeechPlan(1_000), "play");
  assert.equal(heldSpeechPlan(HOLD_MAX_MS), "play");
  assert.equal(heldSpeechPlan(HOLD_MAX_MS + 1), "text");
});

test("the timer is mm:ss even past a minute, and the meter text is a count of bars", () => {
  assert.equal(recordingText(0), "00:00");
  assert.equal(recordingText(7.9), "00:07");
  assert.equal(recordingText(-1), "00:00");
  assert.equal(recordingText(65), "01:05");
  assert.equal(recordingText(240), "04:00");
  assert.equal(meterBars(0), 0);
  assert.equal(meterBars(1), 5);
  assert.equal(meterBars(0.5), 3);
  assert.equal(meterBars(9), 5);
  assert.equal(meterBars("x"), 0);
});

test("the wake label and the wake-stop hint name the phrase", () => {
  assert.equal(wakeLabel("hey jarvis"), "Say hey jarvis or tap the mic");
  assert.equal(wakeLabel(""), VOICE_VIEWS.wake.label);
  // Under the timer of a wake-started recording: the wake phrase ends it too, as well as a tap.
  assert.equal(wakeStopText("hey jarvis"), "Say hey jarvis again or tap to send");
  assert.equal(wakeStopText(""), "Say the wake phrase again or tap to send");
});

test("the page tells the shell once when its audio starts and when the last one stops", () => {
  const told = [];
  const playback = createPlayback((on) => told.push(on));
  const heard = [];
  playback.listen((on) => heard.push(on));
  playback.start("answer");
  playback.start("answer");
  playback.start("watch");
  assert.ok(playback.active());
  playback.end("answer");
  assert.deepEqual(told, [true]);
  playback.end("watch");
  playback.end("watch");
  assert.deepEqual(told, [true, false]);
  assert.deepEqual(heard, [true, false]);
  playback.start("answer");
  playback.clear();
  assert.ok(!playback.active());
  assert.deepEqual(told, [true, false, true, false]);
});

test("audio elements map play, pause and end to playback; the play call itself marks it, so a tap in the fetch window sees speaking", () => {
  const told = [];
  const playback = createPlayback((on) => told.push(on));
  const handlers = {};
  playback.track({ addEventListener: (name, fn) => (handlers[name] = fn) }, "answer");
  handlers.play();
  assert.ok(playback.active());
  handlers.pause();
  assert.deepEqual(told, [true, false]);
  handlers.playing();
  handlers.ended();
  assert.deepEqual(told, [true, false, true, false]);
  assert.equal(turnView({ playing: true }), "speaking");
});

test("a shell without the playback calls never shows the wake view", () => {
  delete globalThis.window.UtubotNative;
  assert.ok(!hasPlaybackBridge());
  globalThis.window.UtubotNative = { startVoice() {} };
  assert.ok(!hasPlaybackBridge());
  assert.equal(turnView({ native: "listening", playbackAware: hasPlaybackBridge() }), "idle");
  globalThis.window.UtubotNative = { startVoice() {}, playbackStarted() {} };
  assert.ok(hasPlaybackBridge());
  assert.equal(turnView({ native: "listening", playbackAware: hasPlaybackBridge() }), "wake");
  delete globalThis.window.UtubotNative;
});

test("the voice controls change their live text only when the turn changes, not with the level", () => {
  const clicks = [];
  const c = createVoiceControls({ onMic: () => clicks.push("mic"), onCancel: () => clicks.push("cancel") });
  const text = c.row.children[0].children[0].children[0].children[0];
  assert.equal(text.textContent, "Tap the mic to ask");
  c.update("recording", 3, 0.2);
  assert.equal(text.textContent, "Listening. Tap to send.");
  assert.ok(c.mic.className.includes("recording"));
  assert.ok(!c.row.children[1].hidden);
  let writes = 0;
  const original = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(text), "textContent");
  Object.defineProperty(text, "textContent", { get: () => original.get.call(text), set: (v) => { writes += 1; original.set.call(text, v); } });
  for (let i = 0; i < 30; i += 1) c.update("recording", 3 + i / 10, (i % 5) / 5);
  assert.equal(writes, 0);
  c.update("transcribing");
  assert.ok(c.mic.disabled && c.row.children[1].hidden);
  c.update("speaking");
  assert.equal(c.row.dataset.voice, "speaking");
  c.mic.dispatch("click");
  c.row.children[1].dispatch("click");
  assert.deepEqual(clicks, ["mic", "cancel"]);
});

test("the shell calls are feature-detected: an older shell without playback calls keeps working", async () => {
  const calls = [];
  globalThis.window.UtubotNative = { startVoice() {}, playbackStarted: () => calls.push("start"), playbackEnded: () => calls.push("end") };
  const withShell = createPlayback();
  withShell.start("answer");
  withShell.end("answer");
  assert.deepEqual(calls, ["start", "end"]);
  globalThis.window.UtubotNative = { startVoice() {} };
  const older = createPlayback();
  assert.doesNotThrow(() => {
    older.start("answer");
    older.end("answer");
  });
  delete globalThis.window.UtubotNative;
  assert.doesNotThrow(() => createPlayback().start("x"));
});

test("level and stop calls from the shell reach the page", () => {
  const seen = [];
  const api = install({ ask() {}, voice() {}, level: (l, e) => seen.push(["level", l, e]), stopPlayback: () => seen.push(["stop"]) });
  api.ready();
  api.setVoiceLevel(0.4, 3);
  api.stopPlayback();
  assert.deepEqual(seen, [["level", 0.4, 3], ["stop"]]);
});

test("the answer bar follows the real audio time and stops when the audio pauses or is not the active player", () => {
  const audio = { currentTime: 30, duration: 120, paused: false, ended: false };
  assert.equal(playerFraction(audio, true), 0.25);
  audio.paused = true;
  assert.equal(playerFraction(audio, true), 0.25, "a paused element keeps its place, the bar does not move on");
  audio.currentTime = 200;
  assert.equal(playerFraction(audio, true), 1, "clamped to the end");
  assert.equal(playerFraction(audio, false), 0, "another answer's player shows nothing");
  assert.equal(playerFraction({ currentTime: 5, duration: 0 }, true), 0, "no length, no bar");
  assert.equal(playerFraction(null, true), 0);
});
