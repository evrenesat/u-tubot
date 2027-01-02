// The mic button with its label row: built once, updated in place. The text sits in a live region that changes only
// when the turn changes; the seconds and the level meter are outside it, so a screen reader is not read to ten times a second.

import { h, icon, mount } from "../dom.js";
import { VOICE_VIEWS, meterBars, recordingText } from "./logic.js";

const METER_BARS = 5;

// `wakeText` (optional) gives the wake phrase label, or null for the generic text. `wakeStateText` (optional) gives the
// paused/off line shown while idle, or null when the wake word is on. `wakeStop` (optional) gives the line under the
// timer of a wake-started recording, or null for none.
export function createVoiceControls({ onMic, onCancel, wakeText = () => null, wakeStateText = () => null, wakeStop = () => null }) {
  const mic = h("button", { type: "button", class: "mic idle", "aria-label": VOICE_VIEWS.idle.label, onclick: onMic }, icon("mic"));
  const text = h("span", { class: "voice-text", role: "status", "aria-live": "polite", text: VOICE_VIEWS.idle.label });
  const time = h("span", { class: "voice-time", "aria-hidden": "true" });
  const bars = Array.from({ length: METER_BARS }, () => h("i"));
  const hint = h("span", { class: "voice-hint", "aria-hidden": "true" });
  const detail = h("span", { class: "voice-detail", "aria-hidden": "true" }, time, h("span", { class: "meter" }, bars));
  const stack = h("span", { class: "voice-stack" }, h("span", { class: "voice-label-row" }, text, detail), hint);
  hint.hidden = true;
  detail.hidden = true;
  const cancel = h("button", { type: "button", class: "cancel-voice", "aria-label": "Cancel recording", onclick: onCancel }, icon("close"));
  cancel.hidden = true;
  const row = h("div", { class: "voice-row", dataset: { voice: "idle" } }, h("span", { class: "voice-label" }, stack), cancel);
  let shown = "idle";
  let shownLabel = VOICE_VIEWS.idle.label;
  let shownWake = null;

  function labelFor(view) {
    const spec = VOICE_VIEWS[view] || VOICE_VIEWS.idle;
    if (view === "wake") return wakeText() || spec.label;
    if (view === "idle") return wakeStateText() || spec.label;
    return spec.label;
  }

  function update(view, elapsedS = 0, level = 0, wakeStarted = false) {
    const spec = { ...(VOICE_VIEWS[view] || VOICE_VIEWS.idle) };
    const label = labelFor(view);
    if (view !== shown) {
      shown = view;
      shownLabel = label;
      mic.className = "mic " + view;
      mic.disabled = spec.disabled;
      mic.setAttribute("aria-label", label);
      mount(mic, icon(spec.icon));
      text.textContent = label;
      row.dataset.voice = view;
      detail.hidden = view !== "recording";
      cancel.hidden = !spec.cancel;
      shownWake = null;
    } else if (label !== shownLabel) {
      shownLabel = label;
      mic.setAttribute("aria-label", label);
      text.textContent = label;
    }
    if (view === "recording") {
      if (wakeStarted !== shownWake) {
        shownWake = wakeStarted;
        hint.textContent = wakeStarted ? wakeStop() || "" : "";
        hint.hidden = !hint.textContent;
      }
      time.textContent = recordingText(elapsedS);
      const lit = meterBars(level, METER_BARS);
      bars.forEach((bar, i) => bar.className = i < lit ? "on" : "");
      mic.style.setProperty("--level", String(Math.min(1, Math.max(0, level / METER_BARS))));
    }
  }

  return { mic, row, update, view: () => shown };
}
