// Which TV the phone follows: the stored choice, the labels and the freshness words. No DOM, no network.
//
// A choice is a device id, or null for "Auto": the screen poll sends no `device`, so the server follows the TV it ranks first
// (active and in the app, then playing, then newest report), and the page names that TV. Every ask (research, the watch-along
// start, the frame) names the TV the strip shows, so an answer is about what the strip showed. `tvs` is the reply of
// `GET /v1/me/screen/tvs`: `{device, name, age_s, active, screen, paused, title}`, newest report first.

export const CHOICE_KEY = "utubot_phone_tv";
export const AUTO_LABEL = "Auto (follows the active TV)";
export const FALLBACK_NAME = "TV";
// A TV with no report for this long is "off" in the list and the strip says how long it has been quiet.
export const OFF_AFTER_S = 900;
export const TVS_REFRESH_MS = 20_000;
export const TVS_MIN_GAP_MS = 5_000;
// A list older than this says nothing about quiet TVs (the phone may just have lost its network): no quiet notice is shown.
export const TVS_STALE_MS = 60_000;
export const AUTO_FOLLOW_TEXT = "Following the active TV";

const PLAYING = ["player", "film"];
const AWAY = "away";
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

// What the screen poll sends: the chosen device, nothing for Auto (the server picks, and the page shows what it answered).
export function deviceQuery(choice) {
  return choice ? { device: choice } : {};
}

// The TV an ask or the frame is about: the choice, else the TV the strip shows (`tv` is the poll's answer), else none.
export function askDevice(choice, tv) {
  return choice || (tv && tv.device) || undefined;
}

// After a poll answers the list is fetched again when the strip shows a quiet TV, or when the list is too old to tell.
export function needsListRefresh(model) {
  return !!(model && (model.quiet || model.stale));
}

// A voice turn is about the TV shown when the speech started, not when the transcript came back: the mic tap or the change to
// recording marks it, a turn that ends without an ask drops it. `take` falls back to `current` when nothing was marked.
export function createTurnDevice(current) {
  let held = null;
  return {
    mark() {
      if (held === null) held = current() || null;
    },
    drop() {
      held = null;
    },
    take() {
      const device = held || current();
      held = null;
      return device;
    },
  };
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

// A list older than TVS_STALE_MS says nothing about how long a TV has been off: "off" gets no duration then.
export function listIsStale(fetchedAt, now) {
  return fetchedAt > 0 && now - fetchedAt > TVS_STALE_MS;
}

// live: reported within the server's heartbeat window and in the app; idle: quiet for a while (or out of the app);
// off: quiet for a long time.
export function tier(tv, age) {
  if (age >= OFF_AFTER_S) return "off";
  return tv && tv.active && tv.screen !== AWAY ? "live" : "idle";
}

export function freshness(tv, age, stale = false) {
  const level = tier(tv, age);
  if (level === "live") return PLAYING.includes(tv.screen) && !tv.paused ? "playing now" : "on now";
  if (level === "idle") return `idle ${duration(age)}`;
  return stale ? "off" : `off for ${duration(age)}`;
}

export function tvName(tv) {
  return (tv && String(tv.name || "").trim()) || FALLBACK_NAME;
}

// ---- what the strip and the menu show --------------------------------------------------------------------

// The TV Auto follows, as the server ranks it: live first, a playing (not paused) one before the others, then the newest report.
function autoRow(rows, skip = null) {
  const live = rows.filter((r) => r.level === "live" && r.tv.device !== skip);
  return live.find((r) => PLAYING.includes(r.tv.screen) && !r.tv.paused) || live[0] || null;
}

// Under Auto: the TV followed. Under a choice: the TV Auto would follow now.
function autoDetail(rows, choice, shown) {
  if (!rows.length) return "";
  return choice ? `Currently ${tvName((autoRow(rows) || rows[0]).tv)}` : `Following ${tvName(shown.tv)}`;
}

// `followed` is the device the screen poll answered with (the TV the page shows now), `fetchedAt`/`now` are ms.
export function pickerModel({ tvs = [], choice = null, followed = null, fetchedAt = 0, now = 0 } = {}) {
  const stale = listIsStale(fetchedAt, now);
  const rows = tvs.map((tv) => {
    const age = ageNow(tv, fetchedAt, now);
    return { tv, age, level: tier(tv, age) };
  });
  const chosen = choice ? rows.find((r) => r.tv.device === choice) || null : null;
  const shown = chosen || rows.find((r) => r.tv.device === followed) || autoRow(rows) || rows[0] || null;
  const items = [
    { id: null, kind: "auto", name: AUTO_LABEL, detail: autoDetail(rows, choice, shown), fresh: "", level: "", selected: !choice },
    ...rows.map((r) => ({ id: r.tv.device, kind: "tv", name: tvName(r.tv), detail: r.tv.title || "", fresh: freshness(r.tv, r.age, stale), level: r.level, selected: choice === r.tv.device })),
  ];
  let quiet = null;
  if (shown && shown.level === "off" && !stale) {
    const other = autoRow(rows, shown.tv.device);
    quiet = { name: tvName(shown.tv), ago: duration(shown.age), switchTo: other ? { device: other.tv.device, name: tvName(other.tv) } : null };
  }
  return {
    count: rows.length,
    stale,
    interactive: rows.length > 1,
    auto: !choice,
    label: shown ? tvName(shown.tv) : "",
    shownDevice: shown ? shown.tv.device : null,
    items,
    quiet,
  };
}

// The strip's line for a followed TV that stopped reporting. An older TV app reports only while it plays, so a paused or
// parked TV looks the same as a switched-off one: the words say what is known, not that the TV is off.
export function quietLine(quiet) {
  return `No report for ${quiet.ago}`;
}

// What a screen reader and the toast say after a choice: the TV followed, or the automatic mode.
export function followText(name) {
  return name ? `Following ${name}` : AUTO_FOLLOW_TEXT;
}
