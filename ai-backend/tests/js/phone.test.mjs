// Frontend tests for the phone page: speed cue and toggle, suggestions, safe Markdown, the block renderers and the native bridge.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { renderBlocks, linksOf } from "../../src/utubot/web/ui/js/phone/blocks.js";
import { install, speak, hasVoice, currentVoiceState } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { answerTitle, askBody, clock, createAnswerModeStore, docHash, effectiveTheme, externalHref, hasSpeedCue, initials, mayReload, modeReasonText, modeToSend, parseRoute, plural, progress, sessionHash, stateLine, stripContent, suggestions, themeFromSearch, voiceMode, youtubeUrl } from "../../src/utubot/web/ui/js/phone/logic.js";
import { galleryImages, inlineImages, renderArticle, renderSources } from "../../src/utubot/web/ui/js/phone/article.js";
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

test("the theme comes from the page address: auto by default, light or dark forced, anything else auto", () => {
  assert.equal(themeFromSearch(""), "auto");
  assert.equal(themeFromSearch("?theme=dark"), "dark");
  assert.equal(themeFromSearch("?x=1&theme=light"), "light");
  assert.equal(themeFromSearch("?theme=auto"), "auto");
  for (const bad of ["?theme=purple", "?theme=", "?THEME=dark", undefined, null]) assert.equal(themeFromSearch(bad), "auto");
  assert.equal(effectiveTheme("auto", true), "dark");
  assert.equal(effectiveTheme("auto", false), "light");
  assert.equal(effectiveTheme("light", true), "light");
  assert.equal(effectiveTheme("dark", false), "dark");
});

test("hash routes: documents, sessions, anything else is home", () => {
  assert.deepEqual(parseRoute("#/r/42"), { view: "doc", id: "42" });
  assert.deepEqual(parseRoute("#/r/42/"), { view: "doc", id: "42" });
  assert.deepEqual(parseRoute("#/s/7"), { view: "session", id: "7" });
  for (const bad of ["", "#", "#/r/", "#/r/abc", "#/r/1/2", "#/x/1", undefined]) assert.equal(parseRoute(bad).view, "home");
  assert.equal(docHash("42"), "#/r/42");
  assert.equal(sessionHash("7"), "#/s/7");
  assert.equal(plural(1, "question", "questions"), "1 question");
  assert.equal(plural(3, "question", "questions"), "3 questions");
});

test("the mode reason says how the mode was chosen", () => {
  assert.equal(modeReasonText("quick", "cue:be quick"), "Quick, because you said 'be quick'");
  assert.equal(modeReasonText("quick", "toggle"), "Quick, because you chose Quick");
  assert.equal(modeReasonText("accurate", "default"), "Accurate by default");
  assert.equal(modeReasonText("accurate", undefined), "Accurate by default");
  assert.equal(initials("www.bbc.co.uk"), "B");
  assert.equal(initials(""), "?");
});

test("the article renders headings, tables, quotes, lists and citation chips from text nodes only", () => {
  const links = [{ title: "A", url: "https://a.example/x", site: "a.example" }];
  const cited = [];
  const md = [
    "Lead with <b>raw</b> html [1].",
    "",
    "## Key facts",
    "",
    "| Fact | Value |",
    "| --- | --- |",
    "| Opened | 1932 |",
    "",
    "> A quote [1]",
    "",
    "- one",
    "- two [9]",
    "",
    "### Small",
    "",
    "![cap](/v1/me/research/image?u=https%3A%2F%2Fi.example%2Fa.png)",
    "![evil](https://evil.example/a.png)",
  ].join("\n");
  const nodes = renderArticle(md, { links, cite: (n) => { cited.push(n); return { tagName: "SUP", children: [], textContent: String(n) }; } });
  const flat = all(nodes);
  assert.deepEqual(tags(nodes, "H2").map((n) => n.textContent), ["Key facts"]);
  assert.equal(tags(nodes, "H3").length, 1);
  assert.equal(tags(nodes, "TABLE").length, 1);
  assert.deepEqual(tags(nodes, "TH").map((n) => n.textContent), ["Fact", "Value"]);
  assert.equal(tags(nodes, "BLOCKQUOTE").length, 1);
  assert.equal(tags(nodes, "LI").length, 2);
  assert.deepEqual(cited, [1, 1]);
  const imgs = tags(nodes, "IMG");
  assert.equal(imgs.length, 1);
  assert.ok(imgs[0].attributes.src.startsWith("/v1/me/research/image?u="));
  assert.ok(flat.every((n) => n.tagName !== "B"));
  assert.ok(text(nodes).includes("<b>raw</b>"));
});

test("sources are a numbered list with initials, and the gallery skips what the article already shows", () => {
  const src = renderSources([{ title: "Story", url: "https://news.example/s", site: "news.example" }, { title: "Bad", url: "javascript:alert(1)", site: "x" }]);
  assert.equal(tags(src, "LI").length, 2);
  assert.deepEqual(tags(src, "LI").map((n) => n.attributes.id), ["src-1", "src-2"]);
  assert.equal(tags(src, "A").length, 1);
  assert.equal(renderSources([]), null);
  const p = (n) => "/v1/me/research/image?u=" + n;
  const answer = { blocks: [{ type: "image", url: p("a"), caption: "A" }, { type: "card", title: "C", image: p("b") }, { type: "image", url: p("a") }, { type: "image", url: "https://evil/x.png" }] };
  assert.deepEqual(galleryImages(answer, [p("b")]).map((g) => g.url), [p("a")]);
  assert.deepEqual(inlineImages("x ![c](" + p("z") + ") y"), [p("z")]);
});

test("the spoken-answer level is off, short, medium or full, medium by default, and goes with every question", async () => {
  const { SPOKEN_DETAILS, askBody, speaksAnswers, spokenDetailOf } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  assert.deepEqual(SPOKEN_DETAILS, ["off", "short", "medium", "full"]);
  assert.equal(spokenDetailOf("full"), "full");
  assert.equal(spokenDetailOf("loud"), "medium");
  assert.equal(spokenDetailOf(undefined), "medium");
  assert.equal(spokenDetailOf("loud", "off"), "off");
  assert.equal(speaksAnswers("off"), false);
  assert.equal(speaksAnswers("short"), true);
  assert.deepEqual(askBody("who?", "auto", "short", { device: "d1" }), { question: "who?", mode: "auto", spoken_detail: "short", device: "d1" });
  assert.equal(askBody("who?", "auto", "nonsense").spoken_detail, "medium");
});

test("the shell's spoken-answer level reaches the page and an unknown value keeps the last known level", () => {
  const seen = [];
  const api = install({ ask: () => {}, spokenDetail: (level) => seen.push(level) });
  api.ready();
  globalThis.window.utubotPhone.setSpokenDetail("off");
  globalThis.window.utubotPhone.setSpokenDetail("bogus");
  assert.deepEqual(seen, ["off", "off"]);
  assert.equal(api.spokenDetail, "off");
});

test("the answer title is the document title, else the question, never the screen", () => {
  assert.equal(answerTitle("who plays him", { document: { title: "Blade Runner 2099 cast" } }), "Blade Runner 2099 cast");
  assert.equal(answerTitle("I'm just testing", { spoken: "I hear you.", blocks: [] }), "I'm just testing");
  assert.equal(answerTitle("I'm just testing", { document: { title: "  " } }), "I'm just testing");
  assert.equal(answerTitle("", null), "What am I seeing?");
  assert.equal(answerTitle("  ", { document: { title: "" } }), "What am I seeing?");
  assert.equal(answerTitle("what is the capital of France", null), "what is the capital of France");
});

test("the strip: a YouTube video shows its poster, a film its frame or a card, a browse screen its name and icon", () => {
  const id = "dQw4w9WgXcQ";
  const poster = "https://i.ytimg.com/vi/" + id + "/mqdefault.jpg";
  const video = stripContent({ screen: "player", video_id: id, title: "Clip", position_s: 5, duration_s: 60 });
  assert.deepEqual(video, { kind: "poster", title: "Clip", line: "Watching · 0:05 / 1:00", icon: "play", image: poster });
  assert.equal(stripContent({ screen: "player", video_id: id, title: "Clip" }, { broken: new Set([poster]) }).kind, "card");
  assert.equal(stripContent({ screen: "player", video_id: "bad id" }).image, null);
  const film = { screen: "film", film: { name: "Heat", id: "tt1" }, position_s: 10, duration_s: 7200 };
  assert.deepEqual(stripContent(film), { kind: "card", title: "Heat", line: "Watching · 0:10 / 2:00:00", icon: "films", image: null });
  const frame = "/v1/me/screen/frame?device=tv&r=x";
  assert.equal(stripContent(film, { frameUrl: frame }).kind, "frame");
  assert.equal(stripContent(film, { frameUrl: frame }).image, frame);
  assert.equal(stripContent(film, { frameUrl: frame, broken: new Set([frame]) }).kind, "card");
  const browse = stripContent({ screen: "browse", focused: { video_id: id, title: "Card" } });
  assert.deepEqual(browse, { kind: "card", title: "Browsing", line: "Browsing", icon: "films", image: null });
  assert.equal(stripContent({ screen: "settings" }).title, "Settings");
  assert.equal(stripContent({ screen: "settings" }).icon, "settings");
  assert.equal(stripContent({ screen: "search" }).icon, "tv");
});

test("the strip shows nothing but a line when nothing plays", () => {
  for (const state of [null, undefined, { screen: "away" }]) {
    assert.deepEqual(stripContent(state), { kind: "none", title: "Nothing playing", line: "", icon: null, image: null });
  }
});

test("a voice turn says what it heard, and a blank one says it caught no words", async () => {
  const { heardNotice, NO_WORDS_NOTICE } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  assert.equal(heardNotice("  what is the capital of France "), "Heard: what is the capital of France");
  assert.equal(NO_WORDS_NOTICE, "I didn't catch any words");
});

test("the chosen default answer mode goes with typed, spoken and follow-up questions", () => {
  assert.equal(voiceMode("auto", "quick", "who is this"), "quick");
  assert.equal(voiceMode("auto", "accurate", "who is this"), "auto");
  assert.equal(voiceMode("auto", "quick", "be quick, who is this"), "auto");
  assert.equal(voiceMode("accurate", "quick", "who is this"), "auto");
  assert.equal(voiceMode("quick", "accurate", "who is this"), "quick");
  assert.equal(modeToSend("quick", "who is this"), "quick");
  assert.equal(modeToSend("quick", "who is this, briefly"), "auto");
  assert.equal(modeToSend("accurate", "who is this"), "auto");
  assert.deepEqual(askBody("who?", modeToSend("quick", "who?"), "medium").mode, "quick");
});

test("the default answer mode is remembered per device and falls back to accurate", () => {
  const data = new Map();
  const storage = { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)) };
  assert.equal(createAnswerModeStore(storage).load(), "accurate");
  createAnswerModeStore(storage).save("quick");
  assert.equal(createAnswerModeStore(storage).load(), "quick");
  createAnswerModeStore(storage).save("bogus");
  assert.equal(createAnswerModeStore(storage).load(), "accurate");
  assert.equal(createAnswerModeStore(undefined).load(), "accurate");
  const broken = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("full"); } };
  assert.equal(createAnswerModeStore(broken).load(), "accurate");
  assert.doesNotThrow(() => createAnswerModeStore(broken).save("quick"));
});

test("a page started with the level off keeps it off whether or not the shell message comes", async () => {
  const { startSpokenDetail, rememberSpokenDetail, spokenFromSearch, speaksAnswers, SPOKEN_DETAIL_KEY } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  const store = new Map();
  const storage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
  assert.equal(spokenFromSearch("?theme=dark&spoken=off"), "off");
  assert.equal(spokenFromSearch("?spoken=loud"), null);
  assert.equal(startSpokenDetail("?spoken=off", storage), "off");
  assert.equal(speaksAnswers(startSpokenDetail("?spoken=off", storage)), false);
  rememberSpokenDetail(storage, "off");
  assert.equal(store.get(SPOKEN_DETAIL_KEY), "off");
  assert.equal(startSpokenDetail("", storage), "off", "no address: the last known level, not medium");
  assert.equal(startSpokenDetail("?spoken=garbage", storage), "off");
  assert.equal(startSpokenDetail("", null), "medium", "nothing known: the default");
  rememberSpokenDetail(storage, "bogus");
  assert.equal(store.get(SPOKEN_DETAIL_KEY), "off", "an unknown level is not saved");
});

test("a setSpokenDetail call before the page installs its bridge is not lost and an unknown one keeps the level", () => {
  const seen = [];
  const handlers = { ask: () => {}, spokenDetail: (level) => seen.push(level) };
  const api = install(handlers);
  globalThis.window.utubotPhone.setSpokenDetail("off");
  api.ready();
  globalThis.window.utubotPhone.setSpokenDetail("garbled");
  assert.deepEqual(seen, ["off", "off"]);
  assert.equal(api.spokenDetail, "off");
});

test("a bridge that was never told a level sends none when the page becomes ready", () => {
  const seen = [];
  const api = install({ ask: () => {}, spokenDetail: (level) => seen.push(level) });
  api.ready();
  assert.deepEqual(seen, [], "the default is not sent as if the shell had named a level");
  assert.equal(api.spokenDetail, "medium");
});

test("a page started with ?spoken=off stays off after the bridge is ready", async () => {
  const { startSpokenDetail } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  const store = new Map();
  const storage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
  const seen = [];
  let pageLevel = startSpokenDetail("?spoken=off", storage);
  const api = install({ ask: () => {}, spokenDetail: (level) => { pageLevel = level; seen.push(level); } });
  api.ready();
  assert.deepEqual(seen, [], "no level was received: the page keeps the level of its address");
  assert.equal(pageLevel, "off");
  globalThis.window.utubotPhone.setSpokenDetail("off");
  assert.deepEqual(seen, ["off"], "the shell confirms the level the page already has");
  assert.equal(pageLevel, "off");
});

test("a question asked by a page started with ?spoken=off carries spoken_detail off", async () => {
  const { askBody, startSpokenDetail } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  const store = new Map();
  const storage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
  assert.equal(askBody("who?", "auto", startSpokenDetail("?spoken=off", storage)).spoken_detail, "off");
  assert.equal(askBody("who?", "auto", startSpokenDetail("", storage)).spoken_detail, "medium");
});

test("startSpokenDetail survives a storage that throws on read", async () => {
  const { startSpokenDetail } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  const broken = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("full"); } };
  assert.equal(startSpokenDetail("", broken), "medium");
  assert.equal(startSpokenDetail("?spoken=off", broken), "off", "the address wins over a storage that refuses");
});

test("rememberSpokenDetail survives a storage that throws on write", async () => {
  const { rememberSpokenDetail, SPOKEN_DETAIL_KEY } = await import("../../src/utubot/web/ui/js/phone/logic.js");
  const written = [];
  const broken = { getItem: () => null, setItem() { throw new Error("full"); } };
  assert.doesNotThrow(() => rememberSpokenDetail(broken, "off"));
  assert.doesNotThrow(() => rememberSpokenDetail(null, "off"));
  assert.doesNotThrow(() => rememberSpokenDetail({ setItem: (k, v) => written.push([k, v]) }, "bogus"));
  assert.deepEqual(written, [], "an unknown level is not written");
  assert.equal(SPOKEN_DETAIL_KEY, "utubot_spoken_detail");
});
