// Frontend tests for the Settings page (plan T4): search, staging, review, 409, chips, history.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { PAGES, SIGN_IN_LINK_REFUSED_TEXT, chipFor, clearStaged, copyChanges, backendOptions, groupSettings, hitFor, matches, pageOf, pageSettings, pagesFor, parseRest, render, secretSettings, secretState, setServerHits, splitMatches, stage, stagedFor, syncNote, tooNewFor, whoWhere } from "../../src/utubot/web/ui/js/pages/settings.js";

const S = (key, title, description, extra = {}) => ({
  key, title, description, group: "ai", type: "bool", default: false, phase: 1, remote: "rw", device_override: true, store: "values", ...extra,
});
const SCHEMA = {
  schema_version: 1,
  groups: [{ id: "ai", title: "AI features", order: 10 }, { id: "cuts", title: "Cuts", order: 50 }],
  settings: [
    S("ai.summary_panel", "Summary panel", "Show the side panel with a summary while you browse.", { help: "A side panel with a short summary of the focused video" }),
    S("ai.auto_cuts", "Apply ready cuts", "Apply a ready director's cut.", { confirm: true, confirm_text: "Apply cuts on all your TVs?" }),
    S("cuts.cut_mode", "Default cut mode", "Quick or watched.", { group: "cuts", type: "enum", default: "quick", choices: [{ value: "quick", label: "Quick" }, { value: "watched", label: "Watched" }] }),
    S("secrets.token", "A secret", "later", { phase: 3 }),
  ],
};

function* walk(n) {
  yield n;
  for (const c of n.children) yield* walk(c);
}
const find = (root, pred) => [...walk(root)].filter(pred);
const buttons = (root, text) => find(root, (n) => n.tagName === "BUTTON" && n.textContent === text);
const rows = (root) => find(root, (n) => n.className.split(/\s+/).includes("set-row"));
const row = (root, id) => find(root, (n) => n.attributes && n.attributes.id === id)[0];
// The password fields of the generic "Accounts and services" card only, not the Stremio card's sign-in.
const accountsFields = (root) => {
  const h2 = find(root, (n) => n.tagName === "H2" && n.textContent === "Accounts and services")[0];
  const card = h2 && h2._parent;
  return card ? find(card, (n) => n.tagName === "INPUT" && n.type === "password") : [];
};
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0)); };

function install({ conflict = false, values = {} } = {}) {
  const calls = [];
  const state = { version: 7, values: { "ai.summary_panel": { v: false, rev: 3, from: "default" }, "ai.auto_cuts": { v: false, rev: 0, from: "default" }, "cuts.cut_mode": { v: "quick", rev: 0, from: "default" }, ...values } };
  const device = { id: "d1", device: "Den TV", syncs: true, applied_version: 7, applied_at: 1, last_sync_at: 1, overrides: [], pending: [] };
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url, method, body: init.body ? JSON.parse(init.body) : null });
    const reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(200, { version: state.version, devices: [device] });
    if (url === "/v1/me/devices/d1/settings") return reply(200, { version: state.version, settings: { "ai.summary_panel": { v: false, rev: 3, from: "user" } } });
    if (url.startsWith("/v1/me/settings/history")) return reply(200, { entries: [{ id: 1, at: 100, key: "ai.summary_panel", title: "Summary panel", old: false, new: true, via: "tv", device: "Den TV", by: "owner", outcome: "applied" }] });
    if (url === "/v1/me/settings" && method === "PUT") {
      if (conflict) { state.version = 9; state.values["ai.summary_panel"] = { v: true, rev: 9, from: "user" }; return reply(409, { error: "changed", version: 9 }); }
      return reply(200, { version: ++state.version, values: state.values });
    }
    if (url === "/v1/me/settings") return reply(200, { version: state.version, values: state.values });
    return reply(404, { error: "unexpected " + url });
  };
  return calls;
}

test("search finds a setting by title and description, not its key", () => {
  setServerHits("", []);
  const s = SCHEMA.settings[0];
  assert.ok(matches(s, "panel"));
  assert.ok(matches(s, "browse"));
  assert.ok(matches(s, "side PANEL"));
  assert.ok(!matches(s, "ai.summary"));
  assert.ok(!matches(s, "captions"));
  assert.ok(matches(s, ""));
});

test("search finds a setting by its help text alone, case and partial words included", () => {
  setServerHits("", []);
  const s = SCHEMA.settings[0];
  assert.ok(matches(s, "focused"));
  assert.ok(matches(s, "FOCUSED video"));
  assert.ok(matches(s, "focus"));
  assert.ok(!matches(s, "focused captions"));
});

test("the local fallback folds accents and ignores case", () => {
  setServerHits("", []);
  const s = S("cuts.cafe", "Café mode", "Naïve text", { group: "cuts" });
  assert.ok(matches(s, "CAFE"));
  assert.ok(matches(s, "naive"));
  assert.ok(matches(s, "café"));
  assert.deepEqual(splitMatches("Café mode", "cafe"), [
    { text: "Café", hit: true },
    { text: " mode", hit: false },
  ]);
});

test("search finds a setting by a word of the group it sits in", () => {
  const s = S("ai.voice", "Speech", "Talk to the TV");
  assert.ok(matches(s, "summary", "Summary panel"));
  assert.ok(!matches(s, "summary"));
  assert.ok(!matches(s, "summary", "Voice"));
  const rows = [S("v.a", "A", "d", { group: "voice" }), S("v.b", "B", "d", { group: "voice" })];
  const schema = { groups: [{ id: "voice", title: "Voice", order: 10 }], settings: rows };
  const byId = Object.fromEntries(pagesFor(schema, rows, "Voice").map((r) => [r.page.id, r.count]));
  assert.equal(byId.advanced, 2);
});

test("the server's ranked hits decide the match and carry the path and snippet", () => {
  const s = SCHEMA.settings[0];
  setServerHits("browse", [{ key: "ai.summary_panel", rank: "help", path: "AI features", snippet: "while you browse." }]);
  assert.ok(matches(s, "browse"));
  assert.equal(hitFor(s, "browse").path, "AI features");
  assert.ok(!matches(SCHEMA.settings[2], "browse"));
  assert.equal(hitFor(s, "other"), null);
  setServerHits("", []);
  assert.equal(hitFor(s, "browse"), null);
});

test("a stale failed index request does not clear the newer query's server hits", async () => {
  clearStaged("my");
  install();
  const baseFetch = globalThis.fetch;
  let failFirst;
  globalThis.fetch = (url, init) => {
    if (url === "/v1/settings/index?q=summary") {
      return new Promise((_, reject) => { failFirst = reject; });
    }
    if (url.startsWith("/v1/settings/index")) {
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ schema_version: 1, query: "summary panel", results: [{ key: "ai.summary_panel", title: "Summary panel", path: "AI features", help: "Show the side panel with a summary while you browse.", rank: "title", snippet: "Summary panel" }] }) });
    }
    return baseFetch(url, init);
  };
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  const input = find(view, (n) => n.tagName === "INPUT" && n.type === "search")[0];
  input.value = "summary";
  input.dispatch("input");
  input.value = "summary panel";
  input.dispatch("input");
  await settle();
  assert.equal(hitFor(SCHEMA.settings[0], "summary panel").snippet, "Summary panel");
  failFirst(new Error("network"));
  await settle();
  assert.equal(hitFor(SCHEMA.settings[0], "summary panel").snippet, "Summary panel");
  setServerHits("", []);
  stop();
});

test("groups with no match fold away and later-phase keys are not shown", () => {
  const values = { "ai.summary_panel": 1, "ai.auto_cuts": 1, "cuts.cut_mode": 1, "secrets.token": 1 };
  const all = pageSettings(SCHEMA, values);
  assert.equal(all.length, 3);
  const groups = groupSettings(SCHEMA, all, "quick");
  assert.deepEqual(groups.map((g) => g.group.id), ["cuts"]);
});

test("staging, undoing by returning to the saved value, and the reset marker", () => {
  const map = new Map();
  assert.equal(stage(map, "a", true, false), 1);
  assert.equal(stage(map, "a", false, false), 0);
  stage(map, "a", null, false);
  assert.equal(map.get("a"), null);
});

test("chips: applied, waiting, own value, old app", () => {
  const base = { device: "Den TV", syncs: true, applied_at: Date.now() / 1000, last_sync_at: Date.now() / 1000, overrides: [], pending: [] };
  assert.match(chipFor(base, "k", null, String).text, /^Applied on Den TV/);
  assert.match(chipFor({ ...base, pending: ["k"] }, "k", null, String).text, /^Waiting for Den TV/);
  const own = chipFor({ ...base, overrides: ["k"] }, "k", 3, String);
  assert.ok(own.own && own.text.includes("has its own value: 3"));
  assert.match(chipFor({ ...base, syncs: false }, "k", null, String).text, /cannot sync yet \(update the app\)/);
  // a TV on an older schema cannot take a key that is newer than its app
  assert.match(chipFor({ ...base, schema_version: 1 }, "k", null, String, 2).text, /cannot sync yet \(update the app\)/);
  assert.match(chipFor({ ...base, schema_version: 2 }, "k", null, String, 2).text, /^Applied on Den TV/);
  assert.match(chipFor({ ...base }, "k", null, String).text, /^Applied on Den TV/);
});

const TV_SCHEMA = {
  schema_version: 2,
  groups: [{ id: "tv", title: "This TV only", order: 90 }, { id: "ai", title: "AI features", order: 10 }],
  settings: [
    S("ai.summary_panel", "Summary panel", "Side panel."),
    S("updates.checks", "Check for app updates", "Look for new versions.", { since: 2, clients: ["tv", "web"] }),
    S("updates.interval_minutes", "Update check interval", "How often.", { group: "tv", scope: "device", since: 2, clients: ["tv"], type: "enum", default: 5, choices: [{ value: 5, label: "5 minutes" }, { value: 60, label: "1 hour" }] }),
    S("ai.cut_jump", "Cut jump keys", "Which keys.", { group: "tv", scope: "device", since: 2, clients: ["tv"], type: "enum", default: "left_right", choices: [{ value: "left_right", label: "Left and right" }, { value: "off", label: "Off" }] }),
    S("secrets.token", "A secret", "later", { phase: 3, type: "secret" }),
  ],
};

test("a setting that belongs to one TV is not on My settings, an update-check switch is", () => {
  const values = Object.fromEntries(TV_SCHEMA.settings.map((s) => [s.key, 1]));
  assert.deepEqual(pageSettings(TV_SCHEMA, values).map((s) => s.key), ["ai.summary_panel", "updates.checks"]);
});

const doc = (settings) => ({ settings: Object.fromEntries(Object.entries(settings).map(([k, [v, from]]) => [k, { v, from, rev: 1 }])) });

test("copying a TV stages only the keys that differ and only keys a TV may own", () => {
  const source = doc({
    "ai.summary_panel": [true, "device"],
    "updates.checks": [true, "user"],
    "updates.interval_minutes": [60, "device"],
    "ai.cut_jump": ["left_right", "user"],
    "secrets.token": ["x", "device"],
  });
  const target = doc({
    "ai.summary_panel": [false, "user"],
    "updates.checks": [false, "device"],
    "updates.interval_minutes": [5, "user"],
    "ai.cut_jump": ["off", "device"],
    "secrets.token": ["y", "user"],
  });
  const got = copyChanges(TV_SCHEMA, source, target);
  assert.deepEqual([...got], [["ai.summary_panel", true], ["updates.checks", null], ["updates.interval_minutes", 60], ["ai.cut_jump", null]]);
  assert.equal(copyChanges(TV_SCHEMA, source, source).size, 0);
});

test("settings newer than a TV's app are listed for the note", () => {
  const old = { syncs: true, schema_version: 1 };
  assert.deepEqual(tooNewFor(TV_SCHEMA, old).map((s) => s.key), ["updates.checks", "updates.interval_minutes", "ai.cut_jump"]);
  assert.equal(tooNewFor(TV_SCHEMA, { syncs: true, schema_version: 2 }).length, 0);
  assert.equal(tooNewFor(TV_SCHEMA, { syncs: false }).length, 0);
});

test("the TV tab stages a copy of another TV and saves it with the TV's version", async () => {
  clearStaged("d2");
  const calls = [];
  const status = { version: 4, devices: [
    { id: "d1", device: "Den TV", syncs: true, schema_version: 2, applied_version: 4, applied_at: 1, last_sync_at: 1, overrides: ["updates.interval_minutes"], pending: [] },
    { id: "d2", device: "Bedroom TV", syncs: true, schema_version: 2, applied_version: 4, applied_at: 1, last_sync_at: 1, overrides: [], pending: [] },
  ] };
  const docs = {
    d1: { version: 4, settings: { "ai.summary_panel": { v: true, rev: 1, from: "device" }, "updates.checks": { v: true, rev: 1, from: "user" }, "updates.interval_minutes": { v: 60, rev: 3, from: "device" }, "ai.cut_jump": { v: "left_right", rev: 0, from: "default" } } },
    d2: { version: 4, settings: { "ai.summary_panel": { v: false, rev: 1, from: "user" }, "updates.checks": { v: true, rev: 1, from: "user" }, "updates.interval_minutes": { v: 5, rev: 0, from: "default" }, "ai.cut_jump": { v: "left_right", rev: 0, from: "default" } } },
  };
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url, method, body: init.body ? JSON.parse(init.body) : null });
    const reply = (code, body) => ({ ok: code < 400, status: code, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, TV_SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(200, status);
    if (url === "/v1/me/devices/d1/settings") return reply(200, docs.d1);
    if (url === "/v1/me/devices/d2/settings" && method === "PUT") return reply(200, docs.d2);
    if (url === "/v1/me/devices/d2/settings") return reply(200, docs.d2);
    if (url === "/v1/me/settings") return reply(200, { version: 4, values: { "ai.summary_panel": { v: false, rev: 1, from: "default" }, "updates.checks": { v: true, rev: 1, from: "default" } } });
    return reply(404, { error: "unexpected " + url });
  };
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["tv", "d2"] });
  await settle();
  assert.ok(view.textContent.includes("Copy from another TV"));
  assert.ok(view.textContent.includes("5 minutes"));
  buttons(view, "Stage the copy")[0].dispatch("click");
  await settle();
  assert.deepEqual([...stagedFor("d2")], [["ai.summary_panel", true], ["updates.interval_minutes", 60]]);
  assert.ok(find(view, (n) => n.tagName === "BUTTON" && /^Save$/.test(n.textContent)).length === 1);
  buttons(view, "Save")[0].dispatch("click");
  await settle();
  const put = calls.find((c) => c.method === "PUT");
  assert.deepEqual(put.body, { version: 4, settings: { "ai.summary_panel": true, "updates.interval_minutes": 60 } });
  stop();
});

test("a TV on an old app says which settings wait for the update", async () => {
  clearStaged("d9");
  const dev = { id: "d9", device: "Old TV", syncs: true, schema_version: 1, applied_version: 1, applied_at: 1, last_sync_at: 1, overrides: [], pending: [] };
  globalThis.fetch = async (url) => {
    const reply = (body) => ({ ok: true, status: 200, json: async () => body });
    if (url === "/v1/settings/schema") return reply(TV_SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply({ version: 1, devices: [dev] });
    if (url.startsWith("/v1/me/devices/")) return reply({ version: 1, settings: { "ai.summary_panel": { v: false, rev: 0, from: "user" } } });
    return reply({ version: 1, values: { "ai.summary_panel": { v: false, rev: 0, from: "default" } } });
  };
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["tv", "d9"] });
  await settle();
  assert.ok(view.textContent.includes("3 settings appear here once you update it"));
  stop();
});

test("history wording and routes", () => {
  assert.equal(whoWhere({ via: "web" }), "Web");
  assert.equal(whoWhere({ via: "tv", device: "Den TV" }), "Den TV");
  assert.equal(whoWhere({ via: "admin", by: "root" }), "Admin: root");
  assert.equal(whoWhere({ via: "migration", device: "Den TV" }), "First sync of Den TV");
  assert.equal(whoWhere({ via: "extension" }), "Extension or sign-in link");
  assert.deepEqual(parseRest(["ai.summary_panel"]), { tab: "my", focus: "ai.summary_panel" });
  assert.deepEqual(parseRest(["tv", "d1"]), { tab: "tv", id: "d1" });
  assert.deepEqual(parseRest(["history"]), { tab: "history" });
});

test("the page draws the schema, stages a change, reviews it and saves with the version", async () => {
  clearStaged("my");
  const calls = install();
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  assert.equal(rows(view).length, 2, "General lists the AI switches only");
  const row = rows(view)[0];
  const box = find(row, (n) => n.tagName === "INPUT" && n.type === "checkbox")[0];
  box.checked = true;
  box.dispatch("change");
  assert.equal(stagedFor("my").get("ai.summary_panel"), true);
  assert.ok(find(view, (n) => n.tagName === "BUTTON" && /^Review 1 change$/.test(n.textContent)).length === 1);
  buttons(view, "Review 1 change")[0].dispatch("click");
  assert.ok(view.textContent.includes("Summary panel: Off → On"));
  buttons(view, "Save")[0].dispatch("click");
  await settle();
  const put = calls.find((c) => c.method === "PUT");
  assert.deepEqual(put.body, { version: 7, settings: { "ai.summary_panel": true } });
  assert.equal(stagedFor("my").size, 0);
  stop();
});

test("discard drops the staged changes", async () => {
  clearStaged("my");
  install();
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  const box = find(rows(view)[0], (n) => n.tagName === "INPUT" && n.type === "checkbox")[0];
  box.checked = true;
  box.dispatch("change");
  buttons(view, "Review 1 change")[0].dispatch("click");
  buttons(view, "Discard")[0].dispatch("click");
  await settle();
  assert.equal(stagedFor("my").size, 0);
  assert.equal(buttons(view, "Save").length, 0);
  stop();
});

test("a 409 reloads and keeps the staged changes that still apply", async () => {
  clearStaged("my");
  install({ conflict: true });
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  stagedFor("my").set("ai.summary_panel", true); // the web now says true as well: no longer a change
  stagedFor("my").set("cuts.cut_mode", "watched"); // still a change
  window.confirm = () => true;
  const box = find(rows(view)[1], (n) => n.tagName === "INPUT" && n.type === "checkbox")[0];
  box.checked = true;
  box.dispatch("change");
  buttons(view, "Review 3 changes")[0].dispatch("click");
  buttons(view, "Save")[0].dispatch("click");
  await settle();
  const map = stagedFor("my");
  assert.ok(!map.has("ai.summary_panel"));
  assert.equal(map.get("cuts.cut_mode"), "watched");
  assert.equal(map.get("ai.auto_cuts"), true);
  stop();
});

test("the TV tab and the History tab draw", async () => {
  install();
  const tv = document.createElement("div");
  let stop = await render(tv, { rest: ["tv", "d1"] });
  await settle();
  assert.ok(tv.textContent.includes("Den TV") && tv.textContent.includes("Summary panel"));
  stop();
  const hist = document.createElement("div");
  stop = await render(hist, { rest: ["history"] });
  await settle();
  assert.ok(hist.textContent.includes("Off → On") && hist.textContent.includes("Den TV"));
  stop();
});

const SECRET_SCHEMA = {
  schema_version: 2,
  groups: [{ id: "ai", title: "AI features", order: 10 }, { id: "accounts", title: "Accounts and services", order: 100 }],
  settings: [
    S("ai.summary_panel", "Summary panel", "Side panel."),
    S("secrets.films_rd_token", "Real-Debrid token", "Lets the TV's films entry use your account.", { group: "accounts", type: "secret", phase: 3, device_override: false, deliver: "tv" }),
    S("secrets.films_addon_url", "Stream add-on address", "The address of your stream add-on.", { group: "accounts", type: "secret", phase: 3, device_override: false, deliver: "tv" }),
    S("secrets.films_rd_proxy_url", "Real-Debrid proxy address", "Your home proxy.", { group: "accounts", type: "secret", phase: 3, device_override: false, deliver: "tv" }),
    S("secrets.films_rd_proxy_user", "Real-Debrid proxy user", "The login of the proxy.", { group: "accounts", type: "secret", phase: 3, device_override: false, deliver: "tv" }),
    S("secrets.films_rd_proxy_password", "Real-Debrid proxy password", "The password of the proxy.", { group: "accounts", type: "secret", phase: 3, device_override: false, deliver: "tv" }),
  ],
};

test("secret state shows the last four characters of a token, only the host of an address and nothing of a proxy login", () => {
  assert.equal(secretState({ set: false }, "films_rd_token"), "Not set");
  assert.equal(secretState({ set: true, last4: "4f2a" }, "films_rd_token"), "Set, ends in 4f2a");
  assert.equal(secretState({ set: true, last4: "addon.example.org" }, "films_addon_url"), "Set, host addon.example.org");
  assert.equal(secretState({ set: true, last4: "home.example.org" }, "films_rd_proxy_url"), "Set, host home.example.org");
  assert.equal(secretState({ set: true, last4: "" }, "films_rd_proxy_user"), "Set");
  assert.equal(secretState({ set: true, last4: "" }, "films_rd_proxy_password"), "Set");
  assert.equal(secretState({ set: true, last4: "" }, "films_rd_token"), "Set");
  assert.deepEqual(secretSettings(SECRET_SCHEMA).map((s) => s.key),
    ["secrets.films_rd_token", "secrets.films_addon_url", "secrets.films_rd_proxy_url", "secrets.films_rd_proxy_user", "secrets.films_rd_proxy_password"]);
});

function installSecrets({ available = true, rd = { set: true, last4: "4f2a", delivered_to: [{ id: "d1", device: "Den TV", at: 1 }] }, proxy = { set: true, last4: "home.example.org" } } = {}) {
  const calls = [];
  const secrets = {
    available,
    secrets: available ? [
      { key: "films_rd_token", ...rd },
      { key: "films_addon_url", set: false },
      { key: "films_rd_proxy_url", ...proxy },
      { key: "films_rd_proxy_user", set: true, last4: "" },
      { key: "films_rd_proxy_password", set: false },
    ] : [],
  };
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url, method, body: init.body ? JSON.parse(init.body) : null });
    const reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, SECRET_SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(200, { version: 3, devices: [] });
    if (url === "/v1/me/secrets") return reply(200, secrets);
    if (url.startsWith("/v1/me/secrets/") && method === "PUT") return reply(200, { key: "films_addon_url", set: true, last4: "addon.example.org" });
    if (url === "/v1/me/settings") return reply(200, { version: 3, values: { "ai.summary_panel": { v: false, rev: 0, from: "default" } } });
    return reply(404, { error: "unexpected " + url });
  };
  return calls;
}

test("Accounts and services is write-only: it shows set, the hint and where it went, saves without showing the value", async () => {
  clearStaged("my");
  const calls = installSecrets();
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["p", "films"] });
  await settle();
  const text = view.textContent;
  assert.ok(text.includes("Accounts and services") && text.includes("Set, ends in 4f2a") && text.includes("Given to Den TV"));
  assert.ok(text.includes("Not set"));
  // The proxy address shows its host; the proxy login shows that it is set and nothing of it
  assert.ok(row(view, "set-secrets.films_rd_proxy_url").textContent.includes("Set, host home.example.org"));
  const login = row(view, "set-secrets.films_rd_proxy_user").textContent;
  assert.ok(login.includes("Set") && !login.includes("ends in"), login);
  const fields = accountsFields(view);
  assert.equal(fields.length, 5);
  fields[1].value = "https://addon.example.org/CANARYKEY/manifest.json";
  buttons(view, "Save")[1].dispatch("click");
  await settle();
  const put = calls.find((c) => c.method === "PUT");
  assert.equal(put.url, "/v1/me/secrets/films_addon_url");
  assert.deepEqual(put.body, { value: "https://addon.example.org/CANARYKEY/manifest.json" });
  assert.ok(!view.textContent.includes("CANARYKEY"));
  assert.equal(find(view, (n) => n.tagName === "INPUT" && n.type === "password")[1].value, "");
  stop();
});

test("the Real-Debrid direct line shows only with a token and no proxy address", async () => {
  const line = "Real-Debrid is used directly from this device's connection.";
  clearStaged("my");
  installSecrets({ proxy: { set: false } });
  let view = document.createElement("div");
  let stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(view.textContent.includes(line));
  stop();
  clearStaged("my");
  installSecrets();
  view = document.createElement("div");
  stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(!view.textContent.includes(line));
  stop();
  clearStaged("my");
  installSecrets({ rd: { set: false }, proxy: { set: false } });
  view = document.createElement("div");
  stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(!view.textContent.includes(line));
  stop();
});

test("without a master key the section says so and offers no field", async () => {
  clearStaged("my");
  installSecrets({ available: false });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(view.textContent.includes("Secret storage is not set up on this server"));
  assert.equal(accountsFields(view).length, 0);
  stop();
});

test("a server without secret routes draws no section", async () => {
  clearStaged("my");
  install();
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(!view.textContent.includes("Accounts and services"));
  stop();
});

const STREMIO_SCHEMA = {
  schema_version: 1,
  groups: [{ id: "ai", title: "AI features", order: 10 }],
  settings: [S("ai.summary_panel", "Summary panel", "Show the side panel with a summary while you browse.")],
};

// The Stremio routes: status, then login and import on demand. Status reflects whether a login has happened.
function installStremio({ connected = false, importResult = null } = {}) {
  const calls = [];
  let loggedIn = connected;
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url, method, body: init.body ? JSON.parse(init.body) : null });
    const reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, STREMIO_SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(200, { version: 1, devices: [] });
    if (url === "/v1/me/settings") return reply(200, { version: 1, values: { "ai.summary_panel": { v: false, rev: 0, from: "default" } } });
    if (url === "/v1/films/stremio/status") return reply(200, { set: loggedIn });
    if (url === "/v1/films/stremio/login" && method === "POST") { loggedIn = true; return reply(200, { ok: true }); }
    if (url === "/v1/films/stremio/import" && method === "POST") return reply(200, importResult);
    return reply(404, { error: "unexpected " + url });
  };
  return calls;
}

test("the Stremio card signs in, then imports the watch state and shows the counts", async () => {
  const calls = installStremio({ connected: false, importResult: { watchlist: 12, resume: 3, watched: 4, unmapped: 1, items: [] } });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(view.textContent.includes("Stremio"));
  assert.equal(buttons(view, "Sign in").length, 1);
  assert.equal(buttons(view, "Import now").length, 0);
  const email = find(view, (n) => n.tagName === "INPUT" && n.type === "email")[0];
  const password = find(view, (n) => n.tagName === "INPUT" && n.type === "password")[0];
  email.value = "owner@example.com";
  password.value = "correct horse battery";
  buttons(view, "Sign in")[0].dispatch("click");
  await settle();
  const login = calls.find((c) => c.url === "/v1/films/stremio/login");
  assert.equal(login.method, "POST");
  assert.deepEqual(login.body, { email: "owner@example.com", password: "correct horse battery" });
  await settle();
  // Connected: the sign-in form (and its password field) is gone, an Import button shows.
  assert.equal(buttons(view, "Sign in").length, 0);
  assert.equal(find(view, (n) => n.tagName === "INPUT" && n.type === "password").length, 0);
  assert.equal(buttons(view, "Import now").length, 1);
  buttons(view, "Import now")[0].dispatch("click");
  await settle();
  const imp = calls.find((c) => c.url === "/v1/films/stremio/import");
  assert.equal(imp.method, "POST");
  assert.ok(view.textContent.includes("12 in My list") && view.textContent.includes("3 continue watching") && view.textContent.includes("4 watched") && view.textContent.includes("1 not matched"));
  stop();
});

test("a connected Stremio account shows the Import button without a sign-in form", async () => {
  installStremio({ connected: true, importResult: { watchlist: 5, resume: 0, watched: 0, unmapped: 0, items: [] } });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["p", "films"] });
  await settle();
  assert.ok(view.textContent.includes("Stremio"));
  assert.equal(buttons(view, "Sign in").length, 0);
  assert.equal(buttons(view, "Import now").length, 1);
  assert.equal(find(view, (n) => n.tagName === "INPUT" && n.type === "password").length, 0);
  stop();
});

test("a login failure shows the server message and keeps the sign-in form", async () => {
  const calls = installStremio({ connected: false });
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url, method, body: init.body ? JSON.parse(init.body) : null });
    const reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, STREMIO_SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(200, { version: 1, devices: [] });
    if (url === "/v1/me/settings") return reply(200, { version: 1, values: { "ai.summary_panel": { v: false, rev: 0, from: "default" } } });
    if (url === "/v1/films/stremio/status") return reply(200, { set: false });
    if (url === "/v1/films/stremio/login" && method === "POST") return reply(400, { error: "Wrong email or password." });
    return reply(404, { error: "unexpected " + url });
  };
  const view = document.createElement("div");
  const host = document.createElement("div");
  host.id = "toasts";
  const getElementById = globalThis.document.getElementById;
  globalThis.document.getElementById = () => host;
  const stop = await render(view, { rest: ["p", "films"] });
  await settle();
  const email = find(view, (n) => n.tagName === "INPUT" && n.type === "email")[0];
  const password = find(view, (n) => n.tagName === "INPUT" && n.type === "password")[0];
  email.value = "owner@example.com";
  password.value = "wrong";
  buttons(view, "Sign in")[0].dispatch("click");
  await settle();
  assert.ok(host.textContent.includes("Wrong email or password."));
  assert.equal(buttons(view, "Sign in").length, 1);
  globalThis.document.getElementById = getElementById;
  stop();
});

// ---- grouped pages, search with highlight, reset icon, one sync note (issue 358) ----------------

test("pageOf puts a setting on its page, advanced and prompt/model groups on Advanced, unknown groups on General", () => {
  assert.equal(pageOf(S("a", "A", "d")), "general");
  assert.equal(pageOf(S("c", "C", "d", { group: "cuts" })), "cuts");
  assert.equal(pageOf(S("t", "T", "d", { group: "transcripts" })), "summaries");
  assert.equal(pageOf(S("m", "M", "d", { group: "models" })), "advanced");
  assert.equal(pageOf(S("w", "W", "d", { advanced: true })), "advanced");
  assert.equal(pageOf(S("n", "N", "d", { group: "brand_new" })), "general");
  assert.deepEqual(parseRest(["p", "cuts"]), { tab: "my", page: "cuts" });
  assert.deepEqual(parseRest(["tvs"]), { tab: "tvs" });
  assert.deepEqual(parseRest(["p", "nope"]), { tab: "my" });
  assert.ok(PAGES.some((p) => p.id === "advanced" && p.advanced));
});

test("pagesFor counts matches per page across all pages", () => {
  const all = SCHEMA.settings.filter((s) => s.key !== "updates.checks");
  const byId = Object.fromEntries(pagesFor(SCHEMA, all, "").map((r) => [r.page.id, r.count]));
  assert.equal(byId.general, 3);
  assert.equal(byId.cuts, 1);
  const hit = Object.fromEntries(pagesFor(SCHEMA, all, "cut").map((r) => [r.page.id, r.count]));
  assert.equal(hit.general, 1);
  assert.equal(hit.cuts, 1);
});

test("splitMatches marks every word of the query, ignoring case", () => {
  assert.deepEqual(splitMatches("Summary panel", "sum PAN"), [{ text: "Summary", hit: true }.constructor === Object ? { text: "Sum", hit: true } : null, { text: "mary ", hit: false }, { text: "pan", hit: true }, { text: "el", hit: false }]);
  assert.deepEqual(splitMatches("abc", ""), [{ text: "abc", hit: false }]);
});

test("syncNote is one line per page, and only for pages with a row a TV follows", () => {
  const live = { device: "Den TV", syncs: true, pending: [], last_sync_at: 1 };
  const rows = [S("ai.x", "X", "d")];
  assert.match(syncNote([live], rows).text, /follow on 1 TV\. Changes reach the TV within a minute/);
  assert.equal(syncNote([live], [S("f.x", "X", "d", { device_override: false })]), null);
  assert.match(syncNote([], rows).text, /No TV is paired/);
  const waiting = syncNote([{ ...live, pending: ["ai.x"] }], rows);
  assert.equal(waiting.waiting.length, 1);
});

test("the page shows one sync note, no per-row Default line, and a reset icon only on changed values", async () => {
  clearStaged("my");
  install({ values: { "ai.summary_panel": { v: true, rev: 4, from: "user" }, "ai.auto_cuts": { v: false, rev: 2, from: "user" } } });
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  const text = view.textContent;
  assert.equal(text.split("Changes reach the TV within a minute").length - 1, 1);
  assert.ok(!text.includes("Default:"));
  assert.ok(!text.includes("Applied on Den TV"));
  const icons = find(view, (n) => n.className.split(/\s+/).includes("reset-icon"));
  assert.equal(icons.length, 1, "only the value that differs from its default has a reset icon (auto_cuts equals the default)");
  stop();
});

test("search shows matches from every page with counts, and Advanced stays a separate page", async () => {
  clearStaged("my");
  install();
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  const input = find(view, (n) => n.tagName === "INPUT" && n.type === "search")[0];
  input.value = "cut";
  input.dispatch("input");
  await settle();
  const names = find(view, (n) => n.tagName === "STRONG").map((n) => n.textContent);
  assert.ok(names.includes("Apply ready cuts") && names.includes("Default cut mode"));
  assert.ok(find(view, (n) => n.tagName === "MARK").length > 0);
  stop();
});

test("a reset icon stages the default and the row offers Undo", async () => {
  clearStaged("my");
  install({ values: { "ai.summary_panel": { v: true, rev: 4, from: "user" } } });
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  find(view, (n) => n.className.split(/\s+/).includes("reset-icon"))[0].dispatch("click");
  await settle();
  assert.equal(stagedFor("my").get("ai.summary_panel"), null);
  assert.ok(view.textContent.includes("Back to default when saved"));
  assert.equal(buttons(view, "Undo").length, 1);
  clearStaged("my");
  stop();
});

test("backendOptions names the engines behind each speech alias and keeps an unlisted choice", () => {
  const info = {
    listed: true,
    backends: [
      { id: "stt", balanced: true, targets: [{ engine: "mac-omlx" }, { engine: "xtx-stt" }] },
      { id: "stt-xtx", balanced: false, targets: [{ engine: "xtx-stt" }] },
    ],
  };
  assert.deepEqual(backendOptions(info, "stt"), [
    { value: "stt", label: "stt (mac-omlx, xtx-stt, balanced)" },
    { value: "stt-xtx", label: "stt-xtx (xtx-stt)" },
  ]);
  assert.equal(backendOptions(info, "gone").at(-1).label, "gone (not listed)");
  assert.deepEqual(backendOptions(null, ""), []);
});

test("the Voice backend setting lives on the Advanced page", () => {
  assert.equal(pageOf({ key: "voice.speech_alias", group: "voice", advanced: true }), "advanced");
});

// ---- a session made from a TV or phone link is refused (UTB-424-1, issue 282) -------------------

function installStatusReply(status) {
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url, method });
    const reply = (code, body) => ({ ok: code < 400, status: code, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(status, { error: "forbidden" });
    if (url === "/v1/me/settings") return reply(200, { version: 7, values: {} });
    return reply(404, { error: "unexpected " + url });
  };
  return calls;
}

test("the settings page explains a refused sign-in link session", async () => {
  clearStaged("my");
  installStatusReply(403);
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  assert.equal(stop, undefined, "no poll is started for a refused page");
  await settle();
  const text = view.textContent;
  assert.ok(text.includes(SIGN_IN_LINK_REFUSED_TEXT));
  assert.ok(!text.includes("forbidden"));
  assert.equal(buttons(view, "Try again").length, 0);
});

test("the settings page still shows a server error normally", async () => {
  clearStaged("my");
  installStatusReply(500);
  const view = document.createElement("div");
  await assert.rejects(render(view, { rest: [] }), (err) => err.status === 500);
});

test("the settings page still draws for a normal session", async () => {
  clearStaged("my");
  install();
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  assert.ok(rows(view).length > 0);
  assert.ok(!view.textContent.includes(SIGN_IN_LINK_REFUSED_TEXT));
  stop();
});

// ---- web search ranking, highlight, scroll and snippet (UTB-4196) -----------------------------

const SEARCH_SCHEMA = {
  schema_version: 1,
  groups: [
    { id: "ai", title: "AI features", order: 10 },
    { id: "filters", title: "Filters", order: 30 },
  ],
  settings: [
    S("ai.assess", "Assess videos", "Mark videos as unwanted.", { help: "Uses clickbait and unwanted videos in the rows." }),
    S("filtering.hide_clickbait_above", "Hide clickbait above", "Hide videos flagged as clickbait.", { group: "filters" }),
    S("filtering.mark_clickbait_above", "Mark clickbait above", "Mark videos flagged as clickbait.", { group: "filters" }),
  ],
};

const SEARCH_HITS = [
  { key: "filtering.hide_clickbait_above", title: "Hide clickbait above", path: "Filters", help: "Hide videos flagged as clickbait.", rank: "title", snippet: "Hide clickbait above" },
  { key: "filtering.mark_clickbait_above", title: "Mark clickbait above", path: "Filters", help: "Mark videos flagged as clickbait.", rank: "title", snippet: "Mark clickbait above" },
  { key: "ai.assess", title: "Assess videos", path: "AI features", help: "Uses clickbait and unwanted videos in the rows.", rank: "help", snippet: "Uses clickbait and unwanted videos in the rows." },
];

test("pagesFor orders pages, groups and rows by the server's ranked hits and locally by title over help", () => {
  const settings = SEARCH_SCHEMA.settings;
  setServerHits("clickbait", SEARCH_HITS);
  const pages = pagesFor(SEARCH_SCHEMA, settings, "clickbait");
  assert.deepEqual(pages.filter((p) => p.count).map((p) => p.page.id), ["filters", "general"]);
  assert.deepEqual(
    pages.find((p) => p.page.id === "filters").groups[0].rows.map((r) => r.key),
    ["filtering.hide_clickbait_above", "filtering.mark_clickbait_above"],
  );
  setServerHits("", []);
  const local = pagesFor(SEARCH_SCHEMA, settings, "clickbait");
  assert.deepEqual(local.filter((p) => p.count).map((p) => p.page.id), ["filters", "general"]);
});

test("web search follows the server rank, highlights and scrolls to the top match, and shows the help snippet", async () => {
  clearStaged("my");
  setServerHits("", []);
  const values = Object.fromEntries(SEARCH_SCHEMA.settings.map((s) => [s.key, { v: false, rev: 0, from: "default" }]));
  const scrolls = [];
  const getElementById = globalThis.document.getElementById;
  globalThis.document.getElementById = (id) =>
    id === "set-filtering.hide_clickbait_above" ? { scrollIntoView: (opts) => scrolls.push({ id, opts }) } : null;
  globalThis.fetch = async (url, init = {}) => {
    const reply = (code, body) => ({ ok: code < 400, status: code, json: async () => body });
    if (url === "/v1/settings/schema") return reply(200, SEARCH_SCHEMA);
    if (url.startsWith("/v1/me/settings/status")) return reply(200, { version: 7, devices: [] });
    if (url === "/v1/me/settings") return reply(200, { version: 7, values });
    if (url.startsWith("/v1/settings/index")) return reply(200, { schema_version: 1, query: "clickbait", results: SEARCH_HITS });
    return reply(404, { error: "unexpected " + url });
  };
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  const input = find(view, (n) => n.tagName === "INPUT" && n.type === "search")[0];
  input.value = "clickbait";
  input.dispatch("input");
  await settle();
  const names = find(view, (n) => n.tagName === "STRONG").map((n) => n.textContent);
  assert.ok(names.indexOf("Hide clickbait above") < names.indexOf("Assess videos"));
  assert.ok(names.indexOf("Mark clickbait above") < names.indexOf("Assess videos"));
  assert.ok(row(view, "set-filtering.hide_clickbait_above").classList.contains("focus"));
  assert.ok(view.textContent.includes("AI features - Uses clickbait and unwanted videos in the rows."));
  assert.ok(scrolls.some((s) => s.id === "set-filtering.hide_clickbait_above"));
  globalThis.document.getElementById = getElementById;
  setServerHits("", []);
  stop();
});
