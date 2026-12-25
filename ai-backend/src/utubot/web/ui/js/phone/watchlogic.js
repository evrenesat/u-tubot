// Pure helpers of the Watch along view: labels, number formats, the remark thread, the persona form and its checks.
// No DOM and no network, so `node --test` covers them.

export const DEPTHS = [
  { id: "listen", label: "Listen", hint: "Captions only" },
  { id: "glance", label: "Glance", hint: "Captions and a picture now and then" },
];
export const STRATEGIES = [
  { id: "auto", label: "Automatic", hint: "The server measures the model and picks" },
  { id: "prewatch", label: "Pre-watch", hint: "Works through the video in the background first" },
  { id: "live", label: "Live", hint: "Learns as the video plays" },
];
export const FRAME_CHOICES = [15, 30, 60, 120, 300];
export const FOLLOW_DEFAULT_LABEL = "Server default";
export const TRAIT_KEYS = [
  ["humor", "Humour"],
  ["skepticism", "Scepticism"],
  ["warmth", "Warmth"],
  ["formality", "Formality"],
];
export const ROLE_LABELS = { watcher: "Seeing", planner: "Planning", talker: "Talking" };
export const QUIET_SECONDS = 600;
export const HELD_LABEL = "Held back";
export const NAME_MAX = 40;
export const PROMPT_MAX = 4000;
export const DESCRIPTION_MAX = 200;
export const CATEGORY_MAX = 30;
export const LIST_MAX = 5;
export const ITEM_MAX = 60;
export const PER_HOUR_MAX = 60;
export const COOLDOWN_MAX = 3600;

export function parseWatchRoute(hash) {
  return /^#\/w\/?$/.test(String(hash || ""));
}

export const WATCH_HASH = "#/w";

export function clockText(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

// What the TV is playing, for the page: a video, a film or episode, or any other player with a title. A menu is nothing.
export function playingSubject(state) {
  if (!state || state.screen === "away" || typeof state.position_s !== "number") return null;
  if (state.screen === "film" && state.film && state.film.id) return state.film.name || state.film.id;
  if (state.screen === "player" && state.video_id) return state.title || state.video_id;
  if (state.title && typeof state.duration_s === "number") return state.title;
  return null;
}

export function followingText(subject, positionS) {
  if (!subject) return "";
  return `Following: ${subject} at ${clockText(positionS)}`;
}

export function stateLabel(session, playing) {
  if (!session) return "Not watching";
  if (session.state === "quiet") return "Quiet";
  if (!session.tv || !playing) return "Waiting for a video on the TV";
  return "Watching";
}

export function msText(value) {
  if (value === null || value === undefined) return "-";
  const n = Number(value);
  return n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${Math.round(n)} ms`;
}

export function percentText(value) {
  return value === null || value === undefined ? "-" : `${Math.round(Number(value) * 100)}%`;
}

export function moneyText(value) {
  if (value === null || value === undefined) return "-";
  return Number(value) === 0 ? "$0" : `$${Number(value).toFixed(Number(value) < 0.01 ? 4 : 2)}`;
}

export function tokensText(value) {
  const n = Number(value) || 0;
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

export function classMark(engineClass) {
  if (engineClass === "cloud") return { text: "cloud", cloud: true };
  if (engineClass === "local") return { text: "local", cloud: false };
  return { text: "local only", cloud: false };
}

export function budgetShare(budget) {
  if (!budget || !budget.limit_s) return budget && budget.limit_s === 0 ? 1 : 0;
  return Math.max(0, Math.min(1, budget.used_s / budget.limit_s));
}

export function budgetText(budget) {
  if (!budget) return "";
  const parts = [`${Math.round(budget.used_s)} of ${Math.round(budget.limit_s)} s this hour`];
  if (!budget.prewatch) parts.push("pre-watch paused");
  if (!budget.pictures) parts.push("pictures paused");
  if (!budget.remarks) parts.push("remarks paused");
  return parts.join(", ");
}

export function strategyText(session) {
  if (!session) return "";
  const used = session.strategy && session.strategy.used;
  const job = session.prewatch;
  if (used === "prewatch") {
    const base = "Pre-watch";
    if (!job) return `${base}: starting`;
    if (job.state === "done") return `${base}: done, ${job.chunks_total} parts ready`;
    if (job.error) return `${base}: ${job.error}`;
    return `${base}: ${job.chunks_done} of ${job.chunks_total || "?"} parts${job.state === "waiting" ? ", paused" : ""}`;
  }
  return "Live: learning as the video plays";
}

export function prewatchShare(session) {
  const job = session && session.prewatch;
  if (!job || !job.chunks_total) return 0;
  return Math.max(0, Math.min(1, job.chunks_done / job.chunks_total));
}

export function depthText(session) {
  if (!session) return "";
  const depth = session.depth;
  if (depth.note) return depth.note;
  return depth.effective === "glance" ? `A picture about every ${depth.frame_s} s` : "Captions only";
}

// What a page does with a remark it is told about: play the server's voice, use the phone's own, or only show it.
export function playPlan(item, hasNativeVoice) {
  if (!item || item.state !== "released") return "none";
  if (item.kind !== "remark" && item.kind !== "answer" && item.kind !== "research") return "none";
  if (item.speech === "ready") return "audio";
  if ((item.speech === "none" || item.speech === "failed") && hasNativeVoice) return "native";
  return "none";
}

export function dropText(item) {
  if (item.state === "dropped") {
    if (item.drop_reason === "late") return "dropped: late";
    if (item.drop_reason === "quiet") return "dropped: you asked for quiet";
    return "held back: below your talkativeness";
  }
  if (item.state === "text") return item.drop_reason === "no_gap_text" ? "shown as text: no quiet gap in the dialogue" : "Shown, not spoken";
  return "";
}

// The feedback buttons of a remark and what the toast says after each one.
export function feedbackChoices() {
  return [
    { value: "good", label: "Good" },
    { value: "late", label: "Too late" },
    { value: "bad", label: "Not useful" },
  ];
}

export function feedbackToast(value) {
  return value === "good" ? "Noted, it will say more like that" : "Noted, it will say less like that";
}

export function personaHeader(session) {
  return session.persona.name + " v" + session.persona.version;
}

export function reloadNotice(session) {
  return session.persona.notice || "";
}

export function heardText(session) {
  if (!session.heard) return "";
  return session.heard.line || session.heard.text || "";
}

export function rulesText(session) {
  const persona = session.persona || {};
  const rules = persona.rules || {};
  const parts = [];
  if (persona.language) parts.push("Remarks in " + persona.language);
  if (rules.threshold) parts.push(rules.threshold);
  if (rules.gap) parts.push(rules.gap);
  return parts.join(" · ");
}

export function gateText(session) {
  return session.heard ? session.heard.gate_text || "" : "";
}

export const NO_GAP_MODES = [
  { id: "speak", label: "Speak anyway" },
  { id: "text", label: "Show as text" },
];

export function noGapLabel() {
  return "When there is no quiet gap";
}

// New items into the list: one entry for each id, in the order the server released them.
export function mergeItems(list, incoming) {
  const byId = new Map(list.map((i) => [i.id, i]));
  for (const item of incoming) byId.set(item.id, item);
  return [...byId.values()].sort((a, b) => (a.seq || 0) - (b.seq || 0));
}

// The thread the viewer reads (newest first) and the remarks the persona held back.
export function splitItems(items) {
  const held = items.filter((i) => i.state === "dropped");
  const thread = items.filter((i) => i.state !== "dropped" && i.kind !== "note").slice().reverse();
  const notes = items.filter((i) => i.kind === "note");
  return { thread: thread.concat([]), held: held.slice().reverse(), notes };
}

export function confirmText(role, alias, scope) {
  const where = scope === "persona" ? "for this persona from now on" : scope === "server" ? "as the server default" : "for this session";
  return alias ? `Use ${alias} for ${ROLE_LABELS[role] ? ROLE_LABELS[role].toLowerCase() : role} ${where}?` : `Go back to the default model for ${ROLE_LABELS[role] ? ROLE_LABELS[role].toLowerCase() : role}?`;
}

// ---- the persona form ----------------------------------------------------------------------------------------

export function emptyForm(voices) {
  return {
    id: null,
    name: "",
    category: "",
    description: "",
    system_prompt: "",
    no_gap_mode: "speak",
    traits: { humor: 50, skepticism: 50, warmth: 50, formality: 50 },
    expertise: "",
    catchphrases: "",
    voice_id: voices && voices.length ? voices[0] : "",
    per_hour: 0,
    fact_check: false,
    talkativeness: 50,
    cooldown_s: 90,
    language: "en",
    depth: "",
    strategy: "",
    frame_s: 0,
  };
}

export function formFromPersona(p) {
  const traits = p.traits || {};
  return {
    id: p.id,
    name: p.name,
    category: p.category || "",
    description: p.description || "",
    system_prompt: p.system_prompt,
    no_gap_mode: p.no_gap_mode || "speak",
    traits: {
      humor: traits.humor ?? 50,
      skepticism: traits.skepticism ?? 50,
      warmth: traits.warmth ?? 50,
      formality: traits.formality ?? 50,
    },
    expertise: (traits.expertise || []).join(", "),
    catchphrases: (traits.catchphrases || []).join("; "),
    voice_id: p.voice_id || "",
    per_hour: p.research ? p.research.per_hour : 0,
    fact_check: !!(p.research && p.research.fact_check),
    talkativeness: p.talkativeness,
    cooldown_s: p.cooldown_s,
    language: p.language || "en",
    depth: p.depth || "",
    strategy: p.strategy || "",
    frame_s: p.frame_s || 0,
    roles: p.roles || {},
  };
}

function words(text, separator) {
  return String(text || "")
    .split(separator)
    .map((x) => x.trim())
    .filter(Boolean);
}

export function formErrors(form) {
  const errors = [];
  if (!String(form.name || "").trim()) errors.push("Give the persona a name.");
  if (String(form.name || "").length > NAME_MAX) errors.push(`The name is at most ${NAME_MAX} characters.`);
  if (!String(form.system_prompt || "").trim()) errors.push("Write what the persona is like.");
  if (String(form.system_prompt || "").length > PROMPT_MAX) errors.push(`The prompt is at most ${PROMPT_MAX} characters.`);
  if (String(form.description || "").length > DESCRIPTION_MAX) errors.push(`The description is at most ${DESCRIPTION_MAX} characters.`);
  if (String(form.category || "").length > CATEGORY_MAX) errors.push(`The category is at most ${CATEGORY_MAX} characters.`);
  if (words(form.expertise, ",").length > LIST_MAX || words(form.catchphrases, ";").length > LIST_MAX) errors.push(`At most ${LIST_MAX} items in a list.`);
  for (const x of [...words(form.expertise, ","), ...words(form.catchphrases, ";")]) if (x.length > ITEM_MAX) errors.push(`A list item is at most ${ITEM_MAX} characters.`);
  const per = Number(form.per_hour);
  if (!Number.isInteger(per) || per < 0 || per > PER_HOUR_MAX) errors.push(`Research is 0 to ${PER_HOUR_MAX} a hour.`);
  const cool = Number(form.cooldown_s);
  if (!Number.isInteger(cool) || cool < 0 || cool > COOLDOWN_MAX) errors.push(`The pause between remarks is 0 to ${COOLDOWN_MAX} s.`);
  return errors;
}

export function personaFromForm(form) {
  return {
    name: String(form.name).trim(),
    category: String(form.category || "").trim(),
    description: String(form.description || "").trim(),
    system_prompt: String(form.system_prompt).trim(),
    no_gap_mode: form.no_gap_mode === "text" ? "text" : "speak",
    traits: {
      humor: Number(form.traits.humor),
      skepticism: Number(form.traits.skepticism),
      warmth: Number(form.traits.warmth),
      formality: Number(form.traits.formality),
      expertise: words(form.expertise, ","),
      catchphrases: words(form.catchphrases, ";"),
    },
    voice_id: form.voice_id || "",
    research: { per_hour: Number(form.per_hour), fact_check: !!form.fact_check },
    talkativeness: Number(form.talkativeness),
    cooldown_s: Number(form.cooldown_s),
    language: String(form.language || "en").trim() || "en",
    depth: form.depth || "",
    strategy: form.strategy || "",
    frame_s: Number(form.frame_s) || 0,
  };
}

export function versionLine(v) {
  return `Version ${v.version}: ${v.summary || v.source}`;
}
