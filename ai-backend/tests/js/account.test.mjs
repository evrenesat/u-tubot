// Frontend tests for the account page's "Accounts and services" card (the per-user service secrets).
// Runs with `node --test` using the DOM stub; it never touches the network.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { render } from "../../src/utubot/web/ui/js/pages/account.js";

// A localStorage stand-in for the theme choice; the page reads it while rendering.
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

// What GET /v1/me/services returns, and the last PUT body the save handler sent.
let services = {};
let lastPut = null;

function ok(body) {
  return { ok: true, status: 200, json: async () => body };
}

function installFetch() {
  globalThis.fetch = async (url, init = {}) => {
    if (url === "/v1/auth/session") {
      return ok({ user: "owner", admin: false, class: "normal", via: "token", csrf: null, has_password: false });
    }
    if (url === "/v1/me/services") {
      if (init.method === "PUT") {
        lastPut = JSON.parse(init.body);
        // Echo back a masked describe, as the server does: only that each is set and its last four characters.
        const out = {};
        for (const [key, value] of Object.entries(lastPut)) {
          if (value) out[key] = { set: true, trailer: String(value).slice(-4) };
        }
        return ok({ services: out, updated_at: 1_766_000_000 });
      }
      return ok({ services, updated_at: null });
    }
    throw new Error("unexpected fetch: " + url);
  };
}

function* walk(node) {
  yield node;
  for (const c of node.children) yield* walk(c);
}

function byClass(root, cls) {
  return [...walk(root)].filter((n) => n.className.split(/\s+/).includes(cls));
}

function byPlaceholder(root, placeholder) {
  return [...walk(root)].find((n) => n.tagName === "INPUT" && n.attributes?.placeholder === placeholder);
}

function button(root, text) {
  return [...walk(root)].find((n) => n.tagName === "BUTTON" && n.textContent === text);
}

async function settle() {
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
}

async function renderAccount() {
  const view = document.createElement("div");
  await render(view, {});
  await settle();
  return view;
}

test("shows each service as not set with empty inputs", async () => {
  services = {};
  installFetch();
  const view = await renderAccount();
  const pills = byClass(view, "pill").map((p) => p.textContent);
  assert.ok(pills.some((p) => p.includes("Real-Debrid") && p.includes("not set")));
  assert.ok(pills.some((p) => p.includes("Stream add-on") && p.includes("not set")));
  const token = byPlaceholder(view, "rd-api-token");
  const addon = byPlaceholder(view, "https://torrentio.example/stream");
  assert.ok(token && token.type === "password" && token.value === "", "the token field is empty, never pre-filled");
  assert.ok(addon && addon.value === "", "the add-on field is empty");
});

test("shows each service as set with only its last four characters, never the value", async () => {
  services = { realdebrid_token: { set: true, trailer: "x123" }, addon_url: { set: true, trailer: "y456" } };
  installFetch();
  const view = await renderAccount();
  const pills = byClass(view, "pill").map((p) => p.textContent);
  assert.ok(pills.some((p) => p.includes("Real-Debrid") && p.includes("•••x123")));
  assert.ok(pills.some((p) => p.includes("Stream add-on") && p.includes("•••y456")));
  assert.ok(!pills.some((p) => p.includes("secret") || p.includes("torrentio")), "the stored value never appears");
});

test("saving sends the trimmed values and clears the inputs", async () => {
  services = {};
  installFetch();
  const view = await renderAccount();
  const token = byPlaceholder(view, "rd-api-token");
  const addon = byPlaceholder(view, "https://torrentio.example/stream");
  token.value = "  rd-secret-9999  ";
  addon.value = "https://torrentio.example/stream";
  button(view, "Save").dispatch("click");
  await settle();
  assert.equal(lastPut.realdebrid_token, "rd-secret-9999", "leading and trailing spaces are trimmed");
  assert.equal(lastPut.addon_url, "https://torrentio.example/stream");
  assert.equal(token.value, "", "the field is cleared after a successful save");
  assert.equal(addon.value, "");
});

test("a blank field is sent as null so the server clears it", async () => {
  services = { realdebrid_token: { set: true, trailer: "abcd" }, addon_url: { set: true, trailer: "efgh" } };
  installFetch();
  const view = await renderAccount();
  const token = byPlaceholder(view, "rd-api-token");
  const addon = byPlaceholder(view, "https://torrentio.example/stream");
  token.value = "";
  addon.value = "";
  button(view, "Save").dispatch("click");
  await settle();
  assert.equal(lastPut.realdebrid_token, null);
  assert.equal(lastPut.addon_url, null);
});
