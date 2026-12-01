// Frontend tests for the phone page: speed cue and toggle, suggestions, safe Markdown, the block renderers and the native bridge.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { renderBlocks, linksOf } from "../../src/utubot/web/ui/js/phone/blocks.js";
import { install, speak, hasVoice, currentVoiceState } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { clock, externalHref, hasSpeedCue, mayReload, modeToSend, progress, stateLine, suggestions, youtubeUrl } from "../../src/utubot/web/ui/js/phone/logic.js";
import { renderMarkdown } from "../../src/utubot/web/ui/js/phone/markdown.js";

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (nodes) => [...walk({ children: [].concat(nodes) })];
const tags = (nodes, tag) => all(nodes).filter((n) => n.tagName === tag);
const text = (nodes) => [].concat(nodes).map((n) => n.textContent).join("|");

test("speed cues in English and Turkish win over the toggle", () => {
  for (const q of ["be quick, who is this", "Who is this briefly", "hızlı söyle", "HIZLI söyle", "kısaca bu ne", "give a short answer"]) {
    assert.ok(hasSpeedCue(q), q);
    assert.equal(modeToSend("accurate", q), "auto");
  }
  assert.ok(!hasSpeedCue("a breakfast question") && !hasSpeedCue("fasten the belt"));
  for (const title of ["Is Fast and Furious real?", "The Quick and the Dead", "hızlı ve öfkeli", "Fast and Furious cast"]) {
    assert.ok(!hasSpeedCue(title), title);
  }
  for (const q of ["who is this, quickly", "quick: where is this", "who is this fast", "kısaca anlat"]) assert.ok(hasSpeedCue(q), q);
  assert.equal(modeToSend("accurate", "who is this"), "auto");
  assert.equal(modeToSend("quick", "who is this"), "quick");
});

test("clock, state line and progress", () => {
  assert.equal(clock(73.4), "1:13");
  assert.equal(clock(3725), "1:02:05");
  const state = { screen: "player", position_s: 60, duration_s: 600, paused: false };
  assert.equal(stateLine(state), "Watching · 1:00 / 10:00");
  assert.equal(stateLine({ ...state, paused: true }).startsWith("Paused"), true);
  assert.equal(progress(state), 0.1);
  assert.equal(progress(null), 0);
});

test("the chips follow the screen", () => {
  assert.deepEqual(suggestions({ screen: "player" }).slice(0, 2), ["Who is this?", "Where is this?"]);
  assert.ok(suggestions({ screen: "browse", focused: { title: "x" } }).includes("What is this about?"));
  assert.ok(suggestions(null).length >= 1);
});

test("links are only http(s) and a video link is built from a valid id", () => {
  assert.equal(externalHref("javascript:alert(1)"), null);
  assert.equal(externalHref("https://a.example/x"), "https://a.example/x");
  assert.equal(youtubeUrl("abcdefghijk", 73.9), "https://www.youtube.com/watch?v=abcdefghijk&t=73s");
  assert.equal(youtubeUrl("../evil"), null);
});

test("markdown renders emphasis, lists and citations and never markup", () => {
  const links = [{ url: "https://a.example/1" }, { url: "javascript:x" }];
  const nodes = renderMarkdown("Fact **bold** and *it* [1] [2] [3].\n\n- one\n- two\n\n1. first\n2. second", links);
  assert.equal(tags(nodes, "STRONG")[0].textContent, "bold");
  assert.equal(tags(nodes, "EM")[0].textContent, "it");
  assert.equal(tags(nodes, "UL")[0].children.length, 2);
  assert.equal(tags(nodes, "OL")[0].children.length, 2);
  const cites = tags(nodes, "A").filter((a) => a.className.includes("cite"));
  assert.equal(cites.length, 1);
  assert.equal(cites[0].attributes.href, "https://a.example/1");
  assert.equal(cites[0].attributes.rel, "noopener noreferrer");
  assert.equal(tags(nodes, "SPAN").filter((s) => s.className.includes("dead")).length, 2);

  const mixed = renderMarkdown("[listed](https://a.example/1/) and [injected](https://evil.example/x)", links);
  assert.deepEqual(tags(mixed, "A").map((a) => a.attributes.href), ["https://a.example/1/"]);
  assert.ok(text(mixed).includes("injected"));

  const hostile = renderMarkdown('<img src=x onerror=alert(1)> <script>alert(1)</script> [click](javascript:alert(1)) [ok](https://ok.example/)', [{ url: "https://ok.example/" }]);
  assert.equal(tags(hostile, "IMG").length + tags(hostile, "SCRIPT").length, 0);
  assert.ok(text(hostile).includes("<img src=x onerror=alert(1)>"));
  assert.deepEqual(tags(hostile, "A").map((a) => a.attributes.href), ["https://ok.example/"]);
});

test("blocks render in order, pictures only from the proxy, text as text", () => {
  const proxy = "/v1/me/research/image?u=https%3A%2F%2Fimg.example%2Fa.png";
  const blocks = [
    { type: "text", markdown: "Hello [1]" },
    { type: "image", url: proxy, caption: "<b>cap</b>", source_url: "https://s.example/" },
    { type: "image", url: "https://evil.example/a.png", caption: "bad" },
    { type: "card", title: "<i>Title</i>", subtitle: "Sub", image: proxy, url: "javascript:x", facts: [["Born", "1950"]] },
    { type: "links", items: [{ title: "Story", url: "https://s.example/", site: "s.example" }] },
    { type: "video", youtube_id: "abcdefghijk", start_s: 5, title: "V" },
    { type: "timeline", items: [{ t: "1:13", label: "bridge" }] },
    { type: "quote", text: "q", source_url: "https://s.example/" },
    { type: "table", columns: ["a"], rows: [["1"]] },
    { type: "mystery" },
  ];
  const out = renderBlocks(blocks, { links: linksOf(blocks) });
  const classes = out.map((n) => n.className.split(" ")[1] || n.className);
  assert.deepEqual(classes, ["text", "strip-images", "card", "sources", "video", "timeline", "quote", "table-wrap"]);
  const imgs = tags(out, "IMG");
  assert.ok(imgs.every((i) => i.attributes.src.startsWith("/v1/me/research/image?u=") || i.attributes.src.startsWith("https://i.ytimg.com/")));
  assert.equal(tags(out[1], "IMG").length, 1);
  assert.equal(tags(out, "H3").find((n) => n.textContent.includes("Title")).textContent, "<i>Title</i>");
  assert.equal(tags(out[2], "A").length, 0);
  assert.equal(tags(out[3], "A")[0].attributes.href, "https://s.example/");
  assert.equal(tags(out[4], "A")[0].attributes.href, "https://www.youtube.com/watch?v=abcdefghijk&t=5s");
  assert.equal(out[6].tagName, "BLOCKQUOTE");
});

test("the bridge is optional and queues asks until the page is ready", () => {
  delete globalThis.window.UtubotNative;
  assert.equal(hasVoice(), false);
  assert.doesNotThrow(() => speak("x"));
  assert.equal(currentVoiceState(), "idle");
  const heard = [];
  const api = install({ ask: (q, m) => heard.push([q, m]), voice: (s) => heard.push(["voice", s]) });
  globalThis.window.utubotPhone.ask("who?", "auto");
  globalThis.window.utubotPhone.setVoiceState("recording");
  assert.deepEqual(heard, []);
  api.ready();
  assert.deepEqual(heard, [["voice", "recording"], ["who?", "auto"]]);
  globalThis.window.utubotPhone.setVoiceState("nonsense");
  assert.deepEqual(heard.at(-1), ["voice", "idle"]);

  const spoken = [];
  globalThis.window.UtubotNative = { speak: (t) => spoken.push(t), startVoice() {}, voiceState: () => "speaking" };
  speak("Hello");
  assert.deepEqual(spoken, ["Hello"]);
  assert.equal(hasVoice(), true);
  assert.equal(currentVoiceState(), "speaking");
  delete globalThis.window.UtubotNative;
});

test("a 401 reloads the page at most once a minute", () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  assert.equal(mayReload(storage, 1_000_000), true);
  assert.equal(mayReload(storage, 1_030_000), false);
  assert.equal(mayReload(storage, 1_061_000), true);
  assert.equal(mayReload({ getItem() { throw new Error("blocked"); } }, 5), false);
});
