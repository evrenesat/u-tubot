import { api, ApiError, session } from "../api.js";
import { h, icon, mount } from "../dom.js";
import { button, card, chipEditor, empty, errorText, every, fmtAgo, fmtTime, note, numberInput, pill, select, textInput, toast } from "../components.js";

// The Settings page (ai/WEB_SETTINGS_PLAN.md, section 5): every setting from the schema, the TVs' own
// values, a review before saving and the History. Nothing here names a setting: the page draws what
// GET /v1/settings/schema lists.

const POLL_MS = 5000;
const MAX_PHASE = 2;
const FORBIDDEN_STATUS = 403;
export const SIGN_IN_LINK_REFUSED_TEXT = "This page is closed for a browser that was signed in from a TV or phone link. Sign in with your user name and password to open it.";
const HISTORY_LIMIT = 100;
const SEARCHABLE = ["title", "description", "help"];
const LINKED_PAGES = { model: ["#/models", "Models"], prompt: ["#/prompts", "Prompts"] };
const HOST_HINT_SUFFIXES = ["addon_url", "proxy_url"];
const RD_DIRECT_TEXT = "Real-Debrid is used directly from this device's connection.";

// Staged changes live outside the page so a tab switch or a reload keeps them. Key "my" is the user's
// own values, otherwise a TV id. A value of null means "back to the default".
const staged = new Map();

export function stagedFor(scope) {
  if (!staged.has(scope)) staged.set(scope, new Map());
  return staged.get(scope);
}

export function clearStaged(scope) {
  staged.delete(scope);
}

// ---- pure helpers (tested without a browser) -----------------------------------------------

// The server's ranked answer for the last query (GET /v1/settings/index): the keys it found and, per key,
// the rank and snippet. Until it arrives, or when the server is unreachable, the page matches locally.
let serverHits = null;

export function setServerHits(query, results) {
  const q = normalizeQuery(query);
  serverHits = q ? { query: q, byKey: new Map(results.map((r) => [r.key, r])) } : null;
}

export function hitFor(setting, query) {
  if (!serverHits || serverHits.query !== normalizeQuery(query)) return null;
  return serverHits.byKey.get(setting.key) || null;
}

export function fold(text) {
  return String(text || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function normalizeQuery(query) {
  return fold(query).trim().split(/\s+/).filter(Boolean).join(" ");
}

export function matches(setting, query, groupTitle = "") {
  const q = normalizeQuery(query);
  if (!q) return true;
  if (serverHits && serverHits.query === q) return serverHits.byKey.has(setting.key);
  const group = fold(groupTitle);
  return q.split(" ").every((word) => group.includes(word) || SEARCHABLE.some((field) => fold(setting[field]).includes(word)));
}

// The server's ranked key order for the query, or null when no answer for it has arrived.
function hitOrder(query) {
  const q = normalizeQuery(query);
  if (!serverHits || serverHits.query !== q) return null;
  const order = new Map();
  for (const key of serverHits.byKey.keys()) order.set(key, order.size);
  return order;
}

// The best local rank of a setting (title 0, path 1, help 2), or null when no field holds every word.
function localRank(setting, query, groupTitle) {
  const words = normalizeQuery(query).split(" ").filter(Boolean);
  if (!words.length) return null;
  const fields = [fold(setting.title), fold(groupTitle), fold((setting.description || "") + " " + (setting.help || ""))];
  let best = null;
  for (const word of words) {
    const rank = fields.findIndex((field) => field.includes(word));
    if (rank === -1) return null;
    if (best === null || rank < best) best = rank;
  }
  return best;
}

// Rows for a query in the server's ranked order, or the local title/path/help rank when the server did not answer.
function rankedRows(rows, query, groupTitle = "") {
  if (!normalizeQuery(query)) return rows;
  const order = hitOrder(query);
  if (order) return rows.slice().sort((a, b) => (order.get(a.key) ?? Infinity) - (order.get(b.key) ?? Infinity));
  return rows
    .map((s, position) => ({ s, position, rank: localRank(s, query, groupTitle) }))
    .sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity) || a.position - b.position)
    .map((x) => x.s);
}

function groupRank(group, query) {
  if (!normalizeQuery(query)) return Infinity;
  const order = hitOrder(query);
  if (order) return Math.min(...group.rows.map((s) => order.get(s.key) ?? Infinity));
  return Math.min(...group.rows.map((s) => localRank(s, query, group.group.title) ?? Infinity));
}

function pageRank(page, query) {
  if (!normalizeQuery(query)) return Infinity;
  return Math.min(...page.groups.map((g) => groupRank(g, query)));
}

export function fmtValue(setting, value) {
  if (value === null || value === undefined) return "default";
  if (setting.type === "bool") return value ? "On" : "Off";
  if (setting.type === "enum") {
    const choice = (setting.choices || []).find((c) => c.value === value);
    return choice ? choice.label : String(value);
  }
  if (setting.type === "list") return value.length ? value.join(", ") : "none";
  if (setting.type === "int" || setting.type === "float") return String(value) + (setting.unit ? " " + setting.unit : "");
  return String(value) === "" ? "default" : String(value);
}

export function sameValue(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

// Put a change in or out of the staged map: a value equal to what is saved is no change.
export function stage(map, key, value, base) {
  if (value !== null && sameValue(value, base)) map.delete(key);
  else map.set(key, value);
  return map.size;
}

export function pageSettings(schema, values) {
  return schema.settings.filter((s) => (s.phase || 1) <= MAX_PHASE && s.scope !== "device" && s.remote === "rw" && s.type !== "secret" && values && s.key in values);
}

// The short pages. A setting lands on the page that lists its schema group; a setting flagged `advanced`
// and the groups of the Advanced page (prompts, models) land there; a group no page lists falls back to
// General, so a new schema group never disappears.
export const PAGES = [
  { id: "general", title: "General", groups: ["ai", "updates"] },
  { id: "films", title: "Films and Stremio", groups: ["accounts"], stremio: true },
  { id: "cuts", title: "Director's cuts", groups: ["cuts"], autoCuts: true },
  { id: "summaries", title: "Summaries and captions", groups: ["summaries", "transcripts"] },
  { id: "filters", title: "Filters", groups: ["filters"] },
  { id: "advanced", title: "Advanced", groups: ["prompts", "models", "voice"], advanced: true },
];
export const TVS_PAGE = "tvs";
const FALLBACK_PAGE = "general";

export function pageOf(setting) {
  if (setting.advanced) return "advanced";
  const page = PAGES.find((p) => p.groups.includes(setting.group));
  return page ? page.id : FALLBACK_PAGE;
}

// Settings per page, each page split by schema group, for a search query (empty = everything).
// A query orders rows, groups and pages by the server's ranked hits (or the local rank when the server did not answer).
export function pagesFor(schema, settings, query) {
  const out = [];
  for (const page of PAGES) {
    const groups = [];
    for (const g of [...schema.groups].sort((a, b) => a.order - b.order)) {
      const rows = rankedRows(
        settings.filter((s) => s.group === g.id && pageOf(s) === page.id && matches(s, query, g.title)),
        query,
        g.title,
      );
      if (rows.length) groups.push({ group: g, rows });
    }
    if (normalizeQuery(query)) groups.sort((a, b) => groupRank(a, query) - groupRank(b, query));
    out.push({ page, groups, count: groups.reduce((n, g) => n + g.rows.length, 0) });
  }
  if (normalizeQuery(query)) out.sort((a, b) => pageRank(a, query) - pageRank(b, query));
  return out;
}

// Cut text into pieces so the words of a query can be shown marked.
export function splitMatches(text, query) {
  const value = String(text || "");
  const words = normalizeQuery(query).split(" ").filter(Boolean);
  if (!words.length) return [{ text: value, hit: false }];
  const lower = fold(value);
  const hit = new Array(value.length).fill(false);
  for (const word of words) {
    for (let at = lower.indexOf(word); at !== -1; at = lower.indexOf(word, at + word.length)) hit.fill(true, at, at + word.length);
  }
  const pieces = [];
  for (let i = 0; i < value.length; i++) {
    const last = pieces[pieces.length - 1];
    if (last && last.hit === hit[i]) last.text += value[i];
    else pieces.push({ text: value[i], hit: hit[i] });
  }
  return pieces;
}

export function groupSettings(schema, settings, query) {
  const groups = [];
  for (const g of [...schema.groups].sort((a, b) => a.order - b.order)) {
    const rows = rankedRows(
      settings.filter((s) => s.group === g.id && matches(s, query, g.title)),
      query,
      g.title,
    );
    if (rows.length) groups.push({ group: g, rows });
  }
  if (normalizeQuery(query)) groups.sort((a, b) => groupRank(a, query) - groupRank(b, query));
  return groups;
}

// One chip per TV for a setting that a TV may hold its own value of.
export function chipFor(device, key, ownValue, fmt, since = 1) {
  if (!device.syncs || (device.schema_version || 1) < since) return { kind: "warn", text: device.device + " cannot sync yet (update the app)" };
  if (device.overrides.includes(key)) return { kind: "", text: device.device + " has its own value: " + fmt(ownValue), own: true };
  if (device.pending.includes(key)) return { kind: "warn", text: "Waiting for " + device.device + " (last seen " + fmtAgo(device.last_sync_at) + ")" };
  return { kind: "ok", text: "Applied on " + device.device + ", " + fmtAgo(device.applied_at || device.last_sync_at) };
}

export function cannotSync(device, setting) {
  return !device.syncs || (device.schema_version || 1) < (setting.since || 1);
}

// The one line per page about TV sync, or null when no row of the page reaches a TV.
export function syncNote(devices, rows) {
  const synced = rows.filter((s) => s.device_override);
  if (!synced.length) return null;
  const live = devices.filter((d) => d.syncs);
  if (!devices.length) return { text: "No TV is paired yet. These settings reach a TV once you pair one.", waiting: [] };
  if (!live.length) return { text: "Your TV cannot sync yet. Update the app on it.", waiting: [] };
  const count = live.length === 1 ? "1 TV" : live.length + " TVs";
  const waiting = live.filter((d) => synced.some((s) => d.pending.includes(s.key))).map((d) => "Waiting for " + d.device + " (last seen " + fmtAgo(d.last_sync_at) + ")");
  return { text: "These settings follow on " + count + ". Changes reach the TV within a minute.", waiting };
}

// What to stage on a TV so that it matches another TV: only keys a TV may hold its own value of, only the
// ones that differ. A source that follows the user's default makes the target follow it too (null).
export function copyChanges(schema, sourceDoc, targetDoc) {
  const out = new Map();
  for (const s of schema.settings) {
    if (s.remote !== "rw" || !s.device_override || s.type === "secret") continue;
    const from = sourceDoc.settings[s.key];
    const to = targetDoc.settings[s.key];
    if (!from || !to) continue;
    if (from.from !== "device") {
      if (to.from === "device") out.set(s.key, null);
    } else if (!sameValue(from.v, to.v) || to.from !== "device") {
      out.set(s.key, from.v);
    }
  }
  return out;
}

// Settings a TV cannot take yet because its app is older than the key.
export function tooNewFor(schema, device) {
  if (!device.syncs) return [];
  return schema.settings.filter((s) => s.remote === "rw" && (s.since || 1) > (device.schema_version || 1) && (s.clients || []).includes("tv"));
}

// "Set" with the hint the server keeps: the host of an address, the last 4 characters of a token, and nothing of a proxy login.
export function secretState(state, name) {
  if (!state.set) return "Not set";
  if (HOST_HINT_SUFFIXES.some((suffix) => name.endsWith(suffix))) return "Set, host " + state.last4;
  return state.last4 ? "Set, ends in " + state.last4 : "Set";
}

export function secretSettings(schema) {
  return schema.settings.filter((s) => s.type === "secret" && s.remote === "rw");
}

const EXTENSION_LABEL = "Extension or sign-in link";

export function whoWhere(entry) {
  if (entry.via === "tv") return entry.device || "a TV";
  if (entry.via === "migration") return "First sync of " + (entry.device || "a TV");
  if (entry.via === "admin") return "Admin: " + (entry.by || "?");
  if (entry.via === "extension") return EXTENSION_LABEL;
  return "Web";
}

export function parseRest(rest) {
  const [first, second] = rest || [];
  if (first === "history") return { tab: "history" };
  if (first === "tv" && second) return { tab: "tv", id: second };
  if (first === TVS_PAGE) return { tab: "tvs" };
  if (first === "p" && PAGES.some((p) => p.id === second)) return { tab: "my", page: second };
  if (first && first.includes(".")) return { tab: "my", focus: first };
  return { tab: "my" };
}

// The Voice backend picker: the gateway's speech aliases with the engines behind each. `info` is
// GET /v1/speech/backends; a value the list lacks (an alias since removed) stays selectable.
export function backendOptions(info, value) {
  const rows = (info && info.backends) || [];
  const options = rows.map((b) => {
    const engines = (b.targets || []).map((t) => t.engine).filter(Boolean);
    const detail = engines.length ? " (" + engines.join(", ") + (b.balanced ? ", balanced" : "") + ")" : "";
    return { value: b.id, label: b.id + detail };
  });
  if (value && !options.some((o) => o.value === value)) options.push({ value, label: value + " (not listed)" });
  return options;
}

let speechBackends = null;

// ---- controls -------------------------------------------------------------------------------

function toggle(label, checked, onChange, disabled) {
  const input = h("input", { type: "checkbox", checked: !!checked, role: "switch", "aria-label": label });
  input.disabled = !!disabled;
  input.addEventListener("change", () => onChange(input.checked));
  return h("label", { class: "switch-row compact" }, input, h("span", { class: "switch-ui", "aria-hidden": "true" }));
}

// `el` sits to the right of the label on a wide screen; `wide` controls get a line of their own.
function control(setting, value, onChange, disabled) {
  switch (setting.type) {
    case "bool":
      return { el: toggle(setting.title, value, onChange, disabled) };
    case "int": {
      const input = numberInput(value, { min: setting.min, max: setting.max, step: setting.step || 1 });
      input.disabled = !!disabled;
      input.setAttribute("aria-label", setting.title);
      input.addEventListener("input", () => {
        const n = Math.round(Number(input.value));
        if (input.value !== "" && Number.isFinite(n)) onChange(Math.min(setting.max, Math.max(setting.min, n)));
      });
      const presets = (setting.presets || []).map((p) => {
        const btn = h("button", { type: "button", class: "btn sec small", text: String(p) });
        btn.disabled = !!disabled;
        btn.addEventListener("click", () => {
          input.value = p;
          onChange(p);
        });
        return btn;
      });
      const unit = setting.unit ? h("span", { class: "muted", text: setting.unit }) : null;
      return { el: h("div", { class: "row nowrap set-number" }, input, unit), extra: presets.length ? h("div", { class: "row" }, presets) : null };
    }
    case "float": {
      const out = h("output", { class: "slider-value", text: Number(value).toFixed(2) });
      const input = h("input", { type: "range", min: setting.min, max: setting.max, step: setting.step || 0.05, value, "aria-label": setting.title });
      input.disabled = !!disabled;
      input.addEventListener("input", () => {
        out.textContent = Number(input.value).toFixed(2);
        onChange(Number(input.value));
      });
      return { el: h("div", { class: "set-range" }, input, out) };
    }
    case "enum": {
      // option values are text in a select; choices may be numbers (minutes), so map back to the typed value
      const choices = setting.choices.map((c) => ({ value: String(c.value), label: c.label }));
      const sel = select(choices, String(value), (text) => onChange(setting.choices.find((c) => String(c.value) === text).value));
      sel.disabled = !!disabled;
      sel.setAttribute("aria-label", setting.title);
      return { el: sel };
    }
    case "list": {
      const editor = chipEditor(value || [], { placeholder: "Add", onChange: (items) => onChange([...items]), max: setting.max_items });
      return { el: editor, wide: true };
    }
    case "model":
    case "prompt": {
      const [href, label] = LINKED_PAGES[setting.type];
      return { el: h("div", { class: "set-linked" }, h("strong", { text: String(value || "default") }), h("a", { href, text: "Change on " + label })) };
    }
    default: {
      if (setting.options_from === "speech_backends" && speechBackends && speechBackends.listed) {
        const sel = select(backendOptions(speechBackends, value), String(value || ""), onChange);
        sel.disabled = !!disabled;
        sel.setAttribute("aria-label", setting.title);
        return { el: sel };
      }
      const input = textInput(value, { maxlength: setting.max_len });
      input.disabled = !!disabled;
      input.setAttribute("aria-label", setting.title);
      input.addEventListener("input", () => onChange(input.value));
      return { el: input };
    }
  }
}

// While searching: where the setting lives and the help text the server matched.
function searchHit(s, query) {
  const hit = hitFor(s, query);
  if (!hit) return null;
  return h("small", { class: "set-path muted", text: hit.path + (hit.rank === "help" ? " - " + hit.snippet : "") });
}

// Text with the words of the search shown marked.
function marked(text, query) {
  return splitMatches(text, query).map((piece) => (piece.hit ? h("mark", { text: piece.text }) : piece.text));
}

// ---- the page -------------------------------------------------------------------------------

export async function render(view, { rest = [] } = {}) {
  const where = parseRest(rest);
  const S = { schema: null, doc: null, status: null, devDocs: {}, history: null, query: "", signature: "", secrets: null, stremio: null, stremio_sync: null, stremio_result: null, autoCuts: null };
  const host = h("div", { class: "stack" });
  const bar = h("div", { class: "stage-host" });
  let stopPoll = null;
  let reviewOpen = false;
  let searchFocus = null;

  const deviceName = (id) => (S.status.devices.find((d) => d.id === id) || {}).device || "this TV";
  const scopeKey = () => (where.tab === "tv" ? where.id : "my");

  async function loadAll() {
    const [schema, doc, status] = await Promise.all([api("/v1/settings/schema"), api("/v1/me/settings"), api("/v1/me/settings/status")]);
    S.schema = schema;
    S.doc = doc;
    S.status = status;
    S.devDocs = {};
    try {
      speechBackends = await api("/v1/speech/backends");
    } catch {
      speechBackends = null; // a server without the voice routes: the alias stays a text box
    }
    try {
      S.secrets = await api("/v1/me/secrets");
    } catch {
      S.secrets = null; // a server without secrets: the section is not drawn
    }
    try {
      S.stremio = await api("/v1/films/stremio/status");
    } catch {
      S.stremio = { set: false }; // a backend without the Stremio routes: the card is not drawn
    }
    try {
      S.autoCuts = await api("/v1/auto-cuts/channels");
    } catch {
      S.autoCuts = null; // a backend without automatic cuts: the card is not drawn
    }
    try {
      S.stremio_sync = await api("/v1/films/stremio/sync");
    } catch {
      S.stremio_sync = null; // a backend without the states sync: no switch
    }
    await Promise.all(
      status.devices.map(async (d) => {
        try {
          S.devDocs[d.id] = await api("/v1/me/devices/" + encodeURIComponent(d.id) + "/settings");
        } catch {
          /* a TV that vanished meanwhile */
        }
      }),
    );
    S.signature = signatureOf(status);
  }

  function signatureOf(status) {
    return JSON.stringify([status.version, status.devices.map((d) => [d.id, d.applied_version, d.applied_at, d.last_sync_at, d.overrides, d.pending])]);
  }

  function setting(key) {
    return S.schema.settings.find((s) => s.key === key);
  }

  // ---- rows
  // One line: label and help on the left, the control and (only when the value differs from the default)
  // a reset icon on the right. A TV badge appears only when a TV has its own value or cannot take the key.
  function row(s, { base, from, scope, disabled }) {
    const map = stagedFor(scope);
    const isStaged = map.has(s.key);
    const shown = isStaged && map.get(s.key) !== null ? map.get(s.key) : base;
    const resetHost = h("span", { class: "set-reset" });
    const stateHost = h("div", { class: "set-state" });
    const el = h("div", { class: "set-row t-" + s.type, id: "set-" + s.key, dataset: { key: s.key } });
    const onChange = (v) => {
      stage(map, s.key, v, base);
      el.classList[map.has(s.key) ? "add" : "remove"]("dirty");
      drawBar();
      drawMeta();
    };
    function drawMeta() {
      const resetting = map.has(s.key) && map.get(s.key) === null;
      const own = (scope === "my" && from === "user") || (scope !== "my" && from === "device");
      const defaultText = s.default !== undefined && s.default !== "" ? fmtValue(s, s.default) : "the default";
      const label = scope === "my" ? "Reset to default (" + defaultText + ")" : "Use my default";
      mount(
        resetHost,
        own && !resetting && (scope !== "my" || !sameValue(base, s.default)) ? h("button", { type: "button", class: "reset-icon", title: label, "aria-label": label + ": " + s.title, onClick: () => (stage(map, s.key, null, base), draw()) }, icon("reset")) : null,
      );
      mount(
        stateHost,
        resetting ? h("span", { class: "warn", text: "Back to default when saved. " }) : null,
        resetting ? h("button", { type: "button", class: "linklike", text: "Undo", onClick: () => (map.delete(s.key), draw()) }) : null,
      );
    }
    const c = control(s, shown, onChange, disabled || (isStaged && map.get(s.key) === null));
    drawMeta();
    if (isStaged) el.classList.add("dirty");
    if (where.focus === s.key || searchFocus === s.key) el.classList.add("focus");
    mount(
      el,
      h(
        "div",
        { class: "set-line" },
        h("div", { class: "set-head" }, h("strong", {}, marked(s.title, S.query)), h("small", { class: "muted" }, marked(s.description, S.query)), searchHit(s, S.query), stateHost),
        c.wide ? null : h("div", { class: "set-ctl" }, c.el, resetHost),
      ),
      c.wide ? h("div", { class: "set-wide" }, c.el, resetHost) : null,
      c.extra,
    );
    if (scope === "my" && s.device_override) {
      const badges = h("div", { class: "chips-row" });
      for (const d of S.status.devices) {
        const own = (S.devDocs[d.id] || { settings: {} }).settings[s.key];
        const chip = chipFor(d, s.key, own ? own.v : null, (v) => fmtValue(s, v), s.since || 1);
        if (!chip.own && !cannotSync(d, s)) continue;
        badges.appendChild(
          h(
            "span",
            { class: "sync-chip" },
            pill(chip.text, chip.kind),
            chip.own ? h("button", { type: "button", class: "linklike", text: "Use my default", onClick: () => useDefaultOn(d.id, s) }) : null,
            chip.own ? h("button", { type: "button", class: "linklike", text: "Use for all my TVs", onClick: () => promote(d.id, s, own.v) }) : null,
          ),
        );
      }
      if (badges.children.length) el.appendChild(badges);
    }
    return el;
  }

  async function useDefaultOn(deviceId, s) {
    await api("/v1/me/devices/" + encodeURIComponent(deviceId) + "/settings", { method: "PUT", body: { version: S.status.version, settings: { [s.key]: null } } });
    toast(deviceName(deviceId) + " now follows your default");
    await refresh();
  }

  async function promote(deviceId, s, value) {
    const doc = await api("/v1/me/settings", { method: "PUT", body: { version: S.doc.version, settings: { [s.key]: value } } });
    await api("/v1/me/devices/" + encodeURIComponent(deviceId) + "/settings", { method: "PUT", body: { version: doc.version, settings: { [s.key]: null } } });
    toast(s.title + " is now the same on all your TVs");
    await refresh();
  }

  // ---- the review bar
  function changesOf(scope) {
    const out = [];
    for (const [key, value] of stagedFor(scope)) {
      const s = setting(key);
      if (!s) continue;
      const baseDoc = scope === "my" ? S.doc.values[key] : (S.devDocs[scope] || { settings: {} }).settings[key];
      const old = baseDoc ? baseDoc.v : null;
      out.push({ s, key, old, next: value });
    }
    return out;
  }

  function drawBar() {
    const scope = scopeKey();
    const changes = where.tab === "history" ? [] : changesOf(scope);
    if (!changes.length) {
      reviewOpen = false;
      mount(bar);
      return;
    }
    const label = "Review " + changes.length + " change" + (changes.length === 1 ? "" : "s");
    const where_ = scope === "my" ? "your settings" : deviceName(scope);
    mount(
      bar,
      h(
        "div",
        { class: "stage-bar" },
        reviewOpen
          ? h(
              "div",
              { class: "review" },
              h("strong", { text: "Saving to " + where_ }),
              h(
                "ul",
                { class: "plain" },
                changes.map((c) =>
                  h("li", {}, h("span", { text: c.s.title + ": " }), h("span", { class: "muted", text: fmtValue(c.s, c.old) }), h("span", { text: " → " }), h("strong", { text: c.next === null ? "default" : fmtValue(c.s, c.next) })),
                ),
              ),
              h("div", { class: "row" }, button("Save", () => save(scope, changes), { kind: "primary" }), button("Discard", () => discard(scope), { kind: "sec" })),
            )
          : null,
        reviewOpen ? null : button(label, () => ((reviewOpen = true), drawBar()), { kind: "primary", full: true }),
      ),
    );
  }

  function discard(scope) {
    clearStaged(scope);
    reviewOpen = false;
    draw();
  }

  async function save(scope, changes) {
    for (const c of changes) {
      if (c.s.confirm && c.next !== c.old && !window.confirm(c.s.confirm_text || "Change " + c.s.title + "?")) return;
    }
    const settings = {};
    for (const c of changes) settings[c.key] = c.next;
    const path = scope === "my" ? "/v1/me/settings" : "/v1/me/devices/" + encodeURIComponent(scope) + "/settings";
    const version = scope === "my" ? S.doc.version : S.devDocs[scope].version;
    try {
      await api(path, { method: "PUT", body: { version, settings } });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await refresh();
        for (const c of changes) {
          const now = (scope === "my" ? S.doc.values[c.key] : (S.devDocs[scope] || { settings: {} }).settings[c.key]) || { v: null };
          if (c.next !== null && sameValue(now.v, c.next)) stagedFor(scope).delete(c.key);
        }
        reviewOpen = true;
        draw();
        toast("Settings changed elsewhere. Your changes are kept; review them again.", "bad");
        return;
      }
      throw err;
    }
    clearStaged(scope);
    reviewOpen = false;
    toast(scope === "my" ? "Saved. Your TVs that are open get it within a few seconds." : "Saved for " + deviceName(scope) + ".");
    await refresh();
  }

  async function refresh() {
    await loadAll();
    draw();
  }

  // ---- pages, search and bodies
  function pageNav(counts) {
    const items = PAGES.filter((p) => p.id !== "advanced").map((p) => [p.id, p.title, "#/settings/p/" + p.id]);
    items.push([TVS_PAGE, "TVs", "#/settings/tvs"]);
    items.push(["advanced", "Advanced", "#/settings/p/advanced"]);
    items.push(["history", "History", "#/settings/history"]);
    const current = where.tab === "history" ? "history" : where.tab === "tvs" || where.tab === "tv" ? TVS_PAGE : currentPage();
    return h(
      "nav",
      { class: "set-nav", "aria-label": "Settings pages" },
      items.map(([id, label, href]) => {
        const hits = S.query && counts[id] !== undefined ? counts[id] : null;
        return h(
          "a",
          { href, class: "set-nav-link" + (id === current && !S.query ? " on" : "") + (id === "advanced" ? " quiet" : ""), "aria-current": id === current && !S.query ? "page" : null },
          h("span", { text: label }),
          hits !== null ? h("span", { class: "set-count" + (hits ? " hit" : ""), text: String(hits) }) : null,
        );
      }),
    );
  }

  function currentPage() {
    if (where.page) return where.page;
    if (where.focus) {
      const s = setting(where.focus);
      if (s) return pageOf(s);
    }
    return "general";
  }

  function searchBox() {
    const input = h("input", { type: "search", placeholder: "Search settings", "aria-label": "Search settings", autocomplete: "off", spellcheck: "false" });
    input.value = S.query;
    input.addEventListener("input", () => {
      S.query = input.value;
      drawNav();
      drawBody();
      askServer(S.query);
    });
    return input;
  }

  const body = h("div", { class: "stack" });
  const navHost = h("div", { class: "set-nav-host" });

  function drawNav() {
    const counts = {};
    if (S.query) {
      for (const r of pagesFor(S.schema, pageSettings(S.schema, S.doc.values), S.query)) counts[r.page.id] = r.count + (r.page.id === "films" ? extraMatches().length : 0);
    }
    mount(navHost, pageNav(counts));
  }

  // Ask the server's index for the query; the answer replaces the local match once it arrives.
  async function askServer(query) {
    const q = normalizeQuery(query);
    if (!q) {
      setServerHits("", []);
      return;
    }
    try {
      const reply = await api("/v1/settings/index", { query: { q } });
      if (S.query === query) {
        setServerHits(query, reply.results);
        drawNav();
        drawBody();
      }
    } catch {
      if (S.query === query) {
        setServerHits("", []);
        drawNav();
        drawBody();
      }
    }
  }

  // The cards that are not schema rows: the secrets (Films and Stremio) and the Stremio sign-in.
  function extraMatches() {
    const q = S.query.trim().toLowerCase();
    const words = q ? q.split(/\s+/) : [];
    const hay = "stremio watchlist continue watching import films";
    const stremio = !words.length || words.every((w) => hay.includes(w)) ? ["stremio"] : [];
    return [...(S.secrets ? secretSettings(S.schema).filter((s) => matches(s, S.query)).map((s) => s.key) : []), ...(S.stremio ? stremio : [])];
  }

  function pageHead(title, noteInfo) {
    return h(
      "div",
      { class: "set-page-head" },
      h("h2", { text: title }),
      noteInfo ? h("p", { class: "muted set-sync", text: noteInfo.text }) : null,
      ...(noteInfo ? noteInfo.waiting.map((t) => h("p", { class: "warn set-sync", text: t })) : []),
    );
  }

  function pageBody(result) {
    const { page, groups } = result;
    const rows = groups.flatMap((g) => g.rows);
    const kids = [pageHead(page.title, syncNote(S.status.devices, rows))];
    for (const { group, rows: groupRows } of groups) {
      kids.push(card(groups.length > 1 || page.advanced ? group.title : null, groupRows.map((s) => row(s, { base: S.doc.values[s.key].v, from: S.doc.values[s.key].from, scope: "my" }))));
    }
    if (page.stremio) {
      const stremio = stremioCard();
      if (stremio && (!S.query || extraMatches().includes("stremio"))) kids.push(stremio);
    }
    if (page.autoCuts && S.autoCuts && !S.query) kids.push(autoCutsCard());
    if (page.id === "films") {
      const accounts = secretsCard();
      if (accounts) kids.push(accounts);
    }
    return kids;
  }

  function myBody() {
    const results = pagesFor(S.schema, pageSettings(S.schema, S.doc.values), S.query);
    if (S.query) {
      const found = results.filter((r) => r.count || (r.page.id === "films" && extraMatches().length));
      if (!found.length) return [empty("No setting matches \"" + S.query + "\".")];
      return found.map((r) => h("div", { class: "stack set-result" }, ...pageBody(r)));
    }
    const result = results.find((r) => r.page.id === currentPage()) || results[0];
    return pageBody(result);
  }

  // The TVs page: one short card per paired TV with a link to its own settings.
  function tvsBody() {
    if (!S.status.devices.length) return [pageHead("TVs"), empty("No TV is paired yet.")];
    return [
      pageHead("TVs"),
      card(
        null,
        S.status.devices.map((d) =>
          h(
            "div",
            { class: "set-row" },
            h(
              "div",
              { class: "set-line" },
              h("div", { class: "set-head" }, h("strong", { text: d.device }), h("small", { class: "muted", text: d.syncs ? "App " + (d.app_version || "unknown") + ", last sync " + fmtAgo(d.last_sync_at) + (d.overrides.length ? ", " + d.overrides.length + " own value" + (d.overrides.length === 1 ? "" : "s") : "") : "Cannot sync yet. Update the app on it." }), d.syncs ? null : null),
              h("div", { class: "set-ctl" }, h("a", { class: "btn sec small", href: "#/settings/tv/" + encodeURIComponent(d.id), text: "Open settings" })),
            ),
          ),
        ),
      ),
    ];
  }

  // Accounts and services (plan section 6): write-only. The page never holds a value it was not just given.
  function secretsCard() {
    if (!S.secrets) return null;
    const defs = secretSettings(S.schema).filter((s) => matches(s, S.query));
    if (!defs.length) return null;
    if (!S.secrets.available) return card("Accounts and services", note("Secret storage is not set up on this server. The server's owner has to give it a master key first.", "warn"));
    const isSet = (name) => (S.secrets.secrets.find((x) => x.key === name) || { set: false }).set;
    const direct = isSet("films_rd_token") && !isSet("films_rd_proxy_url");
    return card("Accounts and services", defs.map(secretRow), ...(direct ? [note(RD_DIRECT_TEXT)] : []));
  }

  function secretRow(s) {
    const name = s.key.split(".")[1];
    const state = S.secrets.secrets.find((x) => x.key === name) || { set: false };
    const input = h("input", { type: "password", autocomplete: "new-password", spellcheck: "false", placeholder: state.set ? "New value" : "Value", "aria-label": s.title });
    const save = async () => {
      if (!input.value.trim()) return;
      try {
        await api("/v1/me/secrets/" + name, { method: "PUT", body: { value: input.value } });
      } catch (err) {
        toast(err instanceof ApiError ? errorText(err) : "Could not save", "bad");
        return;
      }
      input.value = "";
      toast(s.title + " saved. Your TVs get it within a few seconds.");
      await refresh();
    };
    const remove = async () => {
      if (!window.confirm("Remove " + s.title + " from the server and from your TVs?")) return;
      await api("/v1/me/secrets/" + name, { method: "DELETE" });
      toast(s.title + " removed.");
      await refresh();
    };
    return h(
      "div",
      { class: "set-row" + (where.focus === s.key || searchFocus === s.key ? " focus" : ""), id: "set-" + s.key, dataset: { key: s.key } },
      h("div", { class: "set-head" }, h("strong", { text: s.title }), h("small", { class: "muted", text: s.description })),
      h("div", { class: "row" }, pill(secretState(state, name), state.set ? "ok" : ""), state.set ? h("button", { type: "button", class: "linklike", text: "Remove", onClick: remove }) : null),
      state.set && state.delivered_to && state.delivered_to.length ? h("small", { class: "muted", text: "Given to " + state.delivered_to.map((d) => d.device + " (" + fmtAgo(d.at) + ")").join(", ") }) : null,
      h("div", { class: "row nowrap" }, input, button("Save", save, { kind: "primary" })),
      h("small", { class: "muted", text: "Write-only: the value is never shown here again." }),
    );
  }

  // Stremio (r0): the owner signs in on the server, which keeps only the auth key; the web then
  // imports the watch state. The email is kept between draws for convenience, the password is not.
  let stremioEmail = "";

  function result_summary(r) {
    const parts = [r.watchlist + " in My list"];
    if (r.resume) parts.push(r.resume + " continue watching");
    if (r.watched) parts.push(r.watched + " watched");
    if (r.unmapped) parts.push(r.unmapped + " not matched");
    return "Last import: " + parts.join(", ") + ".";
  }

  function syncSummary(sync) {
    if (!sync.last) return "Not synced yet.";
    const parts = [sync.last.pulled + " taken from Stremio", sync.last.pushed + " sent"];
    if (sync.last.skipped) parts.push(sync.last.skipped + " kept here only (an episode that cannot be placed in Stremio's list)");
    return (sync.last.error ? "Last sync failed: " + sync.last.error : "Last sync: " + parts.join(", ") + ".") + (sync.synced_at ? " " + fmtAgo(sync.synced_at) + "." : "");
  }

  function stremioSyncRow() {
    const sync = S.stremio_sync;
    if (!sync || !S.stremio.set) return null;
    return h(
      "div",
      { class: "stack" },
      switchRow(
        "Stremio sync",
        "Two-way: Want to watch is your Stremio library, Watched is its watched mark. The newest change wins. Liked and disliked have no place in Stremio, so they stay in u·tubot. Off: this server alone is the truth.",
        sync.enabled,
        async (on) => {
          try {
            S.stremio_sync = await api("/v1/films/stremio/sync", { method: "PUT", body: { enabled: on } });
            toast(on ? "Stremio sync is on." : "Stremio sync is off.");
          } catch (err) {
            toast(errorText(err), "bad");
          }
          await refresh();
        },
      ),
      sync.enabled
        ? h("div", { class: "row nowrap" }, button("Sync now", async () => {
            S.stremio_sync = await api("/v1/films/stremio/sync", { method: "POST", body: {} });
            toast("Synced with Stremio.");
            await refresh();
          }, { kind: "primary" }), h("small", { class: "muted", text: syncSummary(sync) }))
        : null,
    );
  }

  function stremioCard() {
    if (!S.stremio) return null;
    const connected = S.stremio.set;
    const last = S.stremio_result;
    const email = textInput(stremioEmail, { placeholder: "you@example.com", type: "email", autocomplete: "email" });
    const password = h("input", { type: "password", placeholder: "Your Stremio password", autocomplete: "new-password", spellcheck: "false", autocapitalize: "none", autocorrect: "off" });
    const signin = async () => {
      const value = email.value.trim();
      const secret = password.value;

      if (!value || !secret) {
        throw new ApiError("Enter your Stremio email and password.");
      }

      await api("/v1/films/stremio/login", { method: "POST", body: { email: value, password: secret } });
      stremioEmail = value;
      password.value = "";
      S.stremio = { set: true };
      toast("Connected to Stremio. Import it into films when you are ready.");
      await refresh();
    };
    const imp = async () => {
      const result = await api("/v1/films/stremio/import", { method: "POST", body: {} });
      S.stremio_result = result;
      toast("Imported " + result.watchlist + " titles from Stremio.");
      await refresh();
    };
    return card(
      null,
      h("div", { class: "stremio-account" },
        h("div", { class: "set-head" }, h("strong", { text: "Stremio" }), h("small", { class: "muted", text: "Copy your Stremio watchlist and continue watching into u·tubot films. The server keeps only the auth key, never your password." })),
        connected ? h("div", { class: "row nowrap" }, pill("Set", "ok"), button("Import now", imp, { kind: "primary" })) : h("div", { class: "row nowrap" }, email, password, button("Sign in", signin, { kind: "primary" })),
        last ? h("small", { class: "muted", text: result_summary(last) }) : null,
        stremioSyncRow(),
      ),
    );
  }

  // Cuts for new videos (UTB-521): per channel, the presets built for every new video of it in the
  // background. The film Trailer switch is a schema row above this card.
  let autoPick = { channel: "", presets: new Set() };

  async function saveRule(channelId, channelName, presets) {
    await api("/v1/auto-cuts/channels/" + encodeURIComponent(channelId), { method: "PUT", body: { presets, channel_name: channelName } });
    S.autoCuts = await api("/v1/auto-cuts/channels");
    await refresh();
  }

  function presetBoxes(presets, chosen, onChange) {
    return h(
      "div",
      { class: "chips preset-pick" },
      ...presets.map((p) => {
        const input = h("input", { type: "checkbox", checked: chosen.has(p.id) });
        input.addEventListener("change", () => onChange(p.id, input.checked));
        return h("label", { class: "chip" }, input, h("span", { class: "chip-text", text: p.label }));
      }),
    );
  }

  function ruleRow(rule) {
    const chosen = new Set(rule.presets);
    return h(
      "div",
      { class: "set-row auto-rule" },
      h("div", { class: "set-head" }, h("strong", { text: rule.channel_name || rule.channel_id }), rule.channel_name ? h("small", { class: "muted", text: rule.channel_id }) : null),
      presetBoxes(S.autoCuts.presets, chosen, async (id, on) => {
        if (on) chosen.add(id);
        else chosen.delete(id);
        try {
          await saveRule(rule.channel_id, rule.channel_name, [...chosen]);
          toast(chosen.size ? "Rule saved" : "Rule removed");
        } catch (err) {
          toast(errorText(err), "bad");
          await refresh();
        }
      }),
      button(
        "Remove",
        async () => {
          await api("/v1/auto-cuts/channels/" + encodeURIComponent(rule.channel_id), { method: "DELETE" });
          S.autoCuts = await api("/v1/auto-cuts/channels");
          toast("Rule removed");
          await refresh();
        },
        { kind: "danger" },
      ),
    );
  }

  function addRuleForm() {
    const known = S.autoCuts.known;
    if (!known.length) return note("A channel appears here once your TV has shown one of its videos or you have cut one.");
    const options = [{ value: "", label: "Pick a channel" }, ...known.map((c) => ({ value: c.channel_id, label: c.channel_name || c.channel_id }))];
    const picker = select(options, autoPick.channel, (value) => {
      autoPick.channel = value;
    });
    return h(
      "div",
      { class: "set-row" },
      h("div", { class: "set-head" }, h("strong", { text: "Add a channel" })),
      picker,
      presetBoxes(S.autoCuts.presets, autoPick.presets, (id, on) => {
        if (on) autoPick.presets.add(id);
        else autoPick.presets.delete(id);
      }),
      button(
        "Add rule",
        async () => {
          const channel = known.find((c) => c.channel_id === autoPick.channel);
          if (!channel) throw new ApiError(0, "Pick a channel first.");
          if (!autoPick.presets.size) throw new ApiError(0, "Pick at least one cut.");
          await saveRule(channel.channel_id, channel.channel_name, [...autoPick.presets]);
          autoPick = { channel: "", presets: new Set() };
          toast("Rule saved");
        },
        { kind: "primary" },
      ),
    );
  }

  function autoCutsCard() {
    const rules = S.autoCuts.channels;
    return card(
      "Cuts for new videos of a channel",
      note(
        "Every new video of a channel in the list gets these cuts, built in the background after your own requests. A new video is noticed when a TV shows it in a feed or you open it. Your TV reads the same list.",
      ),
      rules.length ? rules.map(ruleRow) : empty("No channel rules yet."),
      addRuleForm(),
    );
  }

  function tvBody() {
    const dev = S.status.devices.find((d) => d.id === where.id);
    const doc = S.devDocs[where.id];
    if (!dev || !doc) return [empty("This TV is not linked any more.")];
    const synced = S.schema.settings.filter((s) => doc.settings[s.key]);
    const hidden = tooNewFor(S.schema, dev);
    const facts = card(
      dev.device,
      h("a", { class: "muted", href: "#/settings/tvs", text: "All TVs" }),
      dev.syncs ? null : note("This TV cannot sync yet. Update the app on it, then it shows up here.", "warn"),
      hidden.length ? note("This TV's app is older: " + hidden.length + " setting" + (hidden.length === 1 ? "" : "s") + " appear here once you update it.", "warn") : null,
      copyControl(dev),
      h(
        "dl",
        { class: "kv" },
        fact("App version", dev.app_version || "unknown"),
        fact("Last sync", dev.syncs ? fmtAgo(dev.last_sync_at) : "never"),
        fact("Applied version", dev.syncs ? String(dev.applied_version) : "none"),
        fact("Own values", dev.overrides.length ? String(dev.overrides.length) : "none"),
        dev.report && dev.report.caption_store_bytes !== undefined ? fact("Caption storage", Math.round(dev.report.caption_store_bytes / 1024) + " KiB") : null,
      ),
    );
    const groups = groupSettings(S.schema, synced, S.query);
    if (!groups.length) return [facts, empty("No setting matches \"" + S.query + "\".")];
    return [
      facts,
      ...groups.map(({ group: g, rows }) =>
        card(
          g.title,
          rows.map((s) => row(s, { base: doc.settings[s.key].v, from: doc.settings[s.key].from, scope: where.id })),
        ),
      ),
    ];
  }

  // "Copy from another TV": stages the other TV's values here; nothing is saved until you review and press Save.
  function copyControl(dev) {
    const others = S.status.devices.filter((d) => d.id !== dev.id && d.syncs);
    if (!dev.syncs || !others.length) return null;
    const pick = select(others.map((d) => ({ value: d.id, label: d.device })), others[0].id);
    return h(
      "div",
      { class: "row copy-from" },
      h("label", { class: "muted", text: "Copy from another TV" }),
      pick,
      button("Stage the copy", () => {
        const sourceId = pick.value || others[0].id;
        const source = S.devDocs[sourceId];
        const changes = source ? copyChanges(S.schema, source, S.devDocs[dev.id]) : new Map();
        if (!changes.size) {
          toast(deviceName(sourceId) + " already matches " + dev.device + ".");
          return;
        }
        const map = stagedFor(dev.id);
        for (const [key, value] of changes) stage(map, key, value, S.devDocs[dev.id].settings[key].v);
        reviewOpen = true;
        draw();
        toast(changes.size + " change" + (changes.size === 1 ? "" : "s") + " staged from " + deviceName(sourceId) + ". Review and save.");
      }, { kind: "sec" }),
    );
  }

  function fact(label, value) {
    return h("div", {}, h("dt", { text: label }), h("dd", { text: value }));
  }

  async function historyBody() {
    if (!S.history) S.history = (await api("/v1/me/settings/history", { query: { limit: HISTORY_LIMIT } })).entries;
    if (!S.history.length) return [card("History", empty("Nothing has changed yet."))];
    return [
      card(
        "History",
        S.history.map((e) =>
          h(
            "div",
            { class: "job" },
            h("div", { class: "row between nowrap" }, h("strong", { class: "job-title", text: e.title }), e.outcome === "superseded" ? pill("Not applied", "warn") : null),
            h("span", {}, h("span", { class: "muted", text: fmtHist(e, e.old) }), h("span", { text: " → " }), h("strong", { text: fmtHist(e, e.new) })),
            h("small", { class: "muted", text: whoWhere(e) + " · " + fmtTime(e.at) + (e.outcome === "superseded" ? " · the web value was newer" : "") }),
          ),
        ),
      ),
    ];
  }

  function fmtHist(e, value) {
    const s = setting(e.key);
    return s ? fmtValue(s, value) : String(value);
  }

  // The top-ranked setting of the current query: the one the page scrolls to and highlights.
  function topSearchKey() {
    if (!S.query || !S.schema || !S.doc) return null;
    if (where.tab === "tv") {
      const doc = S.devDocs[where.id];
      if (!doc) return null;
      const groups = groupSettings(S.schema, S.schema.settings.filter((s) => doc.settings[s.key]), S.query);
      return groups.length ? groups[0].rows[0].key : null;
    }
    if (where.tab === "my") {
      const results = pagesFor(S.schema, pageSettings(S.schema, S.doc.values), S.query);
      for (const r of results) {
        if (r.groups.length) return r.groups[0].rows[0].key;
      }
      const secrets = S.secrets ? secretSettings(S.schema).filter((s) => matches(s, S.query)) : [];
      return secrets.length ? secrets[0].key : null;
    }
    return null;
  }

  async function drawBody() {
    searchFocus = S.query ? topSearchKey() : null;
    const kids = where.tab === "history" ? await historyBody() : where.tab === "tv" ? tvBody() : where.tab === "tvs" ? tvsBody() : myBody();
    mount(body, kids);
    const target = where.focus || searchFocus;
    if (target && typeof document.getElementById === "function") {
      const el = document.getElementById("set-" + target);
      if (el && el.scrollIntoView) el.scrollIntoView({ block: "center" });
    }
  }

  function draw() {
    mount(
      host,
      h("h1", { class: "page-title", text: "Settings" }),
      where.tab === "history" || where.tab === "tvs" ? null : searchBox(),
      h("div", { class: "set-layout" }, navHost, body),
    );
    drawNav();
    drawBar();
    return drawBody();
  }

  try {
    await loadAll();
  } catch (err) {
    // A session made from a TV or phone link is refused the browser-only routes (UTB-424-1): show one
    // sentence the person can act on, not the bare "forbidden" with a Try again that can never pass.
    if (err instanceof ApiError && err.status === FORBIDDEN_STATUS) {
      mount(view, card("Settings", note(SIGN_IN_LINK_REFUSED_TEXT)));
      return undefined;
    }
    throw err;
  }
  mount(view, host, bar);
  await draw();

  stopPoll = every(POLL_MS, async () => {
    try {
      const status = await api("/v1/me/settings/status");
      if (signatureOf(status) === S.signature) return;
      S.history = null;
      await refresh();
    } catch {
      /* the page keeps what it has until the server answers again */
    }
  });
  return () => {
    if (stopPoll) stopPoll();
  };
}

export { errorText, session };
