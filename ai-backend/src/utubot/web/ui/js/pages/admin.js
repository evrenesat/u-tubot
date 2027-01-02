import { api, session } from "../api.js";
import { h, mount } from "../dom.js";
import { fmtBytes } from "../jobtext.js";
import { bigCode, button, card, empty, errorText, field, fmtAgo, fmtDuration, fmtNumber, note, pill, segmented, select, statRow, switchRow, textInput, toast } from "../components.js";
import * as ledger from "./ledger.js";
import { filteringForm } from "./filtering.js";
import { modelsForm } from "./models.js";
import { transcriptPolicyForm } from "./transcripts.js";
import { tvSettingsForm } from "./devices.js";
import { secretState } from "./settings.js";
import { llmRoutesPage } from "./llmroutes.js";
import { readingSitesPage } from "./readingsites.js";

function userRow(user, reload) {
  const panel = h("div", {});
  const usage = user.usage || { cost: 0, calls: 0, day: "" };
  const provider = user.provider || {};
  const flags = [
    user.admin ? pill("admin", "ok") : null,
    user.prime ? pill("prime", "ok") : pill("normal"),
    pill(user.has_password ? "password" : "no password", user.has_password ? "" : "warn"),
    pill(user.has_token ? "token" : "no token"),
    pill(user.devices + (user.devices === 1 ? " TV" : " TVs")),
    pill("today " + fmtCost(usage.cost) + " \u00b7 " + fmtNumber(usage.calls) + (usage.calls === 1 ? " call" : " calls"), "muted"),
    provider.host ? pill("own upstream " + provider.host.replace(/^https?:\/\//, ""), "ok") : pill("server upstream", "muted"),
  ];

  function passwordForm() {
    const pw = textInput("", { type: "password", autocomplete: "new-password", maxlength: 512 });
    const msg = h("p", { class: "bad", text: "" });
    mount(
      panel,
      h(
        "form",
        { class: "stack inset", onsubmit: (e) => e.preventDefault() },
        field("New password for " + user.name, pw, "At least 10 characters. Their other sessions are signed out."),
        msg,
        h("div", { class: "row" }, button("Set password", async () => {
          try {
            const r = await api("/v1/users/" + encodeURIComponent(user.name) + "/password", { method: "PUT", body: { password: pw.value } });
            if (r.csrf) session.csrf = r.csrf;
            toast("Password set for " + user.name);
            await reload();
          } catch (err) {
            msg.textContent = errorText(err);
          }
        }, { kind: "primary", type: "submit" }), button("Cancel", () => mount(panel), { kind: "sec" })),
      ),
    );
    pw.focus();
  }

  async function pairing() {
    const r = await api("/v1/admin/pair", { method: "POST", body: { user: user.name } });
    mount(panel, h("div", { class: "inset" }, bigCode(r.code), h("small", { class: "muted", text: "One-time code for " + user.name + ", valid " + Math.round(r.expires_in_s / 60) + " minutes." })));
  }

  async function toggleAdmin() {
    await api("/v1/users/" + encodeURIComponent(user.name), { method: "PUT", body: { admin: !user.admin } });
    toast(user.name + (user.admin ? " is no longer an admin" : " is now an admin"));
    await reload();
  }

  async function togglePrime() {
    await api("/v1/users/" + encodeURIComponent(user.name), { method: "PUT", body: { prime: !user.prime } });
    toast(user.name + (user.prime ? " is now normal" : " is now prime"));
    await reload();
  }

  return h(
    "div",
    { class: "job" },
    h("strong", { text: user.name }),
    h("div", { class: "row" }, flags),
    h(
      "div",
      { class: "row" },
      h("a", { class: "btn sec", href: "#/admin/user/" + encodeURIComponent(user.name), text: "Settings" }),
      button("Password", passwordForm, { kind: "sec" }),
      button("Pairing code", pairing, { kind: "sec" }),
      user.admin_editable && user.name !== session.user ? button(user.admin ? "Remove admin" : "Make admin", toggleAdmin, { kind: "sec" }) : null,
      user.admin_editable ? button(user.prime ? "Make normal" : "Make prime", togglePrime, { kind: "sec" }) : null,
    ),
    panel,
  );
}

function newUserCard(reload) {
  const name = textInput("", { placeholder: "name", maxlength: 32, autocomplete: "off" });
  const pw = textInput("", { type: "password", autocomplete: "new-password", maxlength: 512 });
  const adminSwitch = switchRow("Admin", "Can manage users and see every user's settings.", false);
  const primeSwitch = switchRow("Prime", "Goes first for demanding work; normal users wait.", false);
  const msg = h("p", { class: "bad", text: "" });
  return card(
    "Add a user",
    h(
      "form",
      { class: "stack", onsubmit: (e) => e.preventDefault() },
      field("Name", name, "Letters, digits, dot, dash and underscore."),
      field("Password (optional)", pw, "Without one the user can only sign in with a token or from a TV."),
      adminSwitch,
      primeSwitch,
      msg,
      button("Create user", async () => {
        msg.textContent = "";
        try {
          await api("/v1/users", { method: "POST", body: { name: name.value.trim(), password: pw.value || null, admin: adminSwitch.input.checked, prime: primeSwitch.input.checked } });
          toast("User created");
          name.value = "";
          pw.value = "";
          await reload();
        } catch (err) {
          msg.textContent = errorText(err);
        }
      }, { kind: "primary", type: "submit" }),
    ),
  );
}

// One page for "Add a TV for someone else": make a new account, share only the chosen film keys
// without showing them, and give one setup link for the TV. Its route is kept on the link: Direct
// marks that TV at redemption, Through the tunnel lets the shared proxy apply. An old pairing can
// be revoked in the same step.
export function addTvForSomeoneCard(users, onCreated, result) {
  const names = users.map((u) => u.name);
  const source = select(names.map((n) => ({ value: n, label: n })), names[0] || "", () => loadSource());
  source.value = names[0] || "";
  const name = textInput("", { placeholder: "tv2", maxlength: 32 });
  const device = textInput("TV", { placeholder: "TV", maxlength: 64 });
  const keysHost = h("div", {});
  const revokeHost = h("div", {});
  const msg = h("p", { class: "bad", text: "" });
  const resultHost = h("div", {});
  const chosen = new Map();
  let route = "tunnel";
  let revokeSelect = null;

  function drawResult(r) {
    if (!r) {
      mount(resultHost);
      return;
    }
    mount(
      resultHost,
      h("img", {
        class: "qr",
        src: "/v1/qr?data=" + encodeURIComponent(r.link),
        alt: "Link this TV to " + r.user,
        width: "220",
        height: "220",
      }),
      h("code", { class: "enroll-link", text: r.link }),
      h("small", {
        class: "muted",
        text:
          "Valid for " + fmtDuration(r.expires_in_s) + ", single use. Account " + r.user +
          "; shared " + (r.shared || []).join(", ") + "; route " + r.route +
          (r.revoked ? "; old pairing " + r.revoked + " revoked." : "."),
      }),
      h(
        "ol",
        { class: "steps" },
        h("li", { text: "On the TV: Settings, u·tubot, Import setup, then pick Scan QR or paste this link." }),
        h("li", { text: "The TV applies this server and is linked to " + r.user + " in one step." }),
      ),
    );
  }

  async function loadSource() {
    msg.textContent = "";
    mount(keysHost);
    mount(revokeHost);
    chosen.clear();
    revokeSelect = null;
    const src = source.value;
    if (!src) return;
    try {
      const doc = await api("/v1/admin/users/" + encodeURIComponent(src) + "/secrets");
      const secrets = doc.secrets || [];
      const devices = doc.devices || [];
      if (!doc.available) {
        keysHost.appendChild(note("Secret storage is not set up on this server; film keys cannot be shared."));
      } else if (!secrets.some((s) => s.set)) {
        keysHost.appendChild(note("No film key is set on " + src + "."));
      } else {
        for (const s of secrets) {
          if (!s.set) continue;
          const row = switchRow(
            s.title || s.key,
            secretState(s, s.key) + " on " + src,
            true,
            (on) => (on ? chosen.set(s.key, true) : chosen.delete(s.key)),
          );
          chosen.set(s.key, true);
          keysHost.appendChild(row);
        }
      }
      revokeSelect = select(
        [
          { value: "", label: "Do not revoke an old pairing" },
          ...devices.map((d) => ({ value: d.id, label: d.device + " (" + d.id + ")" })),
        ],
        "",
        null,
      );
      revokeSelect.value = "";
      revokeHost.appendChild(
        field(
          "Revoke old pairing (optional)",
          revokeSelect,
          "Removed after the new account and link are made, with the old TV's own settings and keys.",
        ),
      );
    } catch (err) {
      msg.textContent = errorText(err);
    }
  }

  async function create() {
    msg.textContent = "";
    const target = name.value.trim();
    if (!source.value) {
      msg.textContent = "Choose the account to share from.";
      return;
    }
    if (!target) {
      msg.textContent = "Enter the new account name.";
      return;
    }
    const keys = [...chosen.keys()];
    if (!keys.length) {
      msg.textContent = "Choose at least one film key to share.";
      return;
    }
    const body = {
      source: source.value,
      name: target,
      keys,
      device: device.value.trim() || "TV",
      route,
      revoke_device_id: revokeSelect && revokeSelect.value ? revokeSelect.value : null,
    };
    try {
      const r = await api("/v1/admin/tv-accounts", { method: "POST", body });
      toast("Account " + r.user + " and its TV link are ready");
      drawResult(r);
      if (onCreated) await onCreated(r);
    } catch (err) {
      msg.textContent = errorText(err);
    }
  }

  drawResult(result);
  if (names.length) loadSource();
  return card(
    "Add a TV for someone else",
    note("Makes a new account, shares only the chosen film keys without showing them, and gives one setup link for the TV. History, Stremio and YouTube stay separate."),
    field("Film keys from", source, "The account whose Real-Debrid key, add-on address and tunnel address are shared."),
    field("New account name", name, "The new account keeps its own history, Stremio and YouTube."),
    keysHost,
    field("TV name", device, "The name the TV is linked under."),
    field(
      "Route",
      segmented([["tunnel", "Through the tunnel"], ["direct", "Direct"]], "tunnel", (v) => (route = v)),
      "Through the tunnel uses the shared proxy address; Direct marks this TV to skip it.",
    ),
    revokeHost,
    msg,
    button("Create account and TV link", create, { kind: "primary", type: "submit" }),
    resultHost,
  );
}

// The optional parts the server was installed without, from /v1/health's `optional_missing`:
// each line says in plain words what does not work and the install line that fixes it.
// Nothing is shown when no part is missing.
export function missingPartsCard(health) {
  const rows = health && Array.isArray(health.optional_missing) ? health.optional_missing : [];
  if (!rows.length) return null;
  return card(
    "Missing parts",
    rows.map((row) =>
      h(
        "div",
        { class: "job" },
        h(
          "div",
          { class: "row between nowrap" },
          h("strong", { class: "job-title", text: String(row.part || "?") }),
          row.used ? pill("in use", "bad") : pill("not in use", "muted"),
        ),
        note(String(row.effect || "")),
        note("Install it with: uv sync --extra " + String(row.part || "")),
      ),
    ),
    note("These optional parts are not installed on the server. Each line says what does not work without it and which install line fixes it."),
  );
}

async function usersPage(view) {
  const host = h("div", { class: "stack" });
  let addResult = null;
  async function load() {
    const { users } = await api("/v1/users");
    const health = await api("/v1/health").catch(() => null);
    mount(
      host,
      h("h1", { class: "page-title", text: "Admin" }),
      missingPartsCard(health),
      card("Users", users.length ? users.map((u) => userRow(u, load)) : empty("No users.")),
      newUserCard(load),
      addTvForSomeoneCard(users, async (r) => {
        addResult = r;
        await load();
      }, addResult),
      card(
        "Media archive",
        h("div", { class: "row" }, h("a", { class: "btn sec", href: "#/admin/archive", text: "Open the media archive" })),
        note("Every downloaded audio or video file, kept for reuse. Removing entries is manual."),
      ),
      card(
        "Feature models",
        h("div", { class: "row" }, h("a", { class: "btn sec", href: "#/admin/features", text: "Choose the model each feature runs on" })),
        note("Point each feature at a gateway alias, with the last 7 days of calls, tokens, cost and time."),
      ),
      card(
        "LLM routing",
        h("div", { class: "row" }, h("a", { class: "btn sec", href: "#/admin/llm-routes", text: "See which model answers each task" })),
        note("Every named task, its alias and fallbacks, and the last 24 hours of calls, latency and tokens."),
      ),
      card(
        "Error ledger",
        h("div", { class: "row" }, h("a", { class: "btn sec", href: "#/admin/ledger", text: "See, count and triage every failure" })),
        note("Every failure the backend and the clients report, counted per category per day, with the newest examples and a link to the job."),
      ),
      card(
        "Reading sites",
        h("div", { class: "row" }, h("a", { class: "btn sec", href: "#/admin/reading-sites", text: "See and mark the sites research reads" })),
        note("Every site the research pipeline read, with visits, last read time and whether it asked for a sign-in."),
      ),
      note("Users declared in config.toml keep their admin and prime flags there. Tokens are created with `utubot user add`."),
    );
  }
  mount(view, host);
  await load();
}

async function userSettingsPage(view, name) {
  const path = "/v1/users/" + encodeURIComponent(name) + "/settings";
  let doc = await api(path);
  let catalog = await api("/v1/models");
  let target = (await api("/v1/admin/users")).users.find((u) => u.name === name);
  const host = h("div", { class: "stack" });

  async function draw() {
    const models = await modelsForm(path, doc, catalog, (next) => {
      doc = next;
      draw();
    });
    const update = (next) => {
      doc = next;
      draw();
    };
    mount(
      host,
      h("a", { class: "back", href: "#/admin", text: "Back to users" }),
      h("h1", { class: "page-title", text: "Settings of " + name }),
      note("Version " + doc.version + ". Prompt defaults: panel " + doc.settings.prompts.panel_default + ", long " + doc.settings.prompts.default + " (the user changes these themselves)."),
      card("Models", models),
      filteringForm(path, doc, update),
      transcriptPolicyForm(path, doc, update),
      tvSettingsForm(path, doc, update),
      card(
        "Linked TVs",
        target && target.devices.length
          ? target.devices.map((d) =>
              h(
                "div",
                { class: "job" },
                h("div", { class: "row between nowrap" }, h("strong", { class: "job-title", text: d.device }), button("Revoke", async () => {
                  if (!window.confirm("Revoke " + d.device + "?")) return;
                  await api("/v1/admin/devices/" + encodeURIComponent(d.id), { method: "DELETE" });
                  toast("Revoked");
                  target = (await api("/v1/admin/users")).users.find((u) => u.name === name);
                  await draw();
                }, { kind: "danger" })),
                h("small", { class: "muted", text: "Linked " + fmtAgo(d.created_at) + ", last used " + fmtAgo(d.last_used) }),
              ),
            )
          : empty("No TV is linked."),
      ),
    );
  }
  mount(view, host);
  await draw();
}

function entryDetail(entry) {
  const parts = [
    entry.format_id ? "format " + entry.format_id : null,
    entry.codec && entry.codec !== "none" ? entry.codec : null,
    entry.bitrate_kbps ? Math.round(entry.bitrate_kbps) + " kbps" : null,
    entry.language ? "language " + entry.language : null,
    entry.size ? fmtBytes(entry.size) : null,
    "sha256 " + String(entry.sha256).slice(0, 12) + "…",
    "kept " + fmtAgo(entry.fetched_at),
  ].filter((p) => p !== null);
  return h("small", { class: "muted", text: parts.join(", ") });
}

function videoRow(videoId, entries, reload) {
  const bytes = entries.reduce((sum, e) => sum + (e.size || 0), 0);
  const kinds = [...new Set(entries.map((e) => e.kind || "audio"))];
  return h(
    "div",
    { class: "job" },
    h(
      "div",
      { class: "row between nowrap" },
      h("strong", { class: "job-title", text: videoId }),
      button("Remove", async () => {
        if (!window.confirm("Remove the archived media of " + videoId + " (" + fmtBytes(bytes) + ")?")) return;
        try {
          await api("/v1/admin/archive/" + encodeURIComponent(videoId), { method: "DELETE" });
          toast("Removed " + fmtBytes(bytes) + " from the media archive");
        } catch (err) {
          toast(errorText(err), "bad");
        }
        await reload();
      }, { kind: "danger" }),
    ),
    h("div", { class: "row" }, kinds.map((k) => pill(k)), entries.some((e) => e.original) ? pill("original", "ok") : null, pill(fmtBytes(bytes))),
    entryDetail(entries[0]),
    entries.length > 1 ? h("small", { class: "muted", text: entries.length + " entries" }) : null,
  );
}

async function archivePage(view) {
  const host = h("div", { class: "stack" });
  async function load() {
    const doc = await api("/v1/admin/archive");
    const byVideo = new Map();
    for (const entry of doc.entries) {
      byVideo.set(entry.video_id, [...(byVideo.get(entry.video_id) || []), entry]);
    }
    const usage = doc.quota_bytes
      ? fmtBytes(doc.usage_bytes) + " of " + fmtBytes(doc.quota_bytes)
      : fmtBytes(doc.usage_bytes) + " (no quota set)";
    const statePill =
      doc.state === "full" ? pill("full", "bad")
      : doc.state === "warn" ? pill("near quota", "warn")
      : doc.quota_bytes ? pill("ok", "ok")
      : pill("no quota");
    mount(
      host,
      h("a", { class: "back", href: "#/admin", text: "Back to users" }),
      h("h1", { class: "page-title", text: "Media archive" }),
      card(
        "Storage",
        h("div", { class: "row" }, statePill, h("strong", { text: usage }), h("span", { class: "muted", text: doc.files + (doc.files === 1 ? " file" : " files") })),
        note("Every audio or video file downloaded from YouTube is kept here once, content-addressed by its sha256, and reused instead of downloading it again. Nothing is deleted automatically: when the quota is reached new downloads wait until an admin removes entries."),
      ),
      card(
        "Stored videos",
        byVideo.size ? [...byVideo.entries()].map(([videoId, entries]) => videoRow(videoId, entries, load)) : empty("Nothing has been archived yet."),
      ),
    );
  }
  mount(view, host);
  await load();
}

const FEATURE_LABELS = {
  glance: "Glance",
  summary: "Summary",
  answer: "Answer",
  triage: "Triage",
  analysis: "Analysis",
  captions: "Captions",
  cuts: "Cuts",
  cuts_vision: "Watched cuts",
  cuts_director: "Director (cuts you describe)",
};

const FEATURE_HINTS = {
  glance: "The short side-panel summary shown while you browse.",
  summary: "The long summary view and prompt-set summaries.",
  answer: "Questions you ask about a video.",
  triage: "Batch title scoring behind hide and mark.",
  analysis: "Insights and the deep inflation check.",
  captions: "Automatic translation of caption tracks.",
  cuts: "Building director's cuts from a chosen timeline.",
  cuts_vision: "Watching the video frame by frame to build a cut.",
  cuts_director: "Works out what you asked for and checks the finished cut.",
};

function fmtCost(cost) {
  return cost == null ? "unknown" : "$" + Number(cost).toFixed(4);
}

function usageTime(ms) {
  return ms == null ? "—" : fmtDuration(ms / 1000);
}

function featureCard(feature, aliases, windowDays, reload) {
  const sel = select(
    aliases.map((a) => ({ value: a, label: a })),
    feature.alias,
    async (next) => {
      try {
        await api("/v1/admin/features/" + encodeURIComponent(feature.feature), { method: "PUT", body: { alias: next } });
        toast("Alias set for " + feature.feature);
        await reload();
      } catch (err) {
        toast(errorText(err), "bad");
        await reload();
      }
    },
  );
  const head = h(
    "div",
    { class: "row between nowrap" },
    h(
      "div",
      {},
      h("div", { class: "row between nowrap" }, h("strong", { class: "job-title", text: FEATURE_LABELS[feature.feature] || feature.feature }), feature.overridden ? pill("overridden", "warn") : null),
      h("div", { class: "row" }, sel, feature.overridden ? button("Reset to default", async () => {
        if (!window.confirm("Reset " + feature.feature + " to the server default?")) return;
        try {
          await api("/v1/admin/features/" + encodeURIComponent(feature.feature), { method: "DELETE" });
          toast("Reset " + feature.feature + " to the server default");
          await reload();
        } catch (err) {
          toast(errorText(err), "bad");
          await reload();
        }
      }, { kind: "sec" }) : null),
    ),
  );
  const stats = h("div", { class: "stack" }, statRow("Calls", fmtNumber(feature.usage.calls)), statRow("Tokens", fmtNumber(feature.usage.tokens)), statRow("Cost", fmtCost(feature.usage.cost)), statRow("Median time", usageTime(feature.usage.median_ms)), statRow("p90 time", usageTime(feature.usage.p90_ms)));
  const since = note("Over the last " + Math.round(windowDays) + " days. Cost is estimated from tokens and [usage] price_usd_per_million; unknown for an alias with no price.");
  const changes = feature.changes && feature.changes.length
    ? note("History: " + feature.changes.map((c) => (c.from ? c.from : "default") + " → " + (c.to ? c.to : "default") + ", by " + c.by + " " + fmtAgo(c.at)).join("; "))
    : null;
  return card(FEATURE_LABELS[feature.feature] || feature.feature, head, stats, since, changes);
}

async function featuresPage(view) {
  const host = h("div", { class: "stack" });
  async function load() {
    const doc = await api("/v1/admin/features");
    mount(
      host,
      h("a", { class: "back", href: "#/admin", text: "Back to admin" }),
      h("h1", { class: "page-title", text: "Feature models" }),
      note("Choose the gateway alias each feature runs on. A choice overrides the server's configured model for everyone and takes effect on the next call; the default stays in config.toml."),
      card(
        "Feature models",
        doc.features.length
          ? doc.features.map((f) => featureCard(f, doc.aliases, doc.window_days, load))
          : empty("No feature is configured."),
      ),
    );
  }
  mount(view, host);
  await load();
}

export async function render(view, { rest }) {
  if (rest[0] === "archive") return archivePage(view);
  if (rest[0] === "features") return featuresPage(view);
  if (rest[0] === "llm-routes") return llmRoutesPage(view);
  if (rest[0] === "reading-sites") return readingSitesPage(view);
  if (rest[0] === "ledger") return ledger.render(view, { rest });
  if (rest[0] === "user" && rest[1]) return userSettingsPage(view, rest[1]);
  return usersPage(view);
}
