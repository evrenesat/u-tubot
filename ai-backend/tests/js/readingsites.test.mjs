// Frontend tests for the reading sites admin page: site rows show status, visits and last read,
// and the "Mark read" button posts the encoded url and reloads the list.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { readingSitesPage } from "../../src/utubot/web/ui/js/pages/readingsites.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const settle = async () => {
  for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0));
};
const find = (root, pred) => [...walk(root)].find(pred);

const NOW = Math.round(Date.now() / 1000);
const OK_SITE = {
  url: "https://news.example/story?q=a/b",
  site_name: "news.example",
  visit_count: 1,
  last_read_at: NOW - 10,
  sign_in_status: "ok",
};
const REFUSED_SITE = {
  url: "https://members.example/a",
  site_name: "members.example",
  visit_count: 0,
  last_read_at: null,
  sign_in_status: "sign_in_required",
};

test("renders sites with their status, visits and last read, and marks one read", async () => {
  const calls = [];
  let sites = [{ ...OK_SITE }, { ...REFUSED_SITE }];
  globalThis.fetch = async (url, opts) => {
    const path = String(url).split("?")[0];
    const method = opts?.method || "GET";
    calls.push({ path, method });
    if (path === "/v1/admin/reading-sites" && method === "GET") {
      return { ok: true, status: 200, json: async () => ({ sites }) };
    }
    if (path.endsWith("/mark-read") && method === "POST") {
      sites = [
        { ...sites[0], visit_count: sites[0].visit_count + 1, last_read_at: Math.round(Date.now() / 1000) },
        ...sites.slice(1),
      ];
      return { ok: true, status: 200, json: async () => sites[0] };
    }
    return { ok: false, status: 404, json: async () => ({ error: "unexpected " + path }) };
  };

  const view = document.createElement("div");
  await readingSitesPage(view);
  await settle();
  assert.ok(view.textContent.includes("Reading sites"));
  assert.ok(view.textContent.includes("news.example"));
  assert.ok(view.textContent.includes("readable"));
  assert.ok(view.textContent.includes("1 visit"));
  assert.ok(view.textContent.includes("last read just now"));
  assert.ok(view.textContent.includes("sign-in needed"));
  assert.ok(view.textContent.includes("0 visits"));
  assert.ok(view.textContent.includes("never read"));

  const mark = find(view, (n) => n.tagName === "BUTTON" && n.textContent === "Mark read");
  assert.ok(mark, "a Mark read button is shown for each site");
  mark.dispatch("click", { preventDefault: () => {} });
  await settle();

  const post = calls.find((c) => c.method === "POST");
  assert.ok(post, "Mark read posts to the server");
  assert.equal(
    post.path,
    "/v1/admin/reading-sites/" + encodeURIComponent(OK_SITE.url) + "/mark-read",
  );
  assert.ok(view.textContent.includes("2 visits"));
  assert.ok(calls.filter((c) => c.method === "GET" && c.path === "/v1/admin/reading-sites").length === 2);
});

test("shows the empty line when no site has been read", async () => {
  globalThis.fetch = async (url) => {
    const path = String(url).split("?")[0];
    if (path === "/v1/admin/reading-sites") {
      return { ok: true, status: 200, json: async () => ({ sites: [] }) };
    }
    return { ok: false, status: 404, json: async () => ({ error: "unexpected " + path }) };
  };
  const view = document.createElement("div");
  await readingSitesPage(view);
  await settle();
  assert.ok(view.textContent.includes("No site has been read yet."));
  assert.equal(find(view, (n) => n.tagName === "BUTTON"), undefined);
});
