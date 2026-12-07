// The taste profile on the phone: what the server holds, the switch, the exclusions and clearing the profile.
// The same endpoints as the web admin's Taste page (`GET`/`PUT /v1/me/taste`); the shape helpers live in ../taste.js.
import { api, ApiError } from "../api.js";
import { h, mount } from "../dom.js";
import { EXCLUDE_KINDS, clearBody, enabledBody, excludeBody, excludedList, keysError, parseKeys, tasteBrief, tasteHeading, tasteLists, tasteSummary } from "../taste.js";

const KIND_LABELS = { title: "Titles", channel: "Channels" };
const PLACEHOLDERS = { title: "IMDb ids, comma separated", channel: "Channel ids, comma separated" };

export async function renderTasteView(root, { onExpired } = {}) {
  let data;
  try {
    data = await api("/v1/me/taste");
  } catch (err) {
    if (err instanceof ApiError && err.status === 401 && onExpired) onExpired();
    mount(root, h("p", { class: "bad", text: err.message || "Could not load your taste" }));
    return;
  }
  draw(root, data);
}

function draw(root, data) {
  const save = async (body, message) => {
    const next = await api("/v1/me/taste", { method: "PUT", body });
    if (message) flash(root, message);
    draw(root, next);
  };
  mount(root, h("h1", { class: "page-title", text: "Taste" }), summary(data, save), brief(data), lists(data), excludes(data, save));
}

function flash(root, message) {
  const line = h("p", { class: "muted taste-flash", role: "status", text: message });
  root.prepend(line);
  setTimeout(() => line.remove(), 2400);
}

function summary(data, save) {
  const toggle = h(
    "label",
    { class: "switch-row" },
    h("span", { class: "switch-text" }, h("span", { text: "Use my taste" }), h("small", { class: "muted", text: "Used only for questions about what to watch." })),
    h("input", {
      type: "checkbox",
      role: "switch",
      checked: !!data.enabled,
      onchange: (e) => save(enabledBody(e.target.checked), e.target.checked ? "Taste is on" : "Taste is off"),
    }),
    h("span", { class: "switch-ui", "aria-hidden": "true" }),
  );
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

function excludes(data, save) {
  const blocks = EXCLUDE_KINDS.map((kind) => {
    const field = h("textarea", { rows: 2, placeholder: PLACEHOLDERS[kind], "aria-label": KIND_LABELS[kind] }, excludedList(data, kind).join(", "));
    const apply = h(
      "button",
      {
        type: "button",
        class: "btn",
        onclick: async () => {
          const keys = parseKeys(field.value);
          const problem = keysError(kind, keys);
          if (problem) return flash(field.parentNode, problem);
          await save(excludeBody(kind, keys), "Exclusions saved");
        },
      },
      "Save " + KIND_LABELS[kind].toLowerCase(),
    );
    return h("div", { class: "stack" }, h("h3", { text: "Leave out: " + KIND_LABELS[kind] }), field, apply);
  });
  return h("section", { class: "taste-card" }, h("h2", { text: "Leave out of my taste" }), h("p", { class: "muted", text: "A title or channel listed here never counts toward your taste." }), ...blocks);
}
