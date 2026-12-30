// Research in the web UI: the sessions (one per video, per film or per day of other questions), each with its entries
// in order. An entry shows its question, mode, time, the About line, the answer as the phone shows it, the sources and
// its steps (collapsed). "Copy as Markdown" and "Download .md" use GET /v1/me/research/sessions/{id}.md, the same text
// the server writes (ai/CONTRACT.md, "Research as Markdown").

import { api } from "../api.js";
import { h, icon, mount, youtubeHref } from "../dom.js";
import { button, card, empty, errorText, fmtAgo, note, pill, toast } from "../components.js";
import { galleryImages, inlineImages, renderArticle, renderGallery, renderSources, sourceId } from "../phone/article.js";
import { linksOf, renderBlocks } from "../phone/blocks.js";
import { aboutLine } from "../phone/onset.js";
import { DEFAULT_QUESTION, hasSpoiler, plural, stepLabel } from "../phone/logic.js";

const PAGE = 20;
const SEARCH_MAX = 200;
const STATUS_KIND = { done: "ok", failed: "bad", cancelled: "warn" };
const STATUS_LABEL = { done: "Answered", failed: "Failed", cancelled: "Cancelled", queued: "Queued", working: "Working" };
const FLASH_MS = 1600;
const SUBJECT = { video: "Video", film: "Film", other: "Other questions" };

export function sessionHash(id) {
  return "#/research/" + encodeURIComponent(id);
}

function sessionRow(item) {
  const thumb = /^https:\/\/i\.ytimg\.com\//.test(item.thumbnail || "") ? item.thumbnail : null;
  const img = thumb ? h("img", { class: "thumb", src: thumb, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null;
  if (img) img.addEventListener("error", () => img.remove());
  return h(
    "a",
    { class: "job research-row", href: sessionHash(item.id) },
    h(
      "div",
      { class: "row nowrap" },
      img,
      h(
        "div",
        { class: "cut-text" },
        h("strong", { class: "job-title", text: item.title || SUBJECT[item.subject_kind] || "Research" }),
        h("small", { class: "muted", text: [SUBJECT[item.subject_kind] || "", plural(item.count, "question", "questions"), "updated " + fmtAgo(item.updated_at)].filter(Boolean).join(" · ") }),
        item.last_question ? h("small", { class: "muted", text: "Last: " + item.last_question }) : null,
      ),
    ),
  );
}

function fileName(title) {
  const base = String(title || "research").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  return (base || "research") + ".md";
}

async function markdownOf(id) {
  const res = await fetch("/v1/me/research/sessions/" + encodeURIComponent(id) + ".md", { credentials: "same-origin", cache: "no-store" });
  if (!res.ok) throw new Error("The Markdown could not be made (HTTP " + res.status + ")");
  return res.text();
}

function saveFile(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function copyText(text) {
  if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error("This browser cannot copy here");
  await navigator.clipboard.writeText(text);
}

function exportBar(id, title) {
  let pending = null;
  const markdown = () => {
    if (!pending) {
      pending = markdownOf(id).catch((err) => {
        pending = null;
        throw err;
      });
    }
    return pending;
  };
  return h(
    "div",
    { class: "row" },
    button(
      "Copy as Markdown",
      async () => {
        const text = await markdown();
        try {
          await copyText(text);
          toast("Copied as Markdown");
        } catch {
          saveFile(fileName(title), text);
          toast("Copying is not allowed here; the Markdown file was downloaded instead.", "warn");
        }
      },
      { kind: "sec" },
    ),
    button(
      "Download .md",
      async () => {
        saveFile(fileName(title), await markdown());
      },
      { kind: "sec" },
    ),
  );
}

function stepsOf(steps) {
  if (!steps || !steps.length) return null;
  return h(
    "details",
    { class: "research-steps" },
    h("summary", { text: "Steps (" + steps.length + ")" }),
    h(
      "ol",
      { class: "steps" },
      steps.map((s) => h("li", { class: "step" }, h("span", { class: "kind", text: stepLabel(s.kind) }), h("span", { text: s.text }))),
    ),
  );
}

function findById(root, id) {
  if (!root) return null;
  if (root.querySelector) return root.querySelector("#" + id);
  const stack = [...(root.children || [])];
  while (stack.length) {
    const node = stack.shift();
    if (node.attributes && node.attributes.id === id) return node;
    stack.push(...(node.children || []));
  }
  return null;
}

function closestDetails(el) {
  let node = el;
  while (node) {
    if (node.tagName === "DETAILS") return node;
    node = node.parentElement || node._parent || null;
  }
  return null;
}

function scrollToSource(root, n) {
  const el = findById(root, sourceId(n));
  if (!el) return;
  const box = closestDetails(el);
  if (box) box.open = true;
  if (el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("flash");
  setTimeout(() => el.classList.remove("flash"), FLASH_MS);
}

function citeChip(root) {
  return (n) => {
    const go = (event) => {
      event.preventDefault();
      scrollToSource(root, n);
    };
    return h("sup", { class: "cite-sup" }, h("a", { class: "cite", role: "button", tabindex: "0", "aria-label": "Source " + n, text: String(n), onclick: go, onkeydown: (e) => (e.key === "Enter" || e.key === " " ? go(e) : null) }));
  };
}

// The answer as the phone shows it: the article when there is one, else the answer blocks.
function answerOf(answer, question) {
  const links = linksOf(answer.blocks);
  const doc = answer.document;
  if (doc && doc.markdown) {
    const shown = [doc.hero_image, ...inlineImages(doc.markdown)];
    const box = h("div", { class: "research-answer" });
    mount(
      box,
      doc.hero_image ? h("img", { class: "research-hero", src: doc.hero_image, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null,
      h("h3", { text: doc.title || question }),
      doc.subtitle ? h("p", { class: "muted", text: doc.subtitle }) : null,
      h("div", { class: "doc-body" }, renderArticle(doc.markdown, { links, cite: citeChip(box) })),
      renderGallery(galleryImages(answer, shown)),
      hasSpoiler(answer) ? h("div", { class: "blocks" }, renderBlocks(answer.blocks.filter((b) => b.type === "spoiler"), { links })) : null,
      renderSources(links),
    );
    return box;
  }
  return h("div", { class: "research-answer" }, renderBlocks(answer.blocks, { links }));
}

function entryCard(entry, index) {
  const status = entry.status;
  const line = aboutLine(entry.about);
  return card(
    null,
    h(
      "div",
      { class: "row between nowrap" },
      h("small", { class: "muted", text: "#" + (index + 1) + " · " + new Date(entry.created_at * 1000).toLocaleString() }),
      pill(STATUS_LABEL[status] || status, STATUS_KIND[status] || ""),
    ),
    h("h3", { class: "research-q", text: entry.question || DEFAULT_QUESTION }),
    h("p", { class: "muted", text: "Mode: " + entry.mode + (entry.mode_reason && entry.mode_reason !== "default" ? " (" + entry.mode_reason + ")" : "") }),
    line ? note(line) : null,
    status === "failed" ? note(entry.error || "The research could not be completed.", "bad") : null,
    status === "done" && entry.answer ? answerOf(entry.answer, entry.question) : null,
    status !== "done" && status !== "failed" && status !== "cancelled" ? note("Still working.") : null,
    stepsOf(entry.steps),
  );
}

// The session's tree as a list, depth first, so follow-ups come right after the question they follow.
function flatten(nodes, depth = 0, out = []) {
  for (const node of nodes || []) {
    out.push({ node, depth });
    flatten(node.children, depth + 1, out);
  }
  return out;
}

export async function render(view, { rest }) {
  const host = h("div", { class: "stack" });
  if (rest && rest[0]) return renderSession(view, host, rest[0]);
  return renderList(view, host);
}

async function renderList(view, host) {
  let query = "";
  let before = null;
  let items = [];
  let hasMore = false;
  const search = h("input", { type: "search", placeholder: "Search questions", maxlength: SEARCH_MAX, "aria-label": "Search questions", value: "" });

  async function load(reset) {
    const params = { limit: PAGE };
    if (query) params.q = query;
    if (!reset && before) params.before = before;
    const page = await api("/v1/me/research/sessions", { query: params });
    items = reset ? page.items : items.concat(page.items);
    before = page.next;
    hasMore = !!page.next;
    draw();
  }

  function draw() {
    const list = items.length ? items.map(sessionRow) : empty(query ? "No question matches \"" + query + "\"." : "No research yet. Ask a question on the phone page.");
    mount(
      host,
      h("h1", { class: "page-title", text: "Research" }),
      note("Every question asked about a video, a film or the day's other questions, with its answer and sources. Newest first."),
      card(
        "Sessions",
        h(
          "div",
          { class: "row nowrap" },
          search,
          button("Search", () => {
            query = search.value.trim();
            before = null;
            return load(true);
          }, { kind: "sec" }),
        ),
        list,
      ),
      hasMore ? button("Older sessions", () => load(false), { kind: "sec", full: true }) : null,
    );
  }

  search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      query = search.value.trim();
      before = null;
      load(true).catch((err) => toast(errorText(err), "bad"));
    }
  });
  mount(view, host);
  await load(true);
  return () => {};
}

async function renderSession(view, host, id) {
  mount(view, host);
  mount(host, h("p", { class: "muted", text: "Loading" }));
  const data = await api("/v1/me/research/sessions/" + encodeURIComponent(id));
  const entries = await Promise.all(
    flatten(data.tasks).map(async ({ node, depth }) => ({ depth, full: await api("/v1/me/research/" + encodeURIComponent(node.id)) })),
  );
  const video = data.subject_kind === "video" ? youtubeHref(data.subject_id) : null;
  mount(
    host,
    h("p", null, h("a", { href: "#/research", class: "btn sec" }, icon("back"), h("span", { text: "All research" }))),
    h("h1", { class: "page-title", text: data.title || "Research" }),
    h(
      "p",
      { class: "muted" },
      [SUBJECT[data.subject_kind], plural(data.count, "question", "questions"), "updated " + fmtAgo(data.updated_at)].filter(Boolean).join(" · "),
      video ? h("span", null, " · ", h("a", { href: video, target: "_blank", rel: "noopener noreferrer", text: "Open on YouTube" })) : null,
    ),
    card("Markdown", note("The whole session as one Markdown file: the questions, the About lines, the answers, the sources, and the pictures as links."), exportBar(id, data.title)),
    entries.length
      ? entries.map(({ depth, full }, i) => h("div", { class: "research-entry", "data-depth": String(Math.min(depth, 4)) }, entryCard(full, i)))
      : empty("No questions in this session."),
  );
  return () => {};
}
