// A small, safe Markdown renderer: paragraphs, lists, **bold**, *italic*, `code`, [text](https://link) and [n]
// citations. Everything is built with DOM nodes and text, never as markup, so model text cannot inject HTML.

import { h } from "../dom.js";
import { externalHref } from "./logic.js";

const INLINE = /\*\*([^*]+)\*\*|(?<![\w*])\*([^*\n]+)\*(?![\w*])|`([^`]+)`|\[([^\]\n]+)\]\(([^)\s]+)\)|\[(\d{1,3})\]/g;

const trimmed = (url) => String(url).replace(/\/+$/, "");

// A Markdown link is a link only when its address is one of the answer's sources; anything else stays plain text.
function listedHref(url, links) {
  const href = externalHref(url);
  if (!href) return null;
  return links.some((item) => item && externalHref(item.url) && trimmed(externalHref(item.url)) === trimmed(href)) ? href : null;
}

// `cite(number, item)` may build the node of a [n] citation (the document view makes superscript chips).
export function inline(text, links = [], cite = null) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1] !== undefined) out.push(h("strong", { text: m[1] }));
    else if (m[2] !== undefined) out.push(h("em", { text: m[2] }));
    else if (m[3] !== undefined) out.push(h("code", { text: m[3] }));
    else if (m[4] !== undefined) {
      const href = listedHref(m[5], links);
      out.push(href ? h("a", { href, target: "_blank", rel: "noopener noreferrer", text: m[4] }) : m[4]);
    } else {
      const item = links[Number(m[6]) - 1];
      const href = item ? externalHref(item.url) : null;
      out.push(
        cite && item
          ? cite(Number(m[6]), item)
          : href
          ? h("a", { class: "cite", href, target: "_blank", rel: "noopener noreferrer", "aria-label": "Source " + m[6], text: m[6] })
          : h("span", { class: "cite dead", text: m[6] }),
      );
    }
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d{1,2}[.)]\s+(.*)$/;
const HEADING = /^#{1,4}\s+(.*)$/;

export function renderMarkdown(markdown, links = []) {
  const nodes = [];
  let paragraph = [];
  let list = null;
  const flushParagraph = () => {
    if (paragraph.length) nodes.push(h("p", null, inline(paragraph.join(" "), links)));
    paragraph = [];
  };
  const flushList = () => {
    if (list) nodes.push(h(list.tag, null, list.items.map((item) => h("li", null, inline(item, links)))));
    list = null;
  };
  for (const raw of String(markdown || "").split("\n")) {
    const line = raw.trimEnd();
    const bullet = BULLET.exec(line);
    const numbered = bullet ? null : NUMBERED.exec(line);
    const heading = HEADING.exec(line);
    if (!line.trim()) {
      flushParagraph();
      flushList();
    } else if (bullet || numbered) {
      flushParagraph();
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tag !== tag) {
        flushList();
        list = { tag, items: [] };
      }
      list.items.push((bullet || numbered)[1]);
    } else if (heading) {
      flushParagraph();
      flushList();
      nodes.push(h("h4", null, inline(heading[1], links)));
    } else {
      flushList();
      paragraph.push(line.trim());
    }
  }
  flushParagraph();
  flushList();
  return nodes;
}
