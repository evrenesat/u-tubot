import assert from "node:assert/strict";
import { test } from "node:test";

import {
  delayed,
  delayedWithCountdown,
  noCaptionsLong,
  noCaptionsShort,
  retryIn,
  transcribeAction,
  transcribing,
} from "../../src/shared/statetext.js";

function state(values) {
  return { canTranscribe: false, estimateMinutes: 0, progressPercent: -1, retryInSec: 0, ...values };
}

test("the panel shows the server's message for a video that can be transcribed", () => {
  const message = "Captions are temporarily unavailable from YouTube; transcribe the audio instead (~90 s)?";

  assert.equal(noCaptionsShort(state({ message, canTranscribe: true })), message);
  assert.equal(noCaptionsLong(state({ message, canTranscribe: true })), message);
});

test("a blank server message is not a message", () => {
  assert.equal(noCaptionsShort(state({ message: "   ", canTranscribe: true })), "No captions — press Info to transcribe");
  assert.equal(noCaptionsLong(state({ message: "", canTranscribe: true })), "This video has no captions. Its audio can be transcribed in the background.");
});

test("the panel points to the way to transcribe when the server said nothing", () => {
  assert.equal(noCaptionsShort(state({ canTranscribe: true })), "No captions — press Info to transcribe");
  assert.equal(noCaptionsLong(state({ canTranscribe: true })), "This video has no captions. Its audio can be transcribed in the background.");
});

test("a video that cannot be transcribed gets the reason, on the panel and in the view", () => {
  assert.equal(noCaptionsShort(state({ message: "Live streams have no transcript" })), "Live streams have no transcript");
  assert.equal(noCaptionsShort(state()), "No captions are available for this video");
  assert.equal(noCaptionsLong(state()), "No captions are available for this video");
});

test("the server's error stands in for its message", () => {
  assert.equal(noCaptionsShort(state({ error: "Live streams have no transcript" })), "Live streams have no transcript");
  assert.equal(delayed(state({ error: "YouTube asked us to wait" })), "YouTube asked us to wait");
});

test("a delay shows the server's reason, else the client's own words", () => {
  assert.equal(delayed(state({ message: "YouTube asked us to wait" })), "YouTube asked us to wait");
  assert.equal(delayed(state()), "YouTube is slowing us down, trying again shortly");
});

test("transcribing shows the percentage when it is known", () => {
  assert.equal(transcribing(state({ progressPercent: 0 })), "Transcribing… 0%");
  assert.equal(transcribing(state({ progressPercent: 42 })), "Transcribing… 42%");
  assert.equal(transcribing(state()), "Transcribing…");
});

test("transcribing shows the estimate next to the progress", () => {
  assert.equal(transcribing(state({ progressPercent: 42, estimateMinutes: 4 })), "Transcribing… 42% (~4 min)");
  assert.equal(transcribing(state({ estimateMinutes: 4 })), "Transcribing… (~4 min)");
  assert.equal(transcribing(state({ progressPercent: 0, estimateMinutes: 0 })), "Transcribing… 0%");
});

test("a delay counts down in seconds, then in minutes", () => {
  assert.equal(retryIn(state({ retryInSec: 42 })), "Retrying in 42 s");
  assert.equal(retryIn(state({ retryInSec: 59 })), "Retrying in 59 s");
  assert.equal(retryIn(state({ retryInSec: 60 })), "Retrying in 1:00");
  assert.equal(retryIn(state({ retryInSec: 125 })), "Retrying in 2:05");
  assert.equal(retryIn(state({ retryInSec: -1 })), "");
  assert.equal(retryIn(state()), "");
});

test("the delayed text is the server's words, then the countdown", () => {
  assert.equal(
    delayedWithCountdown(state({ message: "YouTube is limiting transcript downloads; retrying in ~1 min", retryInSec: 30 })),
    "YouTube is limiting transcript downloads; retrying in ~1 min\nRetrying in 30 s",
  );
  assert.equal(delayedWithCountdown(state({ retryInSec: 30 })), "YouTube is slowing us down, trying again shortly\nRetrying in 30 s");
  assert.equal(delayedWithCountdown(state({ message: "Server words" })), "Server words");
});

test("the action names the estimate in minutes", () => {
  assert.equal(transcribeAction(state({ estimateMinutes: 4 })), "Transcribe in background (~4 min)");
  assert.equal(transcribeAction(state()), "Transcribe in background");
  assert.equal(transcribeAction(state({ estimateMinutes: -1 })), "Transcribe in background");
});