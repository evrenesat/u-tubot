// The quiet card for a question the intent gate held: nothing is spoken, no sound, no navigation. "Ask anyway" sends the
// same text again with `force: true`; "Dismiss" removes the card. All text goes in through `h()` (textContent).

import { h } from "../dom.js";
import { liveHeld } from "./logic.js";

export function heldCards(list, { now, onAsk, onDismiss }) {
  const live = liveHeld(list, now);
  if (!live.length) return null;
  return h(
    "section",
    { class: "held-cards", "aria-label": "Questions I did not answer" },
    ...live.map((card) =>
      h(
        "article",
        { class: "held-card rise", "data-id": card.id },
        h("h3", { text: "I wasn't sure this was a question" }),
        h("p", { class: "held-text", text: "\u201C" + card.text + "\u201D" }),
        h(
          "div",
          { class: "held-actions" },
          h("button", { class: "btn", type: "button", onclick: () => onAsk(card) }, "Ask anyway"),
          h("button", { class: "btn sec", type: "button", onclick: () => onDismiss(card) }, "Dismiss"),
        ),
      ),
    ),
  );
}
