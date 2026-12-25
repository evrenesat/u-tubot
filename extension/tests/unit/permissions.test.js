import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { originOf, SetupError } from "../../src/background/setup.js";

/**
 * A browser stub, installed before the modules that touch api.js load, so `permissions.request` can answer false or
 * true, the message stub records what the page sends, and storage keeps the previous backend on a refusal.
 */
const state = {
  granted: new Set(),
  requestAllowed: true,
  requestCalls: [],
  removeCalls: [],
  containsCalls: [],
  messages: [],
  stored: {},
  setup: { backendUrl: "http://127.0.0.2:8790", defaults: {}, promptSetUrls: [] },
  fetchFailure: null,
  healthFailure: null,
  meFailure: null,
  pairFailure: null,
};

function reset({
  requestAllowed = true,
  setup = { backendUrl: "http://127.0.0.2:8790", defaults: {}, promptSetUrls: [] },
  stored = {},
  fetchFailure = null,
  healthFailure = null,
  meFailure = null,
  pairFailure = null,
} = {}) {
  state.granted.clear();
  state.requestAllowed = requestAllowed;
  state.requestCalls = [];
  state.removeCalls = [];
  state.containsCalls = [];
  state.messages = [];
  state.stored = stored;
  state.setup = setup;
  state.fetchFailure = fetchFailure;
  state.healthFailure = healthFailure;
  state.meFailure = meFailure;
  state.pairFailure = pairFailure;
}

function failure(answer) {
  return {
    error: answer.message ?? "the request failed",
    code: answer.code ?? "unreachable",
    status: answer.status ?? null,
    retry_after_s: answer.retry_after_s ?? null,
  };
}

function answerFor(message) {
  if (message.type === "setup.fetch") {
    if (state.fetchFailure) {
      return { error: state.fetchFailure, code: "unreachable", status: null, retry_after_s: null };
    }

    const setup = typeof state.setup === "function" ? state.setup(message.payload.url) : state.setup;
    return setup;
  }

  if (message.type === "setup.apply") {
    const backendUrl = message.payload.setup.backendUrl;
    state.stored["utubot.backend"] = backendUrl;
    return { applied: true, backendUrl };
  }

  if (message.type === "connection.read") {
    return { backend: state.stored["utubot.backend"] ?? "", token: Boolean(state.stored["utubot.token"]) };
  }

  if (message.type === "backend.set") {
    state.stored["utubot.backend"] = message.payload.url;
    return { backendUrl: message.payload.url };
  }

  if (message.type === "backend.clear") {
    const backend = state.stored["utubot.backend"] ?? "";
    state.stored["utubot.backend"] = "";
    state.stored["utubot.token"] = "";
    return { cleared: true, backend };
  }

  if (message.type === "token.set") {
    state.stored["utubot.token"] = message.payload.token ?? "";
    return { token: Boolean(message.payload.token) };
  }

  if (message.type === "pair") {
    if (state.pairFailure) {
      return failure(state.pairFailure);
    }

    state.stored["utubot.token"] = "utb_emulator";
    state.stored["utubot.user"] = "emu";
    return { token: "utb_emulator", user: "emu" };
  }

  if (message.type === "health") {
    return state.healthFailure ? failure(state.healthFailure) : { ok: true };
  }

  if (message.type === "me") {
    return state.meFailure ? failure(state.meFailure) : { user: "emu" };
  }

  return { error: `Unknown message: ${message.type}` };
}

globalThis.browser = {
  permissions: {
    contains({ origins }) {
      state.containsCalls.push([...origins]);
      return Promise.resolve(origins.every((origin) => state.granted.has(origin)));
    },
    request({ origins }) {
      state.requestCalls.push([...origins]);

      if (state.requestAllowed) {
        for (const origin of origins) {
          state.granted.add(origin);
        }
        return Promise.resolve(true);
      }

      return Promise.resolve(false);
    },
    remove({ origins }) {
      state.removeCalls.push([...origins]);
      for (const origin of origins) {
        state.granted.delete(origin);
      }
      return Promise.resolve(true);
    },
  },
  runtime: {
    lastError: undefined,
    sendMessage(message, callback) {
      state.messages.push(message);
      callback(answerFor(message));
    },
  },
};

const { hasOrigins, originPattern, removeOrigins, requestOrigins } = await import("../../src/background/permissions.js");
const { renderOptions } = await import("../../src/pages/options.js");

class FakeElement {
  constructor(tag, doc) {
    this.tagName = String(tag).toUpperCase();
    this.ownerDocument = doc;
    this.childNodes = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.className = "";
    this.ownText = "";
    this.id = "";
    this.type = "";
    this.name = "";
    this.value = "";
    this.placeholder = "";
    this.htmlFor = "";
    this.hidden = false;
    this.parentNode = null;
  }

  append(...nodes) {
    for (const node of nodes) {
      node.parentNode = this;
      this.childNodes.push(node);
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  addEventListener(type, listener) {
    const list = this.listeners.get(type) ?? [];

    list.push(listener);
    this.listeners.set(type, list);
  }

  set textContent(value) {
    this.ownText = String(value);
    this.childNodes = [];
  }

  get textContent() {
    return this.ownText + this.childNodes.map((child) => child.textContent ?? "").join("");
  }

  click({ trusted = true } = {}) {
    for (const listener of this.listeners.get("click") ?? []) {
      listener({ type: "click", isTrusted: trusted });
    }
  }
}

function makeRoot() {
  const doc = {
    createElement(tag) {
      return new FakeElement(tag, doc);
    },
  };

  globalThis.document = doc;

  const target = new FakeElement("div", doc);
  target.id = "utubot-options";
  return target;
}

function all(root) {
  const nodes = [];

  const walk = (node) => {
    nodes.push(node);
    for (const child of node.childNodes) {
      walk(child);
    }
  };

  walk(root);
  return nodes;
}

function byClass(root, name) {
  return all(root).find((node) => node.className.split(" ").includes(name)) ?? null;
}

function byId(root, id) {
  return all(root).find((node) => node.id === id) ?? null;
}

function byTag(root, tag) {
  return all(root).find((node) => node.tagName === tag) ?? null;
}

function settle() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

/** What the page sent after it opened: the open read of the connection is not part of a flow's own messages. */
function sent() {
  return state.messages.filter((message) => message.type !== "connection.read");
}

const YOUTUBE_PATTERNS = ["https://www.youtube.com/*", "https://m.youtube.com/*"];

test("originPattern turns a URL into its host permission pattern without the port", () => {
  assert.equal(originPattern("http://127.0.0.2:8790/setup.json"), "http://127.0.0.2/*");
  assert.equal(originPattern("https://utubot.example.com/setup.json"), "https://utubot.example.com/*");
  assert.equal(originPattern("http://[::1]:8790/setup.json"), "http://[::1]/*");
  assert.equal(originPattern("https://www.youtube.com/"), "https://www.youtube.com/*");
  assert.throws(() => originPattern("not a url"), SetupError);
});

test("the permission helpers call contains, request and remove with the given origins", async () => {
  reset();

  assert.equal(await hasOrigins(YOUTUBE_PATTERNS), false);
  assert.equal(await requestOrigins(YOUTUBE_PATTERNS), true);
  assert.equal(await hasOrigins(YOUTUBE_PATTERNS), true);
  assert.equal(await removeOrigins(YOUTUBE_PATTERNS), true);
  assert.equal(await hasOrigins(YOUTUBE_PATTERNS), false);

  reset({ requestAllowed: false });
  assert.equal(await requestOrigins(["http://127.0.0.2/*"]), false);
  assert.equal(await hasOrigins(["http://127.0.0.2/*"]), false);
});

test("the page binds the address label to its input and checks YouTube permission on every open", async () => {
  reset();

  const target = makeRoot();
  renderOptions(target);
  const root = byClass(target, "utubot-options");
  const heading = byTag(root, "H1");
  const label = byClass(root, "server-label");
  const input = byId(root, "utubot-server-address");
  const importButton = byClass(root, "import-button");

  assert.equal(heading.textContent, "u·tubot");
  assert.equal(label.textContent, "Server address");
  assert.equal(label.htmlFor, input.id);
  assert.equal(label.getAttribute("for"), input.id);
  assert.equal(input.type, "text");
  assert.equal(input.placeholder, "utubot.example.com");
  assert.equal(importButton.textContent, "Import");
  assert.equal(byClass(root, "notice-text").textContent, "u·tubot is not allowed to run on YouTube");
  assert.equal(byClass(root, "allow-youtube").textContent, "Allow on YouTube");

  await settle();
  assert.equal(byClass(root, "youtube-notice").hidden, false);
  assert.deepEqual(state.containsCalls, [YOUTUBE_PATTERNS]);

  for (const origin of YOUTUBE_PATTERNS) {
    state.granted.add(origin);
  }

  const second = makeRoot();
  renderOptions(second);
  await settle();
  assert.equal(byClass(second, "youtube-notice").hidden, true);
  assert.deepEqual(state.containsCalls[1], YOUTUBE_PATTERNS);

  state.granted.clear();
  const third = makeRoot();
  renderOptions(third);
  await settle();
  assert.equal(byClass(third, "youtube-notice").hidden, false);
});

test("Allow on YouTube requests both origins directly in the click handler", async () => {
  reset();

  const target = makeRoot();
  renderOptions(target);
  await settle();
  const notice = byClass(target, "youtube-notice");
  const button = byClass(target, "allow-youtube");

  assert.equal(notice.hidden, false);
  button.click();
  assert.deepEqual(state.requestCalls, [YOUTUBE_PATTERNS]);

  await settle();
  assert.equal(notice.hidden, true);
  assert.equal(await hasOrigins(YOUTUBE_PATTERNS), true);

  reset({ requestAllowed: false });
  const second = makeRoot();
  renderOptions(second);
  await settle();
  byClass(second, "allow-youtube").click();
  await settle();

  assert.equal(byClass(second, "youtube-notice").hidden, false);
  assert.equal(byClass(second, "youtube-status").textContent, "Permission was not given");
  assert.deepEqual(state.requestCalls, [YOUTUBE_PATTERNS]);
});

test("untrusted clicks do not request permissions or send messages", async () => {
  reset();

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byClass(target, "import-button").click({ trusted: false });
  byClass(target, "allow-youtube").click({ trusted: false });
  await settle();

  assert.deepEqual(state.requestCalls, []);
  assert.deepEqual(sent(), []);
});

test("a refused import permission stores nothing and shows Permission was not given", async () => {
  reset({ requestAllowed: false, stored: { "utubot.backend": "https://previous.example.com" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-server-address").value = "127.0.0.2:8790";
  byClass(target, "import-button").click();

  assert.deepEqual(state.requestCalls, [["http://127.0.0.2/*"]], "the request runs synchronously in the handler");
  await settle();

  assert.deepEqual(sent(), []);
  assert.equal(byClass(target, "import-status").textContent, "Permission was not given");
  assert.equal(byClass(target, "applied").hidden, true);
  assert.equal(byClass(target, "allow-access").hidden, true);
  assert.equal(state.stored["utubot.backend"], "https://previous.example.com");
});

test("a same-origin import fetches the setup, applies it and shows the next step", async () => {
  reset({ setup: { backendUrl: "http://127.0.0.2:8790", defaults: { assess: true }, promptSetUrls: [] } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-server-address").value = "127.0.0.2:8790";
  byClass(target, "import-button").click();

  assert.deepEqual(state.requestCalls, [["http://127.0.0.2/*"]], "the request runs synchronously in the handler");
  await settle();

  assert.deepEqual(sent().map((message) => message.type), ["setup.fetch", "setup.apply"]);
  assert.deepEqual(sent()[0].payload, { url: "http://127.0.0.2:8790/setup.json" });
  assert.equal(sent()[1].payload.setup.backendUrl, "http://127.0.0.2:8790");
  assert.equal(state.stored["utubot.backend"], "http://127.0.0.2:8790");
  assert.equal(byClass(target, "applied").hidden, false);
  assert.match(byClass(target, "applied-address").textContent, /http:\/\/127\.0\.0\.2:8790/);
  assert.match(byClass(target, "next-step").textContent, /Pair with code/);
  assert.equal(byClass(target, "allow-access").hidden, true);
  assert.equal(byClass(target, "import-status").textContent, "");
});

test("a setup on another origin is applied only after Allow access, and the typed permission is removed", async () => {
  reset({ setup: { backendUrl: "http://127.0.0.3:8790", defaults: {}, promptSetUrls: [] } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-server-address").value = "127.0.0.2:8790";
  byClass(target, "import-button").click();
  await settle();

  assert.deepEqual(sent().map((message) => message.type), ["setup.fetch"], "nothing is applied yet");
  assert.equal(state.stored["utubot.backend"], undefined);
  assert.equal(state.granted.has("http://127.0.0.2/*"), true);
  assert.equal(state.granted.has("http://127.0.0.3/*"), false);
  assert.equal(byClass(target, "allow-access").hidden, false);
  assert.equal(byClass(target, "allow-access-text").textContent, "This setup uses http://127.0.0.3:8790");
  assert.equal(byClass(target, "allow-access-button").textContent, "Allow access to http://127.0.0.3:8790");
  assert.equal(byClass(target, "applied").hidden, true);

  const allow = byClass(target, "allow-access-button");
  allow.click();
  assert.deepEqual(state.requestCalls, [["http://127.0.0.2/*"], ["http://127.0.0.3/*"]], "the request runs synchronously");

  await settle();
  assert.deepEqual(sent().map((message) => message.type), ["setup.fetch", "setup.apply"]);
  assert.equal(state.stored["utubot.backend"], "http://127.0.0.3:8790");
  assert.deepEqual(state.removeCalls, [["http://127.0.0.2/*"]]);
  assert.equal(state.granted.has("http://127.0.0.2/*"), false);
  assert.equal(state.granted.has("http://127.0.0.3/*"), true);
  assert.equal(byClass(target, "allow-access").hidden, true);
  assert.equal(byClass(target, "applied").hidden, false);
  assert.match(byClass(target, "applied-address").textContent, /http:\/\/127\.0\.0\.3:8790/);
  assert.match(byClass(target, "next-step").textContent, /Pair with code/);
});

test("a refused Allow access stores nothing, keeps the previous backend and shows Permission was not given", async () => {
  reset({
    setup: { backendUrl: "http://127.0.0.3:8790", defaults: {}, promptSetUrls: [] },
    stored: { "utubot.backend": "http://127.0.0.5:8790" },
  });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-server-address").value = "127.0.0.2:8790";
  byClass(target, "import-button").click();
  await settle();

  assert.equal(byClass(target, "allow-access").hidden, false);
  state.requestAllowed = false;

  const allow = byClass(target, "allow-access-button");
  allow.click();
  assert.deepEqual(state.requestCalls[1], ["http://127.0.0.3/*"], "the request runs synchronously");
  await settle();

  assert.deepEqual(sent().map((message) => message.type), ["setup.fetch"], "no apply was sent");
  assert.equal(state.stored["utubot.backend"], "http://127.0.0.5:8790");
  assert.equal(byClass(target, "import-status").textContent, "Permission was not given");
  assert.equal(byClass(target, "applied").hidden, true);
  assert.equal(byClass(target, "allow-access").hidden, false);
  assert.deepEqual(state.removeCalls, []);
});

test("http is accepted for private hosts and a public http address is refused without a request", async () => {
  const privateCases = [
    ["10.0.0.5", "http://10.0.0.5/setup.json", "http://10.0.0.5/*"],
    ["192.168.1.10", "http://192.168.1.10/setup.json", "http://192.168.1.10/*"],
    ["host.local", "http://host.local/setup.json", "http://host.local/*"],
  ];

  for (const [typed, url, pattern] of privateCases) {
    reset({ setup: (fetched) => ({ backendUrl: originOf(fetched), defaults: {}, promptSetUrls: [] }) });
    const target = makeRoot();
    renderOptions(target);
    await settle();
    byId(target, "utubot-server-address").value = typed;
    byClass(target, "import-button").click();
    assert.deepEqual(state.requestCalls, [[pattern]]);
    await settle();

    assert.equal(sent()[0].payload.url, url, typed);
    assert.deepEqual(sent().map((message) => message.type), ["setup.fetch", "setup.apply"], typed);
    assert.equal(byClass(target, "import-status").textContent, "", typed);
  }

  reset();
  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-server-address").value = "http://example.com/setup.json";
  byClass(target, "import-button").click();
  await settle();

  assert.deepEqual(state.requestCalls, []);
  assert.deepEqual(sent(), []);
  assert.equal(
    byClass(target, "import-status").textContent,
    "http is allowed for private addresses only: http://example.com/setup.json",
  );
});

test("a failed setup fetch is shown and nothing is applied", async () => {
  reset({ fetchFailure: "HTTP 404" });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-server-address").value = "127.0.0.2:8790";
  byClass(target, "import-button").click();
  await settle();

  assert.deepEqual(sent().map((message) => message.type), ["setup.fetch"]);
  assert.equal(state.stored["utubot.backend"], undefined);
  assert.equal(byClass(target, "import-status").textContent, "HTTP 404");
  assert.equal(byClass(target, "applied").hidden, true);
});

test("the page reads the stored connection on open and shows the address, never the token", async () => {
  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790", "utubot.token": "secret-token", "utubot.user": "emu" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();

  assert.deepEqual(state.messages.map((message) => message.type), ["connection.read"]);
  assert.equal(byClass(target, "advanced-summary").textContent, "Advanced");
  assert.equal(byClass(target, "advanced-address-label").textContent, "Backend address");
  assert.equal(byId(target, "utubot-advanced-address").value, "http://127.0.0.2:8790");
  assert.equal(byClass(target, "token-label").textContent, "Access token");
  assert.equal(byClass(target, "token-status").textContent, "a token is stored");
  assert.equal(byClass(target, "token-input").value, "", "the field is never filled from storage");
  assert.equal(all(target).some((node) => node.textContent.includes("secret-token")), false, "the token is in no node");

  reset();
  const second = makeRoot();
  renderOptions(second);
  await settle();
  assert.equal(byClass(second, "token-status").textContent, "Not set");
  assert.equal(byId(second, "utubot-advanced-address").value, "");
});

test("the pairing ends in Connected with the stored address and the user", async () => {
  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-pair-code").value = "123456";
  byClass(target, "pair-button").click();
  await settle();

  assert.equal(byClass(target, "pair-status").textContent, "Paired as emu. Connected: backend http://127.0.0.2:8790, user emu");
  assert.deepEqual(sent().map((message) => message.type), ["pair", "health", "me"]);
});

test("a pairing whose connection test failed says so around the user it paired as", async () => {
  reset({
    stored: { "utubot.backend": "http://127.0.0.2:8790" },
    meFailure: { message: "can't connect to the server", code: "unreachable" },
  });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-pair-code").value = "123456";
  byClass(target, "pair-button").click();
  await settle();

  assert.equal(byClass(target, "pair-status").textContent, "Paired as emu, but the connection test failed: can't connect to the server");
});

test("a lockout on pairing shows the wait the server named", async () => {
  reset({ pairFailure: { message: "HTTP 429", code: "rate_limited", status: 429, retry_after_s: 30 } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-pair-code").value = "123456";
  byClass(target, "pair-button").click();
  await settle();

  assert.equal(byClass(target, "pair-status").textContent, "Pairing failed: the server is limiting requests, try again in 30 s");
});

test("Test connection alone shows the same line, and its failure in the page's words", async () => {
  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byClass(target, "test-button").click();
  await settle();
  assert.equal(byClass(target, "pair-status").textContent, "Connected: backend http://127.0.0.2:8790, user emu");

  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790" }, healthFailure: { message: "HTTP 503", code: "server", status: 503 } });
  const second = makeRoot();
  renderOptions(second);
  await settle();
  byClass(second, "test-button").click();
  await settle();
  assert.equal(byClass(second, "pair-status").textContent, "HTTP 503");
});

test("Advanced Save requests the new origin in the click, stores it on grant and releases the previous one", async () => {
  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-advanced-address").value = "http://127.0.0.3:8790";
  byClass(target, "advanced-save").click();

  assert.deepEqual(state.requestCalls, [["http://127.0.0.3/*"]], "the request runs synchronously in the handler");
  await settle();

  assert.equal(state.stored["utubot.backend"], "http://127.0.0.3:8790");
  assert.deepEqual(state.removeCalls, [["http://127.0.0.2/*"]]);
  assert.equal(byId(target, "utubot-advanced-address").value, "http://127.0.0.3:8790");
  assert.equal(byClass(target, "advanced-status").textContent, "");
});

test("a refused Advanced Save stores nothing, keeps the previous address and says so", async () => {
  reset({ requestAllowed: false, stored: { "utubot.backend": "http://127.0.0.2:8790" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-advanced-address").value = "http://127.0.0.3:8790";
  byClass(target, "advanced-save").click();

  assert.deepEqual(state.requestCalls, [["http://127.0.0.3/*"]]);
  await settle();

  assert.equal(state.stored["utubot.backend"], "http://127.0.0.2:8790");
  assert.deepEqual(state.removeCalls, []);
  assert.deepEqual(sent().map((message) => message.type), [], "no backend.set was sent");
  assert.equal(byClass(target, "advanced-status").textContent, "Permission was not given");
  assert.equal(byId(target, "utubot-advanced-address").value, "http://127.0.0.3:8790");
});

test("an http address that is not private is refused in Advanced without a request", async () => {
  reset();

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byId(target, "utubot-advanced-address").value = "http://example.com";
  byClass(target, "advanced-save").click();
  await settle();

  assert.deepEqual(state.requestCalls, []);
  assert.deepEqual(sent(), []);
  assert.match(byClass(target, "advanced-status").textContent, /^http is allowed for private addresses only: /);
});

test("clearing the address removes its permission, the token and the address", async () => {
  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790", "utubot.token": "secret-token" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  byClass(target, "advanced-clear").click();
  await settle();

  assert.deepEqual(sent().map((message) => message.type), ["backend.clear"]);
  assert.equal(state.stored["utubot.backend"], "");
  assert.equal(state.stored["utubot.token"], "");
  assert.deepEqual(state.removeCalls, [["http://127.0.0.2/*"]]);
  assert.equal(byId(target, "utubot-advanced-address").value, "");
  assert.equal(byClass(target, "token-status").textContent, "Not set");
});

test("the token field saves what is typed and clears with an empty token", async () => {
  reset({ stored: { "utubot.backend": "http://127.0.0.2:8790" } });

  const target = makeRoot();
  renderOptions(target);
  await settle();
  assert.equal(byClass(target, "token-status").textContent, "Not set");

  byClass(target, "token-input").value = "secret-token";
  byClass(target, "token-save").click();
  await settle();

  assert.deepEqual(sent().map((message) => message.type), ["token.set"]);
  assert.deepEqual(sent()[0].payload, { token: "secret-token" });
  assert.equal(state.stored["utubot.token"], "secret-token");
  assert.equal(byClass(target, "token-input").value, "");
  assert.equal(byClass(target, "token-status").textContent, "a token is stored");
  assert.equal(all(target).some((node) => node.textContent.includes("secret-token")), false, "the token is in no node");

  byClass(target, "token-clear").click();
  await settle();

  assert.deepEqual(sent()[1].payload, { token: "" });
  assert.equal(state.stored["utubot.token"], "");
  assert.equal(byClass(target, "token-status").textContent, "Not set");
});

test("the options page links its stylesheet, which has light and dark palettes, focus outlines and zoom-friendly sizes", () => {
  const html = readFileSync(new URL("../../src/pages/options.html", import.meta.url), "utf8");
  const css = readFileSync(new URL("../../src/pages/pages.css", import.meta.url), "utf8");

  assert.match(html, /href="\.\/pages\.css"/);
  assert.match(css, /color-scheme: light dark/);
  assert.match(css, /@media \(prefers-color-scheme: dark\)/);
  assert.match(css, /\[hidden\]/);
  assert.match(css, /:focus-visible/);
  assert.match(css, /font-size: 1rem/);
  assert.match(css, /max-width: 44rem/);
});
