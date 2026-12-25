/**
 * The options page: the YouTube notice, Import setup with both permission flows, Pair with code with the connection
 * test after it, and Advanced (closed) with the address and the token by hand. The page builds its DOM with
 * textContent only, talks to the background only through messages and calls permissions.request directly in the click
 * handler, before any await. It reads the stored address and whether a token is stored through `connection.read`; the
 * token itself never reaches a node of the page.
 */
import { originOf, requireUrl, resolveUrl, SetupError } from "../background/setup.js";
import { hasOrigins, originPattern, removeOrigins, requestOrigins } from "../background/permissions.js";
import { sendMessage } from "../shared/api.js";
import { YOUTUBE_ORIGINS } from "../shared/messages.js";
import { t } from "../shared/strings.js";

const YOUTUBE_PATTERNS = YOUTUBE_ORIGINS.map((origin) => originPattern(origin));
const PERMISSION_DENIED = "Permission was not given";
const PAIR_CODE_DIGITS = 6;
const DEVICE_NAME = "Firefox (desktop)";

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

function errorText(error) {
  return error?.message ? String(error.message) : String(error);
}

/** The address typed in Advanced: a whole URL, held to the private-host rule the router's `backend.set` holds it to. */
function typedBackend(value) {
  const typed = (value ?? "").trim();

  if (!typed) {
    throw new SetupError("Type the server address");
  }

  return requireUrl(typed, "backend address");
}

export function renderOptions(target, helpers = {}) {
  const doc = target.ownerDocument;
  const send = helpers.sendMessage ?? sendMessage;
  const has = helpers.hasOrigins ?? hasOrigins;
  const request = helpers.requestOrigins ?? requestOrigins;
  const remove = helpers.removeOrigins ?? removeOrigins;
  /** The stored address the page knows (the connection test names it, Advanced shows it); never the token. */
  let storedBackend = "";

  const root = element(doc, "main", "utubot-options");
  const heading = element(doc, "h1", null, "u·tubot");
  root.append(heading);

  const youtubeSection = element(doc, "section", "youtube");
  const youtubeHeading = element(doc, "h2", null, "YouTube");
  const youtubeNotice = element(doc, "div", "youtube-notice");
  const youtubeNoticeText = element(doc, "p", "notice-text", "u·tubot is not allowed to run on YouTube");
  const allowYoutube = element(doc, "button", "allow-youtube", "Allow on YouTube");
  allowYoutube.type = "button";
  youtubeNotice.append(youtubeNoticeText, allowYoutube);
  youtubeNotice.hidden = true;
  const youtubeStatus = element(doc, "p", "youtube-status", "");
  youtubeStatus.setAttribute("aria-live", "polite");
  youtubeSection.append(youtubeHeading, youtubeNotice, youtubeStatus);
  root.append(youtubeSection);

  function showYoutubeNotice(missing) {
    youtubeNotice.hidden = !missing;
    youtubeSection.hidden = !missing && !youtubeStatus.textContent;
  }

  Promise.resolve(has(YOUTUBE_PATTERNS)).then((granted) => {
    showYoutubeNotice(granted === false);
  }).catch(() => {
    showYoutubeNotice(false);
  });

  allowYoutube.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    youtubeStatus.textContent = "";

    let asking;

    try {
      asking = request(YOUTUBE_PATTERNS);
    } catch (error) {
      youtubeStatus.textContent = errorText(error);
      return;
    }

    Promise.resolve(asking).then((granted) => {
      if (granted) {
        showYoutubeNotice(false);
      } else {
        showYoutubeNotice(true);
        youtubeStatus.textContent = PERMISSION_DENIED;
      }
    }).catch((error) => {
      youtubeStatus.textContent = errorText(error);
    });
  });

  const importSection = element(doc, "section", "import-setup");
  const importHeading = element(doc, "h2", null, "Import setup");
  const label = element(doc, "label", "server-label", "Server address");
  const input = element(doc, "input", "server-address");
  const inputId = "utubot-server-address";
  input.id = inputId;
  input.type = "text";
  input.name = "server-address";
  input.placeholder = "utubot.example.com";
  label.htmlFor = inputId;
  label.setAttribute("for", inputId);
  const importButton = element(doc, "button", "import-button", "Import");
  importButton.type = "button";
  const importStatus = element(doc, "p", "import-status", "");
  importStatus.setAttribute("aria-live", "polite");
  const allowAccess = element(doc, "div", "allow-access");
  const allowAccessText = element(doc, "p", "allow-access-text", "");
  const allowAccessButton = element(doc, "button", "allow-access-button", "");
  allowAccessButton.type = "button";
  allowAccess.append(allowAccessText, allowAccessButton);
  allowAccess.hidden = true;
  const applied = element(doc, "div", "applied");
  const appliedAddress = element(doc, "p", "applied-address", "");
  const nextStep = element(doc, "p", "next-step", "Next step: Pair with code");
  applied.append(appliedAddress, nextStep);
  applied.hidden = true;
  importSection.append(importHeading, label, input, importButton, importStatus, allowAccess, applied);
  root.append(importSection);

  const pairSection = element(doc, "section", "pair");
  const pairHeading = element(doc, "h2", null, t("utubot_pair"));
  const pairLabel = element(doc, "label", "pair-label", t("utubot_pair_hint"));
  const pairInput = element(doc, "input", "pair-code");
  pairInput.id = "utubot-pair-code";
  pairInput.type = "text";
  pairInput.name = "pair-code";
  pairInput.inputMode = "numeric";
  pairInput.autocomplete = "off";
  pairInput.maxLength = PAIR_CODE_DIGITS;
  pairInput.placeholder = "123456";
  pairLabel.htmlFor = pairInput.id;
  pairLabel.setAttribute("for", pairInput.id);
  const pairButton = element(doc, "button", "pair-button", t("utubot_pair"));
  pairButton.type = "button";
  const testButton = element(doc, "button", "test-button", t("utubot_test_connection"));
  testButton.type = "button";
  const pairStatus = element(doc, "p", "pair-status", "");
  pairStatus.setAttribute("aria-live", "polite");
  pairSection.append(pairHeading, pairLabel, pairInput, pairButton, testButton, pairStatus);
  root.append(pairSection);

  function wordsOfFailure(error) {
    if (error?.code === "not_configured") {
      return t("utubot_error_not_configured");
    }

    if (error?.code === "not_paired") {
      return t("utubot_error_not_paired");
    }

    if (error?.code === "refused") {
      return t("utubot_error_refused");
    }

    return errorText(error);
  }

  /** The reason of a failed pairing: a wrong code, a lockout with the wait the server named, or what it said. */
  function reasonOf(error) {
    if (error?.code === "rate_limited" && typeof error.retry_after_s === "number") {
      return t("utubot_pair_limited", error.retry_after_s);
    }

    return error?.status === 403 ? t("utubot_pair_wrong_code") : errorText(error);
  }

  /**
   * The connection test of the plan's matrix row `connection-test`: health, then me. It answers with the line to show,
   * so the pairing can word its own failure around it ("Paired as <user>, but the connection test failed: <reason>").
   */
  function testConnection() {
    return send({ type: "health", payload: {} }).then(() => send({ type: "me", payload: {} })).then(
      (me) => ({ ok: true, line: t("utubot_test_ok", storedBackend, me?.user ?? "") }),
      (error) => ({ ok: false, reason: wordsOfFailure(error) }),
    );
  }

  pairButton.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    const code = pairInput.value.trim();

    if (!/^\d+$/.test(code) || code.length !== PAIR_CODE_DIGITS) {
      pairStatus.textContent = t("utubot_pair_invalid", code.length);
      return;
    }

    pairStatus.textContent = t("utubot_pairing");
    send({ type: "pair", payload: { code, device: DEVICE_NAME } }).then(
      (answer) => {
        pairInput.value = "";
        const paired = t("utubot_paired", answer?.user ?? "");

        return testConnection().then((tested) => {
          pairStatus.textContent = tested.ok ? `${paired}. ${tested.line}` : t("utubot_paired_test_failed", answer?.user ?? "", tested.reason);
          return readConnection();
        });
      },
      (error) => {
        if (error?.code === "not_configured") {
          pairStatus.textContent = t("utubot_error_not_configured");
          return;
        }

        pairStatus.textContent = t("utubot_pair_failed", reasonOf(error));
      },
    );
  });

  testButton.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    pairStatus.textContent = t("utubot_testing");
    testConnection().then((tested) => {
      pairStatus.textContent = tested.ok ? tested.line : tested.reason;
    });
  });

  let pendingSetup = null;
  let pendingOrigin = "";
  let pendingPattern = "";
  let typedPattern = "";

  /**
   * Advanced, closed by default: the address by hand and the token by hand. The token field is never filled from
   * storage — the page only learns whether one is stored — and the address's Save requests the new origin in its own
   * click handler, before any await, and releases the previous one after the store.
   */
  const advanced = element(doc, "details", "advanced");
  const advancedSummary = element(doc, "summary", "advanced-summary", t("utubot_advanced"));
  const advancedLabel = element(doc, "label", "advanced-address-label", t("utubot_backend_url"));
  const advancedInput = element(doc, "input", "advanced-address");
  advancedInput.id = "utubot-advanced-address";
  advancedInput.type = "text";
  advancedInput.name = "advanced-address";
  advancedInput.placeholder = "utubot.example.com";
  advancedLabel.htmlFor = advancedInput.id;
  advancedLabel.setAttribute("for", advancedInput.id);
  const advancedSave = element(doc, "button", "advanced-save", t("utubot_save"));
  advancedSave.type = "button";
  const advancedClear = element(doc, "button", "advanced-clear", t("utubot_clear"));
  advancedClear.type = "button";
  const advancedStatus = element(doc, "p", "advanced-status", "");
  advancedStatus.setAttribute("aria-live", "polite");
  const tokenLabel = element(doc, "label", "token-label", t("utubot_token"));
  const tokenInput = element(doc, "input", "token-input");
  tokenInput.id = "utubot-token";
  tokenInput.type = "password";
  tokenInput.name = "token";
  tokenInput.autocomplete = "off";
  tokenLabel.htmlFor = tokenInput.id;
  tokenLabel.setAttribute("for", tokenInput.id);
  const tokenStatus = element(doc, "p", "token-status", "");
  const tokenSave = element(doc, "button", "token-save", t("utubot_save"));
  tokenSave.type = "button";
  const tokenClear = element(doc, "button", "token-clear", t("utubot_clear"));
  tokenClear.type = "button";
  advanced.append(advancedSummary, advancedLabel, advancedInput, advancedSave, advancedClear, advancedStatus,
    tokenLabel, tokenInput, tokenSave, tokenClear, tokenStatus);
  root.append(advanced);

  function showStored(stored) {
    storedBackend = stored?.backend ?? "";
    advancedInput.value = storedBackend;
    tokenStatus.textContent = stored?.token ? t("utubot_token_stored") : t("utubot_token_unset");
  }

  function readConnection() {
    return Promise.resolve(send({ type: "connection.read", payload: {} })).then(showStored, () => showStored({}));
  }

  readConnection();

  advancedSave.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    advancedStatus.textContent = "";
    let url;
    let pattern;

    try {
      url = typedBackend(advancedInput.value);
      pattern = originPattern(url);
    } catch (error) {
      advancedStatus.textContent = errorText(error);
      return;
    }

    const previous = storedBackend ? originPattern(storedBackend) : "";
    let asking;

    try {
      asking = request([pattern]);
    } catch (error) {
      advancedStatus.textContent = errorText(error);
      return;
    }

    Promise.resolve(asking).then((granted) => {
      if (!granted) {
        advancedStatus.textContent = PERMISSION_DENIED;
        return;
      }

      return send({ type: "backend.set", payload: { url } }).then((answer) => {
        const stored = answer?.backendUrl ?? url;
        const cleanup = previous && previous !== originPattern(stored) ? remove([previous]) : Promise.resolve(false);

        return Promise.resolve(cleanup).catch(() => false).then(readConnection);
      });
    }).catch((error) => {
      advancedStatus.textContent = errorText(error);
    });
  });

  advancedClear.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    advancedStatus.textContent = "";

    send({ type: "backend.clear", payload: {} }).then((answer) => {
      const cleared = answer?.backend ?? "";

      return Promise.resolve(cleared ? remove([originPattern(cleared)]) : false).catch(() => false).then(readConnection);
    }).catch((error) => {
      advancedStatus.textContent = errorText(error);
    });
  });

  function writeToken(token) {
    advancedStatus.textContent = "";

    return Promise.resolve(send({ type: "token.set", payload: { token } })).then(() => {
      tokenInput.value = "";
      return readConnection();
    }, (error) => {
      advancedStatus.textContent = errorText(error);
    });
  }

  tokenSave.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    writeToken(tokenInput.value.trim());
  });

  tokenClear.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    writeToken("");
  });

  function showApplied(backendUrl) {
    appliedAddress.textContent = `Server: ${backendUrl}`;
    storedBackend = backendUrl;
    advancedInput.value = backendUrl;
    applied.hidden = false;
    allowAccess.hidden = true;
    importStatus.textContent = "";
    readConnection();
  }

  importButton.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true) {
      return;
    }

    allowAccess.hidden = true;
    applied.hidden = true;
    importStatus.textContent = "";
    pendingSetup = null;

    let url;
    let origin;
    let pattern;

    try {
      url = resolveUrl(input.value);
      origin = originOf(url);
      pattern = originPattern(url);
    } catch (error) {
      importStatus.textContent = errorText(error);
      return;
    }

    typedPattern = pattern;

    let asking;

    try {
      asking = request([pattern]);
    } catch (error) {
      importStatus.textContent = errorText(error);
      return;
    }

    Promise.resolve(asking).then((granted) => {
      if (!granted) {
        importStatus.textContent = PERMISSION_DENIED;
        return;
      }

      return send({ type: "setup.fetch", payload: { url } }).then((setup) => {
        const backendOrigin = originOf(setup.backendUrl);
        const backendPattern = originPattern(setup.backendUrl);

        if (backendOrigin === origin) {
          return send({ type: "setup.apply", payload: { setup } }).then((answer) => {
            showApplied(answer?.backendUrl ?? setup.backendUrl);
          });
        }

        pendingSetup = setup;
        pendingOrigin = backendOrigin;
        pendingPattern = backendPattern;
        allowAccessText.textContent = `This setup uses ${pendingOrigin}`;
        allowAccessButton.textContent = `Allow access to ${pendingOrigin}`;
        allowAccess.hidden = false;
      }).catch((error) => {
        importStatus.textContent = errorText(error);
      });
    }).catch((error) => {
      importStatus.textContent = errorText(error);
    });
  });

  allowAccessButton.addEventListener("click", (event) => {
    if (!event || event.isTrusted !== true || !pendingSetup) {
      return;
    }

    importStatus.textContent = "";

    const setup = pendingSetup;
    let asking;

    try {
      asking = request([pendingPattern]);
    } catch (error) {
      importStatus.textContent = errorText(error);
      return;
    }

    Promise.resolve(asking).then((granted) => {
      if (!granted) {
        importStatus.textContent = PERMISSION_DENIED;
        return;
      }

      return send({ type: "setup.apply", payload: { setup } }).then((answer) => {
        const cleanup = typedPattern !== pendingPattern ? remove([typedPattern]).catch(() => false) : Promise.resolve(false);

        return Promise.resolve(cleanup).then(() => {
          pendingSetup = null;
          showApplied(answer?.backendUrl ?? setup.backendUrl);
        });
      }).catch((error) => {
        importStatus.textContent = errorText(error);
      });
    }).catch((error) => {
      importStatus.textContent = errorText(error);
    });
  });

  target.append(root);
  return heading;
}

if (typeof document !== "undefined") {
  renderOptions(document.getElementById("utubot-options") ?? document.body);
}
