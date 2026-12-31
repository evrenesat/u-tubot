import assert from "node:assert/strict";
import { test } from "node:test";

import { createPopup, diagnosticsText } from "../../src/pages/popup.js";

const WATCH = "https://www.youtube.com/watch?v=abcdefghijk";
const FIXTURE = "http://127.0.0.1:8080/watch?v=fixturelive";
const HOME = "https://www.youtube.com/";
const PAGE_FACTS = {
  videoId: "pagevid_1",
  meta: { video_id: "pagevid_1", title: "A film", channel: "A channel", duration_s: 60 },
  diagnostics: { siteKind: "www", navigationSignal: "poll", anchor: "secondary-inner", videoFound: true, durationKnown: true },
};

/**
 * The controller of the page, as a recorder: the popup's own decisions are what is under test here, so the fake
 * keeps the deps it was made with (to answer a `meta()`) and lets the test draw a view state through them.
 */
function fakeController() {
  const calls = [];
  let made = null;
  let draw = null;
  let shown = null;
  const controller = {
    show: (id) => {
      shown = id;
      calls.push(["show", id]);
    },
    summarize: () => calls.push(["summarize"]),
    refresh: () => calls.push(["refresh"]),
    dispose: () => calls.push(["dispose"]),
    expandIfAnswer: () => calls.push(["expandIfAnswer"]),
    handlers: { onOpenSettings: () => calls.push(["settings"]) },
    hint: () => "Press Summarize to summarize this video.",
    getVideoId: () => shown,
    getViewState: () => null,
  };

  return {
    calls,
    make: (deps) => {
      made = deps;
      draw = deps.draw;
      return controller;
    },
    meta: () => made?.meta?.(),
    captions: (video) => made?.captions?.(video),
    drawWith: (state) => draw(state, { onOpenSettings: () => {} }),
  };
}

function harness(overrides = {}) {
  const painted = [];
  const sent = [];
  const controller = fakeController();
  const deps = {
    paint: (state) => painted.push(state),
    queryTab: overrides.queryTab ?? (async () => [{ id: 7, url: overrides.url ?? WATCH }]),
    readTab: overrides.readTab ?? (async (id) => ({ id, url: overrides.url ?? WATCH })),
    sendToTab: overrides.sendToTab ?? (async (tabId, message) => {
      sent.push([tabId, message]);
      return overrides.facts === undefined ? PAGE_FACTS : overrides.facts;
    }),
    allowed: overrides.allowed ?? (async () => overrides.granted ?? true),
    requestYouTube: overrides.requestYouTube,
    idOf: overrides.idOf,
    makeController: controller.make,
    matchMedia: overrides.matchMedia ?? (() => overrides.dark === true),
    setDark: overrides.setDark ?? (() => {}),
    testTabId: overrides.testTabId ?? (() => null),
  };
  const popup = createPopup(deps);

  return { popup, painted, sent, controller };
}

test("the popup shows the video of the page when the page answers", async () => {
  const { popup, painted, sent, controller } = harness();

  assert.equal(await popup.open(), PAGE_FACTS.videoId);
  assert.deepEqual(sent, [[7, { type: "page.video", payload: {} }]]);
  assert.deepEqual(controller.calls, [["show", PAGE_FACTS.videoId]]);
  assert.deepEqual(painted, [], "nothing is drawn before the controller has an answer");
});

test("the video facts of the page are what the controller reads as meta", async () => {
  const { popup, controller } = harness();

  await popup.open();
  assert.equal(controller.meta().title, "A film");
  assert.equal(controller.meta().duration_s, 60);
});

test("the popup takes the video id from the address when the page does not answer", async () => {
  const { popup, controller, sent } = harness({
    url: FIXTURE,
    sendToTab: async (tabId, message) => {
      sent.push([tabId, message]);
      throw new Error("the receiver does not exist");
    },
  });

  assert.equal(await popup.open(), "fixturelive");
  assert.deepEqual(controller.calls, [["show", "fixturelive"]]);
});

test("a tab that is not a video says so and asks nothing", async () => {
  const { popup, painted, sent, controller } = harness({ url: HOME });

  assert.equal(await popup.open(), null);
  assert.deepEqual(painted.map((state) => state.kind), ["no-video"]);
  assert.deepEqual(sent, []);
  assert.deepEqual(controller.calls, []);
});

test("a popup that finds no tab says so", async () => {
  const { popup, painted } = harness({ queryTab: async () => [] });

  assert.equal(await popup.open(), null);
  assert.deepEqual(painted.map((state) => state.kind), ["no-video"]);
});

test("the popup says when YouTube is not allowed and asks the page nothing", async () => {
  const { popup, painted, sent, controller } = harness({ granted: false });

  assert.equal(await popup.open(), null);
  assert.deepEqual(painted.map((state) => state.kind), ["no-permission"]);
  assert.deepEqual(sent, []);
  assert.deepEqual(controller.calls, []);
});

test("the notice's button requests both origins in the click and the notice goes", async () => {
  const asked = [];
  let granted = false;
  const { popup, painted, controller } = harness({
    allowed: async () => granted,
    requestYouTube: async (patterns) => {
      asked.push(patterns);
      granted = true;
      return true;
    },
  });

  assert.equal(await popup.open(), null);
  assert.deepEqual(painted.map((state) => state.kind), ["no-permission"]);

  const pending = popup.allowYouTube();
  assert.deepEqual(asked, [["https://www.youtube.com/*", "https://m.youtube.com/*"]], "the request goes out in the click, before any await");
  await pending;

  assert.deepEqual(controller.calls, [["show", PAGE_FACTS.videoId]], "the popup opened again and shows the video: the notice goes");
});

test("a refused request keeps the notice", async () => {
  const { popup, painted } = harness({ granted: false, requestYouTube: async () => false });

  await popup.open();
  await popup.allowYouTube();

  assert.deepEqual(painted.map((state) => state.kind), ["no-permission", "no-permission"]);
});

test("a block that becomes ready tells the page to read the cache again, once per slot", async () => {
  const { popup, sent, controller } = harness();

  await popup.open();
  controller.drawWith({ long: { phase: "ready", text: "A summary" } });
  controller.drawWith({ short: { phase: "ready", text: "A glance" }, long: { phase: "ready", text: "A summary" } });
  controller.drawWith({ short: { phase: "ready", text: "A glance" }, long: { phase: "ready", text: "A summary" } });

  assert.deepEqual(
    sent.filter((entry) => entry[1].type === "page.refresh"),
    [
      [7, { type: "page.refresh", payload: {} }],
      [7, { type: "page.refresh", payload: {} }],
    ],
  );
});

test("no block becomes ready in a popup that never showed a video", async () => {
  const { popup, sent, controller } = harness({ url: HOME });

  await popup.open();
  controller.drawWith({ long: { phase: "ready", text: "A summary" } });

  assert.deepEqual(sent, []);
});

test("a failure of the refresh message stays inside the popup", async () => {
  const { popup, controller } = harness({
    sendToTab: async () => {
      throw new Error("the tab is gone");
    },
  });

  await popup.open();
  controller.drawWith({ long: { phase: "ready", text: "A summary" } });
});

test("the Summarize button and the settings link spend the controller", async () => {
  const { popup, controller } = harness();

  await popup.open();
  popup.summarize();
  popup.openSettings();

  assert.deepEqual(controller.calls, [["show", PAGE_FACTS.videoId], ["summarize"], ["settings"]]);
});

test("the popup's controller reads the watched tab's caption track through the tab channel", async () => {
  const tracks = {
    tracks: [{ lang: "tr", kind: "manual", name: "Turkish", format: "json3", body: "{\"events\":[]}", original: true }],
  };
  const { popup, controller, sent } = harness({
    sendToTab: async (tabId, message) => {
      sent.push([tabId, message]);

      if (message.type === "page.captions") {
        return tracks;
      }

      return PAGE_FACTS;
    },
  });

  await popup.open();
  assert.deepEqual(await controller.captions(PAGE_FACTS.videoId), tracks);
  assert.deepEqual(
    sent.filter((entry) => entry[1].type === "page.captions"),
    [[7, { type: "page.captions", payload: { video_id: PAGE_FACTS.videoId } }]],
  );
});

test("a caption read the tab does not answer falls back to no track", async () => {
  const { popup, controller } = harness({
    sendToTab: async (tabId, message) => {
      if (message.type === "page.captions") {
        throw new Error("the receiver does not exist");
      }

      return PAGE_FACTS;
    },
  });

  await popup.open();
  assert.equal(await controller.captions(PAGE_FACTS.videoId), null);
});

test("the dark attribute follows the preference of the browser", async () => {
  const dark = [];
  const light = [];

  await harness({ dark: true, setDark: (value) => dark.push(value) }).popup.open();
  await harness({ setDark: (value) => light.push(value) }).popup.open();

  assert.deepEqual(dark, [true]);
  assert.deepEqual(light, [false]);
});

test("the test hook asks about the tab it names instead of the active one", async () => {
  const asked = [];
  const { popup, controller } = harness({
    facts: null,
    testTabId: () => 12,
    readTab: async (id) => {
      asked.push(id);
      return { id, url: FIXTURE };
    },
    queryTab: async () => {
      asked.push("active");
      return [{ id: 7, url: WATCH }];
    },
  });

  assert.equal(await popup.open(), "fixturelive");
  assert.deepEqual(asked, [12]);
  assert.deepEqual(controller.calls, [["show", "fixturelive"]]);
});

test("the diagnostics of the page are one plain line and nothing of the server's", () => {
  assert.equal(
    diagnosticsText(PAGE_FACTS.diagnostics),
    "site www · anchor secondary-inner · video found · duration known · poll",
  );
  assert.equal(diagnosticsText(null), "");
  assert.equal(diagnosticsText({}), "no video · no duration");
  assert.equal(diagnosticsText({ videoFound: true, title: "A film", backend: "utubot.example.com" }), "video found · no duration");
});

test("the popup carries the diagnostics text of the page to its footer", async () => {
  const { popup } = harness();

  await popup.open();
  assert.equal(popup.diagnosticsText(), "site www · anchor secondary-inner · video found · duration known · poll");
});

test("a page that did not answer leaves the footer without diagnostics", async () => {
  const { popup } = harness({ facts: null });

  await popup.open();
  assert.equal(popup.diagnosticsText(), "");
});