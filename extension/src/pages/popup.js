/**
 * The toolbar popup: the summary of the tab the viewer is on, drawn with the page's own controller and view — no
 * second controller and no second view. On open it asks the active tab of the window it is in, asks that tab's
 * content script for the video id, the video's facts and the diagnostics text (`page.video`), and falls back to the
 * video id in the tab's address when the page does not answer (still loading, or orphaned). `controller.show(id)`
 * then shows what the session already holds and the Summarize button asks the rest; the background makes the
 * requests and caches them, so a request still running when the popup closes ends in the cache. On the first
 * Summarize the controller asks that tab's content script for the watched page's own caption track (`page.captions`)
 * and uploads it before any summary is asked, the same order as the page's own panel.
 *
 * A toolbar popup does not hide the tab, so the page never sees a `visibilitychange`: every block that becomes ready
 * here answers with `page.refresh` to the tab, and the page reads the session's cache once more for the blocks it
 * does not hold — the same re-read the tab's visibility does.
 *
 * The DOM is one element with a shadow root linking `content/ui/styles.css` (it sets every colour on `:host` and
 * `:host([dark])`, so a plain stylesheet link in the page would give none) and `pages/popup.css`; the `dark`
 * attribute follows `prefers-color-scheme`. Built with `textContent` only, and every button spends a trusted click.
 */
import { createController } from "../content/controller.js";
import { render } from "../content/ui/view.js";
import { videoId } from "../content/site.js";
import { originPattern } from "../background/permissions.js";
import { YOUTUBE_ORIGINS } from "../shared/messages.js";
import { Phase } from "../shared/panelmodel.js";
import { t } from "../shared/strings.js";
import { permissionsContains, permissionsRequest, sendMessage, tabsGet, tabsQueryActive, tabsSendMessage } from "../shared/api.js";

export const POPUP_ID = "utubot-popup";
export const PANEL_STYLES = "../content/ui/styles.css";
export const POPUP_STYLES = "./popup.css";
/** A tab that is not a YouTube video: there is nothing to summarize here */
export const NO_VIDEO = "Open a YouTube video to summarize it";
/** The YouTube permission is missing: the notice's button requests both origins, a trusted click in a popup may (decision 9) */
export const NO_PERMISSION = "u·tubot is not allowed to run on YouTube";
const YOUTUBE_PATTERNS = YOUTUBE_ORIGINS.map((origin) => originPattern(origin));
/** The two blocks of a view state, in the order the controller draws them */
const SLOTS = ["short", "long"];

/**
 * The diagnostics of the page as one plain line: what the site layer found, and nothing of the server's, the
 * address, the token, the user or the title. A page that did not answer has no report, and an empty report is an
 * empty string.
 */
export function diagnosticsText(report) {
  if (!report || typeof report !== "object") {
    return "";
  }

  const parts = [];

  if (typeof report.siteKind === "string" && report.siteKind) {
    parts.push(`site ${report.siteKind}`);
  }

  if (typeof report.anchor === "string" && report.anchor) {
    parts.push(`anchor ${report.anchor}`);
  }

  parts.push(report.videoFound ? "video found" : "no video");
  parts.push(report.durationKnown ? "duration known" : "no duration");

  if (typeof report.navigationSignal === "string" && report.navigationSignal) {
    parts.push(report.navigationSignal);
  }

  return parts.join(" · ");
}

/**
 * The popup's own decisions, without a DOM: which tab, which video, which state to draw, and when the page hears
 * about it. Everything it touches is injected, so the unit tests drive it with fakes and the page wires the real
 * extension API, the real controller and the real view.
 *
 * @param deps.paint `(state)`: `{ kind: "video", view, handlers }`, `{ kind: "no-video" }` or `{ kind: "no-permission" }`
 * @param deps.queryTab the active tab of the window (a promise of a list); @param deps.readTab one tab by id
 * @param deps.sendToTab `(tabId, message)`: a message to the tab's content script
 * @param deps.allowed whether the YouTube permission is held; @param deps.requestYouTube `(patterns)`: asks the
 *   browser for those origins (the notice's button passes both), called synchronously inside the click; @param deps.idOf
 *   the pure video id parser of `site.js`
 * @param deps.makeController the page's controller factory; @param deps.setDark `(boolean)`; @param deps.testTabId
 *   the tab of the test build's `?tab=` hook, null in a release build
 */
export function createPopup(deps) {
  const send = deps.send ?? sendMessage;
  const paint = deps.paint ?? (() => {});
  const queryTab = deps.queryTab ?? tabsQueryActive;
  const readTab = deps.readTab ?? tabsGet;
  const sendToTab = deps.sendToTab ?? tabsSendMessage;
  const allowed = deps.allowed ?? (() => permissionsContains(YOUTUBE_PATTERNS));
  const requestYouTube = deps.requestYouTube ?? ((patterns) => permissionsRequest(patterns));
  const idOf = deps.idOf ?? videoId;
  const makeController = deps.makeController ?? createController;
  const matchMedia = deps.matchMedia ?? ((query) => globalThis.matchMedia?.(query)?.matches === true);
  const setDark = deps.setDark ?? (() => {});
  const testTabId = deps.testTabId ?? (() => null);

  let tabId = null;
  let facts = null;

  const readySeen = new Set();

  const controller = makeController({
    send,
    meta: () => facts?.meta ?? {},
    draw: onDraw,
    captions: async (video) => {
      if (tabId === null) {
        return null;
      }

      try {
        const answer = await sendToTab(tabId, { type: "page.captions", payload: { video_id: video } });

        return answer && typeof answer === "object" ? answer : null;
      } catch {
        // The page did not answer: today's server path stays
        return null;
      }
    },
  });

  function onDraw(viewState, handlers) {
    announceReady(viewState);
    paint({ kind: "video", view: viewState ?? null, handlers: handlers ?? {} });
  }

  /**
   * A block that became ready in the popup is news to the page, which hides nothing when a popup opens: tell it with
   * `page.refresh`, once per slot — a slot that is ready stays ready. A popup that shows no video tells it nothing.
   */
  function announceReady(viewState) {
    if (tabId === null || !controller.getVideoId()) {
      return;
    }

    for (const slot of SLOTS) {
      if (viewState?.[slot]?.phase !== Phase.READY || readySeen.has(slot)) {
        continue;
      }

      readySeen.add(slot);
      sendToTab(tabId, { type: "page.refresh", payload: {} }).catch(() => {});
    }
  }

  /**
   * What the popup shows for the tab it found: the video of the page when the page answers, its address alone when
   * it does not, the plain line of a tab that is not a video, and the settings line when YouTube is not allowed.
   */
  async function open() {
    setDark(matchMedia("(prefers-color-scheme: dark)"));

    const wanted = testTabId();
    let tab = null;

    try {
      tab = wanted === null ? (await queryTab())[0] ?? null : await readTab(wanted);
    } catch {
      tab = null;
    }

    tabId = typeof tab?.id === "number" ? tab.id : null;

    const id = idOf(typeof tab?.url === "string" ? tab.url : "");

    if (!id) {
      paint({ kind: "no-video" });
      return null;
    }

    let granted = true;

    try {
      granted = await allowed();
    } catch {
      granted = true;
    }

    if (granted === false) {
      paint({ kind: "no-permission" });
      return null;
    }

    if (tabId !== null) {
      try {
        facts = await sendToTab(tabId, { type: "page.video", payload: {} });
      } catch {
        // The page is still loading or its content script is orphaned: the address alone carries the video id
        facts = null;
      }
    }

    const shown = typeof facts?.videoId === "string" && facts.videoId ? facts.videoId : id;

    controller.show(shown);

    return shown;
  }

  /**
   * The notice's button: the request goes out synchronously — inside the click, before any await, as decision 9 and
   * `AGENTS.md` require — and the popup then opens again, so the notice goes when the grant lands and stays when the
   * request is refused or fails.
   */
  function allowYouTube() {
    const requested = requestYouTube(YOUTUBE_PATTERNS);

    return Promise.resolve(requested).catch(() => false).then(() => open());
  }

  return {
    open,
    allowYouTube,
    summarize: () => controller.summarize(),
    hint: () => controller.hint(),
    openSettings: () => controller.handlers.onOpenSettings(),
    diagnosticsText: () => diagnosticsText(facts?.diagnostics),
    getVideoId: () => controller.getVideoId(),
  };
}

function element(doc, name, className, text) {
  const node = doc.createElement(name);

  if (className) {
    node.className = className;
  }

  if (text !== undefined) {
    node.textContent = text;
  }

  return node;
}

function link(shadow, href) {
  const node = element(document, "link");

  node.rel = "stylesheet";
  node.href = href;
  shadow.append(node);
}

/** The test build's `?tab=` hook: the tab to ask about instead of the active one (a release build has no hook) */
function hookTabId() {
  if (!(typeof __UTUBOT_TEST__ !== "undefined" && __UTUBOT_TEST__)) {
    return null;
  }

  const raw = new URLSearchParams(window.location.search).get("tab");
  const id = Number(raw);

  return raw === null || raw === "" || !Number.isInteger(id) || id < 0 ? null : id;
}

/**
 * The test build's `?dark=` hook: the palette to draw without asking the system (`dark=1` dark, `dark=0` light,
 * absent the system's), so a screenshot does not depend on the machine's theme. A release build has no hook.
 */
function hookDark() {
  if (!(typeof __UTUBOT_TEST__ !== "undefined" && __UTUBOT_TEST__)) {
    return null;
  }

  const raw = new URLSearchParams(window.location.search).get("dark");

  return raw === null ? null : raw === "1";
}

/**
 * Builds the popup into `target`: the shadow root with the two stylesheets, the bar with the Summarize button, the
 * body the view draws into and the footer row. Returns the popup, already opened.
 */
export function mountPopup(target, deps = {}) {
  const shadow = target.attachShadow({ mode: "open" });

  link(shadow, PANEL_STYLES);
  link(shadow, POPUP_STYLES);

  const bar = element(document, "div", "bar");
  const symbol = element(document, "span", "symbol");

  symbol.append(element(document, "span", "symbol-play"));
  bar.append(symbol, element(document, "span", "name", "u·tubot"));

  const summarize = element(document, "button", "summarize", "Summarize");

  summarize.type = "button";
  summarize.hidden = true;
  bar.append(summarize);

  const body = element(document, "div", "body");
  const foot = element(document, "div", "foot");
  const settings = element(document, "button", "foot-button foot-settings", "Settings");
  const spacer = element(document, "span", "foot-spacer");
  const toggle = element(document, "button", "foot-button foot-toggle", "Diagnostics");
  const copy = element(document, "button", "foot-button foot-copy", t("utubot_view_copy"));
  const report = element(document, "p", "foot-report", "");

  settings.type = "button";
  toggle.type = "button";
  copy.type = "button";
  toggle.hidden = true;
  copy.hidden = true;
  report.hidden = true;
  foot.append(settings, spacer, toggle, copy, report);
  shadow.append(bar, body, foot);

  const copyText = deps.copy ?? ((text) => globalThis.navigator?.clipboard?.writeText?.(text)?.catch?.(() => {}));
  const publish = deps.publish ?? ((value) => {
    if (typeof __UTUBOT_TEST__ !== "undefined" && __UTUBOT_TEST__ && document.documentElement) {
      document.documentElement.setAttribute("data-utubot-popup", JSON.stringify(value));
    }
  });

  function spend(node, action) {
    node.addEventListener("click", (event) => {
      if (event?.isTrusted === false) {
        return;
      }

      action();
    });
  }

  function showReport(text) {
    report.textContent = text;
    toggle.hidden = !text;
    copy.hidden = !text;

    if (!text) {
      report.hidden = true;
    }
  }

  function describe(state) {
    const note = body.querySelector(".note");
    const hint = body.querySelector(".hint");
    const line = body.querySelector(".state-text");

    return {
      kind: state.kind,
      note: note ? note.textContent : null,
      hint: hint ? hint.textContent : null,
      blocks: [...body.querySelectorAll(".block")].map((card) => ({
        name: card.className.split(" ").find((name) => name.startsWith("block-")) ?? "",
        heading: card.querySelector(".block-heading")?.textContent ?? null,
        lead: card.querySelector(".block-lead")?.textContent ?? null,
        text: card.querySelector(".block-text")?.textContent ?? null,
        words: card.querySelector(".block-words")?.textContent ?? null,
        source: card.querySelector(".block-source")?.textContent ?? null,
        prompts: [...card.querySelectorAll(".prompt")].map((button) => button.textContent),
      })),
      state: line ? line.textContent : null,
      actions: [...body.querySelectorAll(".action")].map((button) => button.textContent),
      summarize: summarize.hidden ? null : summarize.textContent,
      dark: target.hasAttribute("dark"),
      settings: settings.textContent,
      report: report.textContent || null,
      reportShown: !report.hidden,
      buttons: [...shadow.querySelectorAll("button")].map((button) => button.textContent),
    };
  }

  function paint(state) {
    while (body.firstChild) {
      body.removeChild(body.firstChild);
    }

    if (state.kind === "video") {
      summarize.hidden = false;
      render(body, state.view ?? {}, state.handlers ?? {});

      if (!state.view) {
        body.append(element(document, "p", "hint", popup.hint()));
      }

      showReport(popup.diagnosticsText());
    } else {
      summarize.hidden = true;
      body.append(element(document, "p", "note", state.kind === "no-permission" ? NO_PERMISSION : NO_VIDEO));

      if (state.kind === "no-permission") {
        const actions = element(document, "div", "actions");
        const button = element(document, "button", "action action-allow", t("utubot_allow_on_youtube"));

        button.type = "button";
        spend(button, () => popup.allowYouTube());
        actions.append(button);
        body.append(actions);
      }

      showReport("");
    }

    publish(describe(state));
  }

  const popup = createPopup({
    ...deps,
    paint,
    setDark: (dark) => target.toggleAttribute("dark", (hookDark() ?? dark) === true),
    testTabId: deps.testTabId ?? hookTabId,
  });

  spend(summarize, () => popup.summarize());
  spend(settings, () => popup.openSettings());
  spend(toggle, () => {
    report.hidden = !report.hidden;
    toggle.setAttribute("aria-expanded", report.hidden ? "false" : "true");
  });
  spend(copy, () => copyText(report.textContent));
  shadow.addEventListener("focusin", () => {
    if (typeof __UTUBOT_TEST__ !== "undefined" && __UTUBOT_TEST__ && document.documentElement) {
      document.documentElement.setAttribute("data-utubot-popup-focus", shadow.activeElement?.textContent ?? "");
    }
  });

  popup.open().catch(() => {});

  return popup;
}

if (typeof document !== "undefined") {
  mountPopup(document.getElementById(POPUP_ID) ?? document.body);
}