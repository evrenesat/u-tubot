import { api } from "../api.js";
import { h, mount, youtubeHref } from "../dom.js";
import { card, empty, every, fmtAgo, fmtDuration, note, pill, progressBar } from "../components.js";

const GROUPS = [
  ["waiting", "Waiting", "Nothing is waiting."],
  ["processing", "Processing", "Nothing is running."],
  ["ready", "Ready", "Nothing is ready."],
];
const STATE_KIND = { waiting: "warn", processing: "ok", ready: "ok" };
const RESULTS = [
  ["summary", "Summary"],
  ["captions", "Captions"],
  ["cuts", "Cut"],
  ["research", "Research"],
];

function thumbnail(item) {
  const fromYoutube = youtubeHref(item.video_id) ? "https://i.ytimg.com/vi/" + item.video_id + "/mqdefault.jpg" : null;
  const src = /^https:\/\/i\.ytimg\.com\//.test(item.thumbnail || "") ? item.thumbnail : fromYoutube;
  if (!src) return null;
  const img = h("img", { class: "thumb", src, alt: "", loading: "lazy" });
  img.addEventListener("error", () => img.remove());
  return img;
}

function itemHeadline(item) {
  const href = youtubeHref(item.video_id);
  const title = item.title || item.video_id;
  return href
    ? h("a", { class: "job-title", href, target: "_blank", rel: "noopener noreferrer", text: title })
    : h("strong", { class: "job-title", text: title });
}

function itemRow(item) {
  const results = item.state === "ready" ? RESULTS.filter(([key]) => item[key]).map(([, label]) => label) : [];
  const progress = item.state === "processing" ? progressBar(item.progress) : null;
  return h(
    "div",
    { class: "cut" },
    h(
      "div",
      { class: "row nowrap" },
      thumbnail(item),
      h(
        "div",
        { class: "cut-text" },
        itemHeadline(item),
        h("small", { class: "muted", text: [item.duration_s ? fmtDuration(item.duration_s) : null, "updated " + fmtAgo(item.updated_at)].filter(Boolean).join(" · ") }),
      ),
    ),
    h(
      "div",
      { class: "row between nowrap" },
      pill(item.state, STATE_KIND[item.state] || ""),
      item.state === "processing" && item.progress ? h("small", { class: "muted", text: Math.round(item.progress * 100) + "%" }) : null,
      results.length ? h("div", { class: "row" }, ...results.map((label) => pill(label, "ok"))) : null,
    ),
    progress,
  );
}

function groupCard(state, title, blank, videos) {
  return card(title, videos.length ? videos.map(itemRow) : empty(blank));
}

// The three groups the backend always returns (ai/CONTRACT.md, GET /v1/shelf): waiting first,
// then the work that is running, then the results that are ready to open.
export async function render(view) {
  const host = h("div", { class: "stack" });

  async function load() {
    const { groups } = await api("/v1/shelf", { query: { limit: 50 } });
    const byState = new Map((groups || []).map((group) => [group.state, group.videos || []]));
    mount(
      host,
      h("h1", { class: "page-title", text: "Later" }),
      note("Where the videos you asked about stand. A ready summary, transcript or cut opens from the TV; the work itself is unchanged."),
      GROUPS.map(([state, title, blank]) => groupCard(state, title, blank, byState.get(state) || [])),
    );
  }

  mount(view, host);
  await load();
  return every(5000, () => load().catch(() => {}));
}
