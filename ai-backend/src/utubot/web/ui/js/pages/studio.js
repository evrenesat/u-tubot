import { api } from "../api.js";
import { h, icon, mount, youtubeHref } from "../dom.js";
import { button, card, empty, errorText, every, fmtAgo, fmtDuration, note, pill, progressBar, toast } from "../components.js";

// Cut studio: every cut of one video on one shared timeline, and for the selected cut its prompt, the
// frames the picture model saw with its description of each scene, and every model call (prompt,
// reasoning, answer). The same views read an evaluation run later: a cut is a row, a call is a step.

const MARK_OPEN = "";
const MARK_CLOSE = "";
const POLL_MS = 2500;
const SEARCH_DELAY_MS = 250;
const CALLS_SHOWN = 40;
const MAX_TICKS = 8;
const TICK_STEPS_S = [10, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200];
const FRAME_URL = (video, sha, t) => "/v1/studio/frames/" + encodeURIComponent(video) + "/" + sha + "/" + t + ".jpg";
const STATE_KIND = { ready: "ok", failed: "bad", building: "", needs_transcript: "" };
const STAGE_LABEL = {
  transcript: "finding the transcript",
  video: "getting the video copy",
  grids: "taking picture grids",
  describing: "describing the scenes",
  model: "the model is choosing the parts",
  checking: "checking the result",
  map: "reading the long video in parts",
  reduce: "choosing the final parts",
  queued: "waiting for a model slot",
  in_line: "waiting for the other watched cut",
};
const KIND_LABEL = { building: "building", needs_transcript: "needs a transcript", ready: "ready", failed: "failed" };

// ---- pure helpers (tested) ---------------------------------------------------------------

export function clock(ms) {
  const s = Math.max(0, Math.round((ms || 0) / 1000));
  const hh = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return hh ? hh + ":" + String(mm).padStart(2, "0") + ":" + ss : mm + ":" + ss;
}

// A search snippet from the server marks hits with private-use characters; turn them into text and <mark> nodes.
export function highlight(text) {
  const out = [];
  let rest = String(text || "");
  while (rest) {
    const open = rest.indexOf(MARK_OPEN);
    if (open < 0) {
      out.push(rest);
      break;
    }
    if (open > 0) out.push(rest.slice(0, open));
    const close = rest.indexOf(MARK_CLOSE, open);
    const end = close < 0 ? rest.length : close;
    out.push(h("mark", { text: rest.slice(open + 1, end) }));
    rest = close < 0 ? "" : rest.slice(close + 1);
  }
  return out;
}

export function axisTicks(durationMs) {
  const total = (durationMs || 0) / 1000;
  if (total <= 0) return [];
  const step = TICK_STEPS_S.find((s) => total / s <= MAX_TICKS) || TICK_STEPS_S[TICK_STEPS_S.length - 1];
  const ticks = [];
  for (let t = 0; t <= total; t += step) ticks.push({ ms: t * 1000, label: clock(t * 1000), pct: (t / total) * 100 });
  return ticks;
}

export function barBox(part, durationMs) {
  const total = Math.max(1, durationMs || 1);
  const left = Math.min(100, Math.max(0, (part[0] / total) * 100));
  const width = Math.min(100 - left, Math.max(0.3, ((part[1] - part[0]) / total) * 100));
  return { left: left.toFixed(2) + "%", width: width.toFixed(2) + "%" };
}

export function sizeText(n) {
  if (n >= 1e6) return (n / 1e6).toFixed(1) + " MB";
  if (n >= 1e3) return Math.round(n / 1e3) + " KB";
  return n + " B";
}

export function tokensText(n) {
  return n >= 1000 ? (n / 1000).toFixed(1) + "k tokens" : n + " tokens";
}

function stageText(c) {
  const label = STAGE_LABEL[c.stage] || c.stage || "working";
  if (typeof c.stage_progress === "number") return label + " (" + Math.round(c.stage_progress * 100) + "%)";
  if (typeof c.progress === "number") return label + " (" + Math.round(c.progress * 100) + "%)";
  if (c.stage === "queued" && c.ahead) return "queued, " + c.ahead + " ahead";
  return label;
}

function modeName(mode) {
  return mode === "watched" ? "Watched" : "Quick";
}

function building(c) {
  return c.state === "building" || c.state === "needs_transcript";
}

function thumb(video) {
  const poster = video.thumbnail && /^https?:\/\//.test(video.thumbnail) ? video.thumbnail : null;
  const film = video.source_kind === "film";
  if (!poster && (film || !/^[A-Za-z0-9_-]{11}$/.test(video.video_id || ""))) return null;
  const img = h("img", {
    class: film ? "thumb poster" : "thumb",
    src: poster || "https://i.ytimg.com/vi/" + video.video_id + "/mqdefault.jpg",
    alt: "",
    loading: "lazy",
  });
  img.addEventListener("error", () => img.remove());
  return img;
}

// ---- search ------------------------------------------------------------------------------

const KIND_NAME = { video: "video", cut: "cut prompt", frame: "frame", call: "model answer" };

function hitLink(hit) {
  const base = "#/studio/" + encodeURIComponent(hit.video_id);
  if (!hit.request_id) return base;
  const req = base + "/" + encodeURIComponent(hit.request_id);
  if (hit.kind === "call") return req + "/call/" + hit.call_id;
  return req;
}

function searchBox(onResults) {
  const input = h("input", { type: "search", placeholder: "Search videos, cut prompts, frame descriptions, model answers", maxlength: 200, "aria-label": "Search the studio" });
  const host = h("div", { class: "stack" });
  let timer = null;
  let ask = 0;
  async function run() {
    const q = input.value.trim();
    const mine = ++ask;
    if (!q) {
      mount(host);
      onResults(false);
      return;
    }
    let doc;
    try {
      doc = await api("/v1/studio/search", { query: { q } });
    } catch (err) {
      if (mine === ask) mount(host, note(errorText(err), "bad"));
      return;
    }
    if (mine !== ask) return;
    onResults(true);
    if (!doc.available) return mount(host, note("Search needs SQLite with FTS5 on the server.", "bad"));
    if (!doc.hits.length) return mount(host, empty("Nothing found for “" + q + "”."));
    mount(
      host,
      ...doc.hits.map((hit) =>
        h(
          "a",
          { class: "hit", href: hitLink(hit) },
          h("div", { class: "row" }, pill(KIND_NAME[hit.kind] || hit.kind, ""), h("strong", { class: "hit-title", text: hit.video_title || hit.title || hit.video_id }), hit.kind === "frame" ? h("small", { class: "muted", text: "at " + hit.at }) : null, hit.kind === "call" ? h("small", { class: "muted", text: hit.title }) : null),
          h("p", { class: "hit-snippet" }, ...highlight(hit.snippet)),
        ),
      ),
    );
  }
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => void run(), SEARCH_DELAY_MS);
  });
  return { box: h("div", { class: "stack" }, input, host), stop: () => clearTimeout(timer) };
}

// ---- the video list ----------------------------------------------------------------------

function videoRow(v) {
  const counts = [v.cuts + (v.cuts === 1 ? " cut" : " cuts"), v.building ? v.building + " building" : null, v.failed ? v.failed + " failed" : null].filter(Boolean).join(", ");
  return h(
    "a",
    { class: "cut video-row", href: "#/studio/" + encodeURIComponent(v.video_id) },
    h(
      "div",
      { class: "row nowrap" },
      thumb(v),
      h(
        "div",
        { class: "cut-text" },
        h("strong", { class: "cut-title", text: v.title || v.video_id }),
        h("small", { class: "muted", text: [v.channel, v.duration_s ? fmtDuration(v.duration_s) : null].filter(Boolean).join(" · ") }),
        h("small", { class: "muted", text: counts + " · " + fmtAgo(v.updated_at) }),
      ),
    ),
  );
}

async function home(view) {
  const list = h("div", { class: "stack" });
  const found = searchBox((searching) => {
    list.hidden = searching;
  });
  let stopped = false;
  async function load() {
    const doc = await api("/v1/studio/videos");
    if (stopped) return;
    mount(list, ...(doc.videos.length ? doc.videos.map(videoRow) : [empty("No cuts yet. Build one from a video on the TV or from the Cuts tab; its steps appear here.")]));
  }
  view.classList.add("studio-wide");
  mount(
    view,
    h("div", { class: "stack" }, h("h1", { class: "page-title", text: "Cut studio" }), note("Every cut of a video side by side, what the model saw and what it answered."), found.box, list),
  );
  await load();
  const stop = every(POLL_MS * 2, () => load().catch(() => {}));
  return () => {
    stopped = true;
    stop();
    found.stop();
    view.classList.remove("studio-wide");
  };
}

// ---- one video ---------------------------------------------------------------------------

function timelineCard(doc, selected, onSelect) {
  const duration = (doc.video.duration_s || 0) * 1000;
  const ticks = axisTicks(duration);
  const axis = h("div", { class: "tl-axis" }, ...ticks.map((t) => {
    const el = h("span", { class: "tl-tick", text: t.label });
    el.style.left = t.pct.toFixed(2) + "%";
    return el;
  }));
  const rows = doc.cuts.map((c) => {
    const track = h("div", { class: "tl-track" + (building(c) ? " building" : "") });
    for (const part of c.parts || []) {
      const bar = h("span", { class: "tl-kept", title: clock(part[0]) + " to " + clock(part[1]) });
      const box = barBox(part, duration || c.duration_ms);
      bar.style.left = box.left;
      bar.style.width = box.width;
      track.appendChild(bar);
    }
    const label = h("div", { class: "tl-label2" }, h("strong", { text: c.label }), h("small", { class: "muted", text: [modeName(c.mode), c.kept_s ? fmtDuration(c.kept_s) + " kept" : null, building(c) ? stageText(c) : null].filter(Boolean).join(" · ") }));
    return h("button", { type: "button", class: "tl-row2" + (c.request_id === selected ? " on" : ""), "aria-pressed": c.request_id === selected ? "true" : "false", onclick: () => onSelect(c.request_id) }, label, track);
  });
  return card("All cuts of this video", h("div", { class: "tl2" }, ...rows, h("div", { class: "tl-row2 axis-row" }, h("span"), axis)), note("Coloured bars are the parts each cut keeps. Select a cut to read how it was made.", "muted"));
}

function statsRow(c) {
  return h(
    "div",
    { class: "row" },
    pill(KIND_LABEL[c.state] || c.state, STATE_KIND[c.state] || ""),
    pill(modeName(c.mode), ""),
    c.cut_model ? pill("editor " + c.cut_model, "") : null,
    c.vision_model ? pill("vision " + c.vision_model, "") : null,
    c.kept_s ? pill(fmtDuration(c.kept_s) + " kept", "") : null,
    c.target_s ? pill("target " + fmtDuration(c.target_s), "") : null,
    c.calls ? pill(c.calls + (c.calls === 1 ? " call" : " calls"), "") : null,
    c.tokens ? pill(tokensText(c.tokens), "") : null,
    c.elapsed_ms ? pill(fmtDuration(c.elapsed_ms / 1000) + " in the model", "") : null,
  );
}

function cutCard(detail, reload) {
  const c = detail.cut;
  return card(
    c.label,
    statsRow(c),
    building(c) ? h("div", { class: "stack" }, h("small", { class: "muted", text: stageText(c) + (c.eta_s ? " · about " + fmtDuration(c.eta_s) + " left" : "") }), typeof c.progress === "number" ? progressBar(c.progress) : null) : null,
    c.error ? note(c.error, "bad") : null,
    c.summary ? note(c.summary) : null,
    h("div", { class: "field" }, h("span", { class: "label", text: c.source === "preset" ? "Preset instruction" : "Your description" }), h("pre", { class: "prompt", text: c.instruction || "" })),
    h(
      "div",
      { class: "row" },
      c.editable ? h("a", { class: "btn sec", href: c.editable }, "Edit the preset") : null,
      building(c)
        ? button(
            "Dismiss",
            async () => {
              try {
                await api("/v1/cut-requests/" + c.request_id, { method: "DELETE" });
                reload();
              } catch (err) {
                toast(errorText(err), "bad");
              }
            },
            { kind: "sec" },
          )
        : null,
    ),
  );
}

function sceneBlock(video, sha, scene) {
  const strip = h("div", { class: "frames" }, ...scene.frames.map((f) => (f.thumb && sha ? h("figure", { class: "frame" }, h("img", { src: FRAME_URL(video, sha, f.t_ms), alt: "Frame at " + clock(f.t_ms), loading: "lazy" }), h("figcaption", { text: clock(f.t_ms) })) : h("figure", { class: "frame none" }, h("div", { class: "frame-gap", text: "not kept" }), h("figcaption", { text: clock(f.t_ms) })))));
  const block = h(
    "div",
    { class: "scene", dataset: { at: String(scene.start_ms) } },
    strip,
    h(
      "div",
      { class: "scene-text" },
      h("div", { class: "row" }, h("strong", { text: clock(scene.start_ms) + " to " + clock(scene.end_ms) }), scene.kind ? pill(scene.kind, "") : null, scene.same_as_previous ? h("small", { class: "muted", text: "same as before" }) : null),
      h("p", { text: scene.description }),
      scene.on_screen_text ? h("small", { class: "muted", text: "On screen: " + scene.on_screen_text }) : null,
    ),
  );
  return block;
}

function framesCard(detail) {
  const c = detail.cut;
  if (!detail.frames.length) {
    return c.mode === "watched" ? card("What the picture model saw", note(building(c) ? "No scene is described yet." : "No scene descriptions are stored for this cut.", "muted")) : null;
  }
  const kept = detail.frames.reduce((n, s) => n + s.frames.filter((f) => f.thumb).length, 0);
  return card(
    "What the picture model saw",
    note(detail.frames.length + " scenes, " + kept + " frames kept. The model gets four frames of a scene as one picture and describes the scene, not each frame."),
    h("div", { class: "scenes" }, ...detail.frames.map((s) => sceneBlock(detail.video.video_id, detail.sha, s))),
  );
}

function messageBlock(m) {
  return h("div", { class: "msg" }, h("small", { class: "muted", text: m.role }), h("pre", { class: "prompt", text: m.content }));
}

function callBody(call) {
  const kids = [];
  if (call.error) kids.push(note(call.error, "bad"));
  kids.push(h("h3", { class: "call-h", text: "Prompt as sent" }), ...call.messages.map(messageBlock));
  if (call.reasoning) kids.push(h("h3", { class: "call-h", text: "Reasoning" }), h("pre", { class: "prompt", text: call.reasoning }));
  if (call.answer) kids.push(h("h3", { class: "call-h", text: "Answer" }), h("pre", { class: "prompt", text: call.answer }));
  if (call.parsed !== null && call.parsed !== undefined) kids.push(h("h3", { class: "call-h", text: "Parsed" }), h("pre", { class: "prompt", text: JSON.stringify(call.parsed, null, 2) }));
  else if (call.answer) kids.push(note("The answer is not JSON.", "muted"));
  return kids;
}

function callsCard(detail, state) {
  const calls = detail.calls;
  if (!calls.length) return card("Model calls", note(building(detail.cut) ? "No model call yet." : "No model call was kept for this cut (built before the studio, or older than the retention).", "muted"));
  const shown = state.showAll || calls.length <= CALLS_SHOWN ? calls : calls.slice(0, CALLS_SHOWN);
  const items = shown.map((c) => {
    const box = h("div", { class: "call-body" });
    const el = h(
      "details",
      { class: "call", id: "call-" + c.id },
      h(
        "summary",
        {},
        h("span", { class: "call-n", text: "#" + c.seq }),
        h("strong", { text: c.step || "Model call" }),
        h("small", { class: "muted", text: [c.alias, c.effort ? "effort " + c.effort : null, tokensText((c.prompt_tokens || 0) + (c.completion_tokens || 0)), c.elapsed_ms ? (c.elapsed_ms / 1000).toFixed(1) + " s" : null].filter(Boolean).join(" · ") }),
        c.error ? pill("failed", "bad") : null,
        c.has_reasoning ? pill("reasoning", "") : null,
      ),
      box,
    );
    async function fill() {
      const cached = state.calls.get(c.id);
      mount(box, h("p", { class: "muted", text: "Loading..." }));
      try {
        const full = cached || (await api("/v1/studio/calls/" + c.id));
        state.calls.set(c.id, full);
        mount(box, ...callBody(full));
      } catch (err) {
        mount(box, note(errorText(err), "bad"));
      }
    }
    el.addEventListener("toggle", () => {
      if (el.open) {
        state.open.add(c.id);
        void fill();
      } else state.open.delete(c.id);
    });
    if (state.open.has(c.id)) {
      el.open = true;
      void fill();
    }
    return el;
  });
  return card(
    "Model calls (" + calls.length + ")",
    note("Every request the build sent, in order. Open one to read the prompt exactly as the model got it (long transcript lines are cut out of the middle), its reasoning when the provider returns it, and its answer."),
    h("div", { class: "stack" }, ...items),
    calls.length > shown.length ? button("Show all " + calls.length, () => { state.showAll = true; state.again(); }, { kind: "sec" }) : null,
  );
}

async function video(view, videoId, requestId, extra) {
  const state = { open: new Set(), calls: new Map(), showAll: false, again: () => {} };
  if (extra && extra[0] === "call" && extra[1]) state.open.add(Number(extra[1]));
  const host = h("div", { class: "stack" });
  let stopped = false;
  let selected = requestId || null;
  let listDoc = null;
  let detail = null;
  let signature = "";
  const found = searchBox((searching) => {
    host.hidden = searching;
  });

  function select(id) {
    selected = id;
    state.open.clear();
    state.showAll = false;
    try {
      history.replaceState(null, "", "#/studio/" + encodeURIComponent(videoId) + "/" + encodeURIComponent(id));
    } catch {
      /* the address stays; the page still follows the choice */
    }
    void load(true);
  }

  async function load(force) {
    if (stopped) return;
    const doc = await api("/v1/studio/videos/" + encodeURIComponent(videoId));
    if (!selected && doc.cuts.length) selected = (doc.cuts.find((c) => c.state === "ready") || doc.cuts[0]).request_id;
    let next = null;
    if (selected && doc.cuts.some((c) => c.request_id === selected)) next = await api("/v1/studio/requests/" + encodeURIComponent(selected));
    else if (selected && doc.cuts.length) selected = doc.cuts[0].request_id;
    const sig = JSON.stringify([doc, next]);
    if (stopped || (!force && sig === signature)) return;
    signature = sig;
    listDoc = doc;
    detail = next;
    draw();
  }

  function draw() {
    const v = listDoc.video;
    const yt = v.source_kind === "film" ? null : youtubeHref(videoId);
    const head = card(
      null,
      h("div", { class: "row nowrap" }, thumb({ ...v, video_id: videoId }), h("div", { class: "cut-text" }, h("h1", { class: "page-title tight", text: v.title || videoId }), h("small", { class: "muted", text: [v.channel, v.duration_s ? fmtDuration(v.duration_s) : null, listDoc.cuts.length + (listDoc.cuts.length === 1 ? " cut" : " cuts")].filter(Boolean).join(" · ") }), yt ? h("a", { href: yt, target: "_blank", rel: "noopener noreferrer", text: "Open on YouTube" }) : null)),
    );
    const kids = [h("a", { class: "back back-icon", href: "#/studio" }, icon("back"), h("span", { text: "Cut studio" })), head, timelineCard(listDoc, selected, select)];
    if (detail) {
      kids.push(cutCard(detail, () => load(true)));
      const frames = framesCard(detail);
      if (frames) kids.push(frames);
      kids.push(callsCard(detail, state));
    }
    mount(host, ...kids);
    if (extra && extra[0] === "call" && extra[1] && state.scrolled !== "c" + extra[1]) {
      state.scrolled = "c" + extra[1];
      const el = document.getElementById("call-" + extra[1]);
      if (el && el.scrollIntoView) el.scrollIntoView({ block: "center" });
    }
  }
  state.again = () => {
    draw();
  };

  view.classList.add("studio-wide");
  mount(view, h("div", { class: "stack" }, found.box, host));
  await load(true);
  const stop = every(POLL_MS, () => load(false).catch(() => {}));
  return () => {
    stopped = true;
    stop();
    found.stop();
    view.classList.remove("studio-wide");
  };
}

export async function render(view, { rest }) {
  if (rest && rest[0]) return video(view, rest[0], rest[1], rest.slice(2));
  return home(view);
}
