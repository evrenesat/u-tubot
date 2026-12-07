import { api } from "../api.js";
import { h, mount } from "../dom.js";
import { button, card, chipEditor, errorText, note, switchRow, toast } from "../components.js";
import { MAX_EXCLUDE, clearBody, enabledBody, excludeBody, excludedList, keysError, tasteBrief, tasteHeading, tasteLists, tasteSummary } from "../taste.js";

// The taste profile page (ai/CONTRACT.md, "Taste profile"): what the server holds for this user, the switch, the
// exclusions per title and per channel, and clearing the profile. Clearing is followed by a rebuild, so the page says so.

const KIND_LABELS = { title: "Titles", channel: "Channels" };

export async function render(view) {
  mount(view, h("h1", { class: "page-title", text: "Taste" }), h("p", { class: "muted", text: "Loading..." }));
  await draw(view);
}

async function draw(view) {
  let data;
  try {
    data = await api("/v1/me/taste");
  } catch (err) {
    mount(view, h("h1", { class: "page-title", text: "Taste" }), note(errorText(err), "bad"));
    return;
  }
  const save = async (body, message) => {
    data = await api("/v1/me/taste", { method: "PUT", body });
    if (message) toast(message);
    await draw(view);
  };
  mount(view, h("h1", { class: "page-title", text: "Taste" }), summaryCard(data, save), briefCard(data), listsCard(data), excludeCard(data, save));
}

function summaryCard(data, save) {
  const toggle = switchRow("Use my taste", "The answers and the TV use it only for questions about what to watch.", data.enabled, (on) =>
    save(enabledBody(on), on ? "Taste is on" : "Taste is off"),
  );
  const clear = button("Clear profile", () => save(clearBody(), "Profile cleared; it is rebuilt by the next pass"), { kind: "sec" });
  return card(
    tasteHeading(data),
    h("p", { class: "muted", text: tasteSummary(data) }),
    toggle,
    h("div", { class: "row" }, clear),
    note("Clearing deletes the stored profile. It comes back on the next pass, from the same watching."),
  );
}

function briefCard(data) {
  const brief = tasteBrief(data);
  return card("What the answers see", brief ? h("p", { text: brief }) : note("Nothing is shared with the answers yet."));
}

function listsCard(data) {
  const lists = tasteLists(data);
  if (!lists.length) return card("Your profile", note("No titles yet."));
  return card(
    "Your profile",
    ...lists.map(([label, items]) => h("div", { class: "stat" }, h("span", { class: "muted", text: label }), h("strong", { text: items.join(", ") }))),
  );
}

function excludeCard(data, save) {
  const panels = ["title", "channel"].map((kind) => {
    const editor = chipEditor(excludedList(data, kind), {
      placeholder: kind === "title" ? "IMDb id, e.g. tt0123456" : "Channel id",
      max: MAX_EXCLUDE,
      onChange: () => {},
    });
    const apply = button("Save " + KIND_LABELS[kind].toLowerCase(), async () => {
      const keys = editor.get();
      const problem = keysError(kind, keys);
      if (problem) throw new Error(problem);
      await save(excludeBody(kind, keys), "Exclusions saved");
    });
    return h("div", { class: "stack" }, h("h3", { text: "Leave out: " + KIND_LABELS[kind] }), editor, apply);
  });
  return card("Leave out of my taste", note("A title or channel listed here never counts toward your taste."), ...panels);
}
