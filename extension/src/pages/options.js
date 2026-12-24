/**
 * The options page, first part: Import setup with both permission flows and the YouTube permission notice. The page
 * builds its DOM with textContent only, talks to the background only through messages and calls permissions.request
 * directly in the click handler, before any await. No backend address, token or user name is read from storage here.
 */
import { originOf, resolveUrl } from "../background/setup.js";
import { hasOrigins, originPattern, removeOrigins, requestOrigins } from "../background/permissions.js";
import { sendMessage } from "../shared/api.js";
import { YOUTUBE_ORIGINS } from "../shared/messages.js";

const YOUTUBE_PATTERNS = YOUTUBE_ORIGINS.map((origin) => originPattern(origin));
const PERMISSION_DENIED = "Permission was not given";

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

export function renderOptions(target, helpers = {}) {
  const doc = target.ownerDocument;
  const send = helpers.sendMessage ?? sendMessage;
  const has = helpers.hasOrigins ?? hasOrigins;
  const request = helpers.requestOrigins ?? requestOrigins;
  const remove = helpers.removeOrigins ?? removeOrigins;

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

  let pendingSetup = null;
  let pendingOrigin = "";
  let pendingPattern = "";
  let typedPattern = "";

  function showApplied(backendUrl) {
    appliedAddress.textContent = `Server: ${backendUrl}`;
    applied.hidden = false;
    allowAccess.hidden = true;
    importStatus.textContent = "";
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
