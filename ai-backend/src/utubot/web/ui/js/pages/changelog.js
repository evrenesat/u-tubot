import { api, session } from "../api.js";
import { h, mount, safeHref } from "../dom.js";
import { card, empty, fmtAgo, fmtTime, note, pill } from "../components.js";

// The Changelog page: the server's deploys and the TV app's releases (both from GET /v1/changelog), and for
// every paired TV the version it runs and what changed since. No store of its own; the only thing kept in the
// browser is the time of the last look, per tab, to mark what is new.

const KINDS = { server: "backend", tv: "app" };
const GROUP_TITLES = { features: "New", fixes: "Fixed", other: "Other" };
const SEEN_PREFIX = "utubot.changelog.seen.";
const OPEN_ENTRIES = 2;

// ---- pure helpers (tested without a browser) ---------------------------------------------------

// Numbers of a version, ignoring any "+build" or "-suffix": "0.3.202611291915+e9afe4f" -> [0, 3, 202611291915].
export function versionParts(version) {
  return (String(version || "").split(/[+-]/)[0].match(/\d+/g) || []).map(Number);
}

export function compareVersions(a, b) {
  const x = versionParts(a);
  const y = versionParts(b);
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] || 0) - (y[i] || 0);
    if (d) return d < 0 ? -1 : 1;
  }
  return 0;
}

// The releases a TV has not got yet, newest first; null when the TV has not told its version.
export function releasesBehind(entries, version) {
  if (!versionParts(version).length) return null;
  return entries.filter((e) => compareVersions(e.version, version) > 0);
}

export function behindText(count) {
  if (count === 0) return "Up to date";
  return count === 1 ? "1 version behind" : count + " versions behind";
}

// An entry is new when it is younger than the last look; with no last look nothing is marked.
export function isNew(entry, seenAt) {
  return !!seenAt && entry.at > seenAt;
}

export function groupChanges(entry) {
  return ["features", "fixes", "other"]
    .map((group) => [group, (entry.changes || []).filter((c) => (c.group || "other") === group)])
    .filter(([, items]) => items.length);
}

// Where a change came from: the release's own link when it lists one (the owner's forge PR, https only), the task
// key as plain text (the page has no task base url yet; a task_url would become a link). The TV shows the text
// alone, so a link is never part of it.
export function sourceLinks(change) {
  const links = [];
  const pr = safeHref((change && change.pr_url) || "");
  if (pr) links.push({ href: pr, text: change.pr ? "PR " + change.pr : "PR" });
  const task = safeHref((change && change.task_url) || "");
  if (task && change.task) links.push({ href: task, text: change.task });
  return links;
}

export function releaseHref(repo, version) {
  return repo && versionParts(version).length ? safeHref("https://github.com/" + repo + "/releases/tag/utubot-v" + version, ["github.com"]) : null;
}

export function parseRest(rest) {
  return { tab: (rest || [])[0] === "tv" ? "tv" : "server" };
}

function lastLook(kind) {
  try {
    return Number(localStorage.getItem(SEEN_PREFIX + kind)) || 0;
  } catch {
    return 0;
  }
}

function rememberLook(kind, entries) {
  try {
    const newest = entries.reduce((max, e) => Math.max(max, e.at || 0), 0);
    if (newest) localStorage.setItem(SEEN_PREFIX + kind, String(newest));
  } catch {
    /* private window or blocked storage: nothing is marked next time */
  }
}

// ---- drawing --------------------------------------------------------------------------------

function changeList(entry) {
  const groups = groupChanges(entry);
  if (!groups.length) return note("No user-visible changes listed.");
  return groups.map(([group, items]) => [
    h("h3", { text: GROUP_TITLES[group] }),
    h(
      "ul",
      { class: "plain" },
      items.map((c) => {
        const links = sourceLinks(c);
        const taskText = c.task && !links.some((link) => link.text === c.task);
        return h(
          "li",
          {},
          c.text,
          links.map((link) => [" ", h("a", { href: link.href, target: "_blank", rel: "noopener noreferrer", text: link.text })]),
          taskText ? [" ", h("small", { class: "muted", text: c.task })] : null,
        );
      }),
    ),
  ]);
}

function entryList(entries, { repo, seenAt, withRelease, emptyText }) {
  if (!entries.length) return empty(emptyText);
  return h(
    "div",
    { class: "stack changelog-list" },
    entries.map((entry, i) => {
      const release = withRelease ? releaseHref(repo, entry.version) : null;
      return h(
        "details",
        { class: "changelog-entry", open: i < OPEN_ENTRIES },
        h("summary", {}, h("strong", { text: entry.version }), " ", h("small", { class: "muted", text: fmtTime(entry.at) }), isNew(entry, seenAt) ? [" ", pill("New", "ok")] : null),
        changeList(entry),
        release ? h("a", { href: release, target: "_blank", rel: "noopener noreferrer", text: "Release on GitHub" }) : null,
      );
    }),
  );
}

function tvCard(device, appEntries, repo) {
  const behind = releasesBehind(appEntries, device.app_version);
  const head = h(
    "div",
    { class: "row between" },
    h("strong", { text: device.device }),
    behind === null ? pill("Version unknown", "") : pill(behindText(behind.length), behind.length ? "warn" : "ok"),
  );
  const facts = h("small", { class: "muted", text: (device.app_version ? "Runs " + device.app_version : "Has not told its version yet") + (device.last_sync_at ? ", last seen " + fmtAgo(device.last_sync_at) : "") });
  const since =
    behind && behind.length
      ? h("div", { class: "stack" }, behind.map((e) => h("div", {}, h("strong", { text: e.version }), groupChanges(e).flatMap(([, items]) => h("ul", { class: "plain" }, items.map((c) => h("li", { text: c.text })))))))
      : null;
  return h("div", { class: "set-row tv-version" }, head, facts, since);
}

export async function render(view, { rest = [] } = {}) {
  const where = parseRest(rest);
  const kind = KINDS[where.tab];
  const [changelog, appLog, updates, status] = await Promise.all([
    api("/v1/changelog?kind=" + kind).catch(() => ({ entries: [], current: null })),
    where.tab === "tv" ? api("/v1/changelog?kind=app").catch(() => ({ entries: [] })) : Promise.resolve({ entries: [] }),
    api("/v1/updates").catch(() => null),
    where.tab === "tv"
      ? (session.settingsSync ? api("/v1/me/settings/status") : api("/v1/me/devices").then((r) => ({ devices: r.devices.map((d) => ({ ...d, app_version: "" })) }))).catch(() => ({ devices: [] }))
      : Promise.resolve({ devices: [] }),
  ]);
  const repo = updates && updates.github && updates.github.repo ? updates.github.repo : "";
  const seenAt = lastLook(kind);
  const tabs = h(
    "nav",
    { class: "tabs", "aria-label": "Changelog" },
    h("a", { href: "#/changelog", class: "tab" + (where.tab === "server" ? " on" : ""), "aria-current": where.tab === "server" ? "page" : null, text: "Server" }),
    h("a", { href: "#/changelog/tv", class: "tab" + (where.tab === "tv" ? " on" : ""), "aria-current": where.tab === "tv" ? "page" : null, text: "TV app" }),
  );
  const body =
    where.tab === "server"
      ? [
          card(
            "Server",
            changelog.current ? h("p", { class: "muted" }, "Running ", h("strong", { text: changelog.current })) : null,
            entryList(changelog.entries, { repo, seenAt, withRelease: false, emptyText: "No deploy is recorded yet." }),
          ),
        ]
      : [
          card(
            "Your TVs",
            status.devices.length ? status.devices.map((d) => tvCard(d, appLog.entries, repo)) : empty("No TV is paired yet."),
          ),
          card("TV app releases", entryList(changelog.entries, { repo, seenAt, withRelease: true, emptyText: "No app release is recorded yet." })),
        ];
  mount(view, h("div", { class: "stack" }, h("h1", { class: "page-title", text: "Changelog" }), tabs, body));
  rememberLook(kind, changelog.entries);
}
