import { api } from "./api.js";
import { h, mount } from "./dom.js";
import { button, card, errorText, note, pill, toast } from "./components.js";

// The built-in cut presets with the prompt each one really runs on. Edit stores the user's own
// instruction (an override); Reset to default removes it. Shared by the Prompts and Cuts pages.

function presetBlock(p, reload) {
  const box = h("textarea", { class: "code builtin-prompt", rows: 7, spellcheck: "false", "aria-label": p.label + " instruction" });
  box.value = p.instruction;
  const rules = h(
    "details",
    {},
    h("summary", { text: "Editor rules sent with every cut (read-only)" }),
    h("pre", { class: "result", text: p.editor_rules.system + "\n\n" + p.editor_rules.reminder }),
  );
  async function save() {
    try {
      await api("/v1/cut-presets/builtin/" + encodeURIComponent(p.id), { method: "PUT", body: { instruction: box.value } });
      toast("Saved " + p.label);
      await reload();
    } catch (err) {
      toast(errorText(err), "bad");
    }
  }
  async function reset() {
    if (!window.confirm("Reset " + p.label + " to the default prompt?")) return;
    try {
      await api("/v1/cut-presets/builtin/" + encodeURIComponent(p.id), { method: "DELETE" });
      toast(p.label + " is back to the default");
      await reload();
    } catch (err) {
      toast(errorText(err), "bad");
    }
  }
  return h(
    "div",
    { class: "set builtin-preset", dataset: { preset: p.id } },
    h("div", { class: "row between" }, h("strong", { text: p.label }), p.edited ? pill("edited", "ok") : pill("default")),
    box,
    rules,
    h(
      "div",
      { class: "row" },
      button("Save", save, { kind: "primary" }),
      p.edited ? button("Reset to default", reset, { kind: "sec" }) : null,
    ),
  );
}

export async function builtinPresetsCard() {
  const host = h("div", { class: "stack" });
  async function load() {
    const doc = await api("/v1/cut-presets/builtin");
    mount(host, doc.presets.map((p) => presetBlock(p, load)));
  }
  await load();
  return card(
    "Built-in cut presets",
    note("These are the instructions the built-in cuts run on. Edit one and your cuts use your text; Reset to default brings the shipped one back. Cuts made with an edited prompt are kept apart from the default ones."),
    host,
  );
}
