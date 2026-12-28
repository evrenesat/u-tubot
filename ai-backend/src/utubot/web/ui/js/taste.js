// The taste page of the web admin: what the server holds for the signed-in user, and the controls that change it
// (`GET`/`PUT /v1/me/taste`, ai/CONTRACT.md "Taste profile"). Pure helpers here; no DOM, no network.

// The exclusion kinds the page offers: titles only. The server stores channel exclusions too, but they change nothing
// until the server has a YouTube watch history (ai/CONTRACT.md, "Taste profile").
export const EXCLUDE_KINDS = ["title"];

// The page's own limits, which mirror the `[taste] max_exclude` and `max_key_chars` settings. The server checks the body
// itself, so these only save a round trip.
export const MAX_EXCLUDE = 500;
export const MAX_KEY_CHARS = 200;

export function tasteHeading(view) {
  if (!view.enabled) return "Taste is off";
  if (!view.profile) return "No profile yet";
  return "Built from your watching";
}

export function tasteSummary(view) {
  if (!view.enabled) return "Your taste is not used until you turn it back on.";
  if (!view.profile) return "A profile is built from what you watch and like. It appears after the next pass.";
  const counts = view.source_counts || {};
  const titles = counts.titles || 0;
  return `From ${titles} ${titles === 1 ? "title" : "titles"}, rebuilt daily and after you watch or like something.`;
}

export function tasteBrief(view) {
  return view.enabled && view.brief ? view.brief : "";
}

export function tasteLists(view) {
  const profile = view.profile || {};
  const names = (rows) => (rows || []).map((row) => row.name).filter(Boolean);
  return [
    ["Genres", names(profile.genres)],
    ["Languages", names(profile.languages)],
    ["In progress", names(profile.series_in_progress)],
    ["Finished recently", names(profile.finished_recent)],
    ["Stopped early", names(profile.abandoned)],
    ["Liked", names(profile.liked)],
    ["Disliked", names(profile.disliked)],
  ].filter(([, items]) => items.length);
}

export function parseKeys(text) {
  const seen = new Set();
  const out = [];
  for (const raw of String(text || "").split(/[\n,]+/)) {
    const key = raw.trim();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(key);
  }
  return out;
}

export function keysError(kind, keys) {
  if (keys.length > MAX_EXCLUDE) return `Up to ${MAX_EXCLUDE} ${kind}s.`;
  if (keys.some((key) => key.length > MAX_KEY_CHARS)) return `Each ${kind} must be ${MAX_KEY_CHARS} characters or fewer.`;
  return "";
}

export function excludeBody(kind, keys) {
  return { exclude: { [kind]: keys } };
}

export function enabledBody(on) {
  return { enabled: !!on };
}

export function clearBody() {
  return { clear: true };
}

export function excludedList(view, kind) {
  return ((view.exclude || {})[kind] || []).slice();
}