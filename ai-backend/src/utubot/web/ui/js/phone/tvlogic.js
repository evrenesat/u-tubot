// Which TV the phone follows: the stored choice, the labels and the freshness words. No DOM, no network.
//
// A choice is a device id, or null for "Auto" (the server follows the user's most recently active TV and the page sends
// no `device`). `tvs` is the reply of `GET /v1/me/screen/tvs`: `{device, name, age_s, active, screen, title}`, newest first.

export const CHOICE_KEY = "utubot_phone_tv";
export const AUTO_LABEL = "Auto (most recently active)";
export const FALLBACK_NAME = "TV";
// A TV that has not reported for this long is shown as offline.
export const OFF_AFTER_S = 900;
export const TVS_REFRESH_MS = 20_000;
export const TVS_MIN_GAP_MS = 5_000;

const PLAYING = ["player", "film"];
const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;
const SECONDS_PER_DAY = 86_400;
const MS_PER_S = 1000;

// ---- the stored choice -----------------------------------------------------------------------------------

// The stored device id, or null (Auto). Storage may be missing or throw (a private window, blocked site data).
export function readChoice(storage) {
  try {
    const value = storage.getItem(CHOICE_KEY);
    return typeof value === "string" && value ? value : null;
  } catch {
    return null;
  }
}

// Stores the choice; Auto removes it. False when the storage could not be written (the choice still counts for this visit).
export function saveChoice(storage, device) {
  try {
    if (device) storage.setItem(CHOICE_KEY, device);
    else storage.removeItem(CHOICE_KEY);
    return true;
  } catch {
    return false;
  }
}

// What a call sends: the chosen device, nothing for Auto (the server picks).
export function deviceQuery(choice) {
  return choice ? { device: choice } : {};
}

export function deviceField(choice) {
  return choice || undefined;
}

// A stored choice that is not among the listed TVs (revoked, never reported) falls back to Auto. Only a list that was
// loaded counts, so a failed request never drops a choice.
export function resolveChoice(choice, tvs, loaded) {
  if (!choice) return { choice: null, dropped: false };
  if (!loaded || !Array.isArray(tvs)) return { choice, dropped: false };
  if (tvs.some((tv) => tv.device === choice)) return { choice, dropped: false };
  return { choice: null, dropped: true };
}

// ---- freshness -------------------------------------------------------------------------------------------

// "5 min", "2 h", "3 d": one unit, rounded down, at least a minute.
export function duration(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  if (s < SECONDS_PER_HOUR) return `${Math.max(1, Math.floor(s / SECONDS_PER_MINUTE))} min`;
  if (s < SECONDS_PER_DAY) return `${Math.floor(s / SECONDS_PER_HOUR)} h`;
  return `${Math.floor(s / SECONDS_PER_DAY)} d`;
}

// The age of a listed TV now: the age the server gave plus the time since the list arrived.
export function ageNow(tv, fetchedAt, now) {
  const base = Number(tv && tv.age_s) || 0;
  const passed = fetchedAt ? Math.max(0, (now - fetchedAt) / MS_PER_S) : 0;
  return base + passed;
}

// live: reported within the server's heartbeat window; idle: quiet for a while; off: quiet for a long time.
export function tier(tv, age) {
  if (age >= OFF_AFTER_S) return "off";
  return tv && tv.active ? "live" : "idle";
}

export function freshness(tv, age) {
  const level = tier(tv, age);
  if (level === "live") return PLAYING.includes(tv.screen) ? "playing now" : "on now";
  if (level === "idle") return `idle ${duration(age)}`;
  return `off for ${duration(age)}`;
}

export function tvName(tv) {
  return (tv && String(tv.name || "").trim()) || FALLBACK_NAME;
}

// ---- what the strip and the menu show --------------------------------------------------------------------

// Under Auto: the TV followed. Under a choice: the TV Auto would follow now (the one that reported last).
function autoDetail(rows, choice, shown) {
  if (!rows.length) return "";
  return choice ? `Currently ${tvName(rows[0].tv)}` : `Following ${tvName(shown.tv)}`;
}

// `followed` is the device the screen poll answered with (the TV the page shows now), `fetchedAt`/`now` are ms.
export function pickerModel({ tvs = [], choice = null, followed = null, fetchedAt = 0, now = 0 } = {}) {
  const rows = tvs.map((tv) => {
    const age = ageNow(tv, fetchedAt, now);
    return { tv, age, level: tier(tv, age) };
  });
  const chosen = choice ? rows.find((r) => r.tv.device === choice) || null : null;
  const shown = chosen || rows.find((r) => r.tv.device === followed) || rows[0] || null;
  const items = [
    { id: null, kind: "auto", name: AUTO_LABEL, detail: autoDetail(rows, choice, shown), fresh: "", level: "", selected: !choice },
    ...rows.map((r) => ({ id: r.tv.device, kind: "tv", name: tvName(r.tv), detail: r.tv.title || "", fresh: freshness(r.tv, r.age), level: r.level, selected: choice === r.tv.device })),
  ];
  let offline = null;
  if (shown && shown.level === "off") {
    const other = rows.find((r) => r.level === "live" && r.tv.device !== shown.tv.device) || null;
    offline = { name: tvName(shown.tv), ago: duration(shown.age), switchTo: other ? { device: other.tv.device, name: tvName(other.tv) } : null };
  }
  return {
    count: rows.length,
    interactive: rows.length > 1,
    auto: !choice,
    label: shown ? tvName(shown.tv) : "",
    shownDevice: shown ? shown.tv.device : null,
    items,
    offline,
  };
}

export function offlineLine(offline) {
  return `Offline · last report ${offline.ago} ago`;
}

// What a screen reader and the toast say after a choice: the TV followed, or the automatic mode.
export function followText(name) {
  return name ? `Following ${name}` : "Following the most recently active TV";
}
