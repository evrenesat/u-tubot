// Draws a normalised briefing into a fixed 1920x1080 stage: one <section> per page, only the current one shown.
// Every node is made with createElement and set with textContent; model text never becomes markup. A media slot
// with no usable asset falls back to typography, so a page is never empty.

import { assetOf } from "./model.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null && text !== "") node.textContent = text;
  return node;
}

function paragraphs(value) {
  return String(value || "")
    .split(/\n\s*\n/)
    .map((part) => part.trim())
    .filter(Boolean);
}

function heading(text, level = 2) {
  return el(`h${level}`, "heading", text);
}

function picture(slot, base, className) {
  const asset = assetOf(slot, base);
  if (!asset) return null;
  const frame = el("figure", `pic ${className || ""}`.trim());
  const img = document.createElement("img");
  img.alt = asset.alt;
  img.src = asset.href;
  img.decoding = "async";
  frame.appendChild(img);
  const credit = asset.origin === "generated" ? "Illustration (AI-generated)" : asset.credit;
  if (credit) frame.appendChild(el("figcaption", "credit", credit));
  return frame;
}

function typographic(label, text) {
  const block = el("div", "typo");
  block.appendChild(el("span", "typo-label", label));
  block.appendChild(el("p", "typo-text", text));
  return block;
}

function column(text) {
  const wrap = el("div", "columns");
  for (const part of paragraphs(text)) wrap.appendChild(el("p", "body", part));
  return wrap;
}

function pageOf(page, index, total) {
  const section = el("section", `page p-${page.type}`);
  section.dataset.type = page.type;
  section.dataset.index = String(index);
  section.setAttribute("aria-label", `Page ${index + 1} of ${total}`);
  return section;
}

const BUILD = {
  cover(page, base) {
    const section = el("div", "cover-body");
    const text = el("div", "cover-text");
    text.appendChild(el("p", "kicker", page.kicker || ""));
    text.appendChild(el("h1", "display", page.heading || ""));
    if (page.text) text.appendChild(el("p", "standfirst", page.text));
    section.appendChild(text);
    const pic = picture(page.slot, base, "cover-pic");
    if (pic) section.appendChild(pic);
    return section;
  },
  text(page) {
    const section = el("div", "text-body");
    section.appendChild(heading(page.heading));
    if (page.pull) section.appendChild(el("p", "pull", page.pull));
    section.appendChild(column(page.text));
    return section;
  },
  quote(page) {
    const section = el("div", "quote-body");
    section.appendChild(el("p", "quote", page.text));
    if (page.credit) section.appendChild(el("p", "quote-credit", `— ${page.credit}`));
    return section;
  },
  image(page, base) {
    const section = el("div", "image-body");
    const pic = picture(page.slot, base, "full");
    if (pic) {
      section.appendChild(pic);
      section.appendChild(el("div", "caption", [page.heading, page.text].filter(Boolean).join(" · ")));
    } else {
      section.appendChild(typographic(page.heading || "", page.text || ""));
    }
    return section;
  },
  gallery(page, base) {
    const section = el("div", "gallery-body");
    section.appendChild(heading(page.heading));
    const grid = el("div", "grid");
    const slots = Array.isArray(page.slots) ? page.slots.slice(0, 6) : [];
    for (const [i, slot] of slots.entries()) {
      const pic = picture(slot, base, "tile");
      grid.appendChild(pic || typographic(String(i + 1), (slot && slot.query) || ""));
    }
    section.appendChild(grid);
    return section;
  },
  numbers(page) {
    const section = el("div", "numbers-body");
    section.appendChild(heading(page.heading));
    const row = el("div", "figures");
    for (const item of (Array.isArray(page.items) ? page.items : []).slice(0, 4)) {
      const figure = el("div", "figure");
      figure.appendChild(el("p", "figure-value", item.value));
      figure.appendChild(el("p", "figure-label", item.label));
      row.appendChild(figure);
    }
    section.appendChild(row);
    return section;
  },
  timeline(page) {
    const section = el("div", "timeline-body");
    section.appendChild(heading(page.heading));
    const list = el("ol", "steps");
    for (const item of (Array.isArray(page.items) ? page.items : []).slice(0, 7)) {
      const step = el("li", "step");
      step.appendChild(el("span", "when", item.when));
      step.appendChild(el("span", "event", item.text));
      list.appendChild(step);
    }
    section.appendChild(list);
    return section;
  },
  video(page) {
    const section = el("div", "video-body");
    section.appendChild(heading(page.heading));
    const clip = el("div", "clip");
    clip.appendChild(el("p", "clip-title", (page.video && page.video.title) || "Clip"));
    clip.appendChild(el("p", "clip-note", "Plays in the TV player"));
    section.appendChild(clip);
    if (page.text) section.appendChild(el("p", "body", page.text));
    return section;
  },
  related(page) {
    const section = el("div", "related-body");
    section.appendChild(heading(page.heading));
    const list = el("ul", "related");
    for (const item of (Array.isArray(page.items) ? page.items : []).slice(0, 6)) {
      const row = el("li", "related-item");
      row.appendChild(el("span", "kind", item.kind || ""));
      row.appendChild(el("span", "related-title", item.title || ""));
      list.appendChild(row);
    }
    section.appendChild(list);
    return section;
  },
  sources(page) {
    const section = el("div", "sources-body");
    section.appendChild(heading(page.heading));
    const list = el("ol", "sources");
    for (const item of (Array.isArray(page.items) ? page.items : []).slice(0, 12)) {
      const row = el("li", "source");
      row.appendChild(el("span", "source-title", item.title || ""));
      if (item.note) row.appendChild(el("span", "source-note", item.note));
      list.appendChild(row);
    }
    section.appendChild(list);
    return section;
  },
};

export function renderPages(stage, briefing, base) {
  stage.textContent = "";
  const total = briefing.pages.length;
  const sections = briefing.pages.map((page, index) => {
    const section = pageOf(page, index, total);
    section.appendChild(el("p", "folio", `${index + 1} / ${total}`));
    section.appendChild(BUILD[page.type](page, base));
    stage.appendChild(section);
    return section;
  });
  return sections;
}
