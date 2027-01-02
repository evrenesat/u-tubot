import { api } from "../api.js";
import { h, mount } from "../dom.js";
import { button, card, empty, errorText, fmtAgo, note, pill, toast } from "../components.js";

// One card per group, in this order. A group the server sends that is not named here keeps its own
// name, so a new dependency is never left out of the page.
const GROUP_TITLES = [
  ["models", "Language models"],
  ["speech", "Speech to text"],
  ["research", "Research"],
  ["films", "Films"],
  ["youtube", "YouTube"],
];

function groupTitle(group) {
  const named = GROUP_TITLES.find(([key]) => key === group);
  if (named) return named[1];
  return group ? group.charAt(0).toUpperCase() + group.slice(1) : "Other";
}

// The entries grouped the way they are drawn: the named groups first, then any other in the order
// the server sent them. An empty group is not a card.
function groupsOf(services) {
  const order = GROUP_TITLES.map(([key]) => key);
  const byGroup = new Map();
  for (const entry of services || []) {
    const group = entry.group || "other";
    if (!byGroup.has(group)) byGroup.set(group, []);
    byGroup.get(group).push(entry);
  }
  return [...byGroup.entries()]
    .sort(([a], [b]) => {
      const rank = (key) => (order.indexOf(key) < 0 ? order.length : order.indexOf(key));
      return rank(a) - rank(b);
    })
    .map(([group, entries]) => ({ title: groupTitle(group), entries }));
}

function row(entry) {
  const down = entry.state === "down";
  const host = entry.host ? h("small", { class: "muted mono", text: entry.host }) : null;
  const ms = entry.latency_ms === null || entry.latency_ms === undefined ? null : Math.round(entry.latency_ms) + " ms";
  const meta = [entry.detail, ms].filter(Boolean).join(" · ");
  return h(
    "div",
    { class: "row between" },
    h("div", { class: "row nowrap" }, h("strong", { text: entry.label }), host),
    h("div", { class: "row nowrap" }, pill(down ? "down" : "up", down ? "bad" : "ok"), meta ? h("small", { class: "muted", text: meta }) : null),
  );
}

// One plain line per TV that has stayed behind the newest progress: "TV living room shows a list from 2 days ago".
function behindAge(ageMs) {
  const s = Math.max(0, Math.round((ageMs || 0) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) {
    const hours = Math.round(s / 3600);
    return hours + (hours === 1 ? " hour ago" : " hours ago");
  }
  const days = Math.round(s / 86400);
  return days + (days === 1 ? " day ago" : " days ago");
}

function behindCard(entries) {
  if (!entries || !entries.length) return null;
  return card(
    "Old Continue watching lists",
    entries.map((entry) =>
      h("p", { class: "muted", text: "TV " + String(entry.device || "?") + " shows a list from " + behindAge(entry.age_ms) + ", missing " + String(entry.missed || 0) + (entry.missed === 1 ? " change." : " changes.") }),
    ),
  );
}

export async function render(view) {
  let doc = await api("/v1/admin/services");
  const host = h("div", { class: "stack" });

  async function refresh() {
    try {
      doc = await api("/v1/admin/services", { query: { refresh: "true" } });
    } catch (err) {
      toast(errorText(err), "bad");
      return;
    }
    toast("Services checked");
    draw();
  }

  function draw() {
    const groups = groupsOf(doc.services);
    mount(
      host,
      h(
        "div",
        { class: "row between" },
        h("h1", { class: "page-title", text: "Services" }),
        button("Refresh", refresh, { kind: "sec" }),
      ),
      note("Checked " + fmtAgo(doc.checked_at)),
      groups.length
        ? groups.map((g) => card(g.title, h("div", { class: "stack" }, ...g.entries.map(row))))
        : empty("No outside services are configured."),
      behindCard(doc.continue_behind),
    );
  }

  mount(view, host);
  draw();
}