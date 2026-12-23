/**
 * The options page: Import setup with both permission flows, pairing, test connection, Advanced URL and token,
 * the YouTube permission notice, the reading pace setting, the Prompts section and About. Permissions are requested
 * only directly in a click handler, before any await.
 */
import { removeOrigins, requestOrigins } from "../background/permissions.js";
import { hasOrigins } from "../background/permissions.js";
import { originOf, permissionOriginOf, requireUrl, resolveUrl } from "../background/setup.js";
import { platformOs, sendMessage } from "../shared/api.js";
import { YOUTUBE_ORIGINS } from "../shared/messages.js";

const LINKS = {
  repository: "https://github.com/evrenesat/u-tubot",
  releases: "https://github.com/evrenesat/u-tubot/releases",
  issues: "https://github.com/evrenesat/u-tubot/issues",
  electricEel: "https://github.com/cygnusx-1-org/electriceel",
  smartTube: "https://github.com/yuliskov/SmartTube",
};

const READING_PACES = [30, 45, 60];
const DEFAULT_SETTINGS = { auto_scroll_speed: 45 };

function element(tag, className = null, text = null) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== null) {
    node.textContent = text;
  }
  return node;
}

function button(parent, label, onClick, id = null) {
  const node = element("button", "utubot-button", label);
  node.type = "button";
  if (id) {
    node.id = id;
  }
  node.addEventListener("click", onClick);
  parent.append(node);
  return node;
}

function input(placeholder, type = "text", id = null) {
  const node = element("input", "utubot-input");
  node.type = type;
  node.placeholder = placeholder;
  if (id) {
    node.id = id;
  }
  return node;
}

function section(title) {
  const node = element("section", "utubot-section");
  node.append(element("h2", null, title));
  return node;
}

function note(parent, id = null) {
  const node = element("div", "utubot-note");
  if (id) {
    node.id = id;
  }
  parent.append(node);
  return node;
}

function setNote(node, text, warn = false) {
  node.textContent = text;
  node.className = warn ? "utubot-note utubot-warn" : "utubot-note";
}

function link(parent, label, href) {
  const node = element("a", "utubot-link", label);
  node.href = href;
  node.target = "_blank";
  node.rel = "noopener noreferrer";
  parent.append(node);
  return node;
}

function describeError(error) {
  return String(error?.message ?? error ?? "error");
}

function describePairError(error) {
  if (error?.code === 403 || /HTTP 403\b/.test(String(error?.message ?? ""))) {
    return "the code is wrong, used or expired";
  }

  return describeError(error);
}

export function renderOptions(target) {
  const root = element("div");
  target.replaceChildren(root);

  const header = element("div", "utubot-header");
  const brand = element("span", "utubot-brand");
  brand.append(element("span", "utubot-mark"));
  brand.append(element("span", null, "u·tubot"));
  header.append(brand);
  root.append(header);

  const youtubeNotice = element("section", "utubot-section");
  youtubeNotice.id = "youtube-notice";
  root.append(youtubeNotice);

  const setup = section("Import setup");
  setup.append(element("div", "utubot-note", "Type your server's address (for example utubot.example.com) to configure the extension."));
  const setupRow = element("div", "utubot-row");
  const setupInput = input("utubot.example.com", "text", "setup-input");
  setupRow.append(setupInput);
  const setupNote = note(setupRow, "setup-status");
  setup.append(setupRow);
  const setupPending = element("div");
  setupPending.id = "setup-pending";
  setup.append(setupPending);
  root.append(setup);

  const pair = section("Pair with code");
  pair.append(element("div", "utubot-note", "Type the 6-digit code from the backend to get your access token."));
  const pairRow = element("div", "utubot-row");
  const pairInput = input("6-digit pairing code", "text", "pair-input");
  pairRow.append(pairInput);
  const pairNote = note(pairRow, "pair-status");
  pair.append(pairRow);
  root.append(pair);

  const test = section("Test connection");
  test.append(element("div", "utubot-note", "Check that the backend answers with the token."));
  const testRow = element("div", "utubot-row");
  const testNote = note(testRow, "test-status");
  test.append(testRow);
  root.append(test);

  const advanced = section("Advanced");
  advanced.append(element("div", "utubot-note", "Backend address and access token by hand."));
  const backendRow = element("div", "utubot-row");
  const backendInput = input("https://utubot.example.com or http://10.0.0.5:8790", "text", "backend-input");
  const backendNote = note(backendRow, "backend-status");
  backendRow.append(backendInput);
  advanced.append(backendRow);
  const tokenRow = element("div", "utubot-row");
  const tokenInput = input("Access token", "password", "token-input");
  const tokenNote = note(tokenRow, "token-status");
  tokenRow.append(tokenInput);
  advanced.append(tokenRow);
  root.append(advanced);

  const settings = section("Summary");
  settings.append(element("div", "utubot-note", "Reading pace of the long summary when it crawls by itself."));
  const settingsRow = element("div", "utubot-row");
  const paceSelect = element("select", "utubot-input");
  paceSelect.id = "pace-select";
  for (const pace of READING_PACES) {
    const option = element("option", null, `${pace} px/s`);
    option.value = String(pace);
    paceSelect.append(option);
  }
  settingsRow.append(paceSelect);
  const settingsNote = note(settingsRow, "settings-status");
  settings.append(settingsRow);
  root.append(settings);

  const prompts = section("Prompts");
  prompts.append(element("div", "utubot-note", "The prompts for the Summary view."));
  const importRow = element("div", "utubot-row");
  const promptUrlInput = input("https://example.com/my-prompts.json", "text", "prompt-url");
  const promptNote = note(importRow, "prompt-status");
  importRow.append(promptUrlInput);
  prompts.append(importRow);
  const promptsList = element("ul", "utubot-list");
  promptsList.id = "prompts-list";
  prompts.append(promptsList);
  root.append(prompts);

  const about = section("About");
  about.append(element("div", "utubot-note", "u·tubot browser extension"));
  const linksRow = element("div", "utubot-row");
  link(linksRow, "Repository", LINKS.repository);
  link(linksRow, "Releases", LINKS.releases);
  link(linksRow, "Issues", LINKS.issues);
  about.append(linksRow);
  about.append(element(
    "div",
    "utubot-note",
    "Unofficial. Not affiliated with Google or YouTube. Built on Electric Eel and SmartTube, which are separate projects; please don't report u·tubot issues to them.",
  ));
  const creditsRow = element("div", "utubot-row");
  link(creditsRow, "Electric Eel", LINKS.electricEel);
  link(creditsRow, "SmartTube", LINKS.smartTube);
  about.append(creditsRow);
  root.append(about);

  let connection = { backendUrl: "", tokenSet: false, user: "" };
  let device = "Firefox (desktop)";
  let promptsCache = null;

  async function refreshConnection() {
    try {
      connection = await sendMessage({ type: "connection.read", payload: {} });
    } catch {
      connection = { backendUrl: "", tokenSet: false, user: "" };
    }

    backendInput.value = connection.backendUrl || "";
    setNote(tokenNote, connection.tokenSet ? "Access token: Set" : "Access token: Not set");
    return connection;
  }

  function showYouTubeNotice() {
    youtubeNotice.replaceChildren();
    hasOrigins(YOUTUBE_ORIGINS).then((granted) => {
      if (granted) {
        return;
      }
      youtubeNotice.append(element("h2", null, "YouTube"));
      youtubeNotice.append(element("div", "utubot-note utubot-warn", "u·tubot is not allowed to run on YouTube"));
      button(youtubeNotice, "Allow on YouTube", () => {
        requestOrigins(YOUTUBE_ORIGINS).then((answer) => {
          if (answer) {
            youtubeNotice.replaceChildren();
          } else {
            youtubeNotice.append(element("div", "utubot-note utubot-warn", "Permission was not given"));
          }
        });
      });
    }).catch(() => {});
  }

  async function loadPrompts() {
    promptsList.replaceChildren();
    if (!connection.backendUrl || !connection.tokenSet) {
      promptsList.append(element("li", null, "Pair first to load the prompts"));
      return;
    }

    setNote(promptNote, "Loading the prompts…");
    try {
      promptsCache = await sendMessage({ type: "prompts.list", payload: {} });
      setNote(promptNote, "");
      renderPrompts(promptsCache);
    } catch (error) {
      promptsCache = null;
      setNote(promptNote, `Can't load the prompts: ${describeError(error)}`, true);
    }
  }

  function renderPrompts(list) {
    promptsList.replaceChildren();

    for (const set of list?.sets ?? []) {
      const heading = element("li");
      heading.append(element("strong", null, `${set.name ?? set.id ?? "Prompts"}${set.version ? ` (${set.version})` : ""}`));
      promptsList.append(heading);

      for (const prompt of set.prompts ?? []) {
        const item = element("li");
        const label = element("span", null, `${prompt.label ?? prompt.key} · ${prompt.key}${prompt.isDefault ? " · default" : ""}`);
        item.append(label);
        if (!prompt.isDefault) {
          button(item, "Use as default", () => {
            setNote(promptNote, `Default prompt: ${prompt.label ?? prompt.key}`);
            sendMessage({ type: "prompts.default", payload: { key: prompt.key } }).then(() => {
              loadPrompts();
            }).catch((error) => {
              setNote(promptNote, `Default prompt failed: ${describeError(error)}`, true);
            });
          });
        }
        promptsList.append(item);
      }
    }
  }

  async function applySetup(setupValue, typedPattern, backendPattern) {
    try {
      await sendMessage({ type: "setup.apply", payload: { setup: setupValue } });
      if (typedPattern && typedPattern !== backendPattern) {
        removeOrigins([typedPattern]).catch(() => {});
      }
      setupPending.replaceChildren();
      setNote(setupNote, `Setup imported: ${setupValue.name || setupValue.backendUrl}`);
      await refreshConnection();
      await loadPrompts();
    } catch (error) {
      setNote(setupNote, `Setup import failed: ${describeError(error)}`, true);
    }
  }

  function showPendingOrigin(setupValue, backendOrigin, backendPattern, typedPattern) {
    setupPending.replaceChildren();
    setNote(setupNote, `This setup uses ${backendOrigin}`);
    button(setupPending, `Allow access to ${backendOrigin}`, () => {
      requestOrigins([backendPattern]).then((granted) => {
        if (!granted) {
          setNote(setupNote, "Permission was not given", true);
          return;
        }
        return applySetup(setupValue, typedPattern, backendPattern);
      }).catch((error) => {
        setNote(setupNote, `Setup import failed: ${describeError(error)}`, true);
      });
    });
  }

  button(setupRow, "Import", () => {
    let resolved;
    let origin;
    let typedPattern;

    try {
      resolved = resolveUrl(setupInput.value);
      origin = originOf(resolved);
      typedPattern = permissionOriginOf(resolved);
    } catch (error) {
      setNote(setupNote, `Setup import failed: ${describeError(error)}`, true);
      return;
    }

    // The permission request runs directly in the click handler, before any await.
    requestOrigins([typedPattern]).then((granted) => {
      if (!granted) {
        setNote(setupNote, "Permission was not given", true);
        return;
      }

      setNote(setupNote, "Fetching the setup…");
      return sendMessage({ type: "setup.fetch", payload: { url: resolved } }).then((setupValue) => {
        const backendOrigin = originOf(setupValue.backendUrl);
        const backendPattern = permissionOriginOf(setupValue.backendUrl);

        if (backendOrigin !== origin) {
          showPendingOrigin(setupValue, backendOrigin, backendPattern, typedPattern);
          return;
        }

        return applySetup(setupValue, typedPattern, backendPattern);
      });
    }).catch((error) => {
      setNote(setupNote, `Setup import failed: ${describeError(error)}`, true);
    });
  });

  button(pairRow, "Pair", () => {
    const code = pairInput.value.trim();

    if (!/^\d{6}$/.test(code)) {
      setNote(pairNote, "The code has 6 digits", true);
      return;
    }

    setNote(pairNote, "Pairing…");
    sendMessage({ type: "pair", payload: { code, device } }).then(async (result) => {
      await refreshConnection();
      try {
        await sendMessage({ type: "health", payload: {} });
        const me = await sendMessage({ type: "me", payload: {} });
        setNote(pairNote, `Paired as ${me.user || result.user}`);
      } catch (error) {
        setNote(pairNote, `Paired as ${result.user}, but the connection test failed: ${describeError(error)}`, true);
      }
      await loadPrompts();
    }).catch((error) => {
      setNote(pairNote, `Pairing failed: ${describePairError(error)}`, true);
    });
  });

  button(testRow, "Test connection", () => {
    setNote(testNote, "Testing the connection…");
    sendMessage({ type: "health", payload: {} }).then(async (answer) => {
      if (!answer?.ok) {
        setNote(testNote, "The server did not answer OK", true);
        return;
      }
      const me = await sendMessage({ type: "me", payload: {} });
      setNote(testNote, `Connected: user ${me.user}`);
    }).catch((error) => {
      setNote(testNote, `Can't reach the backend: ${describeError(error)}`, true);
    });
  });

  button(backendRow, "Save", () => {
    let url;
    let pattern;

    try {
      url = requireUrl(backendInput.value, "backend address");
      pattern = permissionOriginOf(url);
    } catch (error) {
      setNote(backendNote, `Backend address failed: ${describeError(error)}`, true);
      return;
    }

    const previousPattern = connection.backendUrl ? permissionOriginOf(connection.backendUrl) : null;
    requestOrigins([pattern]).then((granted) => {
      if (!granted) {
        setNote(backendNote, "Permission was not given", true);
        return;
      }

      return sendMessage({ type: "backend.set", payload: { url } }).then(async () => {
        if (previousPattern && previousPattern !== pattern) {
          removeOrigins([previousPattern]).catch(() => {});
        }
        await refreshConnection();
        setNote(backendNote, "Backend saved");
        await loadPrompts();
      });
    }).catch((error) => {
      setNote(backendNote, `Backend save failed: ${describeError(error)}`, true);
    });
  });

  button(tokenRow, "Save token", () => {
    const token = tokenInput.value.trim();
    sendMessage({ type: "token.set", payload: { token } }).then(async () => {
      tokenInput.value = "";
      await refreshConnection();
      setNote(tokenNote, token ? "Access token: Set" : "Access token: Not set");
      await loadPrompts();
    }).catch((error) => {
      setNote(tokenNote, `Token save failed: ${describeError(error)}`, true);
    });
  });

  button(importRow, "Import", () => {
    const url = promptUrlInput.value.trim();
    if (!url) {
      setNote(promptNote, "Import failed: type a URL", true);
      return;
    }
    sendMessage({ type: "prompts.import", payload: { url } }).then((set) => {
      setNote(promptNote, `Imported: ${set.name ?? set.id ?? url}`);
      loadPrompts();
    }).catch((error) => {
      setNote(promptNote, `Import failed: ${describeError(error)}`, true);
    });
  });

  button(prompts, "Refresh all", () => {
    sendMessage({ type: "prompts.refresh", payload: {} }).then(() => {
      setNote(promptNote, "The prompt sets are refreshed");
      loadPrompts();
    }).catch((error) => {
      setNote(promptNote, `Refresh failed: ${describeError(error)}`, true);
    });
  });

  paceSelect.addEventListener("change", () => {
    const pace = Number(paceSelect.value);
    sendMessage({ type: "settings.write", payload: { settings: { auto_scroll_speed: pace } } }).then((next) => {
      setNote(settingsNote, `Reading pace: ${next.auto_scroll_speed} px/s`);
    }).catch((error) => {
      setNote(settingsNote, `Reading pace failed: ${describeError(error)}`, true);
    });
  });

  platformOs().then((os) => {
    device = os === "android" ? "Firefox (Android)" : "Firefox (desktop)";
  }).catch(() => {});

  showYouTubeNotice();
  refreshConnection().then(() => loadPrompts());
  sendMessage({ type: "settings.read", payload: {} }).then((values) => {
    const pace = Number(values?.auto_scroll_speed) || DEFAULT_SETTINGS.auto_scroll_speed;
    paceSelect.value = String(READING_PACES.includes(pace) ? pace : DEFAULT_SETTINGS.auto_scroll_speed);
  }).catch(() => {
    paceSelect.value = String(DEFAULT_SETTINGS.auto_scroll_speed);
  });
}

if (typeof document !== "undefined") {
  renderOptions(document.getElementById("utubot-options") ?? document.body);
}
