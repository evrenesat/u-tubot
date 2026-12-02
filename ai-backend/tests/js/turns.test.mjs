// Frontend tests for the push-to-talk turn: which view shows, what the mic does, the hold rule and the playback bridge calls.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { HOLD_MAX_MS, VOICE_VIEWS, heldSpeechPlan, meterBars, micAction, recordingText, turnView, userHasTurn } from "../../src/utubot/web/ui/js/phone/logic.js";
import { createPlayback, install } from "../../src/utubot/web/ui/js/phone/bridge.js";

test("every view has its own label and the five turns read as the owner asked", () => {
  assert.equal(VOICE_VIEWS.idle.label, "Tap the mic to ask");
  assert.equal(VOICE_VIEWS.wake.label, "Say R2T4 or tap the mic");
  assert.equal(VOICE_VIEWS.recording.label, "Listening… tap to send");
  assert.equal(VOICE_VIEWS.transcribing.label, "Got it, transcribing…");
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

test("the timer and the meter text", () => {
  assert.equal(recordingText(7.9), "7s");
  assert.equal(recordingText(-1), "0s");
  assert.equal(meterBars(0), 0);
  assert.equal(meterBars(1), 5);
  assert.equal(meterBars(0.5), 3);
  assert.equal(meterBars(9), 5);
  assert.equal(meterBars("x"), 0);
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

test("audio elements map their events to playback, and a blocked play never counts", () => {
  const told = [];
  const playback = createPlayback((on) => told.push(on));
  const handlers = {};
  playback.track({ addEventListener: (name, fn) => (handlers[name] = fn) }, "answer");
  handlers.playing();
  handlers.pause();
  assert.deepEqual(told, [true, false]);
  handlers.playing();
  handlers.ended();
  assert.deepEqual(told, [true, false, true, false]);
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
