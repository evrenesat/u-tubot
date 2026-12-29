import { api } from "../api.js";
import { h, mount } from "../dom.js";
import { card, empty, failure, fmtNumber, note, pill } from "../components.js";

function ms(value) {
  return value == null ? "—" : fmtNumber(Math.round(value)) + " ms";
}

function aliasesText(aliases) {
  const parts = Object.entries(aliases).map(([alias, n]) => alias + " " + fmtNumber(n));
  return parts.length ? parts.join(", ") : "—";
}

function flags(route) {
  const out = [];
  if (route.personal) out.push(pill("personal", "warn"));
  else if (route.cloud_ok) out.push(pill("cloud ok"));
  out.push(pill(route.priority));
  return h("div", { class: "row nowrap" }, ...out);
}

function routeRow(route) {
  return h(
    "tr",
    {},
    h("td", {}, h("strong", { text: route.route }), h("div", { class: "muted", text: (route.timeout_s == null ? "timeout —" : "timeout " + route.timeout_s + " s") + (route.max_prompt_tokens ? ", prompt ≤ " + fmtNumber(route.max_prompt_tokens) + " tokens" : "") })),
    h("td", {}, h("div", { text: route.alias }), route.fallback.length ? h("div", { class: "muted", text: "then " + route.fallback.join(", ") }) : null),
    h("td", {}, flags(route)),
    h("td", { class: "num", text: fmtNumber(route.calls) }),
    h("td", { class: "num", text: ms(route.p50_ms) }),
    h("td", { class: "num", text: ms(route.p90_ms) }),
    h("td", { class: "num", text: ms(route.ttft_p50_ms) }),
    h("td", { class: "num", text: fmtNumber(route.prompt_tokens + route.completion_tokens) }),
    h("td", {}, h("div", { text: aliasesText(route.aliases) })),
    h("td", { class: "num", text: fmtNumber(route.fallbacks) + " / " + fmtNumber(route.errors) }),
  );
}

function routesCard(doc) {
  if (!doc.routes.length) {
    return card(
      "LLM routing",
      empty("No [llm.tasks.<name>] route is configured."),
      h("div", { class: "row" }, h("a", { class: "btn sec", href: "https://github.com/evrenesat/u-tubot/blob/main/docs/server.md", target: "_blank", rel: "noopener noreferrer", text: "Read the docs" })),
    );
  }
  return card(
    "LLM routing",
    h(
      "div",
      { class: "table-wrap" },
      h(
        "table",
        {},
        h(
          "thead",
          {},
          h(
            "tr",
            {},
            h("th", { text: "Task" }),
            h("th", { text: "Alias, then" }),
            h("th", { text: "Flags" }),
            h("th", { class: "num", text: "Calls" }),
            h("th", { class: "num", text: "p50" }),
            h("th", { class: "num", text: "p90" }),
            h("th", { class: "num", text: "First token" }),
            h("th", { class: "num", text: "Tokens" }),
            h("th", { text: "Answered by" }),
            h("th", { class: "num", text: "Fallbacks / errors" }),
          ),
        ),
        h("tbody", {}, ...doc.routes.map(routeRow)),
      ),
    ),
    note("Last " + doc.window_hours + " hours, per task. Tune the mapping in config.toml [llm.tasks.<name>] (no secret or prompt is shown here)."),
  );
}

async function llmRoutesPage(view) {
  const host = h("div", { class: "stack" });
  async function load() {
    try {
      const doc = await api("/v1/admin/llm-routes");
      mount(
        host,
        h("a", { class: "back", href: "#/admin", text: "Back to admin" }),
        h("h1", { class: "page-title", text: "LLM routing" }),
        routesCard(doc),
      );
    } catch (err) {
      mount(host, h("a", { class: "back", href: "#/admin", text: "Back to admin" }), failure(err, load));
    }
  }
  mount(view, host);
  await load();
}

export { llmRoutesPage };
