// The answer blocks as DOM. Text goes in through text nodes only; pictures only from the backend's proxy route;
// outside links only as http(s) with rel="noopener noreferrer".

import { h, icon } from "../dom.js";
import { SPOILER_HIDE, SPOILER_SHOW, externalHref, isFrameRoute, isProxyImage, youtubeUrl } from "./logic.js";
import { renderMarkdown } from "./markdown.js";

function picture(url, alt, cls) {
  if (!isProxyImage(url)) return null;
  return h("img", { class: cls, src: url, alt: alt || "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" });
}

function outside(url, label, cls = "ext") {
  const href = externalHref(url);
  return href ? h("a", { class: cls, href, target: "_blank", rel: "noopener noreferrer" }, label, icon("external")) : null;
}

// A spoiler is hidden until tapped: the box says so, its warning line shows, the text is blurred; a tap shows it, a tap again hides it.
export function spoilerBox(b, ctx) {
  const body = h("div", { class: "spoiler-body", "aria-hidden": "true" }, renderMarkdown(b.markdown, ctx.links));
  const label = h("span", { class: "spoiler-label", text: SPOILER_SHOW });
  const head = h("button", { class: "spoiler-head", type: "button", "aria-expanded": "false" }, label, h("span", { class: "spoiler-warning", text: b.warning }));
  const box = h("section", { class: "blk spoiler" }, head, body);
  head.addEventListener("click", () => {
    const open = !box.classList.contains("open");
    if (open) box.classList.add("open");
    else box.classList.remove("open");
    head.setAttribute("aria-expanded", String(open));
    body.setAttribute("aria-hidden", String(!open));
    label.textContent = open ? SPOILER_HIDE : SPOILER_SHOW;
  });
  return box;
}

const RENDER = {
  spoiler: (b, ctx) => spoilerBox(b, ctx),
  text: (b, ctx) => h("section", { class: "blk text" }, renderMarkdown(b.markdown, ctx.links)),
  heading: (b) => h("h3", { class: "blk heading", text: b.text }),
  image: (b) => {
    const img = picture(b.url, b.caption, "fig");
    if (!img) return null;
    return h(
      "figure",
      { class: "blk figure" },
      img,
      b.caption || b.source_url ? h("figcaption", null, b.caption, " ", b.source_url ? outside(b.source_url, "source") : null) : null,
    );
  },
  card: (b) => {
    const img = picture(b.image, b.title, "hero");
    const facts = (b.facts || []).map(([k, v]) => h("div", { class: "fact" }, h("dt", { text: k }), h("dd", { text: v })));
    return h(
      "section",
      { class: "blk card" + (img ? " with-image" : "") },
      img,
      h(
        "div",
        { class: "card-body" },
        h("h3", { text: b.title }),
        b.subtitle ? h("p", { class: "sub", text: b.subtitle }) : null,
        facts.length ? h("dl", { class: "facts" }, facts) : null,
        b.url ? outside(b.url, "Open") : null,
      ),
    );
  },
  cast_compare: (b) => {
    const frame = isFrameRoute(b.frame) ? h("img", { class: "fig", src: b.frame, alt: b.title || "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" }) : null;
    const people = (b.people || []).map((p) => {
      const img = picture(p.image, p.name, "cast-photo");
      return h(
        "li",
        { class: "cast-person" + (img ? "" : " no-photo") },
        img,
        h("span", { class: "cast-name", text: p.name }),
        p.character ? h("span", { class: "cast-role", text: p.character }) : null,
        p.credit ? h("span", { class: "cast-credit", text: p.credit }) : null,
      );
    });
    return h(
      "section",
      { class: "blk cast-compare" },
      frame ? h("figure", { class: "cast-frame" }, frame, h("figcaption", { text: b.title || "On screen" })) : null,
      h("h4", { text: "Credited cast" }),
      people.length ? h("ul", { class: "cast-row" }, people) : null,
    );
  },
  links: (b) =>
    h(
      "details",
      { class: "blk sources" },
      h("summary", { text: "Sources (" + b.items.length + ")" }),
      h(
        "ol",
        { class: "chips" },
        b.items.map((item) => {
          const href = externalHref(item.url);
          const body = [h("span", { class: "chip-title", text: item.title }), h("span", { class: "chip-site", text: item.site || "" })];
          return h("li", null, href ? h("a", { class: "chip", href, target: "_blank", rel: "noopener noreferrer" }, body) : h("span", { class: "chip" }, body));
        }),
      ),
    ),
  video: (b) => {
    const href = youtubeUrl(b.youtube_id, b.start_s);
    const thumb = href ? "https://i.ytimg.com/vi/" + b.youtube_id + "/mqdefault.jpg" : null;
    const inner = [
      thumb ? h("img", { class: "fig", src: thumb, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null,
      h("span", { class: "play" }, icon("play")),
      h("span", { class: "vtitle", text: b.title || "Open on YouTube" }),
    ];
    return h("section", { class: "blk video" }, href ? h("a", { class: "vlink", href, target: "_blank", rel: "noopener noreferrer" }, inner) : inner);
  },
  timeline: (b) =>
    h("ol", { class: "blk timeline" }, b.items.map((i) => h("li", null, h("span", { class: "t", text: i.t }), h("span", { text: i.label })))),
  quote: (b) =>
    h("blockquote", { class: "blk quote" }, h("p", { text: b.text }), b.source_url ? outside(b.source_url, "source") : null),
  table: (b) =>
    h(
      "div",
      { class: "blk table-wrap" },
      h(
        "table",
        null,
        h("thead", null, h("tr", null, b.columns.map((c) => h("th", { text: c })))),
        h("tbody", null, b.rows.map((r) => h("tr", null, r.map((cell) => h("td", { text: cell }))))),
      ),
    ),
};

export function renderBlock(block, ctx) {
  const make = RENDER[block && block.type];
  return make ? make(block, ctx) : null;
}

// Consecutive images become one horizontal strip.
export function renderBlocks(blocks, ctx) {
  const out = [];
  let strip = null;
  for (const block of blocks || []) {
    if (block.type === "image") {
      const node = renderBlock(block, ctx);
      if (!node) continue;
      if (!strip) {
        strip = h("div", { class: "blk strip-images" });
        out.push(strip);
      }
      strip.appendChild(node);
      continue;
    }
    strip = null;
    const node = renderBlock(block, ctx);
    if (node) out.push(node);
  }
  return out;
}

export function linksOf(blocks) {
  const block = (blocks || []).find((b) => b.type === "links");
  return block ? block.items : [];
}
