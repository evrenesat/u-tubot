import assert from "node:assert/strict";
import { test } from "node:test";

import { CAPTIONS_READ_TIMEOUT_MS, MAX_CAPTION_TRACK_BYTES, createSite, pickCaptionTrack, readPageCaptions, videoId } from "../../src/content/site.js";

const ID_A = "abcdefghijk";
const ID_B = "bbbbbbbbbbb";

class FakeElement {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.childNodes = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.className = "";
    this.ownText = "";
    this.parentNode = null;
    this.isConnected = false;
    this.style = { display: "block", visibility: "visible", position: "static" };
    this.rect = { width: 100, height: 50 };
    this.duration = Number.NaN;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  get firstChild() {
    return this.childNodes[0] ?? null;
  }

  append(...nodes) {
    for (const node of nodes) {
      node.parentNode = this;
      node.isConnected = true;
      this.childNodes.push(node);
    }
  }

  prepend(...nodes) {
    for (const node of nodes.reverse()) {
      node.parentNode = this;
      node.isConnected = true;
      this.childNodes.unshift(node);
    }
  }

  removeChild(node) {
    this.childNodes = this.childNodes.filter((child) => child !== node);
    node.parentNode = null;
    node.isConnected = false;
  }

  remove() {
    if (this.parentNode) {
      this.parentNode.removeChild(this);
    } else {
      this.isConnected = false;
    }
  }

  descendants() {
    const found = [];

    const walk = (node) => {
      for (const child of node.childNodes) {
        found.push(child);
        walk(child);
      }
    };

    walk(this);
    return found;
  }

  matches(selector) {
    if (selector === "video") {
      return this.tagName === "VIDEO";
    }

    if (selector === "a") {
      return this.tagName === "A";
    }

    if (selector.startsWith(".")) {
      return this.className.split(" ").includes(selector.slice(1));
    }

    if (selector.startsWith("#")) {
      return this.getAttribute("id") === selector.slice(1);
    }

    return false;
  }

  querySelector(selector) {
    return this.descendants().find((node) => node.matches(selector)) ?? null;
  }

  querySelectorAll(selector) {
    return this.descendants().filter((node) => node.matches(selector));
  }

  get textContent() {
    return this.ownText + this.childNodes.map((child) => child.textContent ?? "").join("");
  }

  set textContent(value) {
    this.ownText = String(value);
    this.childNodes = [];
  }

  getBoundingClientRect() {
    return this.rect;
  }

  addEventListener(type, listener) {
    const list = this.listeners.get(type) ?? [];
    list.push(listener);
    this.listeners.set(type, list);
  }

  removeEventListener(type, listener) {
    const list = this.listeners.get(type) ?? [];
    this.listeners.set(type, list.filter((entry) => entry !== listener));
  }
}

class FakeDocument extends FakeElement {
  constructor() {
    super("document");
    this.documentElement = new FakeElement("html");
    this.body = new FakeElement("body");
    this.documentElement.append(this.body);
    this.title = "";
    this.h1 = null;
    this.meta = null;
    this.player = null;
    this.secondaryInner = null;
    this.below = null;
    this.owner = null;
    this.throwOnQuery = false;
    this.isConnected = true;
  }

  createElement(tag) {
    return new FakeElement(tag);
  }

  querySelector(selector) {
    if (this.throwOnQuery) {
      throw new Error("the page shape broke");
    }

    if (selector === 'meta[name="utubot-fixture-site"]') {
      return this.meta;
    }

    if (selector === "h1") {
      return this.h1;
    }

    if (selector === "#movie_player") {
      return this.player;
    }

    if (selector === "#secondary-inner") {
      return this.secondaryInner;
    }

    if (selector === "#below") {
      return this.below;
    }

    if (selector === "#owner") {
      return this.owner;
    }

    return null;
  }

  querySelectorAll(selector) {
    return [];
  }
}

class FakeWindow extends FakeElement {
  constructor() {
    super("window");
    this.navigation = null;
  }
}

function fakeClock() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();

  return {
    now: () => now,
    setTimeout(callback, ms) {
      const id = nextId++;
      timers.set(id, { id, at: now + Math.max(0, ms ?? 0), callback });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    advance(ms) {
      const target = now + ms;

      for (;;) {
        let next = null;

        for (const timer of timers.values()) {
          if (timer.at <= target && (!next || timer.at < next.at || (timer.at === next.at && timer.id < next.id))) {
            next = timer;
          }
        }

        if (!next) {
          break;
        }

        timers.delete(next.id);
        now = next.at;
        next.callback();
      }

      now = target;
    },
    pending() {
      return timers.size;
    },
  };
}

function setup(overrides = {}) {
  const clock = fakeClock();
  const document = new FakeDocument();
  const window = new FakeWindow();
  const location = { pathname: "/watch", search: `?v=${ID_A}`, hostname: "www.youtube.com" };
  const api = { runtime: { id: "extension-context" } };
  const warnings = [];
  const environment = {
    document,
    window,
    location,
    api,
    console: { warn: (message) => warnings.push(message) },
    setTimeout: (callback, ms) => clock.setTimeout(callback, ms),
    clearTimeout: (handle) => clock.clearTimeout(handle),
    now: clock.now,
    getComputedStyle: (element) => element.style,
    test: false,
    ...overrides,
  };
  const site = createSite(environment);

  return { site, clock, document, window, location, api, warnings };
}

function addMainVideo(document, options = {}) {
  const player = new FakeElement("div");
  player.setAttribute("id", "movie_player");
  const video = new FakeElement("video");
  video.duration = options.duration ?? 240;

  if (options.display) {
    video.style.display = options.display;
  }

  if (options.rect) {
    video.rect = options.rect;
  }

  player.append(video);
  document.player = player;
  return { player, video };
}

function addOwner(document, text = "Fixture Channel") {
  const owner = new FakeElement("div");
  owner.setAttribute("id", "owner");
  const link = new FakeElement("a");
  link.className = "channel";
  link.textContent = text;
  owner.append(link);
  document.owner = owner;
  return owner;
}

test("videoId reads watch, shorts and live ids of exactly eleven characters", () => {
  assert.equal(videoId({ pathname: "/watch", search: `?v=${ID_A}` }), ID_A);
  assert.equal(videoId(`/watch?v=${ID_A}`), ID_A);
  assert.equal(videoId(`https://www.youtube.com/watch?v=${ID_A}&list=abc`), ID_A);
  assert.equal(videoId(`/shorts/${ID_A}`), ID_A);
  assert.equal(videoId(`/shorts/${ID_A}/`), ID_A);
  assert.equal(videoId(`/live/${ID_A}?feature=share`), ID_A);
  assert.equal(videoId({ pathname: `/shorts/${ID_A}`, search: "" }), ID_A);
});

test("videoId refuses anything else", () => {
  for (const bad of [
    { pathname: "/watch", search: "?v=short" },
    { pathname: "/watch", search: "?v=abcdefghijkl" },
    { pathname: "/watch", search: "?v=abcdefghij!" },
    { pathname: "/watch", search: "" },
    { pathname: `/results?v=${ID_A}`, search: `?v=${ID_A}` },
    { pathname: `/shorts/${ID_A}/extra`, search: "" },
    { pathname: "/watch/extra", search: `?v=${ID_A}` },
    { pathname: `/live/${ID_A}extra`, search: "" },
    null,
    undefined,
    "",
  ]) {
    assert.equal(videoId(bad), null, JSON.stringify(bad));
  }
});

test("siteKind is the desktop site by default and m.youtube.com is the mobile one", () => {
  const ctx = setup();
  assert.equal(ctx.site.siteKind(), "www");

  ctx.location.hostname = "m.youtube.com";
  assert.equal(ctx.site.siteKind(), "m");

  ctx.location.hostname = "www.youtube.com";
  assert.equal(ctx.site.siteKind(), "www");

  ctx.location.hostname = "other.example";
  assert.equal(ctx.site.siteKind(), "www");
});

test("siteKind reads the fixture override only in the test build", () => {
  const ctx = setup({ test: true });
  const meta = new FakeElement("meta");
  meta.setAttribute("content", "m");
  ctx.document.meta = meta;

  assert.equal(ctx.site.siteKind(), "m");

  meta.setAttribute("content", "www");
  assert.equal(ctx.site.siteKind(), "www");

  ctx.document.meta = null;
  ctx.location.hostname = "m.youtube.com";
  assert.equal(ctx.site.siteKind(), "m");

  const release = setup({ test: false });
  const releaseMeta = new FakeElement("meta");
  releaseMeta.setAttribute("content", "m");
  release.document.meta = releaseMeta;
  assert.equal(release.site.siteKind(), "www");
});

test("videoMeta reads the id, title, channel and the main video's duration", () => {
  const ctx = setup();
  ctx.document.title = "Fixture live stream - YouTube";
  ctx.document.h1 = new FakeElement("h1");
  ctx.document.h1.textContent = "Heading fallback";
  addOwner(ctx.document, "Fixture Channel");
  addMainVideo(ctx.document, { duration: 240 });

  assert.deepEqual(ctx.site.videoMeta(), {
    video_id: ID_A,
    title: "Fixture live stream",
    channel: "Fixture Channel",
    duration_s: 240,
  });
});

test("videoMeta takes the title from the h1 when the document title has nothing left", () => {
  const ctx = setup();
  ctx.document.title = "";
  ctx.document.h1 = new FakeElement("h1");
  ctx.document.h1.textContent = "  Heading text  ";

  assert.deepEqual(ctx.site.videoMeta(), { video_id: ID_A, title: "Heading text" });

  ctx.document.title = "   ";
  assert.deepEqual(ctx.site.videoMeta(), { video_id: ID_A, title: "Heading text" });

  ctx.document.title = "No suffix";
  assert.deepEqual(ctx.site.videoMeta(), { video_id: ID_A, title: "No suffix" });
});

test("videoMeta omits every field it did not find", () => {
  const ctx = setup();
  ctx.location.pathname = "/results";
  ctx.location.search = "";

  assert.deepEqual(ctx.site.videoMeta(), {});
});

test("videoMeta reports a live video when the main duration is not finite", () => {
  const ctx = setup();
  ctx.document.title = "Fixture live stream - YouTube";
  addOwner(ctx.document);
  addMainVideo(ctx.document, { duration: Infinity });

  assert.deepEqual(ctx.site.videoMeta(), {
    video_id: ID_A,
    title: "Fixture live stream",
    channel: "Fixture Channel",
    is_live: true,
  });
});

test("the main video is the visible video inside #movie_player with a duration, never a hover preview", () => {
  const ctx = setup();
  const preview = new FakeElement("video");
  preview.duration = 90;
  ctx.document.body.append(preview);
  addMainVideo(ctx.document, { duration: 240 });

  assert.deepEqual(ctx.site.videoMeta().duration_s, 240);
  assert.equal(ctx.site.videoMeta().is_live, undefined);

  const hidden = new FakeElement("video");
  hidden.duration = 300;
  hidden.style.display = "none";
  ctx.document.player.prepend(hidden);

  assert.deepEqual(ctx.site.videoMeta().duration_s, 240, "the hidden video inside the player is skipped");
});

test("a video with no duration (NaN) is not the main video", () => {
  const ctx = setup();
  ctx.document.title = "No duration - YouTube";
  const preview = new FakeElement("video");
  preview.duration = 90;
  ctx.document.body.append(preview);
  addMainVideo(ctx.document, { duration: Number.NaN });

  assert.deepEqual(ctx.site.videoMeta(), { video_id: ID_A, title: "No duration" });
});

test("the visible video with a zero rect is skipped", () => {
  const ctx = setup();
  addMainVideo(ctx.document, { duration: 240, rect: { width: 0, height: 0 } });

  assert.deepEqual(ctx.site.videoMeta(), { video_id: ID_A });
});

test("onVideoChange fires once per change of video id or path across every signal", () => {
  const ctx = setup();
  const calls = [];

  ctx.site.onVideoChange((change) => calls.push(change));
  assert.deepEqual(calls, []);

  ctx.location.search = `?v=${ID_B}`;
  ctx.document.listeners.get("yt-navigate-start")[0]();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].videoId, ID_B);

  ctx.document.listeners.get("yt-navigate-finish")[0]();
  ctx.clock.advance(1000);
  assert.equal(calls.length, 1, "the finish event and the poll see the same snapshot");

  ctx.location.pathname = "/results";
  ctx.location.search = "";
  ctx.document.listeners.get("yt-navigate-finish")[0]();
  assert.equal(calls.length, 2);
  assert.equal(calls[1].path, "/results");

  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_B}`;
  ctx.document.listeners.get("yt-navigate-start")[0]();
  assert.equal(calls.length, 3);
  assert.equal(calls[2].videoId, ID_B);

  ctx.location.search = `?v=${ID_B}&list=xyz`;
  ctx.document.listeners.get("yt-navigate-finish")[0]();
  ctx.clock.advance(1000);
  assert.equal(calls.length, 3, "a changed query with the same path and video id does not fire");
});

test("diagnostics names the navigation signal that fired last", () => {
  const ctx = setup();
  ctx.site.onVideoChange(() => {});

  ctx.location.search = `?v=${ID_B}`;
  ctx.document.listeners.get("yt-navigate-start")[0]();
  ctx.document.listeners.get("yt-navigate-finish")[0]();
  assert.equal(ctx.site.diagnostics().navigationSignal, "yt-navigate-finish");

  ctx.location.search = `?v=${ID_A}`;
  ctx.clock.advance(1000);
  assert.equal(ctx.site.diagnostics().navigationSignal, "poll");
});

test("the 500 ms URL poll is the net when no event fires", () => {
  const ctx = setup();
  const calls = [];

  ctx.site.onVideoChange(() => calls.push("changed"));
  ctx.clock.advance(499);
  ctx.location.search = `?v=${ID_B}`;
  ctx.clock.advance(1);
  assert.deepEqual(calls, ["changed"]);
  assert.equal(ctx.site.diagnostics().navigationSignal, "poll");

  ctx.clock.advance(1000);
  assert.deepEqual(calls, ["changed"]);
});

test("popstate fires the same change check", () => {
  const ctx = setup();
  const calls = [];

  ctx.site.onVideoChange((change) => calls.push(change.videoId));
  ctx.location.search = `?v=${ID_B}`;
  ctx.window.listeners.get("popstate")[0]();

  assert.deepEqual(calls, [ID_B]);
  assert.equal(ctx.site.diagnostics().navigationSignal, "popstate");

  ctx.clock.advance(1000);
  assert.deepEqual(calls, [ID_B]);
});

test("the Navigation API navigate event fires the same check", () => {
  const ctx = setup();
  const navigation = new FakeElement("navigation");
  ctx.window.navigation = navigation;
  const calls = [];

  ctx.site.onVideoChange((change) => calls.push(change.videoId));
  navigation.listeners.get("navigate")[0]();
  ctx.location.search = `?v=${ID_B}`;
  ctx.clock.advance(0);

  assert.deepEqual(calls, [ID_B]);
  assert.equal(ctx.site.diagnostics().navigationSignal, "navigation");

  ctx.clock.advance(1000);
  assert.deepEqual(calls, [ID_B]);
});

test("the mobile state-navigateend event fires the same check", () => {
  const ctx = setup();
  ctx.location.hostname = "m.youtube.com";
  const calls = [];

  ctx.site.onVideoChange((change) => calls.push(change.videoId));
  ctx.location.search = `?v=${ID_B}`;
  ctx.window.listeners.get("state-navigateend")[0]();

  assert.deepEqual(calls, [ID_B]);
  assert.equal(ctx.site.diagnostics().navigationSignal, "state-navigateend");

  ctx.clock.advance(1000);
  assert.deepEqual(calls, [ID_B]);
});

test("the browser without the Navigation API is watched without it", () => {
  const ctx = setup();
  const calls = [];

  ctx.site.onVideoChange((change) => calls.push(change.videoId));
  ctx.location.search = `?v=${ID_B}`;
  ctx.window.listeners.get("popstate")[0]();

  assert.deepEqual(calls, [ID_B]);
});

test("the returned unsubscribe stops the listeners and the poll", () => {
  const ctx = setup();
  const calls = [];
  const stop = ctx.site.onVideoChange((change) => calls.push(change.videoId));

  stop();
  ctx.location.search = `?v=${ID_B}`;
  assert.equal((ctx.document.listeners.get("yt-navigate-finish") ?? []).length, 0);
  assert.equal((ctx.document.listeners.get("yt-navigate-start") ?? []).length, 0);
  assert.equal((ctx.window.listeners.get("popstate") ?? []).length, 0);
  assert.equal((ctx.window.listeners.get("state-navigateend") ?? []).length, 0);
  ctx.clock.advance(2000);

  assert.deepEqual(calls, []);
  assert.equal(ctx.clock.pending(), 0);
});

test("panelAnchor prefers #secondary-inner, then #below", async () => {
  const ctx = setup();
  const secondaryInner = new FakeElement("div");
  secondaryInner.setAttribute("id", "secondary-inner");
  const below = new FakeElement("div");
  below.setAttribute("id", "below");
  ctx.document.secondaryInner = secondaryInner;
  ctx.document.below = below;

  assert.equal(await ctx.site.panelAnchor(), secondaryInner);
  assert.equal(ctx.site.diagnostics().anchor, "secondary-inner");

  ctx.document.secondaryInner = null;
  assert.equal(await ctx.site.panelAnchor(), below);
  assert.equal(ctx.site.diagnostics().anchor, "below");
});

test("panelAnchor waits for a real anchor that arrives within five seconds", async () => {
  const ctx = setup();
  const pending = ctx.site.panelAnchor();
  ctx.clock.advance(200);

  const below = new FakeElement("div");
  below.setAttribute("id", "below");
  ctx.document.below = below;
  ctx.clock.advance(100);

  assert.equal(await pending, below);
  assert.equal(ctx.site.diagnostics().anchor, "below");
});

test("panelAnchor creates a fixed box at the bottom right after five seconds without anchors", async () => {
  const ctx = setup();
  const pending = ctx.site.panelAnchor();

  ctx.clock.advance(4999);
  assert.equal(ctx.document.body.childNodes.length, 0, "no box before the five seconds are out");

  ctx.clock.advance(1);
  const box = await pending;

  assert.equal(box.getAttribute("id"), "utubot-fallback-anchor");
  assert.equal(box.style.position, "fixed");
  assert.equal(box.style.right, "16px");
  assert.equal(box.style.bottom, "16px");
  assert.equal(ctx.document.body.childNodes[0], box);
  assert.equal(ctx.site.diagnostics().anchor, "fallback");
});

test("panelAnchor reuses the fallback and drops it when a real anchor appears", async () => {
  const ctx = setup();
  const pending = ctx.site.panelAnchor();
  ctx.clock.advance(5000);
  const box = await pending;

  assert.equal(await ctx.site.panelAnchor(), box);
  assert.equal(ctx.document.body.childNodes.filter((node) => node.getAttribute("id") === "utubot-fallback-anchor").length, 1);

  const below = new FakeElement("div");
  below.setAttribute("id", "below");
  ctx.document.below = below;

  assert.equal(await ctx.site.panelAnchor(), below);
  assert.equal(ctx.document.body.childNodes.includes(box), false);
  assert.equal(ctx.site.diagnostics().anchor, "below");
});

test("clearFallback cancels a pending anchor wait, so leaving the watch page leaves no stray box", async () => {
  const ctx = setup();
  const pending = ctx.site.panelAnchor();
  ctx.clock.advance(100);

  ctx.site.clearFallback();

  assert.equal(await pending, null, "the wait ended when the page was left");
  ctx.clock.advance(5000);

  assert.equal(ctx.document.body.childNodes.length, 0, "the old deadline added no box to the page we left");
  assert.equal(ctx.site.diagnostics().anchor, null);
  assert.equal(ctx.clock.pending(), 0);
});

test("a newer panelAnchor call cancels an older pending wait", async () => {
  const ctx = setup();
  const first = ctx.site.panelAnchor();
  ctx.clock.advance(100);

  const below = new FakeElement("div");
  below.setAttribute("id", "below");
  ctx.document.below = below;

  const second = await ctx.site.panelAnchor();

  assert.equal(second, below);
  assert.equal(await first, null, "the older wait resolved null instead of keeping its timer");
  assert.equal(ctx.site.diagnostics().anchor, "below");

  ctx.clock.advance(5000);
  assert.equal(ctx.document.body.childNodes.length, 0, "the older deadline added no box");
  assert.equal(ctx.clock.pending(), 0);
});

test("diagnostics carries only the site facts, never a title, channel, address or token", () => {
  const ctx = setup();
  ctx.document.title = "Secret Fixture Title - YouTube";
  addOwner(ctx.document, "Secret Channel");
  addMainVideo(ctx.document, { duration: 240 });
  ctx.site.onVideoChange(() => {});

  const report = ctx.site.diagnostics();

  assert.deepEqual(Object.keys(report).sort(), ["anchor", "durationKnown", "navigationSignal", "siteKind", "videoFound"]);
  assert.equal(report.siteKind, "www");
  assert.equal(report.videoFound, true);
  assert.equal(report.durationKnown, true);

  const text = JSON.stringify(report);
  assert.equal(text.includes("Secret Fixture Title"), false);
  assert.equal(text.includes("Secret Channel"), false);
  assert.equal(text.includes("127.0.0"), false);
  assert.equal(text.includes("utb_"), false);
});

test("diagnostics reports video found and duration known from the main video", () => {
  const ctx = setup();
  addMainVideo(ctx.document, { duration: Infinity });

  assert.equal(ctx.site.diagnostics().videoFound, true);
  assert.equal(ctx.site.diagnostics().durationKnown, false);

  ctx.document.player.childNodes[0].duration = 300;
  assert.equal(ctx.site.diagnostics().durationKnown, true);
});

test("every timer checks the extension context and tears everything down when it is gone", () => {
  const ctx = setup();
  const orphaned = [];
  const changes = [];

  ctx.site.onOrphaned(() => orphaned.push("orphaned"));
  ctx.site.onVideoChange(() => changes.push("changed"));
  ctx.clock.advance(1000);

  ctx.api.runtime.id = undefined;
  ctx.clock.advance(500);

  assert.deepEqual(orphaned, ["orphaned"]);
  assert.equal(ctx.clock.pending(), 0, "no timer survives the orphan");

  assert.equal((ctx.document.listeners.get("yt-navigate-finish") ?? []).length, 0);
  assert.equal((ctx.window.listeners.get("popstate") ?? []).length, 0);

  ctx.location.search = `?v=${ID_B}`;
  ctx.clock.advance(5000);

  assert.deepEqual(orphaned, ["orphaned"], "the orphan listener is called once");
  assert.deepEqual(changes, []);
  assert.equal(ctx.site.isAlive(), false);
});

test("an event listener also notices the gone context and calls the orphan listener once", () => {
  const ctx = setup();
  const orphaned = [];

  ctx.site.onOrphaned(() => orphaned.push("orphaned"));
  ctx.site.onVideoChange(() => {});
  ctx.api.runtime.id = undefined;

  ctx.location.search = `?v=${ID_B}`;
  ctx.document.listeners.get("yt-navigate-finish")[0]();
  ctx.clock.advance(5000);

  assert.deepEqual(orphaned, ["orphaned"]);
  assert.equal(ctx.clock.pending(), 0);
});

test("an orphan during the anchor wait resolves null and leaves no fallback box", async () => {
  const ctx = setup();
  const orphaned = [];
  ctx.site.onOrphaned(() => orphaned.push("orphaned"));

  const pending = ctx.site.panelAnchor();
  ctx.clock.advance(100);
  ctx.api.runtime.id = undefined;
  ctx.clock.advance(100);

  assert.equal(await pending, null);
  assert.deepEqual(orphaned, ["orphaned"]);
  assert.equal(ctx.document.body.childNodes.length, 0);
  assert.equal(ctx.clock.pending(), 0);
});

test("an error thrown in site.js logs once under the u-tubot prefix, turns the panel off and changes nothing in the page", async () => {
  const ctx = setup();
  const disabled = [];
  const before = ctx.document.body.childNodes.length;

  ctx.site.onDisabled((error) => disabled.push(error.message));
  ctx.document.throwOnQuery = true;

  assert.deepEqual(ctx.site.videoMeta(), {});
  assert.equal(ctx.warnings.length, 1);
  assert.match(ctx.warnings[0], /^u-tubot: /);
  assert.deepEqual(disabled, ["the page shape broke"]);
  assert.equal(ctx.document.body.childNodes.length, before);
  assert.equal(ctx.clock.pending(), 0);

  ctx.document.throwOnQuery = false;
  assert.deepEqual(ctx.site.diagnostics(), {}, "after the error the site layer stays off");
  assert.equal(ctx.warnings.length, 1, "the log happens once");
  assert.deepEqual(disabled, ["the page shape broke"], "the disabled listener is called once");
});

test("an error thrown while waiting for the anchor turns the panel off and resolves null", async () => {
  const ctx = setup();
  const disabled = [];
  ctx.site.onDisabled((error) => disabled.push(error.message));

  const pending = ctx.site.panelAnchor();
  ctx.clock.advance(100);
  ctx.document.throwOnQuery = true;
  ctx.clock.advance(100);

  assert.equal(await pending, null);
  assert.equal(ctx.warnings.length, 1);
  assert.match(ctx.warnings[0], /^u-tubot: /);
  assert.deepEqual(disabled, ["the page shape broke"]);
  assert.equal(ctx.document.body.childNodes.length, 0, "no box was added to the page");
  assert.equal(ctx.clock.pending(), 0);
});

function captionResponse(tracks = [], originalLanguage = "tr", videoId = ID_A) {
  return {
    videoDetails: { videoId, defaultAudioLanguage: originalLanguage },
    captions: { playerCaptionsTracklistRenderer: { captionTracks: tracks, defaultAudioLanguage: originalLanguage } },
  };
}

function captionTrack(lang, options = {}) {
  return {
    baseUrl: options.baseUrl ?? `https://www.youtube.com/api/timedtext?v=${ID_A}&lang=${lang}`,
    languageCode: lang,
    name: { simpleText: options.name ?? lang },
    ...(options.kind === "auto" ? { kind: "asr", vssId: `a.${lang}` } : { vssId: `.${lang}` }),
  };
}

function captionFetch(body = '{"events":[]}', calls = []) {
  return async (url, options) => {
    calls.push({ url: new URL(url), options });
    return { ok: true, text: async () => body };
  };
}

test("pickCaptionTrack prefers the original language, then manual before auto, and skips translated or dubbed tracks", () => {
  const tracks = [
    captionTrack("en"),
    captionTrack("tr", { kind: "auto", name: "Turkish (auto)" }),
    captionTrack("tr", { name: "Turkish" }),
    captionTrack("de", { baseUrl: "https://www.youtube.com/api/timedtext?v=x&tlang=de" }),
    captionTrack("fr", { baseUrl: "https://www.youtube.com/api/timedtext?v=x&variant=timing-optimized" }),
  ];
  assert.equal(pickCaptionTrack(tracks, "tr").languageCode, "tr");
  assert.equal(pickCaptionTrack(tracks, "tr").name.simpleText, "Turkish");
  assert.equal(pickCaptionTrack(tracks, "en").name.simpleText, "en");

  assert.equal(pickCaptionTrack([captionTrack("tr", { kind: "auto" }), captionTrack("en")], "tr").languageCode, "tr", "original auto beats another language's manual");
  assert.equal(pickCaptionTrack([captionTrack("tr", { baseUrl: "x&tlang=tr" })], "tr"), null);
  assert.equal(pickCaptionTrack([{ baseUrl: "https://www.youtube.com/api/timedtext", languageCode: "bad lang!" }], "tr"), null);
});

test("readCaptionTrack reads the page's own Turkish track through the page's session and returns only text and language", async () => {
  const calls = [];
  const ctx = setup({
    fetch: captionFetch('{"events":[{"segs":[{"utf8":"Merhaba"}]}]}', calls),
    AbortController: globalThis.AbortController,
  });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_A}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.ytInitialPlayerResponse = captionResponse([
    captionTrack("en"),
    captionTrack("tr", { kind: "auto" }),
    captionTrack("tr", { name: "Turkish" }),
  ]);

  const found = await ctx.site.readCaptionTrack(ID_A);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url.pathname, "/api/timedtext");
  assert.equal(calls[0].url.searchParams.get("lang"), "tr");
  assert.equal(calls[0].url.searchParams.get("fmt"), "json3");
  assert.equal(calls[0].options.credentials, "include");
  assert.equal(calls[0].options.cache, "no-store");
  assert.deepEqual(found, {
    tracks: [{ lang: "tr", kind: "manual", name: "Turkish", format: "json3", body: '{"events":[{"segs":[{"utf8":"Merhaba"}]}]}', original: true }],
  });
  assert.equal(Object.hasOwn(found.tracks[0], "cookie"), false);
});

test("readCaptionTrack reads the page world's response through wrappedJSObject", async () => {
  const calls = [];
  const ctx = setup({
    fetch: captionFetch('{"events":[]}', calls),
    AbortController: globalThis.AbortController,
  });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_A}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.wrappedJSObject = { ytInitialPlayerResponse: captionResponse([captionTrack("tr")]) };

  const found = await ctx.site.readCaptionTrack(ID_A);
  assert.equal(found.tracks[0].lang, "tr");
  assert.equal(calls.length, 1);
});

test("readCaptionTrack copies page-world tracks whose array methods are denied before picking", async () => {
  const calls = [];
  const ctx = setup({
    fetch: captionFetch('{"events":[]}', calls),
    AbortController: globalThis.AbortController,
  });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_A}`;
  ctx.location.origin = "https://www.youtube.com";
  const denied = () => {
    throw new Error("Permission denied to access object");
  };
  const runs = [{ text: "Turkish" }];
  runs.map = denied;
  const raw = [
    {
      baseUrl: `https://www.youtube.com/api/timedtext?v=${ID_A}&lang=tr`,
      languageCode: "tr",
      name: { runs },
      vssId: ".tr",
    },
  ];
  raw.filter = denied;
  raw.map = denied;
  raw.sort = denied;
  ctx.window.wrappedJSObject = { ytInitialPlayerResponse: captionResponse(raw) };

  const found = await ctx.site.readCaptionTrack(ID_A);
  assert.equal(found.tracks[0].lang, "tr");
  assert.equal(found.tracks[0].name, "Turkish");
  assert.equal(calls.length, 1);
});

test("readCaptionTrack returns null when the page lists no track, the fetch fails or the track is too large", async () => {
  const ctx = setup({ fetch: captionFetch("WEBVTT"), AbortController: globalThis.AbortController });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_A}`;
  ctx.location.origin = "https://www.youtube.com";

  ctx.window.ytInitialPlayerResponse = captionResponse([]);
  assert.equal(await ctx.site.readCaptionTrack(ID_A), null);

  ctx.window.ytInitialPlayerResponse = captionResponse([captionTrack("tr")]);
  const failing = setup({ fetch: async () => ({ ok: false, text: async () => "" }), AbortController: globalThis.AbortController });
  failing.location.pathname = "/watch";
  failing.location.search = `?v=${ID_A}`;
  failing.location.origin = "https://www.youtube.com";
  failing.window.ytInitialPlayerResponse = captionResponse([captionTrack("tr")]);
  assert.equal(await failing.site.readCaptionTrack(ID_A), null);

  const huge = "x".repeat(MAX_CAPTION_TRACK_BYTES + 1);
  const big = setup({ fetch: captionFetch(huge), AbortController: globalThis.AbortController });
  big.location.pathname = "/watch";
  big.location.search = `?v=${ID_A}`;
  big.location.origin = "https://www.youtube.com";
  big.window.ytInitialPlayerResponse = captionResponse([captionTrack("tr")]);
  assert.equal(await big.site.readCaptionTrack(ID_A), null);
});

test("readCaptionTrack gives up at the few-second limit and leaves no timer behind", async () => {
  const ctx = setup({
    fetch: (url, options) =>
      new Promise((resolve, reject) => {
        options.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
      }),
    AbortController: globalThis.AbortController,
  });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_A}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.ytInitialPlayerResponse = captionResponse([captionTrack("tr")]);

  const pending = ctx.site.readCaptionTrack(ID_A);
  ctx.clock.advance(CAPTIONS_READ_TIMEOUT_MS - 1);
  assert.equal(ctx.clock.pending(), 1, "the fetch timer is still armed");

  ctx.clock.advance(1);
  assert.equal(await pending, null);
  assert.equal(ctx.clock.pending(), 0);
});

test("readCaptionTrack refuses a base URL outside YouTube's caption origins", async () => {
  const calls = [];
  const ctx = setup({ fetch: captionFetch("WEBVTT", calls), AbortController: globalThis.AbortController });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_A}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.ytInitialPlayerResponse = captionResponse([captionTrack("tr", { baseUrl: "https://evil.example/api/timedtext" })]);

  assert.equal(await ctx.site.readCaptionTrack(ID_A), null);
  assert.equal(calls.length, 0);
});

test("readCaptionTrack rejects a stale page response of another video before fetching", async () => {
  const calls = [];
  const ctx = setup({ fetch: captionFetch('{"events":[]}', calls), AbortController: globalThis.AbortController });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_B}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.ytInitialPlayerResponse = captionResponse(
    [captionTrack("tr", { baseUrl: `https://www.youtube.com/api/timedtext?v=${ID_B}&lang=tr` })],
    "tr",
    ID_A,
  );

  assert.equal(await ctx.site.readCaptionTrack(ID_B), null);
  assert.equal(calls.length, 0, "another video's response is never fetched");
});

test("readCaptionTrack reads the current video's tracks from a wrappedJSObject player when the initial response is stale", async () => {
  const calls = [];
  const ctx = setup({ fetch: captionFetch('{"events":[]}', calls), AbortController: globalThis.AbortController });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_B}`;
  ctx.location.origin = "https://www.youtube.com";

  const xrayPlayer = new FakeElement("div");
  const pagePlayer = {
    getPlayerResponse: () => captionResponse(
      [captionTrack("tr", { baseUrl: `https://www.youtube.com/api/timedtext?v=${ID_B}&lang=tr` })],
      "tr",
      ID_B,
    ),
  };
  xrayPlayer.wrappedJSObject = pagePlayer;
  ctx.document.player = xrayPlayer;
  ctx.window.wrappedJSObject = {
    document: ctx.document,
    ytInitialPlayerResponse: captionResponse(
      [captionTrack("tr", { baseUrl: `https://www.youtube.com/api/timedtext?v=${ID_B}&lang=tr` })],
      "tr",
      ID_A,
    ),
  };

  const found = await ctx.site.readCaptionTrack(ID_B);
  assert.equal(found.tracks[0].lang, "tr");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url.searchParams.get("v"), ID_B);
});

test("readCaptionTrack rejects a timedtext URL whose v parameter belongs to another video", async () => {
  const calls = [];
  const ctx = setup({ fetch: captionFetch('{"events":[]}', calls), AbortController: globalThis.AbortController });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_B}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.ytInitialPlayerResponse = captionResponse([captionTrack("tr")], "tr", ID_B);

  assert.equal(await ctx.site.readCaptionTrack(ID_B), null);
  assert.equal(calls.length, 0, "the stale track URL is never fetched");
});

test("readCaptionTrack accepts a response without a video id when the timedtext URL names the expected video", async () => {
  const calls = [];
  const ctx = setup({ fetch: captionFetch('{"events":[]}', calls), AbortController: globalThis.AbortController });
  ctx.location.pathname = "/watch";
  ctx.location.search = `?v=${ID_B}`;
  ctx.location.origin = "https://www.youtube.com";
  ctx.window.ytInitialPlayerResponse = {
    videoDetails: { defaultAudioLanguage: "tr" },
    captions: {
      playerCaptionsTracklistRenderer: {
        captionTracks: [captionTrack("tr", { baseUrl: `https://www.youtube.com/api/timedtext?v=${ID_B}&lang=tr` })],
        defaultAudioLanguage: "tr",
      },
    },
  };

  const found = await ctx.site.readCaptionTrack(ID_B);
  assert.equal(found.tracks[0].lang, "tr");
  assert.equal(calls.length, 1);
});

test("the module's readPageCaptions answers null without an extension context", async () => {
  assert.equal(await readPageCaptions(ID_A), null);
});
