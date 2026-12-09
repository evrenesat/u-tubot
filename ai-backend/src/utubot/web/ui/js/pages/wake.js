import { api } from "../api.js";
import { h, mount } from "../dom.js";
import { button, card, empty, fmtNumber, note, pill, select, statRow } from "../components.js";

// The wake word page: what the phones heard on the wake word, per trigger, and what became of it.
// `sent` reached the server; `no_speech` heard no words; `cancelled` was ended by the user with no speech.
const PERIODS = [7, 14, 30];

const OUTCOMES = {
  sent: { label: "Sent", kind: "" },
  no_speech: { label: "No speech", kind: "warn" },
  cancelled: { label: "Cancelled", kind: "" },
};

function outcomePill(outcome) {
  const known = OUTCOMES[outcome];
  return pill(known ? known.label : outcome || "Unknown", known ? known.kind : "warn");
}

function share(value) {
  return value === null || value === undefined ? "none yet" : Math.round(value * 100) + "%";
}

function score(value) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(2) : "";
}

function summaryCard(doc) {
  return card(
    "Triggers",
    statRow("Triggers in the period", fmtNumber(doc.triggers)),
    statRow("Sent to the server", share(doc.sent_share)),
    statRow("Held as the show's own audio", fmtNumber(doc.tv_audio_held || 0), "warn"),
    statRow("No speech", fmtNumber(doc.outcomes.no_speech || 0), "warn"),
    statRow("Cancelled", fmtNumber(doc.outcomes.cancelled || 0)),
    statRow("False-accept share", share(doc.false_accept_share), "warn"),
    note("A false accept is a trigger the server held as the show's own audio or the user cancelled: (held + cancelled) / triggers. A high no-speech share suggests the wake word fires on TV audio."),
  );
}

function eventsCard(events) {
  if (!events.length) return card("Newest triggers", empty("No wake triggers reported in this period."));
  const rows = events.map((e) =>
    h("tr", {},
      h("td", { text: e.device_name || "TV" }),
      h("td", { text: score(e.score) }),
      h("td", { text: fmtNumber(e.voiced_ms || 0) + " ms" }),
      h("td", { text: e.rec_s === null || e.rec_s === undefined ? "" : e.rec_s + " s" }),
      h("td", {}, outcomePill(e.outcome)),
    ),
  );
  return card(
    "Newest triggers",
    h("table", {},
      h("thead", {}, h("tr", {},
        h("th", { text: "TV" }),
        h("th", { text: "Score" }),
        h("th", { text: "Voice heard" }),
        h("th", { text: "Recorded" }),
        h("th", { text: "Outcome" }),
      )),
      h("tbody", {}, rows),
    ),
  );
}

export async function render(view, { rest }) {
  const host = view;
  let period = PERIODS.includes(Number(rest[1])) ? Number(rest[1]) : 7;

  async function load() {
    let doc;
    try {
      doc = await api("/v1/admin/wake", { query: { days: period, limit: 100 } });
    } catch (err) {
      mount(host, h("a", { class: "back", href: "#/admin", text: "Back to admin" }), note("The wake word report could not be loaded: " + (err && err.message ? err.message : "error"), "warn"));
      return;
    }
    mount(
      host,
      h("a", { class: "back", href: "#/admin", text: "Back to admin" }),
      h("div", { class: "row between" },
        h("h1", { class: "page-title", text: "Wake word" }),
        h("div", { class: "row" },
          select(
            PERIODS.map((p) => ({ value: String(p), label: p + " days" })),
            String(period),
            (next) => { period = Number(next); location.hash = "#/admin/wake/" + next; },
          ),
          button("Refresh", load, { kind: "sec" }),
        ),
      ),
      note("Each wake trigger the phones reported: the score, how much voice was heard and what became of it. Only counts and times are stored, never audio or text."),
      summaryCard(doc),
      eventsCard(doc.events),
    );
  }

  mount(view, h("p", { class: "muted", text: "Loading..." }));
  await load();
}
