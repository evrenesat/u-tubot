// Frontend tests for the Changelog page (issue 359): version order, what a TV is behind, "new since your last look", the two tabs.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { session } from "../../src/utubot/web/ui/js/api.js";
import { behindText, compareVersions, groupChanges, isNew, parseRest, prHref, releaseHref, releasesBehind, render } from "../../src/utubot/web/ui/js/pages/changelog.js";

const APP = [
  { kind: "app", version: "0.3.4", at: 400, changes: [{ group: "features", text: "New: films row", pr: 12 }, { group: "fixes", text: "Fixed: cut picker", pr: null }] },
  { kind: "app", version: "0.3.3", at: 300, changes: [{ group: "features", text: "New: settings sync", pr: null }] },
  { kind: "app", version: "0.3.2", at: 200, changes: [] },
  { kind: "app", version: "0.3.0", at: 100, changes: [{ group: "other", text: "Changed: updates daily", pr: null }] },
];
const BACKEND = [{ kind: "backend", version: "0.3.202611291915+e9afe4f", at: 500, changes: [{ group: "features", text: "New: library states", pr: null }] }];

function* walk(n) {
  yield n;
  for (const c of n.children) yield* walk(c);
}
const find = (root, pred) => [...walk(root)].filter(pred);
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0)); };

function install({ settingsSync = true } = {}) {
  const store = new Map();
  session.settingsSync = settingsSync;
  globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) };
  globalThis.fetch = async (url) => {
    const reply = (body) => ({ ok: true, status: 200, json: async () => body });
    if (url === "/v1/changelog?kind=app") return reply({ kind: "app", current: null, entries: APP });
    if (url === "/v1/changelog?kind=backend") return reply({ kind: "backend", current: BACKEND[0].version, entries: BACKEND });
    if (url === "/v1/updates") return reply({ github: { repo: "example/u-tubot" } });
    if (url === "/v1/me/settings/status") return reply({ version: 1, devices: [{ id: "d1", device: "Den TV", app_version: "0.3.2", last_sync_at: 1 }, { id: "d2", device: "Old TV", app_version: "0.3.4", last_sync_at: 1 }, { id: "d3", device: "Quiet TV", app_version: null, last_sync_at: null }] });
    if (url === "/v1/me/devices") return reply({ devices: [{ id: "d1", device: "Den TV" }] });
    return { ok: false, status: 404, json: async () => ({ error: "unexpected " + url }) };
  };
  return store;
}

test("versions compare by their numbers, ignoring the build suffix", () => {
  assert.equal(compareVersions("0.3.10", "0.3.9"), 1);
  assert.equal(compareVersions("0.3.2", "0.3.2"), 0);
  assert.equal(compareVersions("0.3.202611261715+b2c3d4e", "0.3.202611221030+a1b2c3d"), 1);
  assert.equal(compareVersions("0.9.14-debug", "0.9.14"), 0);
});

test("a TV is behind by the releases newer than its version; an unknown version says nothing", () => {
  assert.deepEqual(releasesBehind(APP, "0.3.2").map((e) => e.version), ["0.3.4", "0.3.3"]);
  assert.deepEqual(releasesBehind(APP, "0.3.4"), []);
  assert.deepEqual(releasesBehind(APP, "0.3.1").map((e) => e.version), ["0.3.4", "0.3.3", "0.3.2"]);
  assert.equal(releasesBehind(APP, ""), null);
  assert.equal(releasesBehind(APP, null), null);
  assert.equal(behindText(0), "Up to date");
  assert.equal(behindText(1), "1 version behind");
  assert.equal(behindText(3), "3 versions behind");
});

test("new means younger than the last look, and nothing is new before a first look", () => {
  assert.equal(isNew({ at: 300 }, 200), true);
  assert.equal(isNew({ at: 200 }, 200), false);
  assert.equal(isNew({ at: 300 }, 0), false);
});

test("changes group as New, Fixed, Other; links need a repo; the tab follows the route", () => {
  assert.deepEqual(groupChanges(APP[0]).map(([g]) => g), ["features", "fixes"]);
  assert.equal(prHref("example/u-tubot", 12), "https://github.com/example/u-tubot/pull/12");
  assert.equal(prHref("", 12), null);
  assert.equal(prHref("example/u-tubot", null), null);
  assert.equal(releaseHref("example/u-tubot", "0.3.4"), "https://github.com/example/u-tubot/releases/tag/utubot-v0.3.4");
  assert.deepEqual(parseRest([]), { tab: "server" });
  assert.deepEqual(parseRest(["tv"]), { tab: "tv" });
});

test("the Server tab lists the deploys with the running version and marks new ones after a first look", async () => {
  const store = install();
  const view = document.createElement("div");
  await render(view, { rest: [] });
  await settle();
  assert.ok(view.textContent.includes("Running 0.3.202611291915+e9afe4f"));
  assert.ok(view.textContent.includes("New: library states"));
  assert.equal(find(view, (n) => n.className.split(/\s+/).includes("pill")).length, 0, "first look marks nothing");
  assert.equal(store.get("utubot.changelog.seen.backend"), "500");
  store.set("utubot.changelog.seen.backend", "400");
  const again = document.createElement("div");
  await render(again, { rest: [] });
  assert.ok(find(again, (n) => n.className.split(/\s+/).includes("pill") && n.textContent === "New").length === 1);
});

test("the TV app tab shows each TV's version and what changed since, with PR links in the releases", async () => {
  install();
  const view = document.createElement("div");
  await render(view, { rest: ["tv"] });
  await settle();
  const text = view.textContent;
  assert.ok(text.includes("Den TV") && text.includes("2 versions behind"));
  assert.ok(text.includes("Runs 0.3.2"));
  assert.ok(text.includes("Old TV") && text.includes("Up to date"));
  assert.ok(text.includes("Quiet TV") && text.includes("Version unknown"));
  assert.ok(text.includes("New: settings sync"));
  const links = find(view, (n) => n.tagName === "A").map((n) => n.attributes.href);
  assert.ok(links.includes("https://github.com/example/u-tubot/pull/12"));
  assert.ok(links.includes("https://github.com/example/u-tubot/releases/tag/utubot-v0.3.4"));
});

test("without settings sync the TV list still draws, with no version", async () => {
  install({ settingsSync: false });
  const view = document.createElement("div");
  await render(view, { rest: ["tv"] });
  await settle();
  assert.ok(view.textContent.includes("Den TV") && view.textContent.includes("Version unknown"));
});
