import { api } from "../api.js";
import { h, mount, safeHref } from "../dom.js";
import { button, card, fmtAgo, fmtTime, note, pill, statRow, toast } from "../components.js";

function parseIso(text) {
  const ms = Date.parse(text || "");
  return Number.isNaN(ms) ? 0 : ms / 1000;
}

const GROUP_TITLES = { features: "New", fixes: "Fixed", other: "Other" };

function entryList(entries, emptyText) {
  if (!entries.length) return note(emptyText);
  return h(
    "div",
    { class: "stack" },
    entries.map((entry) => {
      const groups = ["features", "fixes", "other"]
        .map((group) => [group, entry.changes.filter((c) => (c.group || "other") === group)])
        .filter(([, items]) => items.length);
      return h(
        "details",
        {},
        h("summary", {}, h("strong", { text: entry.version }), " ", h("small", { class: "muted", text: fmtTime(entry.at) })),
        groups.length
          ? groups.map(([group, items]) => [
              h("h3", { text: GROUP_TITLES[group] }),
              h("ul", { class: "plain" }, items.map((c) => h("li", { text: c.text + (c.pr ? " (#" + c.pr + ")" : "") }))),
            ])
          : note("No user-visible changes listed."),
      );
    }),
  );
}

// ---- Apps and devices (admin): the channels' latest versions and every device's app version -------

export function badgeFor(device) {
  if (device.status === "update available") return { text: "update available", kind: "warn" };
  if (device.status === "up to date") return { text: "up to date", kind: "ok" };
  if (device.status === "unknown") return { text: "version unknown", kind: "muted" };
  return null;
}

// Devices with an update first, then the ones that cannot say, then the current ones; by name inside each group.
export function sortDevices(devices) {
  const rank = { "update available": 0, unknown: 1, "up to date": 2 };
  return devices.slice().sort((a, b) => (rank[a.status] ?? 3) - (rank[b.status] ?? 3) || String(a.name).localeCompare(String(b.name)));
}

export function channelText(channel) {
  if (!channel || !channel.published) return "Nothing is published yet.";
  return channel.version_name + (channel.version_code ? " (" + channel.version_code + ")" : "");
}

export function notesLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function channelCard(title, channel, icon) {
  const lines = notesLines(channel && channel.notes);
  return card(
    title,
    channel && channel.published
      ? [
          statRow("Version", channelText(channel)),
          channel.published_at ? statRow("Published", fmtTime(typeof channel.published_at === "number" ? channel.published_at : parseIso(channel.published_at))) : null,
          channel.notes_title ? note(channel.notes_title) : null,
          lines.length
            ? lines.length > 6
              ? h(
                  "details",
                  {},
                  h("summary", { text: "Show all " + lines.length + " lines" }),
                  h("ul", { class: "plain" }, lines.map((l) => h("li", { text: l }))),
                )
              : h("ul", { class: "plain" }, lines.map((l) => h("li", { text: l })))
            : note("No notes for this version."),
        ]
      : note("Nothing is published for " + icon + " yet."),
  );
}

function deviceRow(device) {
  const badge = badgeFor(device);
  return h(
    "div",
    { class: "set-row device-row" },
    h(
      "div",
      { class: "row between nowrap" },
      h("strong", { text: device.name }),
      badge ? pill(badge.text, badge.kind) : null,
    ),
    h(
      "small",
      { class: "muted", text: [device.kind, device.installed ? "runs " + device.installed : "has not told its version", device.last_seen ? "last seen " + fmtAgo(device.last_seen) : "never seen"].join(", ") },
    ),
  );
}

export function appsAndDevicesCard(data) {
  const rows = sortDevices(data.devices || []);
  const phoneRows = rows.filter((d) => d.kind === "phone");
  return [
    card(
      "Latest published",
      channelCard("Phone app", data.channels.phone, "the phone"),
      channelCard("TV app", data.channels.tv, "the TVs"),
      channelCard("Extension", data.channels.extension, "the extension"),
    ),
    card(
      "Apps and devices",
      rows.length
        ? [
            phoneRows.length ? null : note("The phone has not reported its installed version yet."),
            ...rows.map(deviceRow),
          ]
        : note("No device has reported yet. Your phone appears here once it has reported its version."),
    ),
  ];
}

export async function render(view) {
  let info = await api("/v1/updates");
  const [appHistory, backendHistory, appsDevices] = await Promise.all([
    api("/v1/changelog?kind=app").catch(() => ({ entries: [] })),
    api("/v1/changelog?kind=backend").catch(() => ({ entries: [], current: null })),
    api("/v1/admin/apps").catch(() => null),
  ]);
  const host = h("div", { class: "stack" });

  async function check() {
    info = await api("/v1/updates/refresh", { method: "POST" });
    toast("Checked GitHub");
    draw();
  }

  function draw() {
    const ch = info.channel;
    const gh = info.github;
    const sync = info.last_sync;
    const latest = gh.latest;
    const url = latest ? safeHref(latest.url, ["github.com"]) : null;
    mount(
      host,
      h("h1", { class: "page-title", text: "App updates" }),
      card(
        "On this server",
        ch.published
          ? [
              statRow("Version", ch.version_name + " (" + ch.version_code + ")"),
              statRow("Published", fmtAgo(ch.published_at)),
              statRow("Builds", Object.keys(ch.files).join(", ")),
              ch.changelog && ch.changelog.length ? h("ul", { class: "plain" }, ch.changelog.slice(0, 6).map((l) => h("li", { text: l }))) : null,
            ]
          : note("No app is published on this server yet."),
      ),
      card(
        "Latest GitHub release",
        !gh.configured
          ? note("No repository is configured. Set [app] github_repo to follow releases.")
          : gh.error
            ? h("p", { class: "bad", text: gh.error })
            : latest
              ? [
                  h("div", { class: "row between" }, h("strong", { text: latest.version }), info.behind === true ? pill("newer than this server", "warn") : info.behind === false ? pill("server is current", "ok") : null),
                  statRow("Released", latest.published_at ? fmtAgo(parseIso(latest.published_at)) : "unknown"),
                  url ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: "Release notes on GitHub" }) : null,
                ]
              : note("No release found."),
        gh.configured ? h("div", { class: "row" }, button("Check now", check, { kind: "sec" })) : null,
      ),
      card(
        "Last sync",
        sync
          ? [
              statRow("Time", fmtTime(sync.checked_at)),
              statRow("Result", sync.status, sync.status === "error" || sync.status === "unreachable" ? "bad" : ""),
              sync.error ? h("p", { class: "bad", text: sync.error }) : null,
            ]
          : note("No sync has run. Schedule `utubot app sync-github` to follow GitHub releases automatically."),
      ),
      ...(appsDevices ? appsAndDevicesCard(appsDevices) : []),
      card("App versions", entryList(appHistory.entries, "No app release is recorded yet.")),
      card(
        "Backend deploys",
        backendHistory.current ? statRow("Running", backendHistory.current) : null,
        entryList(backendHistory.entries, "No deploy is recorded yet."),
      ),
      card("TV update address", h("p", { class: "mono", text: info.update_url }), note("TVs poll this address for new versions.")),
    );
  }

  mount(view, host);
  draw();
}
