import { ApiError, api, forgetSession, session } from "../api.js";
import { h, mount } from "../dom.js";
import { button, card, errorText, field, segmented, statRow, textInput, toast } from "../components.js";
import { getTheme, setTheme } from "../theme.js";

export async function render(view, { onSignedOut }) {
  const info = await api("/v1/auth/session");
  const current = textInput("", { type: "password", autocomplete: "current-password", maxlength: 512 });
  const next = textInput("", { type: "password", autocomplete: "new-password", maxlength: 512 });
  const msg = h("p", { class: "bad", text: "" });

  async function changePassword() {
    msg.textContent = "";
    try {
      const body = { new_password: next.value };
      if (info.has_password) body.current_password = current.value;
      const r = await api("/v1/me/password", { method: "PUT", body });
      if (r.csrf) session.csrf = r.csrf;
      current.value = "";
      next.value = "";
      toast("Password changed. Other sessions were signed out.");
    } catch (err) {
      msg.textContent = errorText(err);
    }
  }

  async function signOut() {
    try {
      await api("/v1/auth/logout", { method: "POST" });
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
    }
    forgetSession();
    onSignedOut();
  }

  const form = h(
    "form",
    { class: "stack", autocomplete: "on" },
    info.has_password ? field("Current password", current) : h("p", { class: "muted", text: "This account has no password yet. Set one to sign in with a username." }),
    field("New password", next, "At least 10 characters."),
    msg,
    button("Change password", changePassword, { kind: "primary", type: "submit" }),
  );
  form.addEventListener("submit", (e) => e.preventDefault());

  const services = await servicesCard();
  mount(
    view,
    h("h1", { class: "page-title", text: "Account" }),
    card("Signed in", statRow("User", info.user), statRow("Role", info.admin ? "admin" : "user"), statRow("Class", info.class), statRow("Session", info.via === "cookie" ? "browser session" : "token")),
    services,
    card("Password", form),
    card(
      "Theme",
      segmented(
        [
          ["auto", "Auto"],
          ["light", "Light"],
          ["dark", "Dark"],
        ],
        getTheme(),
        setTheme,
      ),
    ),
    card("Session", button("Sign out", signOut, { kind: "danger", full: true })),
  );
}

// The "Accounts and services" card: where a user sets the Real-Debrid token and the stream add-on address that
// the paired TV fetches. The values are stored encrypted; this page only ever shows that each is set and its last
// four characters, never the secret.
async function servicesCard() {
  const token = textInput("", { placeholder: "rd-api-token", type: "password" });
  const addon = textInput("", { placeholder: "https://torrentio.example/stream", type: "text" });
  const status = h("div", { class: "row" });
  const msg = h("p", { class: "bad", text: "" });

  async function refresh() {
    const { services } = await api("/v1/me/services");
    status.textContent = "";
    for (const [key, label] of [["realdebrid_token", "Real-Debrid"], ["addon_url", "Stream add-on"]]) {
      const info = services[key];
      status.appendChild(
        info
          ? h("span", { class: "pill ok", text: `${label} set •••${info.trailer}` })
          : h("span", { class: "pill", text: `${label} not set` }),
      );
    }
  }

  async function save() {
    msg.textContent = "";
    try {
      await api("/v1/me/services", {
        method: "PUT",
        body: { realdebrid_token: token.value.trim() || null, addon_url: addon.value.trim() || null },
      });
      token.value = "";
      addon.value = "";
      await refresh();
      toast("Saved. Your TV fetches these within a minute.");
    } catch (err) {
      msg.textContent = errorText(err);
    }
  }

  await refresh();
  return card(
    "Accounts and services",
    h("p", { class: "muted", text: "Sent to your TV, encrypted on the server. The server never uses your Real-Debrid token — it goes only from your TV." }),
    field("Real-Debrid API token", token, "Your account token from realdebrid.com."),
    field("Stream add-on address", addon, "Torrentio, Comet or MediaFusion address; the token may be part of it."),
    status,
    msg,
    button("Save", save, { kind: "primary", full: true }),
  );
}
