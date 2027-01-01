// The briefing model: which page types exist, and how a briefing JSON is read before the template draws it.
// Pure functions only (no DOM), so the node tests can check them. Model text is never markup: the renderer
// sets text nodes, and every picture address must resolve to this origin or it is dropped.

export const PAGE_TYPES = Object.freeze([
  "cover",
  "text",
  "quote",
  "image",
  "gallery",
  "numbers",
  "timeline",
  "video",
  "related",
  "sources",
]);

const MAX_PAGES = 40;

function text(value) {
  if (value === null || value === undefined) return "";
  return String(value).trim();
}

export function sameOriginUrl(url, base) {
  if (typeof url !== "string" || !url || url.startsWith("//") || /\s/.test(url[0])) return null;
  let origin;
  let target;
  try {
    origin = new URL(base).origin;
    target = new URL(url, base);
  } catch {
    return null;
  }
  if (target.origin !== origin || !/^https?:$/.test(target.protocol)) return null;
  return target.href;
}

export function assetOf(slot, base, assetUrl = null) {
  if (!slot || typeof slot !== "object") return null;
  const asset = slot.asset && typeof slot.asset === "object" ? slot.asset : null;
  let url = asset && typeof asset.url === "string" ? asset.url : null;
  if (!url && typeof slot.asset_id === "string" && typeof assetUrl === "function") {
    url = assetUrl(slot.asset_id);
  }
  const href = sameOriginUrl(url, base);
  if (!href) return null;
  return {
    href,
    alt: text(asset && asset.alt) || text(slot.alt) || text(slot.query),
    credit: text(asset && asset.credit) || text(slot.credit),
    origin: (asset && asset.origin === "generated") || slot.origin === "generated" ? "generated" : "real",
  };
}

export function normalise(source) {
  const list = source && Array.isArray(source.pages) ? source.pages : [];
  const pages = list
    .filter((page) => page && typeof page === "object")
    .slice(0, MAX_PAGES)
    .map((page) => ({ ...page, type: PAGE_TYPES.includes(page.type) ? page.type : "text" }));
  const sources = Array.isArray(source && source.sources)
    ? source.sources.filter((item) => item && typeof item === "object")
    : [];
  return {
    id: text(source && source.id),
    title: text(source && source.title),
    subject: text(source && source.subject),
    language: text(source && source.language) || "en",
    sources,
    pages,
  };
}

export function fitScale(width, height) {
  return Math.min(width / 1920, height / 1080);
}
