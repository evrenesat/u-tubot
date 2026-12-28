// The taste profile on the phone: what the server holds, the switch, the titles to leave out and clearing the profile.
// The same endpoints and cards as the web admin's Taste page (`GET`/`PUT /v1/me/taste`); the shape helpers live in ../taste.js.
import { api, ApiError } from "../api.js";
import { h, icon, mount } from "../dom.js";
import { EXCLUDE_KINDS, clearBody, enabledBody, excludeBody, excludedList, keysError, parseKeys, tasteBrief, tasteHeading, tasteLists, tasteSummary } from "../taste.js";

const KIND_LABELS = { title: "Titles" };
const PLACEHOLDERS = { title: "IMDb id, e.g. tt0123456" };
const FLASH_MS = 2400;

export async function renderTasteView(root, { onExpired, onBack } = {}) {
  const bar = backButton(onBack);
  const note = h("p", { class: "taste-flash", role: "status" });
  let timer = 0;
  const flash = (message, bad) => {
    note.textContent = message;
    note.className = bad ? "taste-flash bad" : "taste-flash";
    clearTimeout(timer);
    timer = setTimeout(() => { note.textContent = ""; }, FLASH_MS);
  };
  let data;
  try {
    data = await api("/v1/me/taste");
  } catch (err) {
    if (err instanceof ApiError && err.status === 401 && onExpired) onExpired();
    mount(root, bar, h("p", { class: "bad", text: err.message || "Could not load your taste" }));
    return;
  }
  draw(root, bar, note, flash, data);
}

// The Back button of the document view, so the page has a way back that is not the browser's.
function backButton(onBack) {
  return h("div", { class: "doc-bar" }, h("button", { class: "back", type: "button", "aria-label": "Back", onclick: onBack }, icon("back"), h("span", { text: "Back" })));
}

function draw(root, bar, note, flash, data) {
  const save = async (body, message, undo) => {
    try {
      const next = await api("/v1/me/taste", { method: "PUT", body });
      if (message) flash(message);
      draw(root, bar, note, flash, next);
    } catch (err) {
      if (undo) undo();
      flash(err.message || "Could not save your taste", true);
    }
  };
  mount(root, bar, note, h("h1", { class: "page-title", text: "Taste" }), summary(data, save), brief(data), lists(data), excludes(data, save, flash));
}

function summary(data, save) {
  const input = h("input", { type: "checkbox", role: "switch", "aria-label": "Use my taste", checked: !!data.enabled });
  input.addEventListener("change", () => {
    const on = !!input.checked;
    save(enabledBody(on), on ? "Taste is on" : "Taste is off", () => { input.checked = !on; });
  });
  const toggle = h("label", { class: "switch-row" }, h("span", { class: "switch-text" }, h("span", { text: "Use my taste" }), h("small", { class: "muted", text: "Used only for questions about what to watch." })), input, h("span", { class: "switch-ui", "aria-hidden": "true" }));
  return h(
    "section",
    { class: "taste-card" },
    h("h2", { text: tasteHeading(data) }),
    h("p", { class: "muted", text: tasteSummary(data) }),
    toggle,
    h("button", { type: "button", class: "btn sec", onclick: () => save(clearBody(), "Profile cleared; rebuilt by the next pass") }, "Clear profile"),
  );
}

function brief(data) {
  const text = tasteBrief(data);
  return h("section", { class: "taste-card" }, h("h2", { text: "What the answers see" }), text ? h("p", { text }) : h("p", { class: "muted", text: "Nothing is shared with the answers yet." }));
}

function lists(data) {
  const rows = tasteLists(data);
  if (!rows.length) return h("section", { class: "taste-card" }, h("h2", { text: "Your profile" }), h("p", { class: "muted", text: "No titles yet." }));
  return h(
    "section",
    { class: "taste-card" },
    h("h2", { text: "Your profile" }),
    ...rows.map(([label, items]) => h("div", { class: "stat" }, h("span", { class: "muted", text: label }), h("strong", { text: items.join(", ") }))),
  );
}

function excludes(data, save, flash) {
  const blocks = EXCLUDE_KINDS.map((kind) => {
    const field = h("textarea", { rows: 2, placeholder: PLACEHOLDERS[kind], "aria-label": KIND_LABELS[kind] }, excludedList(data, kind).join(", "));
    const apply = h(
      "button",
      {
        type: "button",
        class: "btn",
        onclick: () => {
          const keys = parseKeys(field.value);
          const problem = keysError(kind, keys);
          if (problem) return flash(problem, true);
          save(excludeBody(kind, keys), "Exclusions saved");
        },
      },
      "Save " + KIND_LABELS[kind].toLowerCase(),
    );
    return h("div", { class: "stack" }, field, apply);
  });
  return h("section", { class: "taste-card" }, h("h2", { text: "Leave titles out" }), h("p", { class: "muted", text: "A title listed here never counts toward your taste." }), ...blocks);
}