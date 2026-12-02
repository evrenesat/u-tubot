// Frontend tests for the phone page: speed cue and toggle, suggestions, safe Markdown, the block renderers and the native bridge.
import { test } from "node:test";
import assert from "node:assert/strict";

import { readFileSync } from "node:fs";

import "./dom-stub.mjs";
import { renderBlocks, linksOf } from "../../src/utubot/web/ui/js/phone/blocks.js";
import { install, speak, hasVoice, currentVoiceState } from "../../src/utubot/web/ui/js/phone/bridge.js";
import { NO_SPEECH_HINT, NO_SPEECH_HINT_MS, MIN_RECORDING_MS, clock, docHash, effectiveTheme, externalHref, hasSpeedCue, hasSpokenVoice, initials, mayReload, modeReasonText, modeToSend, parseRoute, plural, progress, questionText, recordingTooShort, refusalHint, sessionHash, stateLine, suggestions, themeFromSearch, voiceFrames, youtubeUrl } from "../../src/utubot/web/ui/js/phone/logic.js";
import { micButton } from "../../src/utubot/web/ui/js/pages/cuts.js";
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

test("a refused question shows its hint; a refused recording says I did not catch it, never a question hint", () => {
  assert.equal(refusalHint("no_question"), "What do you want to know?");
  assert.equal(refusalHint("no_speech"), null);
  assert.equal(refusalHint("rate limited"), null);
  assert.equal(refusalHint(undefined), null);
  assert.equal(NO_SPEECH_HINT, "I didn't catch that");
  assert.equal(NO_SPEECH_HINT_MS, 3000);
});

test("ask() sends nothing and navigates nowhere for an empty or blank question", () => {
  assert.equal(questionText("   "), "");
  assert.equal(questionText(undefined), "");
  assert.equal(questionText(null), "");
  assert.equal(questionText("  who is this  "), "who is this");
});

test("ask() stops the audio and leaves the page only once the question is accepted", () => {
  const source = readFileSync(new URL("../../src/utubot/web/ui/js/phone/main.js", import.meta.url), "utf8");
  const body = source.slice(source.indexOf("async function ask("), source.indexOf("async function watch("));
  const post = body.indexOf('api("/v1/me/research", { method: "POST"');
  const hint = body.indexOf("toast(hint);");
  const stop = body.indexOf("stopAudio();");
  const leave = body.indexOf("leaveForAsk();");
  assert.ok(post > 0 && hint > post);
  assert.ok(stop > hint, "a refused question must return before the audio stops");
  assert.ok(leave > hint, "a refused question must return before the page navigates");
  assert.ok(!body.slice(0, post).includes("stopAudio();"), "no audio stop before the POST");
  assert.ok(!body.slice(0, post).includes("location.hash"), "no navigation before the POST");
});

test("a recording shorter than 0.4 s by the recorder's clock is not uploaded", () => {
  assert.equal(MIN_RECORDING_MS, 400);
  assert.ok(recordingTooShort(399));
  assert.ok(recordingTooShort(NaN));
  assert.ok(recordingTooShort(undefined));
  assert.ok(!recordingTooShort(400));
});

test("voice is a 50 ms frame above a small floor after the mean is removed", () => {
  const rate = 8000;
  const tone = (n, a) => Array.from({ length: n }, (_, i) => a * Math.sin((2 * Math.PI * 220 * i) / rate));
  const quiet = new Float32Array(rate * 3);
  assert.equal(voiceFrames(quiet, rate), 0);
  assert.ok(!hasSpokenVoice(quiet, rate));
  const dc = new Float32Array(rate * 2).fill(0.4);
  assert.ok(!hasSpokenVoice(dc, rate), "a DC offset is not voice");
  const voice = Float32Array.from([...new Float32Array(rate * 3), ...tone(rate, 0.05)]);
  assert.ok(hasSpokenVoice(voice, rate));
  const faint = Float32Array.from([...new Float32Array(rate * 3), ...tone(rate, 0.0005)]);
  assert.ok(!hasSpokenVoice(faint, rate));
  assert.equal(voiceFrames([], rate), 0);
  assert.equal(voiceFrames(voice, 0), 0);
});

test("the cut sheet's mic group holds the button and then the hint, so the hint sits under the button", () => {
  const box = { value: "" };
  const mic = micButton(box);
  assert.equal(mic.group.tagName, "DIV");
  assert.deepEqual(mic.group.children.map((n) => n.tagName), ["BUTTON", "P"]);
  assert.equal(mic.group.children[0], mic.btn);
  assert.equal(mic.group.children[1], mic.hint);
  assert.equal(mic.hint.hidden, true);
  assert.ok(mic.hint.className.includes("mic-hint"));
  mic.cancel();
});
