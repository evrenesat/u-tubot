// Frontend test for "Add a TV for someone else": the admin card lists the source's film keys without
// values, sends the chosen keys and shows one setup link for the new account.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { addTvForSomeoneCard } from "../../src/utubot/web/ui/js/pages/admin.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const settle = async () => {
  for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0));
};
const find = (root, pred) => [...walk(root)].find(pred);

test("the card shares chosen film keys and shows the link the server made", async () => {
  const calls = [];
  globalThis.fetch = async (url, opts) => {
    const path = String(url).split("?")[0];
    calls.push({ path, method: opts?.method || "GET", body: opts?.body });
    if (path === "/v1/admin/users/owner/secrets") {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          available: true,
          secrets: [
            { key: "films_rd_token", set: true, last4: "4f2a", title: "Real-Debrid token" },
            { key: "films_addon_url", set: true, last4: "addon.example.org", title: "Stream add-on address" },
            { key: "films_rd_proxy_url", set: false, last4: "", title: "Real-Debrid proxy address" },
          ],
          devices: [{ id: "oldtv1", device: "Old TV" }],
        }),
      };
    }
    if (path === "/v1/admin/tv-accounts" && opts?.method === "POST") {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          user: "tv2",
          shared: ["films_rd_token"],
          device: "Second TV",
          route: "tunnel",
          link: "http://utubot/enroll/etrk_abc",
          expires_in_s: 900,
          revoked: null,
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  const created = [];
  const card = addTvForSomeoneCard([{ name: "owner" }], (r) => created.push(r), null);
  await settle();
  assert.ok(card.textContent.includes("Add a TV for someone else"));
  assert.ok(card.textContent.includes("Real-Debrid token"));
  assert.ok(card.textContent.includes("Stream add-on address"));
  assert.ok(!card.textContent.includes("4f2a") || card.textContent.includes("Set, ends in 4f2a"));
  assert.ok(card.textContent.includes("Old TV (oldtv1)"));

  // Keep only the token chosen (turn off the add-on switch) and name the account.
  const addonRow = find(card, (n) => n.tagName === "LABEL" && n.className.includes("switch-row") && n.textContent.includes("Stream add-on address"));
  addonRow.input.checked = false;
  addonRow.input.dispatch("change");
  const nameInput = find(card, (n) => n.tagName === "INPUT" && n.attributes?.placeholder === "tv2");
  nameInput.value = "tv2";
  const createButton = find(card, (n) => n.tagName === "BUTTON" && n.textContent === "Create account and TV link");
  createButton.dispatch("click", { preventDefault: () => {} });
  await settle();

  const post = calls.find((c) => c.path === "/v1/admin/tv-accounts");
  assert.ok(post && post.method === "POST");
  const body = JSON.parse(post.body);
  assert.equal(body.source, "owner");
  assert.equal(body.name, "tv2");
  assert.deepEqual(body.keys, ["films_rd_token"]);
  assert.equal(body.route, "tunnel");
  assert.equal(body.revoke_device_id, null);
  assert.equal(created.length, 1);
  assert.ok(card.textContent.includes("http://utubot/enroll/etrk_abc"));
  assert.ok(card.textContent.includes("Account tv2"));
});
