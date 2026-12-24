/**
 * The only module that touches the extension API (`browser` on Firefox, `chrome` on Chromium).
 * Promise style everywhere; message handlers answer through `sendResponse` and return `true`.
 */

export const api = globalThis.browser ?? globalThis.chrome;

export function extensionBaseUrl() {
  return api.runtime.getURL("");
}

export function extensionUrl(path = "") {
  return api.runtime.getURL(path);
}

/** The version of this build's manifest, which every call to the backend carries (ai/CONTRACT.md, "Extension version"). */
export function extensionVersion() {
  return String(api.runtime.getManifest().version ?? "").trim();
}

export function sendMessage(message) {
  return new Promise((resolve, reject) => {
    api.runtime.sendMessage(message, (answer) => {
      const error = api.runtime.lastError;

      if (error) {
        reject(new Error(error.message ?? String(error)));
      } else if (answer && answer.error && Object.hasOwn(answer, "code")) {
        // A failed answer of the background always carries the `code` key; a parsed summary or transcript that says
        // `error` (a failed video) is an answer, not a failure of the message.
        const failure = new Error(answer.error);
        failure.code = answer.code ?? null;
        failure.status = answer.status ?? null;
        failure.retry_after_s = answer.retry_after_s ?? null;
        reject(failure);
      } else {
        resolve(answer);
      }
    });
  });
}

/**
 * One long-lived listener. `handler(message, sender)` returns a value or a promise; the router
 * wraps it in the callback style both browsers accept. A failure is answered as
 * {error, code, status, retry_after_s}, the coded form the router's errors carry.
 */
export function onMessage(handler) {
  api.runtime.onMessage.addListener((message, sender, sendResponse) => {
    Promise.resolve()
      .then(() => handler(message, sender))
      .then(
        (answer) => sendResponse(answer ?? null),
        (error) => sendResponse({
          error: error?.message ?? String(error),
          code: error?.code ?? null,
          status: error?.status ?? null,
          retry_after_s: error?.retryAfterSec ?? null,
        }),
      );

    return true;
  });
}

export function storageLocalGet(keys) {
  return api.storage.local.get(keys);
}

export function storageLocalSet(values) {
  return api.storage.local.set(values);
}

export function storageLocalRemove(keys) {
  return api.storage.local.remove(keys);
}

export function storageLocalClear() {
  return api.storage.local.clear();
}

export function storageSessionGet(keys) {
  return api.storage.session.get(keys);
}

export function storageSessionSet(values) {
  return api.storage.session.set(values);
}

export function storageSessionRemove(keys) {
  return api.storage.session.remove(keys);
}

export function storageSessionClear() {
  return api.storage.session.clear();
}

export function storageLocalOnChange(listener) {
  api.storage.onChanged.addListener((changes, area) => {
    if (area === "local") {
      listener(changes);
    }
  });
}

export function openOptionsPage() {
  return api.runtime.openOptionsPage();
}

/**
 * The tab the viewer is on: the active tab of the window the caller is in. Its address needs no `tabs` permission —
 * the host permission of the site makes it readable — so the popup can tell a watch page from any other page.
 */
export function tabsQueryActive() {
  return new Promise((resolve, reject) => {
    api.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const error = api.runtime.lastError;

      if (error) {
        reject(new Error(error.message ?? String(error)));
      } else {
        resolve(Array.isArray(tabs) ? tabs : []);
      }
    });
  });
}

/** One tab by its id, in the callback style both browsers accept, as a promise. */
export function tabsGet(tabId) {
  return new Promise((resolve, reject) => {
    api.tabs.get(tabId, (tab) => {
      const error = api.runtime.lastError;

      if (error) {
        reject(new Error(error.message ?? String(error)));
      } else {
        resolve(tab ?? null);
      }
    });
  });
}

/**
 * One message to the content script of one tab. A tab with no listener (the page is still loading, or the content
 * script is orphaned) answers with `api.runtime.lastError`, which becomes a rejection: the caller reads it as "the
 * page did not answer" and works from the tab's address alone.
 */
export function tabsSendMessage(tabId, message) {
  return new Promise((resolve, reject) => {
    api.tabs.sendMessage(tabId, message, (answer) => {
      const error = api.runtime.lastError;

      if (error) {
        reject(new Error(error.message ?? String(error)));
      } else {
        resolve(answer ?? null);
      }
    });
  });
}

export function onInstalled(listener) {
  api.runtime.onInstalled.addListener(listener);
}

export function setBadgeText(text) {
  return api.action.setBadgeText({ text });
}

export function setBadgeBackgroundColor(color) {
  return api.action.setBadgeBackgroundColor({ color });
}

export function permissionsContains(origins) {
  return api.permissions.contains({ origins });
}

export function permissionsRequest(origins) {
  return api.permissions.request({ origins });
}

export function permissionsRemove(origins) {
  return api.permissions.remove({ origins });
}