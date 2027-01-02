import { api } from "../api.js";
import { h, mount } from "../dom.js";
import { button, card, empty, errorText, failure, fmtAgo, fmtNumber, note, pill, toast } from "../components.js";

const STATUS_LABELS = {
  ok: "readable",
  sign_in_required: "sign-in needed",
  unknown: "unknown",
};

function statusPill(status) {
  const kind = status === "sign_in_required" ? "warn" : status === "ok" ? "ok" : "";
  return pill(STATUS_LABELS[status] || status || "unknown", kind);
}

function siteRow(site, reload) {
  return h(
    "div",
    { class: "job" },
    h(
      "div",
      { class: "row between nowrap" },
      h(
        "div",
        {},
        h("strong", { class: "wrap", text: site.site_name || site.url }),
        h("small", { class: "muted mono wrap", text: site.url }),
      ),
      button(
        "Mark read",
        async () => {
          try {
            await api("/v1/admin/reading-sites/" + encodeURIComponent(site.url) + "/mark-read", { method: "POST" });
            toast("Marked " + (site.site_name || site.url) + " read");
          } catch (err) {
            toast(errorText(err), "bad");
          }
          await reload();
        },
        { kind: "sec" },
      ),
    ),
    h(
      "div",
      { class: "row nowrap" },
      statusPill(site.sign_in_status),
      pill(fmtNumber(site.visit_count) + (site.visit_count === 1 ? " visit" : " visits")),
      h("small", { class: "muted", text: site.last_read_at ? "last read " + fmtAgo(site.last_read_at) : "never read" }),
    ),
  );
}

async function readingSitesPage(view) {
  const host = h("div", { class: "stack" });
  async function load() {
    try {
      const doc = await api("/v1/admin/reading-sites");
      mount(
        host,
        h("a", { class: "back", href: "#/admin", text: "Back to admin" }),
        h("h1", { class: "page-title", text: "Reading sites" }),
        card(
          "Sites the research pipeline reads",
          doc.sites.length
            ? h("div", { class: "stack" }, ...doc.sites.map((site) => siteRow(site, load)))
            : empty("No site has been read yet."),
        ),
        note("Each site is recorded after a successful page read. Mark read counts one more visit and stamps the time; a site that refused a page says it may need your sign-in."),
      );
    } catch (err) {
      mount(host, h("a", { class: "back", href: "#/admin", text: "Back to admin" }), failure(err, load));
    }
  }
  mount(view, host);
  await load();
}

export { readingSitesPage };
