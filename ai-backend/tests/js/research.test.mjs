// Frontend tests for the Research page of the web UI: the sessions list (paged, searched by question), a session view
// with every entry in order (the answer as the phone shows it, the About line, the steps collapsed, the video link),
// and the Markdown export that the Copy and Download buttons use.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { render, sessionHash } from "../../src/utubot/web/ui/js/pages/research.js";

function* walk(n) {
  yield n;
  for (const c of n.children) yield* walk(c);
}
const find = (root, pred) => [...walk(root)].filter(pred);
const settle = async () => {
  for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0));
};

const at = 1_700_000_000;
const DONE = {
  id: "11",
  question: "Who built it?",
  mode: "quick",
  mode_reason: "cue:quick",
  status: "done",
  error: null,
  created_at: at,
  steps: [{ seq: 1, kind: "search", text: "Looked for the bridge", at }],
  about: { text: 'Video "Harbour"', kind: "latest", onset_at: at, position_s: 5, device: null },
  answer: {
    spoken: "It is a bridge.",
    document: {
      title: "The harbour bridge",
      subtitle: "A short history",
      hero_image: "/v1/me/research/image?u=https%3A%2F%2Fimg.example%2Fa.png",
      markdown: "The bridge opened in 1932 [1].\n\n## Key facts\n\n| Fact | Value |\n| --- | --- |\n| Opened | 1932 |",
    },
    blocks: [
      { type: "text", markdown: "The bridge opened in 1932 [1]." },
      { type: "video", youtube_id: "aaaaaaaaaaa", start_s: 3, title: "Clip" },
      { type: "links", items: [{ title: "Story", url: "https://news.example/story", site: "news.example", snippet: "" }] },
    ],
  },
};
const FAILED = { id: "12", question: "Broken?", mode: "accurate", mode_reason: "default", status: "failed", error: "The model is down", created_at: at, steps: [], about: null, answer: null };
const SESSION = {
  id: "5",
  subject_kind: "video",
  subject_id: "aaaaaaaaaaa",
  title: "Video Harbour",
  thumbnail: "https://i.ytimg.com/vi/aaaaaaaaaaa/mqdefault.jpg",
  count: 2,
  created_at: at,
  updated_at: at,
  tasks: [{ id: "11", parent_id: null, question: "Who built it?", children: [{ id: "12", parent_id: "11", question: "Broken?", children: [] }] }],
};
const LIST = {
  next: null,
  items: [
    { id: "5", subject_kind: "video", subject_id: "aaaaaaaaaaa", title: "Video Harbour", thumbnail: "https://i.ytimg.com/vi/aaaaaaaaaaa/mqdefault.jpg", count: 2, last_question: "Broken?", updated_at: at, created_at: at },
    { id: "6", subject_kind: "other", subject_id: null, title: "Other questions 2023-11-14", thumbnail: null, count: 1, last_question: "Where am I?", updated_at: at - 60, created_at: at },
  ],
};

function install(routes) {
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(url);
    const path = url.split("?")[0];
    if (path.endsWith(".md")) return { ok: true, status: 200, text: async () => "# md", json: async () => ({}) };
    const hit = routes[url] ?? routes[path];
    if (!hit) return { ok: false, status: 404, json: async () => ({ error: "no such research" }) };
    return { ok: true, status: 200, json: async () => hit };
  };
  return calls;
}

function stubExportDom() {
  const toasts = document.createElement("div");
  const body = document.createElement("div");
  const downloads = [];
  const blobs = [];
  const origGet = document.getElementById;
  const origBody = document.body;
  const origCreate = document.createElement;
  const origCreateURL = URL.createObjectURL;
  const origRevokeURL = URL.revokeObjectURL;
  const origClipboard = Object.getOwnPropertyDescriptor(globalThis.navigator, "clipboard");
  document.getElementById = (id) => (id === "toasts" ? toasts : null);
  document.body = body;
  document.createElement = (tag) => {
    const node = origCreate(tag);
    if (tag === "a") node.click = () => downloads.push({ href: node.href, download: node.download });
    return node;
  };
  URL.createObjectURL = (blob) => {
    blobs.push(blob);
    return "blob:test";
  };
  URL.revokeObjectURL = () => {};
  Object.defineProperty(globalThis.navigator, "clipboard", {
    configurable: true,
    value: { writeText: async () => { throw new Error("NotAllowedError"); } },
  });
  return {
    toasts,
    downloads,
    blobs,
    restore() {
      document.getElementById = origGet;
      document.body = origBody;
      document.createElement = origCreate;
      URL.createObjectURL = origCreateURL;
      URL.revokeObjectURL = origRevokeURL;
      if (origClipboard) Object.defineProperty(globalThis.navigator, "clipboard", origClipboard);
      else delete globalThis.navigator.clipboard;
    },
  };
}

test("the session links are built from the session id", () => {
  assert.equal(sessionHash(5), "#/research/5");
  assert.equal(sessionHash("a b"), "#/research/a%20b");
});

test("the list shows newest sessions first with their question count and last question", async () => {
  const calls = install({ "/v1/me/research/sessions?limit=20": LIST });
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();

  const text = view.textContent;
  assert.ok(text.includes("Research") && text.includes("Video Harbour") && text.includes("Other questions 2023-11-14"));
  assert.ok(text.includes("2 questions") && text.includes("Last: Broken?"));
  const links = find(view, (n) => n.tagName === "A").map((n) => n.attributes.href);
  assert.ok(links.includes("#/research/5") && links.includes("#/research/6"));
  assert.ok(links.indexOf("#/research/5") < links.indexOf("#/research/6"));
  assert.ok(calls.includes("/v1/me/research/sessions?limit=20"));
  stop();
});

test("the list pages with the cursor and searches question text", async () => {
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(url);
    if (url.includes("q=music")) return { ok: true, status: 200, json: async () => ({ next: null, items: [] }) };
    if (url.includes("before=")) return { ok: true, status: 200, json: async () => ({ next: null, items: [LIST.items[1]] }) };
    return { ok: true, status: 200, json: async () => ({ next: "1700000000_5", items: [LIST.items[0]] }) };
  };
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  const more = find(view, (n) => n.tagName === "BUTTON" && n.textContent === "Older sessions")[0];
  assert.ok(more, "an older-sessions button when there is a next page");
  more.dispatch("click");
  await settle();
  assert.ok(calls.some((u) => u.includes("before=1700000000_5")));
  assert.ok(find(view, (n) => n.textContent === "Other questions 2023-11-14").length >= 1);
  const search = find(view, (n) => n.tagName === "INPUT")[0];
  search.value = "music";
  find(view, (n) => n.tagName === "BUTTON" && n.textContent === "Search")[0].dispatch("click");
  await settle();
  assert.ok(calls.some((u) => u.includes("q=music")));
  assert.ok(view.textContent.includes('No question matches "music".'));
  stop();
});

test("an empty search result says which question was searched for", async () => {
  globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({ next: null, items: [] }) });
  const view = document.createElement("div");
  const stop = await render(view, { rest: [] });
  await settle();
  assert.ok(view.textContent.includes("No research yet."));
  const search = find(view, (n) => n.tagName === "INPUT")[0];
  search.value = "music";
  find(view, (n) => n.tagName === "BUTTON" && n.textContent === "Search")[0].dispatch("click");
  await settle();
  assert.ok(view.textContent.includes('No question matches "music".'));
  stop();
});

test("a session shows every entry in order with the answer, the About line, the steps and the video", async () => {
  install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": DONE, "/v1/me/research/12": FAILED });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();

  const text = view.textContent;
  assert.ok(text.includes("Video Harbour") && text.includes("1 question") === false);
  assert.ok(text.includes("Who built it?") && text.includes("Broken?"));
  assert.ok(text.indexOf("Who built it?") < text.indexOf("Broken?"));
  assert.ok(text.includes('Context: Video "Harbour" (latest the TV reported)'));
  assert.ok(text.includes("Mode: quick (cue:quick)"));
  assert.ok(text.includes("The model is down"));
  assert.ok(text.includes("Steps (1)") && text.includes("Looked for the bridge"));
  const headings = find(view, (n) => n.tagName === "H3" && n.textContent === "The harbour bridge");
  assert.equal(headings.length, 1);
  const tables = find(view, (n) => n.tagName === "TABLE");
  assert.equal(tables.length, 1);
  const links = find(view, (n) => n.tagName === "A").map((n) => n.attributes.href);
  const watch = "https://www.youtube" + ".com/watch?v=aaaaaaaaaaa";
  assert.ok(links.includes(watch));
  assert.ok(links.includes("https://news.example/story"));
  stop();
});

test("a loaded session leaves no stale Loading line behind", async () => {
  install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": DONE, "/v1/me/research/12": FAILED });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  assert.ok(!view.textContent.includes("Loading"));
  stop();
});

test("a cancelled entry is shown as cancelled and not still working", async () => {
  const cancelled = { id: "13", question: "Stop that?", mode: "quick", mode_reason: "default", status: "cancelled", error: "the research was cancelled", created_at: at, steps: [], about: null, answer: null };
  const session = { ...SESSION, count: 1, tasks: [{ id: "13", parent_id: null, question: "Stop that?", children: [] }] };
  install({ "/v1/me/research/sessions/5": session, "/v1/me/research/13": cancelled });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  const text = view.textContent;
  assert.ok(text.includes("Cancelled"));
  assert.ok(!text.includes("Still working."));
  const pill = find(view, (n) => n.className.split(/\s+/).includes("pill") && n.textContent === "Cancelled")[0];
  assert.ok(pill && pill.className.split(/\s+/).includes("warn"));
  stop();
});

test("a document citation is a chip that opens its source, not an external link", async () => {
  install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": DONE, "/v1/me/research/12": FAILED });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  const chip = find(view, (n) => n.tagName === "A" && n.className.split(/\s+/).includes("cite") && n.attributes["aria-label"] === "Source 1")[0];
  assert.ok(chip, "a citation chip");
  assert.equal(chip.attributes.role, "button");
  assert.equal(chip.attributes.href, undefined);
  const details = find(view, (n) => n.tagName === "DETAILS" && n.className.split(/\s+/).includes("art-sources"))[0];
  assert.ok(details);
  assert.ok(!details.open);
  chip.dispatch("click");
  assert.equal(details.open, true);
  const source = find(view, (n) => n.attributes.id === "src-1")[0];
  assert.ok(source && source.classList.contains("flash"));
  stop();
});

test("follow-ups are indented under the question they follow", async () => {
  install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": DONE, "/v1/me/research/12": FAILED });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  const entries = find(view, (n) => n.attributes["data-depth"] !== undefined);
  assert.deepEqual(entries.map((n) => n.attributes["data-depth"]), ["0", "1"]);
  stop();
});

test("the Copy and Download buttons fetch the session's Markdown route", async () => {
  const calls = install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": DONE, "/v1/me/research/12": FAILED });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  const button = (label) => find(view, (n) => n.tagName === "BUTTON" && n.textContent === label)[0];
  assert.ok(button("Copy as Markdown") && button("Download .md"));
  const before = calls.length;
  button("Download .md").dispatch("click");
  await settle();
  assert.ok(calls.slice(before).includes("/v1/me/research/sessions/5.md"));
  stop();
});

test("the clipboard refusal falls back to the download and says so", async () => {
  const calls = install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": DONE, "/v1/me/research/12": FAILED });
  const dom = stubExportDom();
  try {
    const view = document.createElement("div");
    const stop = await render(view, { rest: ["5"] });
    await settle();
    const copy = find(view, (n) => n.tagName === "BUTTON" && n.textContent === "Copy as Markdown")[0];
    copy.dispatch("click");
    await settle();
    assert.ok(calls.includes("/v1/me/research/sessions/5.md"));
    assert.equal(dom.downloads.length, 1);
    assert.equal(dom.downloads[0].download, "video-harbour.md");
    assert.equal(dom.downloads[0].href, "blob:test");
    assert.equal(dom.blobs.length, 1);
    assert.equal(await dom.blobs[0].text(), "# md");
    assert.ok(dom.toasts.textContent.includes("downloaded instead"));
    assert.equal(copy.disabled, false);
    stop();
  } finally {
    dom.restore();
  }
});

test("a failed Markdown fetch shows the error and keeps the buttons usable", async () => {
  const dom = stubExportDom();
  try {
    globalThis.fetch = async (url) => {
      if (url.endsWith(".md")) return { ok: false, status: 500, json: async () => ({ error: "server down" }) };
      const hit = url === "/v1/me/research/sessions/5" ? SESSION : url.endsWith("/11") ? DONE : FAILED;
      return { ok: true, status: 200, json: async () => hit };
    };
    const view = document.createElement("div");
    const stop = await render(view, { rest: ["5"] });
    await settle();
    const download = find(view, (n) => n.tagName === "BUTTON" && n.textContent === "Download .md")[0];
    download.dispatch("click");
    await settle();
    assert.ok(dom.toasts.textContent.includes("HTTP 500"));
    assert.equal(download.disabled, false);
    stop();
  } finally {
    dom.restore();
  }
});

test("the export and the page never build markup from strings", async () => {
  install({ "/v1/me/research/sessions/5": SESSION, "/v1/me/research/11": { ...DONE, question: "<img src=x onerror=alert(1)>" }, "/v1/me/research/12": FAILED });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  const imgs = find(view, (n) => n.tagName === "IMG").map((n) => n.attributes.src);
  assert.ok(!imgs.some((src) => String(src).includes("onerror")));
  assert.ok(view.textContent.includes("<img src=x onerror=alert(1)>"));
  stop();
});

test("a spoiler block stays hidden in the page until tapped", async () => {
  const spoiler = { type: "spoiler", warning: "The ending", markdown: "The keeper is the father." };
  const withSpoiler = { ...DONE, answer: { ...DONE.answer, blocks: [...DONE.answer.blocks, spoiler] } };
  const session = { ...SESSION, count: 1, tasks: [{ id: "11", parent_id: null, question: "Who built it?", children: [] }] };
  install({ "/v1/me/research/sessions/5": session, "/v1/me/research/11": withSpoiler });
  const view = document.createElement("div");
  const stop = await render(view, { rest: ["5"] });
  await settle();
  const box = find(view, (n) => n.tagName === "SECTION" && n.className.split(/\s+/).includes("spoiler"))[0];
  const head = find(view, (n) => n.className.split(/\s+/).includes("spoiler-head"))[0];
  const body = find(view, (n) => n.className.split(/\s+/).includes("spoiler-body"))[0];
  assert.ok(box && head && body);
  assert.ok(!box.classList.contains("open"));
  assert.equal(body.attributes["aria-hidden"], "true");
  assert.ok(head.textContent.includes("Spoiler: tap to show"));
  head.dispatch("click");
  assert.ok(box.classList.contains("open"));
  assert.equal(body.attributes["aria-hidden"], "false");
  assert.ok(head.textContent.includes("Spoiler: tap to hide"));
  stop();
});

test("a session the server does not know shows the failure, not an empty page", async () => {
  install({});
  const view = document.createElement("div");
  await assert.rejects(render(view, { rest: ["99"] }), /no such research/);
});

test("a list that cannot load rejects so the shell shows the failure with Retry", async () => {
  globalThis.fetch = async () => ({ ok: false, status: 503, json: async () => ({ error: "the server is busy" }) });
  const view = document.createElement("div");
  await assert.rejects(render(view, { rest: [] }), /the server is busy/);
});
