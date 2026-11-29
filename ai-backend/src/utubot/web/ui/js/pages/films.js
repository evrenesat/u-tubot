import { api } from "../api.js";
import { h, mount } from "../dom.js";
import { button, card, empty, fmtNumber, note, pill, toast } from "../components.js";

const LABELS = { want_to_watch: "Want to watch", watched: "Watched", liked: "Liked", disliked: "Disliked" };
// Liked and disliked exclude each other on the server; the page mirrors it so a tap shows the result at once.
const EXCLUDES = { liked: "disliked", disliked: "liked" };
const TOGGLES = ["want_to_watch", "watched", "liked", "disliked"];

// The films library the u·tubot server keeps (the source of truth the TVs follow): one line per title with the same toggles as the TV.
export async function render(view) {
  const host = h("div", { class: "stack" });
  let titles = [];
  let filter = "all";

  async function load() {
    titles = (await api("/v1/films/states/titles")).titles;
    draw();
  }

  async function set(title, state, on) {
    await api("/v1/films/states", { method: "PUT", body: { title_id: title.title_id, state, on, type: title.type, name: title.name, origin: "web" } });
    await load();
  }

  function toggle(title, state) {
    const on = title.states.includes(state);
    // A series is watched per episode: its page line shows the count, the TV and Stremio set the episodes.
    if (state === "watched" && title.type === "series") return null;
    return button(LABELS[state], () => set(title, state, !on), { kind: on ? "primary" : "sec" });
  }

  function entry(title) {
    const episodes = title.watched_episodes.length;
    return h(
      "div",
      { class: "job" },
      h(
        "div",
        { class: "row nowrap" },
        title.poster ? h("img", { class: "thumb poster", src: title.poster, alt: "", loading: "lazy" }) : null,
        h("div", { class: "stack" }, h("strong", { class: "job-title", text: title.name }), h("div", { class: "row" }, pill(title.type === "series" ? "Series" : "Film"), episodes ? pill(fmtNumber(episodes) + (episodes === 1 ? " episode watched" : " episodes watched"), "ok") : null)),
      ),
      h("div", { class: "row" }, TOGGLES.map((state) => toggle(title, state)).filter(Boolean)),
      h(
        "div",
        { class: "row" },
        button(
          "Remove from library",
          async () => {
            await api("/v1/films/states/" + encodeURIComponent(title.title_id), { method: "DELETE", query: { origin: "web" } });
            toast("Removed");
            await load();
          },
          { kind: "danger" },
        ),
      ),
    );
  }

  function draw() {
    const shown = titles.filter((t) => filter === "all" || t.states.includes(filter) || (filter === "watched" && t.watched_episodes.length));
    const chips = ["all", ...TOGGLES].map((key) => button(key === "all" ? "All" : LABELS[key], async () => { filter = key; draw(); }, { kind: filter === key ? "primary" : "sec" }));
    mount(
      host,
      h("h1", { class: "page-title", text: "Films library" }),
      card(
        "Your titles",
        note("The server keeps this list and every TV follows it. Stremio has no like or dislike, so those stay in u·tubot; Want to watch and Watched sync with Stremio when it is on."),
        h("div", { class: "row" }, chips),
        shown.length ? shown.map(entry) : empty(titles.length ? "Nothing in this view." : "Nothing yet. Add titles from the TV, or sync Stremio."),
      ),
    );
  }

  mount(view, host);
  await load();
}
