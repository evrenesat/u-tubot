// The mic button with its label row: built once, updated in place. The text sits in a live region that changes only
// when the turn changes; the seconds and the level meter are outside it, so a screen reader is not read to ten times a second.

import { h, icon, mount } from "../dom.js";
import { VOICE_VIEWS, meterBars, recordingLabel, recordingText } from "./logic.js";

const METER_BARS = 5;

// `wakeText` (optional) gives the wake phrase label, or null for the generic text.
export function createVoiceControls({ onMic, onCancel, wakeText = () => null }) {
  const mic = h("button", { type: "button", class: "mic idle", "aria-label": VOICE_VIEWS.idle.label, onclick: onMic }, icon("mic"));
  const text = h("span", { class: "voice-text", role: "status", "aria-live": "polite", text: VOICE_VIEWS.idle.label });
  const time = h("span", { class: "voice-time", "aria-hidden": "true" });
  const bars = Array.from({ length: METER_BARS }, () => h("i"));
  const detail = h("span", { class: "voice-detail", "aria-hidden": "true" }, time, h("span", { class: "meter" }, bars));
  detail.hidden = true;
  const ambient = Array.from({ length: METER_BARS }, () => h("i"));
  const listen = h("span", { class: "voice-listen", "aria-hidden": "true" }, h("span", { class: "meter" }, ambient));
  listen.hidden = true;
  const cancel = h("button", { type: "button", class: "cancel-voice", "aria-label": "Cancel recording", onclick: onCancel }, icon("close"));
  cancel.hidden = true;
  const row = h("div", { class: "voice-row", dataset: { voice: "idle" } }, h("span", { class: "voice-label" }, text, detail, listen), cancel);
  let shown = "idle";
  let shownLabel = "";

  function update(view, elapsedS = 0, level = 0, speechHeard = false) {
    const label = view === "recording" ? recordingLabel(speechHeard) : null;
    if (view !== shown || label !== shownLabel) {
      const spec = { ...(VOICE_VIEWS[view] || VOICE_VIEWS.idle) };
      if (view === "wake") spec.label = wakeText() || spec.label;
      if (label) spec.label = label;
      shown = view;
      shownLabel = label;
      mic.className = "mic " + view;
      mic.disabled = spec.disabled;
      mic.setAttribute("aria-label", spec.label);
      mount(mic, icon(spec.icon));
      text.textContent = spec.label;
      row.dataset.voice = view;
      detail.hidden = view !== "recording";
      listen.hidden = view !== "wake";
      cancel.hidden = !spec.cancel;
    }
    if (view === "recording") {
      time.textContent = recordingText(elapsedS);
      const lit = meterBars(level, METER_BARS);
      bars.forEach((bar, i) => bar.className = i < lit ? "on" : "");
    }
    if (view === "wake") {
      const lit = meterBars(level, METER_BARS);
      ambient.forEach((bar, i) => bar.className = i < lit ? "on" : "");
    }
  }

  return { mic, row, update, view: () => shown };
}
