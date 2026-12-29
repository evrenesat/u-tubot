// Frontend tests for the Watch along view: the pure helpers, and the view against a fake server.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { parseRoute } from "../../src/utubot/web/ui/js/phone/logic.js";
import {
  budgetShare,
  budgetText,
  classMark,
  clockText,
  confirmText,
  depthText,
  dropText,
  heardText,
  gateText,
  rulesText,
  NO_GAP_MODES,
  personaHeader,
  reloadNotice,
  emptyForm,
  feedbackChoices,
  feedbackToast,
  formErrors,
  formFromPersona,
  mergeItems,
  moneyText,
  msText,
  parseWatchRoute,
  percentText,
  personaFromForm,
  followingText,
  playingSubject,
  playPlan,
  prewatchShare,
  splitItems,
  stateLabel,
  strategyText,
  tokensText,
} from "../../src/utubot/web/ui/js/phone/watchlogic.js";

globalThis.Audio = class {
  addEventListener() {}
  play() {
    return Promise.resolve();
  }
  pause() {}
};
const { createWatchAlong } = await import("../../src/utubot/web/ui/js/phone/watchalong.js");

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];
const byClass = (node, name) => all(node).filter((n) => n.className && n.className.split(" ").includes(name));
const byTag = (node, tag) => all(node).filter((n) => n.tagName === tag);
const text = (node) => node.textContent;
const buttons = (node, label) => byTag(node, "BUTTON").filter((b) => text(b).includes(label));

test("the watch route and the labels", () => {
  assert.ok(parseWatchRoute("#/w") && parseWatchRoute("#/w/") && !parseWatchRoute("#/r/5") && !parseWatchRoute(""));
  assert.deepEqual(parseRoute("#/w"), { view: "watch", id: null });
  assert.deepEqual(parseRoute("#/r/5"), { view: "doc", id: "5" });
  assert.equal(clockText(73.4), "1:13");
  assert.equal(stateLabel(null, false), "Not watching");
  assert.equal(stateLabel({ state: "quiet", tv: true }, true), "Quiet");
  assert.equal(stateLabel({ state: "watching", tv: false }, false), "Waiting for a video on the TV");
  assert.equal(stateLabel({ state: "watching", tv: true }, true), "Watching");
});

test("the page follows a video, a film or episode and any other player, and not a menu", () => {
  assert.equal(playingSubject({ screen: "player", video_id: "abcdefghijk", title: "A video", position_s: 4 }), "A video");
  assert.equal(playingSubject({ screen: "film", film: { id: "f1", name: "Farscape S04E13" }, position_s: 1506 }), "Farscape S04E13");
  assert.equal(playingSubject({ screen: "film", film: { id: "f1" }, position_s: 3 }), "f1");
  assert.equal(playingSubject({ screen: "other", title: "Live stream", position_s: 9, duration_s: 60 }), "Live stream");
  assert.equal(playingSubject({ screen: "browse", visible: [], position_s: undefined }), null);
  assert.equal(playingSubject({ screen: "away", title: "x", position_s: 3, duration_s: 9 }), null);
  assert.equal(playingSubject(null), null);
  assert.equal(followingText("Farscape S04E13", 1506), "Following: Farscape S04E13 at 25:06");
  assert.equal(followingText(null, 5), "");
});

test("numbers read the way the Engines card shows them", () => {
  assert.equal(msText(null), "-");
  assert.equal(msText(420), "420 ms");
  assert.equal(msText(1530), "1.5 s");
  assert.equal(percentText(0.456), "46%");
  assert.equal(percentText(null), "-");
  assert.equal(moneyText(0), "$0");
  assert.equal(moneyText(0.00123), "$0.0012");
  assert.equal(moneyText(1.5), "$1.50");
  assert.equal(tokensText(12_345), "12.3k");
  assert.deepEqual(classMark("cloud"), { text: "cloud", cloud: true });
  assert.deepEqual(classMark("local"), { text: "local", cloud: false });
  assert.equal(classMark("unknown").cloud, false);
  assert.equal(budgetShare({ used_s: 150, limit_s: 600 }), 0.25);
  assert.equal(budgetShare({ used_s: 5, limit_s: 0 }), 1);
  assert.equal(budgetShare(null), 0);
  assert.equal(budgetText({ used_s: 12.4, limit_s: 600, prewatch: false, pictures: true, remarks: false }), "12 of 600 s this hour, pre-watch paused, remarks paused");
});

test("the keeping-up and depth lines say what the server does", () => {
  const live = { strategy: { used: "live" }, prewatch: null, depth: { effective: "glance", frame_s: 30, note: "" } };
  assert.equal(strategyText(live), "Live: learning as the video plays");
  assert.equal(depthText(live), "A picture about every 30 s");
  const pre = { strategy: { used: "prewatch" }, prewatch: { state: "running", chunks_done: 3, chunks_total: 7, error: null } };
  assert.equal(strategyText(pre), "Pre-watch: 3 of 7 parts");
  assert.equal(strategyText({ ...pre, prewatch: { ...pre.prewatch, state: "waiting" } }), "Pre-watch: 3 of 7 parts, paused");
  assert.equal(strategyText({ ...pre, prewatch: { state: "done", chunks_total: 7 } }), "Pre-watch: done, 7 parts ready");
  assert.equal(strategyText({ ...pre, prewatch: { state: "waiting", error: "waiting for captions" } }), "Pre-watch: waiting for captions");
  assert.equal(prewatchShare(pre), 3 / 7);
  assert.equal(depthText({ depth: { effective: "listen", note: "pictures paused: the engine is busy" } }), "pictures paused: the engine is busy");
});

test("what the page does with a remark", () => {
  const item = (o) => ({ id: 1, kind: "remark", state: "released", speech: "ready", ...o });
  assert.equal(playPlan(item({}), false), "audio");
  assert.equal(playPlan(item({ speech: "none" }), true), "native");
  assert.equal(playPlan(item({ speech: "failed" }), true), "native");
  assert.equal(playPlan(item({ speech: "none" }), false), "none");
  assert.equal(playPlan(item({ speech: "pending" }), true), "none");
  assert.equal(playPlan(item({ state: "text" }), true), "none");
  assert.equal(playPlan(item({ state: "dropped" }), true), "none");
  assert.equal(playPlan(item({ kind: "question" }), true), "none");
  assert.equal(playPlan(item({ kind: "answer" }), false), "audio");
  assert.equal(dropText({ state: "dropped", drop_reason: "late" }), "dropped: late");
  assert.equal(dropText({ state: "dropped", drop_reason: "below_threshold" }), "held back: below your talkativeness");
  assert.equal(dropText({ state: "text" }), "Shown, not spoken");
  assert.equal(dropText({ state: "released" }), "");
});

test("the feedback buttons and their toasts", () => {
  assert.deepEqual(
    feedbackChoices().map((c) => c.value),
    ["good", "late", "bad"]
  );
  assert.deepEqual(
    feedbackChoices().map((c) => c.label),
    ["Good", "Too late", "Not useful"]
  );
  assert.notEqual(feedbackToast("good"), feedbackToast("bad"));
  assert.equal(feedbackToast("good"), "Noted, it will say more like that");
  assert.equal(feedbackToast("late"), "Noted, it will say less like that");
  assert.equal(feedbackToast("bad"), "Noted, it will say less like that");
});

test("items merge once by id in the server's order and the held back ones are set apart", () => {
  const a = { id: 1, seq: 1, state: "released", kind: "remark", role: "persona" };
  const b = { id: 2, seq: 2, state: "dropped", kind: "remark", role: "persona" };
  const c = { id: 3, seq: 3, state: "shown", kind: "question", role: "viewer" };
  const n = { id: 4, seq: 4, state: "shown", kind: "note", role: "persona" };
  let list = mergeItems([], [c, a]);
  list = mergeItems(list, [b, { ...a, text: "again" }, n]);
  assert.deepEqual(list.map((i) => i.id), [1, 2, 3, 4]);
  assert.equal(list[0].text, "again");
  const { thread, held, notes } = splitItems(list);
  assert.deepEqual(thread.map((i) => i.id), [3, 1]);
  assert.deepEqual(held.map((i) => i.id), [2]);
  assert.deepEqual(notes.map((i) => i.id), [4]);
});

test("the persona form is checked and turned into the server's body", () => {
  const form = emptyForm(["Bella", "Jasper"]);
  assert.equal(form.voice_id, "Bella");
  assert.deepEqual(formErrors(form), ["Give the persona a name.", "Write what the persona is like."]);
  Object.assign(form, { name: "Rex", system_prompt: "You are Rex.", expertise: "sport, tennis", catchphrases: "Go go; Again", per_hour: 2, fact_check: true, talkativeness: 80, cooldown_s: 45, frame_s: 60, depth: "listen" });
  form.traits.humor = 70;
  assert.deepEqual(formErrors(form), []);
  const body = personaFromForm(form);
  assert.deepEqual(body.traits, { humor: 70, skepticism: 50, warmth: 50, formality: 50, expertise: ["sport", "tennis"], catchphrases: ["Go go", "Again"] });
  assert.deepEqual(body.research, { per_hour: 2, fact_check: true });
  assert.equal(body.talkativeness, 80);
  assert.equal(body.depth, "listen");
  assert.equal(body.frame_s, 60);
  assert.ok(formErrors({ ...form, name: "x".repeat(41) })[0].includes("at most 40"));
  assert.ok(formErrors({ ...form, expertise: "a,b,c,d,e,f" })[0].includes("At most 5"));
  assert.ok(formErrors({ ...form, per_hour: 99 })[0].includes("0 to 60"));
  assert.ok(formErrors({ ...form, cooldown_s: -1 })[0].includes("0 to 3600"));
  const back = formFromPersona({ id: "p1", name: "Rex", system_prompt: "x", traits: { humor: 10, expertise: ["a", "b"], catchphrases: ["c", "d"] }, research: { per_hour: 3, fact_check: true }, talkativeness: 20, cooldown_s: 30, language: "en", depth: "", strategy: "", frame_s: 0, voice_id: "Hugo" });
  assert.equal(back.expertise, "a, b");
  assert.equal(back.catchphrases, "c; d");
  assert.equal(back.traits.humor, 10);
  assert.equal(back.traits.warmth, 50);
});

test("the persona form's empty option is named honestly: Server default", async () => {
  const { readFileSync } = await import("node:fs");
  const { FOLLOW_DEFAULT_LABEL } = await import("../../src/utubot/web/ui/js/phone/watchlogic.js");
  assert.equal(FOLLOW_DEFAULT_LABEL, "Server default");
  const source = readFileSync(new URL("../../src/utubot/web/ui/js/phone/watchalong.js", import.meta.url), "utf8");
  assert.ok(!source.includes("Follow my setting"));
});

test("the confirmation says which job, which model and for how long", () => {
  assert.equal(confirmText("talker", "fast-small", "session"), "Use fast-small for talking for this session?");
  assert.equal(confirmText("watcher", "eye", "persona"), "Use eye for seeing for this persona from now on?");
  assert.equal(confirmText("talker", "", "session"), "Go back to the default model for talking?");
});

// ---- the view against a fake server ---------------------------------------------------------------------------

const PERSONAS = [
  { id: "p1", slug: "mira", name: "Mira", category: "friend", description: "A curious friend", system_prompt: "x", traits: {}, voice_id: "Luna", research: { per_hour: 3, fact_check: false }, talkativeness: 55, cooldown_s: 90, language: "en", depth: "", strategy: "", frame_s: 0, roles: {}, builtin: true, version: 1 },
  { id: "p2", slug: "gus", name: "Gus", category: "critic", description: "A dry fact-checker", system_prompt: "x", traits: {}, voice_id: "Bruno", research: { per_hour: 6, fact_check: true }, talkativeness: 45, cooldown_s: 90, language: "en", depth: "", strategy: "", frame_s: 0, roles: {}, builtin: true, version: 1 },
  { id: "p3", slug: "pip", name: "Pip", category: "quiet", description: "A quiet companion", system_prompt: "x", traits: {}, voice_id: "Rosie", research: { per_hour: 0, fact_check: false }, talkativeness: 20, cooldown_s: 150, language: "en", depth: "", strategy: "", frame_s: 0, roles: {}, builtin: true, version: 1 },
];
const SESSION = {
  id: "s1",
  state: "watching",
  persona: { id: "p1", name: "Mira", version: 1 },
  video: { id: "abcdefghijk", title: "Bridges", position_s: 61 },
  tv: true,
  depth: { setting: "glance", effective: "glance", note: "", frame_s: 30 },
  strategy: { setting: "auto", used: "live", why: "the talker model remembers prompts" },
  talk_delta: 0,
  budget: { limit_s: 600, used_s: 30, prewatch: true, pictures: true, remarks: true },
  prewatch: null,
  speech: true,
};
const ROLES = {
  roles: [
    { role: "watcher", alias: "watch-vision", class: "local", calls: 2, median_ms: 900, p90_ms: 1200, ttft_ms: 300, queue_ms: 5, cache_share: null, tokens: 400, cost_hour: null },
    { role: "planner", alias: "watch-plan", class: "unknown", calls: 0, median_ms: null, p90_ms: null, ttft_ms: null, queue_ms: null, cache_share: null, tokens: 0, cost_hour: null },
    { role: "talker", alias: "watch-talk", class: "local", calls: 5, median_ms: 700, p90_ms: 900, ttft_ms: 120, queue_ms: 4, cache_share: 0.8, tokens: 9000, cost_hour: 0.002, probe: { cache_capable: true } },
  ],
  tts: { available: true, model: "kitten" },
  budget: SESSION.budget,
};

function fakeServer({ session = null, items = [] } = {}) {
  const calls = [];
  const state = { session };
  let evented = false;
  globalThis.fetch = async (url, init = {}) => {
    const path = String(url).split("?")[0];
    const method = init.method || "GET";
    const body = init.body ? JSON.parse(init.body) : undefined;
    calls.push({ method, path, body });
    const json = (data, status = 200) => ({ ok: status < 400, status, json: async () => data });
    if (path === "/v1/me/personas") return json({ items: PERSONAS, voices: ["Bella", "Luna"] });
    if (path === "/v1/me/voices") return json({ items: [], available: true });
    if (path === "/v1/me/watch" && method === "GET") return json({ enabled: true, session: state.session, settings: { depth: "glance", strategy: "auto", frame_s: 30 } });
    if (path === "/v1/me/watch" && method === "POST") {
      state.session = { ...SESSION, depth: { ...SESSION.depth, setting: body.depth || "glance" } };
      return json(state.session, 201);
    }
    if (path === "/v1/me/watch" && method === "PUT") {
      if (body.state) state.session = { ...state.session, state: body.state };
      return json(state.session);
    }
    if (path === "/v1/me/watch" && method === "DELETE") {
      state.session = null;
      return json({}, 204);
    }
    if (path === "/v1/me/watch/events") {
      if (evented) return new Promise(() => {});
      evented = true;
      return json({ rev: 1, items, last: items.length ? items[items.length - 1].seq : 0, session: state.session });
    }
    if (path === "/v1/me/watch/roles") return json(ROLES);
    if (path.startsWith("/v1/me/watch/roles/") && method === "PUT") {
      if (body.alias === "big-cloud") return json({ error: "watch along runs on local engines only; that model is a cloud engine" }, 403);
      return json({ ...ROLES, roles: ROLES.roles.map((r) => (r.role === "talker" ? { ...r, alias: body.alias } : r)) });
    }
    if (path === "/v1/me/watch/ask") return json({ id: 9, command: null }, 202);
    if (path === "/v1/me/personas" && method === "POST") return json({ ...PERSONAS[0], id: "p9", name: body.name }, 201);
    if (path.match(/^\/v1\/me\/voices\/[^/]+\/preview$/) && method === "POST") {
      return { ok: true, status: 200, blob: async () => new Blob(["fake-audio"]), headers: new Headers({ "content-type": "audio/mpeg" }) };
    }
    return json({ error: "no route " + path }, 404);
  };
  return calls;
}

function mountView(options = {}) {
  const toasts = [];
  const view = createWatchAlong({ canPlay: options.canPlay, voiceControls: options.voiceControls, getTv: () => ({ device: "dev1", state: { screen: "player", video_id: "abcdefghijk" } }), getDevice: () => options.device, toast: (m) => toasts.push(m), back: () => {}, changed: () => {} });
  return { view, toasts, ...options };
}
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

test("the picker shows the three ready personas and a way to make one", async () => {
  fakeServer();
  const { view } = mountView();
  await view.enter();
  const cards = byClass(view.root, "persona");
  assert.equal(cards.length, 4);
  assert.deepEqual(byTag(view.root, "STRONG").map(text).filter((t) => ["Mira", "Gus", "Pip", "New persona"].includes(t)), ["Mira", "Gus", "Pip", "New persona"]);
  assert.ok(buttons(view.root, "Watch along with Mira").length === 1);
  assert.ok(byClass(view.root, "seg").some((b) => text(b) === "Listen") && byClass(view.root, "seg").some((b) => text(b) === "Glance"));
  view.leave();
});

test("starting sends the persona, the chosen TV and the chosen options and shows the controls", async () => {
  const calls = fakeServer();
  const { view } = mountView({ device: "dev1" });
  await view.enter();
  buttons(view.root, "Gus")[0].dispatch("click");
  byClass(view.root, "seg").find((b) => text(b) === "Listen").dispatch("click");
  byClass(view.root, "seg").find((b) => text(b) === "Live").dispatch("click");
  buttons(view.root, "Watch along with Gus")[0].dispatch("click");
  await settle();
  const start = calls.find((c) => c.method === "POST" && c.path === "/v1/me/watch");
  assert.deepEqual(start.body, { persona: "p2", device: "dev1", depth: "listen", strategy: "live" });
  assert.ok(buttons(view.root, "Quiet").length && buttons(view.root, "More").length && buttons(view.root, "Less").length);
  assert.ok(text(view.root).includes("Mira") || text(view.root).includes("Gus"));
  assert.equal(byTag(view.root, "TEXTAREA").length, 1);
  view.leave();
});

test("starting with Auto sends no TV, so the server picks", async () => {
  const calls = fakeServer();
  const { view } = mountView();
  await view.enter();
  buttons(view.root, "Watch along with Mira")[0].dispatch("click");
  await settle();
  const start = calls.find((c) => c.method === "POST" && c.path === "/v1/me/watch");
  assert.ok(!("device" in start.body));
  view.leave();
});

test("quiet, more and less go to the server and a question is sent as text", async () => {
  const calls = fakeServer({ session: SESSION });
  const { view, toasts } = mountView();
  await view.enter();
  await settle();
  buttons(view.root, "Quiet")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.filter((c) => c.method === "PUT" && c.path === "/v1/me/watch").map((c) => c.body), [{ state: "quiet", quiet_s: 600 }]);
  buttons(view.root, "More")[0].dispatch("click");
  buttons(view.root, "Less")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.filter((c) => c.method === "PUT" && c.path === "/v1/me/watch").slice(1).map((c) => c.body), [{ talk: "more" }, { talk: "less" }]);
  assert.ok(toasts.includes("Talking more"));
  const field = byTag(view.root, "TEXTAREA")[0];
  field.value = "Who built it?";
  field.dispatch("keydown", { key: "Enter", shiftKey: false, preventDefault() {} });
  await settle();
  assert.deepEqual(calls.find((c) => c.path === "/v1/me/watch/ask").body, { text: "Who built it?", source: "text" });
  assert.equal(field.value, "");
  view.leave();
});

test("the conversation shows remarks newest first and keeps the held back ones folded", async () => {
  const items = [
    { id: 1, seq: 1, kind: "question", role: "viewer", state: "shown", text: "Who is that?", position_s: 10 },
    { id: 2, seq: 2, kind: "answer", role: "persona", state: "released", speech: "ready", text: "That is the bridge engineer.", position_s: 10 },
    { id: 3, seq: 3, kind: "remark", role: "persona", state: "dropped", drop_reason: "below_threshold", speech: "none", text: "Hmm.", position_s: 20 },
    { id: 4, seq: 4, kind: "remark", role: "persona", state: "text", speech: "none", text: "Notice the cables.", position_s: 30 },
  ];
  fakeServer({ session: SESSION, items });
  const { view } = mountView();
  await view.enter();
  await settle();
  const said = byClass(view.root, "said").map(text);
  assert.deepEqual(said, ["Notice the cables.", "That is the bridge engineer."]);
  assert.ok(text(view.root).includes("Who is that?") && text(view.root).includes("Shown, not spoken"));
  assert.ok(!text(view.root).includes("Hmm."));
  const folded = buttons(view.root, "Held back (1)")[0];
  folded.dispatch("click");
  assert.ok(text(view.root).includes("Hmm.") && text(view.root).includes("held back: below your talkativeness"));
  assert.ok(buttons(view.root, "Too late").length >= 1);
  view.leave();
});

test("the Engines card lists each job and a model switch asks first and refuses a cloud model", async () => {
  const calls = fakeServer({ session: SESSION });
  const { view, toasts } = mountView();
  await view.enter();
  await settle();
  const rows = byClass(view.root, "role");
  assert.equal(rows.length, 3);
  assert.ok(text(rows[0]).includes("Seeing") && text(rows[0]).includes("watch-vision") && text(rows[0]).includes("900 ms"));
  assert.ok(text(rows[2]).includes("Talking") && text(rows[2]).includes("80%") && text(rows[2]).includes("Remembers prompts"));
  assert.ok(text(view.root).includes("30 of 600 s this hour"));
  buttons(rows[2], "Change model")[0].dispatch("click");
  const input = byTag(view.root, "INPUT").find((i) => i.attributes["aria-label"] === "Model name for talker");
  input.value = "fast-small";
  input.dispatch("input");
  buttons(view.root, "Switch")[0].dispatch("click");
  assert.ok(text(view.root).includes("Use fast-small for talking for this session?"));
  assert.equal(calls.filter((c) => c.method === "PUT" && c.path.startsWith("/v1/me/watch/roles/")).length, 0);
  buttons(view.root, "Confirm")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.find((c) => c.path === "/v1/me/watch/roles/talker").body, { alias: "fast-small", scope: "session", confirm: true });
  assert.ok(text(byClass(view.root, "role")[2]).includes("fast-small"));
  buttons(view.root, "Change model")[2].dispatch("click");
  const again = byTag(view.root, "INPUT").find((i) => i.attributes["aria-label"] === "Model name for talker");
  again.value = "big-cloud";
  again.dispatch("input");
  buttons(view.root, "Switch")[0].dispatch("click");
  buttons(view.root, "Confirm")[0].dispatch("click");
  await settle();
  assert.ok(toasts.some((m) => m.includes("local engines only")));
  view.leave();
});

test("a new persona is checked before it is sent", async () => {
  const calls = fakeServer();
  const { view, toasts } = mountView();
  await view.enter();
  buttons(view.root, "New persona")[0].dispatch("click");
  assert.ok(text(view.root).includes("New persona"));
  buttons(view.root, "Save")[0].dispatch("click");
  assert.ok(text(view.root).includes("Give the persona a name."));
  assert.equal(calls.filter((c) => c.method === "POST" && c.path === "/v1/me/personas").length, 0);
  const name = byTag(view.root, "INPUT").find((i) => i.type === "text");
  name.value = "Rex";
  name.dispatch("input");
  const prompt = byTag(view.root, "TEXTAREA")[0];
  prompt.value = "You are Rex.";
  prompt.dispatch("input");
  buttons(view.root, "Save")[0].dispatch("click");
  await settle();
  const sent = calls.find((c) => c.method === "POST" && c.path === "/v1/me/personas");
  assert.equal(sent.body.name, "Rex");
  assert.equal(sent.body.system_prompt, "You are Rex.");
  assert.deepEqual(sent.body.research, { per_hour: 0, fact_check: false });
  assert.ok(toasts.includes("Saved"));
  view.leave();
});

test("when the server has it off the view says so", async () => {
  globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({ enabled: false }) });
  const { view } = mountView();
  await view.enter();
  assert.ok(text(view.root).includes("Watch along is off"));
  view.leave();
});

test("a remark that is ready while the user has the turn is held, then spoken after the turn", async () => {
  const said = [];
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: (t) => said.push(t), startVoice() {}, stopSpeaking() {} };
  const items = [{ id: 7, seq: 1, kind: "remark", role: "persona", state: "released", speech: "none", text: "Look at the cables.", position_s: 5 }];
  fakeServer({ session: SESSION, items: [] });
  const base = globalThis.fetch;
  let polls = 0;
  globalThis.fetch = async (url, init = {}) => {
    if (String(url).split("?")[0] !== "/v1/me/watch/events") return base(url, init);
    polls += 1;
    if (polls === 1) return { ok: true, status: 200, json: async () => ({ rev: 1, items: [], last: 0, session: SESSION }) };
    if (polls === 2) return { ok: true, status: 200, json: async () => ({ rev: 2, items, last: 1, session: SESSION }) };
    return new Promise(() => {});
  };
  let free = false;
  const { view } = mountView({ canPlay: () => free });
  await view.enter();
  await settle();
  assert.deepEqual(said, [], "nothing is said over the user");
  free = true;
  await new Promise((resolve) => setTimeout(resolve, 400));
  assert.deepEqual(said, ["Look at the cables."]);
  view.leave();
  view.silence();
  delete globalThis.window.UtubotNative;
});

test("the watch view's mic is the shared turn control (state, label row and click)", async () => {
  const said = [];
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: (t) => said.push(t), startVoice() {}, stopSpeaking() {} };
  const { createVoiceControls } = await import("../../src/utubot/web/ui/js/phone/voiceui.js");
  const clicks = [];
  const controls = createVoiceControls({ onMic: () => clicks.push("mic"), onCancel: () => {} });
  fakeServer({ session: SESSION, items: [] });
  const { view } = mountView({ voiceControls: () => controls });
  await view.enter();
  const mics = byTag(view.root, "BUTTON").filter((b) => b.className.includes("mic"));
  assert.equal(mics.length, 1);
  assert.equal(mics[0], controls.mic);
  controls.update("recording", 2, 0.5);
  assert.ok(mics[0].className.includes("recording"));
  mics[0].dispatch("click");
  assert.deepEqual(clicks, ["mic"]);
  assert.ok(byClass(view.root, "voice-row").length === 1);
  view.leave();
  view.silence();
  delete globalThis.window.UtubotNative;
});

test("the persona header carries the version, and a reload notice shows the new one", () => {
  const session = { persona: { name: "Mira", version: 2, notice: "Updated to v3" } };
  assert.equal(personaHeader(session), "Mira v2");
  assert.equal(reloadNotice(session), "Updated to v3");
  assert.equal(reloadNotice({ persona: { name: "Mira", version: 2 } }), "");
});

test("the status line prefers the server's heard line and the rules read in words", () => {
  const session = { heard: { state: "ready", text: "Heard up to 00:25", line: "Hearing the video: captions (Turkish, automatic)" }, persona: { language: "Turkish", rules: { threshold: "remarks need interest 0.40 or more", gap: "at most one remark every 90 s of video" } } };
  assert.equal(heardText(session), "Hearing the video: captions (Turkish, automatic)");
  assert.equal(heardText({ heard: { text: "Heard up to 00:25" } }), "Heard up to 00:25");
  assert.equal(rulesText(session), "Remarks in Turkish · remarks need interest 0.40 or more · at most one remark every 90 s of video");
  assert.equal(rulesText({ persona: {} }), "");
});

test("the heard line is the server's text, and the no-gap drop reads as shown as text", () => {
  assert.equal(heardText({ heard: { state: "partial", text: "Heard up to 12:30" } }), "Heard up to 12:30");
  assert.equal(heardText({}), "");
  assert.equal(dropText({ state: "text", drop_reason: "no_gap_text" }), "shown as text: no quiet gap in the dialogue");
});

test("a quiet drop says the viewer asked for quiet, and the gate reason is shown under the heard line", () => {
  assert.equal(dropText({ state: "dropped", drop_reason: "quiet" }), "dropped: you asked for quiet");
  assert.equal(gateText({ heard: { state: "partial", text: "Heard up to 12:30", gate_text: "Not commenting: I have not heard this part yet" } }), "Not commenting: I have not heard this part yet");
  assert.equal(gateText({}), "");
});

test("no_gap_mode round-trips through the persona form and defaults to speak", () => {
  assert.deepEqual(NO_GAP_MODES.map((m) => m.id), ["speak", "text"]);
  const form = formFromPersona({ id: 1, name: "Mira", system_prompt: "x", traits: {} });
  assert.equal(form.no_gap_mode, "speak");
  form.no_gap_mode = "text";
  assert.equal(personaFromForm(form).no_gap_mode, "text");
  assert.equal(personaFromForm({ ...form, no_gap_mode: "bogus" }).no_gap_mode, "speak");
});

test("a held voice question shows a quiet card: nothing spoken, Ask anyway re-sends with force", async () => {
  const said = [];
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: (t) => said.push(t) };
  const calls = fakeServer({ session: SESSION, items: [] });
  const base = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    const body = init.body ? JSON.parse(init.body) : undefined;
    if (String(url) === "/v1/me/watch/ask" && !body.force) {
      calls.push({ method: "POST", path: "/v1/me/watch/ask", body });
      return { ok: true, status: 200, json: async () => ({ held: true, text: body.text, reason: "judge-unclear" }) };
    }
    return base(url, init);
  };
  const { view } = mountView();
  await view.enter();
  await view.ask("and then the", {});
  await settle();
  assert.deepEqual(said, []);
  const card = byClass(view.root, "held-card")[0];
  assert.ok(card, "the held card is shown");
  assert.ok(text(card).includes("\u201Cand then the\u201D"));
  assert.deepEqual(buttons(card, "Ask anyway").length, 1);
  assert.deepEqual(buttons(card, "Dismiss").length, 1);
  buttons(card, "Ask anyway")[0].dispatch("click");
  await settle();
  const forced = calls.filter((c) => c.path === "/v1/me/watch/ask" && c.body.force === true);
  assert.equal(forced.length, 1);
  assert.equal(forced[0].body.text, "and then the");
  assert.equal(byClass(view.root, "held-card").length, 0);
  assert.deepEqual(said, []);
  delete globalThis.window.UtubotNative;
  view.leave();
  view.silence();
  globalThis.fetch = base;
});

test("watch-along speech is recorded as the page's own voice when the phone says it", async () => {
  const said = [];
  const recorded = [];
  globalThis.window = globalThis.window || {};
  globalThis.window.UtubotNative = { speak: (t) => said.push(t), startVoice() {}, stopSpeaking() {} };
  const items = [{ id: 8, seq: 1, kind: "remark", role: "persona", state: "released", speech: "none", text: "This hero is Tom Hanks.", position_s: 5 }];
  fakeServer({ session: SESSION, items: [] });
  const base = globalThis.fetch;
  let polls = 0;
  globalThis.fetch = async (url, init = {}) => {
    if (String(url).split("?")[0] !== "/v1/me/watch/events") return base(url, init);
    polls += 1;
    if (polls === 1) return { ok: true, status: 200, json: async () => ({ rev: 1, items: [], last: 0, session: SESSION }) };
    if (polls === 2) return { ok: true, status: 200, json: async () => ({ rev: 2, items, last: 1, session: SESSION }) };
    return new Promise(() => {});
  };
  const { createWatchAlong: create } = await import("../../src/utubot/web/ui/js/phone/watchalong.js");
  const view = create({ spoken: (t) => recorded.push(t), getTv: () => ({ device: "dev1", state: { screen: "player", video_id: "abcdefghijk" } }), toast: () => {}, back: () => {}, changed: () => {} });
  await view.enter();
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.deepEqual(said, ["This hero is Tom Hanks."]);
  assert.deepEqual(recorded, ["This hero is Tom Hanks."]);
  view.leave();
  view.silence();
  delete globalThis.window.UtubotNative;
  globalThis.fetch = base;
});

test("a film without captions shows its title and its sentence once on the phone card", async () => {
  const LINE = "Listening to the video: no transcript";
  const film = {
    ...SESSION,
    video: { id: "f1a2b3c4d5", title: "Farscape S04E13", position_s: 61 },
    heard: { state: "none", text: LINE, line: LINE, reason: "no_transcript", heard_until_s: null },
    note: LINE,
  };
  fakeServer({ session: film });
  const { view } = mountView();
  await view.enter();
  const shown = byTag(view.root, "SPAN").concat(byTag(view.root, "P")).map(text);
  assert.equal(shown.filter((t) => t === LINE).length, 1);
  assert.equal(shown.filter((t) => t.includes("Farscape S04E13") && !t.startsWith("Following")).length, 0);
  assert.equal(shown.filter((t) => t.startsWith("Following: Farscape S04E13")).length, 1);
  view.leave();
});

test("the persona form has a Hear it button that calls the preview route", async () => {
  globalThis.URL = globalThis.URL || {};
  const origCreate = URL.createObjectURL;
  const origRevoke = URL.revokeObjectURL;
  URL.createObjectURL = () => "blob:fake";
  URL.revokeObjectURL = () => {};
  const calls = fakeServer();
  const { view } = mountView();
  await view.enter();
  buttons(view.root, "New persona")[0].dispatch("click");
  const hearButtons = buttons(view.root, "Hear it");
  assert.equal(hearButtons.length, 1);
  assert.equal(hearButtons[0].disabled, false);
  hearButtons[0].dispatch("click");
  await settle();
  const previewCall = calls.find((c) => c.method === "POST" && c.path.includes("/preview"));
  assert.ok(previewCall, "a POST to the preview route was made");
  assert.ok(previewCall.path.startsWith("/v1/me/voices/"));
  view.leave();
  URL.createObjectURL = origCreate;
  URL.revokeObjectURL = origRevoke;
});
