// The research document as an article. Markdown is parsed into DOM nodes and text only (no markup from the model):
// ## headings, paragraphs, lists, tables, blockquotes, pictures from the backend's proxy route, **bold**, *italic*,
// `code`, and [n] citations as small superscript chips that scroll to the numbered Sources section.

import { h, icon } from "../dom.js";
import { externalHref, initials, isProxyImage } from "./logic.js";
import { inline } from "./markdown.js";

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d{1,2}[.)]\s+(.*)$/;
const HEADING = /^(#{1,6})\s+(.*)$/;
const PICTURE = /^!\[([^\]\n]*)\]\(([^)\s]+)\)\s*$/;
const TABLE_ROW = /^\s*\|(.*)\|\s*$/;
const TABLE_RULE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const QUOTE = /^\s*>\s?(.*)$/;

export const sourceId = (n) => "src-" + n;

function cells(line) {
  return TABLE_ROW.exec(line)[1].split("|").map((c) => c.trim());
}

// `ctx.cite(n, item)` builds a citation node; `ctx.links` are the answer's sources.
export function renderArticle(markdown, ctx) {
  const nodes = [];
  const lines = String(markdown || "").split("\n");
  const links = ctx.links || [];
  const text = (value) => inline(value, links, ctx.cite);
  let paragraph = [];
  let list = null;
  let quote = [];
  const flushParagraph = () => {
    if (paragraph.length) nodes.push(h("p", null, text(paragraph.join(" "))));
    paragraph = [];
  };
  const flushList = () => {
    if (list) nodes.push(h(list.tag, null, list.items.map((item) => h("li", null, text(item)))));
    list = null;
  };
  const flushQuote = () => {
    if (quote.length) nodes.push(h("blockquote", null, h("p", null, text(quote.join(" ")))));
    quote = [];
  };
  const flushAll = () => {
    flushParagraph();
    flushList();
    flushQuote();
  };
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trimEnd();
    const picture = PICTURE.exec(line.trim());
    const heading = HEADING.exec(line);
    const bullet = BULLET.exec(line);
    const numbered = bullet ? null : NUMBERED.exec(line);
    const quoted = QUOTE.exec(line);
    if (!line.trim()) {
      flushAll();
    } else if (TABLE_ROW.test(line) && i + 1 < lines.length && TABLE_RULE.test(lines[i + 1])) {
      flushAll();
      const head = cells(line);
      const rows = [];
      i += 2;
      while (i < lines.length && TABLE_ROW.test(lines[i])) {
        rows.push(cells(lines[i]));
        i += 1;
      }
      i -= 1;
      const hasHead = head.some((c) => c);
      nodes.push(
        h(
          "div",
          { class: "table-wrap" },
          h(
            "table",
            null,
            hasHead ? h("thead", null, h("tr", null, head.map((c) => h("th", null, text(c))))) : null,
            h("tbody", null, rows.map((r) => h("tr", null, head.map((_, k) => h("td", null, text(r[k] || "")))))),
          ),
        ),
      );
    } else if (picture) {
      flushAll();
      const [, caption, url] = picture;
      if (isProxyImage(url)) {
        nodes.push(
          h(
            "figure",
            { class: "art-figure" },
            h("img", { src: url, alt: caption, loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" }),
            caption ? h("figcaption", { text: caption }) : null,
          ),
        );
      }
    } else if (heading) {
      flushAll();
      nodes.push(h(heading[1].length >= 3 ? "h3" : "h2", null, text(heading[2])));
    } else if (bullet || numbered) {
      flushParagraph();
      flushQuote();
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tag !== tag) {
        flushList();
        list = { tag, items: [] };
      }
      list.items.push((bullet || numbered)[1]);
    } else if (quoted) {
      flushParagraph();
      flushList();
      quote.push(quoted[1]);
    } else {
      flushList();
      flushQuote();
      paragraph.push(line.trim());
    }
  }
  flushAll();
  return nodes;
}

// The answer page in reading order: the answer, its follow-ups and controls, then the Sources last. Missing parts are null.
export function answerPageSections({ bar, heroBox, meta, player, held, body, followUp, sources }) {
  return [bar, heroBox, meta, player, held, body, followUp, sources];
}

// The sources as a numbered list; the favicon is not offered by the backend, so each gets the site's initial.
export function renderSources(links) {
  if (!links.length) return null;
  return h(
    "section",
    { class: "art-sources" },
    h("h2", { text: "Sources" }),
    h(
      "ol",
      null,
      links.map((item, index) => {
        const href = externalHref(item.url);
        const body = [
          h("span", { class: "fav", "aria-hidden": "true", text: initials(item.site) }),
          h("span", { class: "src-text" }, h("strong", { text: item.title }), h("span", { class: "muted", text: item.site || "" })),
          href ? icon("external") : null,
        ];
        return h(
          "li",
          { id: sourceId(index + 1) },
          href ? h("a", { class: "src", href, target: "_blank", rel: "noopener noreferrer" }, body) : h("span", { class: "src" }, body),
        );
      }),
    ),
  );
}

// Every distinct picture of the answer that the article does not already show inline or as the hero.
export function galleryImages(answer, shown = []) {
  const seen = new Set(shown);
  const out = [];
  const add = (url, caption) => {
    if (isProxyImage(url) && !seen.has(url)) {
      seen.add(url);
      out.push({ url, caption: caption || "" });
    }
  };
  for (const block of (answer && answer.blocks) || []) {
    if (block.type === "image") add(block.url, block.caption);
    else if (block.type === "card") add(block.image, block.title);
  }
  return out;
}

export function inlineImages(markdown) {
  return [...String(markdown || "").matchAll(/!\[[^\]\n]*\]\(([^)\s]+)\)/g)].map((m) => m[1]);
}

export function renderGallery(images) {
  if (!images.length) return null;
  return h(
    "section",
    { class: "art-gallery" },
    h("h2", { text: "Pictures" }),
    h(
      "div",
      { class: "gallery-strip" },
      images.map((img) =>
        h("figure", null, h("img", { src: img.url, alt: img.caption, loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" }), img.caption ? h("figcaption", { text: img.caption }) : null),
      ),
    ),
  );
}
