// F1a page side: the onset of a question, the About line, the wake label, the duck level and the spoke call.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { ONSET_MAX_MS, TYPED_IDLE_MS, TYPED_MAX_MS, aboutLine, createOnsetTracker, nativeOnsetAgoMs } from "../../src/utubot/web/ui/js/phone/onset.js";
import { duckLevel, install, spoke, wakeMode, wakePhrase } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { VOICE_VIEWS, wakeLabel, wakeStateLabel } from "../../src/utubot/web/ui/js/phone/logic.js";
import { createVoiceControls } from "../../src/utubot/web/ui/js/phone/voiceui.js";

function clockAt(start = 1000) {
  const clock = { t: start, now: () => clock.t, advance: (ms) => (clock.t += ms) };
  return clock;
}

test("a mic tap is the onset of the spoken ask that follows", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.markTap();
  clock.advance(300);
  onsets.voiceState("recording");
  clock.advance(4200);
  assert.deepEqual(onsets.take({ fromVoice: true }), { onset_ago_ms: 4500, onset_source: "tap" });
  assert.equal(onsets.take({ fromVoice: true }), null, "a mark is used once");
});

test("a wake-word turn has no tap: the change to recording is the onset", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.voiceState("listening");
  clock.advance(5000);
  onsets.voiceState("recording");
  clock.advance(2000);
  onsets.voiceState("transcribing");
  clock.advance(1000);
  assert.deepEqual(onsets.take({ fromVoice: true }), { onset_ago_ms: 3000, onset_source: "page" });
});

test("the first recording change counts, a later one in the same turn does not move it", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.voiceState("recording");
  clock.advance(1000);
  onsets.voiceState("recording");
  clock.advance(1000);
  assert.equal(onsets.take({ fromVoice: true }).onset_ago_ms, 2000);
});

test("a turn that ended without an ask drops its marks", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.markTap();
  onsets.voiceState("recording");
  onsets.voiceState("idle");
  clock.advance(1000);
  assert.equal(onsets.take({ fromVoice: true }), null);
});

test("the shell's own onset wins when it provides one, and an odd value is ignored", () => {
  const clock = clockAt();
  let shell = 1800.4;
  const onsets = createOnsetTracker({ now: clock.now, native: () => ({ lastOnsetAgoMs: () => shell }) });
  onsets.markTap();
  clock.advance(5000);
  assert.deepEqual(onsets.take({ fromVoice: true }), { onset_ago_ms: 1800, onset_source: "voice" });
  for (const bad of [-1, NaN, ONSET_MAX_MS + 1, "soon", null]) {
    shell = bad;
    assert.equal(nativeOnsetAgoMs({ lastOnsetAgoMs: () => shell }), null, String(bad));
  }
  assert.equal(nativeOnsetAgoMs({ lastOnsetAgoMs() { throw new Error("x"); } }), null);
  assert.equal(nativeOnsetAgoMs({}), null);
});

test("an onset handed over with the transcript grows with the time it waited on the page", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  const meta = { onset_ago_ms: 2500, source: "wake", received: clock.now() };
  clock.advance(400);
  assert.deepEqual(onsets.take({ fromVoice: true, meta }), { onset_ago_ms: 2900, onset_source: "wake" });
});

test("a typed question starts when the field first got a character", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.typing("w");
  clock.advance(2000);
  onsets.typing("who is this");
  clock.advance(3000);
  assert.deepEqual(onsets.take({ fromVoice: false }), { onset_ago_ms: 5000, onset_source: "typed" });
  assert.equal(onsets.take({ fromVoice: false }), null);
  onsets.typing("x");
  onsets.typing("");
  assert.equal(onsets.take({ fromVoice: false }), null, "an emptied field forgets the mark");
});

test("a typed ask never uses a voice mark, a voice ask never a typed one", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.typing("abc");
  assert.equal(onsets.take({ fromVoice: true }), null);
  onsets.markTap();
  assert.deepEqual(onsets.take({ fromVoice: false }), { onset_ago_ms: 0, onset_source: "typed" });
});

test("a mark older than ten minutes is not an onset", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.typing("a");
  clock.advance(ONSET_MAX_MS + 1);
  assert.equal(onsets.take({ fromVoice: false }), null);
});

test("the Context line names the screen at speech start, is labelled Context and is honest about old data", () => {
  assert.equal(aboutLine({ text: 'Video "Tides" at 12:03', kind: "exact" }), 'Context: Video "Tides" at 12:03');
  assert.equal(aboutLine({ text: "Browse", kind: null }), "Context: Browse");
  assert.match(aboutLine({ text: "Browse", kind: "stale" }), /^Context: .*not reported for a while/);
  assert.match(aboutLine({ text: "Browse", kind: "latest" }), /latest the TV reported/);
  for (const none of [null, undefined, {}, { text: "  " }, { text: 4 }]) assert.equal(aboutLine(none), "");
});

test("the wake label names the phrase the shell gives, else the generic text", () => {
  assert.equal(wakeLabel("hey jarvis"), "Say hey jarvis or tap the mic");
  assert.equal(wakeLabel("  hey jarvis "), "Say hey jarvis or tap the mic");
  for (const none of [null, undefined, "", "   "]) assert.equal(wakeLabel(none), VOICE_VIEWS.wake.label);

  globalThis.window.UtubotNative = { wakePhrase: () => "hey jarvis" };
  assert.equal(wakePhrase(), "hey jarvis");
  globalThis.window.UtubotNative = { wakePhrase: () => "" };
  assert.equal(wakePhrase(), null);
  globalThis.window.UtubotNative = { wakePhrase() { throw new Error("x"); } };
  assert.equal(wakePhrase(), null);
  delete globalThis.window.UtubotNative;
  assert.equal(wakePhrase(), null);
});

test("the wake view shows the phrase label in the mic row", () => {
  const phrase = { value: "hey jarvis" };
  const controls = createVoiceControls({ onMic() {}, onCancel() {}, wakeText: () => wakeLabel(phrase.value) });
  controls.update("wake");
  assert.equal(controls.mic.attributes["aria-label"], "Say hey jarvis or tap the mic");
  const plain = createVoiceControls({ onMic() {}, onCancel() {} });
  plain.update("wake");
  assert.equal(plain.mic.attributes["aria-label"], VOICE_VIEWS.wake.label);
});

test("the wake mode bridge reads on, off and a paused end; an expired pause reads as on; an older shell gives nothing", () => {
  globalThis.window = { UtubotNative: {} };
  assert.equal(wakeMode(), null);
  globalThis.window.UtubotNative = { wakeMode: () => "on" };
  assert.equal(wakeMode(), "on");
  globalThis.window.UtubotNative = { wakeMode: () => "off" };
  assert.equal(wakeMode(), "off");
  const future = Date.now() + 600_000;
  globalThis.window.UtubotNative = { wakeMode: () => `paused:${future}` };
  assert.equal(wakeMode(), `paused:${future}`);
  globalThis.window.UtubotNative = { wakeMode: () => `paused:${Date.now() - 1_000}` };
  assert.equal(wakeMode(), "on");
  for (const bad of ["paused:soon", "paused:", "", "  ", "maybe"]) {
    globalThis.window.UtubotNative = { wakeMode: () => bad };
    assert.equal(wakeMode(), null, bad);
  }
  globalThis.window.UtubotNative = { wakeMode() { throw new Error("x"); } };
  assert.equal(wakeMode(), null);
  delete globalThis.window.UtubotNative;
  assert.equal(wakeMode(), null);
});

test("the wake line follows on, paused and off, and an older shell keeps today's phrase text", () => {
  const future = Date.now() + 60_000;
  const when = new Date(future);
  const clock = `${String(when.getHours()).padStart(2, "0")}:${String(when.getMinutes()).padStart(2, "0")}`;
  const paused = wakeLabel("hey jarvis", `paused:${future}`, Date.now());
  assert.equal(paused, `Wake word paused until ${clock}`);
  assert.ok(!paused.includes("Say hey jarvis"));
  assert.equal(wakeLabel("hey jarvis", "off"), "Wake word off");
  assert.equal(wakeLabel("hey jarvis", "on"), "Say hey jarvis or tap the mic");
  assert.equal(wakeLabel("hey jarvis", null), "Say hey jarvis or tap the mic");
  assert.equal(wakeLabel("hey jarvis", `paused:${Date.now() - 1_000}`, Date.now()), "Say hey jarvis or tap the mic");
  assert.equal(wakeLabel("hey jarvis"), "Say hey jarvis or tap the mic");
  assert.equal(wakeLabel(""), "Say R2T4 or tap the mic");
  assert.equal(wakeStateLabel("on"), null);
  assert.equal(wakeStateLabel(null), null);
  assert.equal(wakeStateLabel("off"), "Wake word off");
});

test("the mic line shows paused or off while idle and the mic still works, and an older shell stays as it was", () => {
  const clicks = [];
  let mode = "off";
  const controls = createVoiceControls({
    onMic: () => clicks.push("mic"),
    onCancel() {},
    wakeText: () => wakeLabel("hey jarvis", mode),
    wakeStateText: () => wakeStateLabel(mode),
  });
  controls.update("idle");
  assert.equal(controls.mic.attributes["aria-label"], "Wake word off");
  assert.equal(controls.mic.disabled, false);
  controls.mic.dispatch("click");
  mode = "on";
  controls.update("wake");
  assert.equal(controls.mic.attributes["aria-label"], "Say hey jarvis or tap the mic");
  assert.equal(controls.mic.disabled, false);
  controls.mic.dispatch("click");
  assert.deepEqual(clicks, ["mic", "mic"]);

  const old = createVoiceControls({ onMic() {}, onCancel() {}, wakeText: () => wakeLabel("hey jarvis", null) });
  old.update("idle");
  assert.equal(old.mic.attributes["aria-label"], VOICE_VIEWS.idle.label);
  old.update("wake");
  assert.equal(old.mic.attributes["aria-label"], "Say hey jarvis or tap the mic");
});

test("the line asks the wake state again on every draw so a pause that ends shows as on", () => {
  let mode = `paused:${Date.now() + 60_000}`;
  const controls = createVoiceControls({
    onMic() {},
    onCancel() {},
    wakeText: () => wakeLabel("hey jarvis", mode),
    wakeStateText: () => wakeStateLabel(mode),
  });
  controls.update("idle");
  assert.match(controls.mic.attributes["aria-label"], /^Wake word paused until /);
  mode = "on";
  controls.update("idle");
  assert.equal(controls.mic.attributes["aria-label"], VOICE_VIEWS.idle.label);
  controls.update("wake");
  assert.equal(controls.mic.attributes["aria-label"], "Say hey jarvis or tap the mic");
});

test("setDuck reaches the page, queues until it is ready, and clamps the level", () => {
  const heard = [];
  const api = install({ ask() {}, voice() {}, duck: (level) => heard.push(level) });
  globalThis.window.utubotPhone.setDuck(0.7);
  assert.deepEqual(heard, []);
  api.ready();
  assert.deepEqual(heard, [0.7]);
  globalThis.window.utubotPhone.setDuck(1);
  assert.deepEqual(heard, [0.7, 1]);
  assert.equal(duckLevel(0.7), 0.7);
  assert.equal(duckLevel(7), 1);
  assert.equal(duckLevel(-2), 0);
  assert.equal(duckLevel("x"), 1);
  assert.equal(duckLevel(undefined), 1);
});

test("the shell's boolean duck: true lowers the page volume, false restores it to full", () => {
  assert.equal(duckLevel(true), 0.7);
  assert.equal(duckLevel(false), 1);
  const heard = [];
  const api = install({ ask() {}, voice() {}, duck: (level) => heard.push(level) });
  api.ready();
  globalThis.window.utubotPhone.setDuck(true);
  globalThis.window.utubotPhone.setDuck(false);
  assert.deepEqual(heard.map(duckLevel), [0.7, 1]);
});

test("the shell's onset meta passes through ask() with the page's receive time", () => {
  const heard = [];
  const api = install({ ask: (q, m, meta) => heard.push([q, m, meta]), voice() {} });
  api.ready();
  globalThis.window.utubotPhone.ask("who?", "auto", { onset_ago_ms: 1500, source: "wake" });
  globalThis.window.utubotPhone.ask("typed", "auto");
  assert.equal(heard[0][2].onset_ago_ms, 1500);
  assert.equal(heard[0][2].source, "wake");
  assert.equal(typeof heard[0][2].received, "number");
  assert.equal(heard[1][2], null);
});

test("spoke tells the shell what the page's audio says, only when the shell can hear it", () => {
  delete globalThis.window.UtubotNative;
  assert.doesNotThrow(() => spoke("hello"));
  const told = [];
  globalThis.window.UtubotNative = { spoke: (text) => told.push(text) };
  spoke("  The bridge opened in 1932.  ");
  spoke("");
  spoke(null);
  assert.deepEqual(told, ["The bridge opened in 1932."]);
  globalThis.window.UtubotNative = { spoke() { throw new Error("shell gone"); } };
  assert.doesNotThrow(() => spoke("still fine"));
  delete globalThis.window.UtubotNative;
});

test("a typed onset older than a minute is not sent", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.typing("a");
  for (let i = 0; i < 4; i += 1) {
    clock.advance(TYPED_IDLE_MS - 1);
    onsets.typing("a" + i);
  }
  assert.ok(clock.t - 1000 > TYPED_MAX_MS);
  assert.equal(onsets.take({ fromVoice: false }), null);
});

test("a long pause in typing starts the mark again", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.typing("a");
  clock.advance(TYPED_IDLE_MS + 1);
  onsets.typing("ab");
  clock.advance(2000);
  assert.deepEqual(onsets.take({ fromVoice: false }), { onset_ago_ms: 2000, onset_source: "typed" });
});

test("a draft keeps its mark until it is taken: nothing else consumes it", () => {
  const clock = clockAt();
  const onsets = createOnsetTracker({ now: clock.now, native: () => null });
  onsets.typing("draft");
  clock.advance(1000);
  onsets.take({ fromVoice: true });
  assert.deepEqual(onsets.take({ fromVoice: false }), { onset_ago_ms: 1000, onset_source: "typed" });
});
