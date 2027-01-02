// Pins what the admin-side pages show today (UTB-987 checkpoint 1): admin, devices, updates and changelog must keep these texts.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { session } from "../../src/utubot/web/ui/js/api.js";
import { render as renderAdmin } from "../../src/utubot/web/ui/js/pages/admin.js";
import { render as renderDevices } from "../../src/utubot/web/ui/js/pages/devices.js";
import { appsAndDevicesCard, badgeFor, channelText, notesLines, render as renderUpdates, sortDevices } from "../../src/utubot/web/ui/js/pages/updates.js";
import { render as renderChangelog } from "../../src/utubot/web/ui/js/pages/changelog.js";

const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setTimeout(r, 0)); };

const CHANNEL = { published: true, version_name: "0.3.4", version_code: 340, changelog: ["New: films row"], files: { "arm64-v8a": { file: "u-tubot_0.3.4_arm64-v8a.apk", size: 9 } }, published_at: 1700000000 };
const UPDATES = {
  channel: CHANNEL,
  github: { configured: true, repo: "example/u-tubot", latest: { version: "0.3.4", published_at: "2026-12-01T10:00:00Z", url: "https://github.com/example/u-tubot/releases/tag/utubot-v0.3.4" } },
  behind: false,
  last_sync: { checked_at: 1700000000, status: "up-to-date", version_name: "0.3.4", error: null },
  update_url: "https://utubot.example.com/app/update.json",
};
const APP_LOG = { kind: "app", current: null, entries: [{ kind: "app", version: "0.3.4", at: 1700000000, commit: "", changes: [{ group: "features", text: "New: films row", pr: 12 }] }] };
const BACKEND_LOG = { kind: "backend", current: "0.3.202611291915+e9afe4f", entries: [{ kind: "backend", version: "0.3.202611291915+e9afe4f", at: 1700000000, commit: "e9afe4f", changes: [{ group: "fixes", text: "Fixed: cuts", pr: null }] }] };
const SETTINGS = { version: 3, settings: { tv: { summary_panel: true, summary_delay_ms: 500, auto_captions: false, update_checks: true }, cuts: { cut_mode: "quick" } } };
const STATUS = { version: 1, devices: [{ id: "d1", device: "Den TV", app_version: "0.3.2", last_sync_at: 1700000000 }] };

function install() {
  session.admin = true;
  session.settingsSync = false;
  session.voice = null;
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(url);
    const reply = (body) => ({ ok: true, status: 200, json: async () => body });
    const table = {
      "/v1/users": { users: [] },
      "/v1/me/settings": SETTINGS,
      "/v1/me/devices": { devices: [{ id: "d1", user: "owner", device: "Den TV", created_at: 1700000000, last_used: 1700000100 }] },
      "/v1/updates": UPDATES,
      "/v1/changelog?kind=app": APP_LOG,
      "/v1/changelog?kind=backend": BACKEND_LOG,
      "/v1/me/settings/status": STATUS,
    };
    if (url in table) return reply(table[url]);
    return { ok: false, status: 404, json: async () => ({ error: "unexpected " + url }) };
  };
  return calls;
}

function texts(root) {
  const out = [];
  const walk = (n) => {
    if (n._text) out.push(n._text);
    for (const c of n.children || []) walk(c);
  };
  walk(root);
  return out.join("\n");
}

test("the Admin page keeps its users, archive, feature models and error ledger", async () => {
  install();
  const view = document.createElement("div");
  await renderAdmin(view, { rest: [] });
  await settle();
  const text = view.textContent;
  for (const s of ["Admin", "Users", "No users.", "Add a user", "Add a TV for someone else", "Media archive", "Open the media archive", "Feature models", "LLM routing", "See which model answers each task", "Error ledger"]) {
    assert.ok(text.includes(s), "Admin page shows " + s);
  }
});

test("the TV devices page keeps its link, linked TVs, TV settings and cut mode", async () => {
  install();
  const view = document.createElement("div");
  await renderDevices(view, { rest: [] });
  await settle();
  const text = view.textContent;
  for (const s of ["TV devices", "Link a TV", "Make a code", "Make a link and QR", "Linked TVs", "Den TV", "TV settings", "Save TV settings", "Summary panel on by default", "Check for app updates", "Cut mode", "Save cut mode"]) {
    assert.ok(text.includes(s), "TV devices page shows " + s);
  }
});

test("the App updates page keeps its channel, GitHub, sync, version lists and TV address", async () => {
  install();
  const view = document.createElement("div");
  await renderUpdates(view, { rest: [] });
  await settle();
  const text = view.textContent;
  for (const s of ["App updates", "On this server", "Version", "0.3.4 (340)", "Published", "Builds", "arm64-v8a", "Latest GitHub release", "Release notes on GitHub", "Check now", "Last sync", "up-to-date", "App versions", "New: films row", "Backend deploys", "Running", "TV update address", "https://utubot.example.com/app/update.json", "TVs poll this address for new versions."]) {
    assert.ok(text.includes(s), "App updates page shows " + s);
  }
});

test("the Changelog page keeps its Server and TV app tabs, the TV list and the release list", async () => {
  install();
  session.settingsSync = true;
  const view = document.createElement("div");
  await renderChangelog(view, { rest: ["tv"] });
  await settle();
  const text = view.textContent;
  for (const s of ["Changelog", "Server", "TV app", "Your TVs", "Den TV", "Runs 0.3.2", "1 version behind", "TV app releases", "0.3.4", "Release on GitHub"]) {
    assert.ok(text.includes(s), "Changelog TV tab shows " + s);
  }
  session.settingsSync = false;
  const server = document.createElement("div");
  await renderChangelog(server, { rest: [] });
  await settle();
  assert.ok(server.textContent.includes("Running 0.3.202611291915+e9afe4f"));
  assert.ok(server.textContent.includes("Fixed: cuts"));
});


test("the Apps and devices card sorts updates first and badges each device", () => {
  const sorted = sortDevices([
    { name: "Zed", status: "up to date" },
    { name: "Alpha", status: "" },
    { name: "Bravo", status: "update available" },
    { name: "Carol", status: "unknown" },
  ]).map((d) => d.name);
  assert.deepEqual(sorted, ["Bravo", "Carol", "Zed", "Alpha"]);
  assert.deepEqual(badgeFor({ status: "update available" }), { text: "update available", kind: "warn" });
  assert.deepEqual(badgeFor({ status: "unknown" }), { text: "version unknown", kind: "muted" });
  assert.equal(badgeFor({ status: "" }), null);
});

test("the Apps and devices card shows the phone empty state even when another device reported", () => {
  const cards = appsAndDevicesCard({
    channels: { phone: { published: true, version_name: "0.3.8", version_code: 11 }, tv: { published: false }, extension: { published: false } },
    devices: [{ name: "Den TV", kind: "TV", installed: "0.3.2", status: "update available", last_seen: 1700000000 }],
  });
  const text = [];
  const walk = (n) => {
    if (n._text) text.push(n._text);
    for (const c of n.children || []) walk(c);
  };
  walk(cards[1]);
  assert.ok(text.join("\n").includes("The phone has not reported its installed version yet."));
});

test("the Apps and devices card shows a phone row when the phone reported", () => {
  const cards = appsAndDevicesCard({
    channels: { phone: { published: true, version_name: "0.3.8", version_code: 11 }, tv: { published: false }, extension: { published: false } },
    devices: [{ name: "Pixel phone", kind: "phone", installed: "", status: "unknown", last_seen: 0 }],
  });
  const text = [];
  const walk = (n) => {
    if (n._text) text.push(n._text);
    for (const c of n.children || []) walk(c);
  };
  walk(cards[1]);
  const devices = text.join("\n");
  assert.ok(devices.includes("Pixel phone"));
  assert.ok(devices.includes("has not told its version"));
  assert.ok(devices.includes("version unknown"));
  assert.ok(!devices.includes("The phone has not reported its installed version yet."));
});

test("the Apps and devices card keeps the full notes of a channel beyond six lines", () => {
  const lines = Array.from({ length: 9 }, (_, i) => "Line " + (i + 1));
  const cards = appsAndDevicesCard({
    channels: {
      phone: { published: true, version_name: "0.3.8", version_code: 11, notes: lines.join("\n") },
      tv: { published: false },
      extension: { published: false },
    },
    devices: [],
  });
  const text = [];
  const walk = (n) => {
    if (n._text) text.push(n._text);
    for (const c of n.children || []) walk(c);
  };
  walk(cards[0]);
  const all = text.join("\n");
  assert.ok(all.includes("Show all 9 lines"));
  for (const line of lines) assert.ok(all.includes(line), "Notes show " + line);
});

test("channel text and notes stay readable when nothing is published", () => {
  assert.equal(channelText({ published: false }), "Nothing is published yet.");
  assert.equal(channelText({ published: true, version_name: "0.3.8", version_code: 11 }), "0.3.8 (11)");
  assert.deepEqual(notesLines("New: films row\n\n  Fixed: cut picker  \n"), ["New: films row", "Fixed: cut picker"]);
});

test("the Apps and devices card renders channels and device rows", () => {
  const cards = appsAndDevicesCard({
    channels: {
      phone: { published: true, version_name: "0.3.8", version_code: 11, published_at: "2026-12-05T10:00:00Z", notes_title: "0.3.8", notes: "New: films row" },
      tv: { published: false },
      extension: { published: true, version_name: "0.0.12", published_at: 1700000000 },
    },
    devices: [
      { name: "Den TV", kind: "TV", installed: "0.3.2", status: "update available", last_seen: 0 },
      { name: "Firefox", kind: "extension", installed: "0.0.10", status: "update available", last_seen: 0 },
    ],
  });
  assert.equal(cards.length, 2);
  assert.equal(typeof cards[1], "object");
  const text = [];
  const walk = (n) => {
    if (n._text) text.push(n._text);
    for (const c of n.children || []) walk(c);
  };
  walk(cards[0]);
  assert.ok(text.join("\n").includes("Extension"));
  assert.ok(text.join("\n").includes("0.0.12"));
  walk(cards[1]);
  const devices = text.join("\n");
  assert.ok(devices.includes("Firefox"));
  assert.ok(devices.includes("extension"));
  assert.ok(devices.includes("runs 0.0.10"));
});
