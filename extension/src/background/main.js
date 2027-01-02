/**
 * Loads the router with the real extension storage and API, and listens for the two message sets. On install the
 * options page opens, where the setup and the YouTube permission notice are the first things shown.
 */
import { api, extensionBaseUrl, extensionVersion, onInstalled, onMessage, openOptionsPage, permissionsContains } from "../shared/api.js";
import { originPattern } from "./permissions.js";
import { createRouter } from "./router.js";
import { createStremioHook } from "./stremio-hook.js";
import { DEFAULT_DEVICE as DEFAULT_STREMIO_DEVICE } from "./progress-sync.js";

const storage = {
  local: {
    get: (keys) => api.storage.local.get(keys),
    set: (values) => api.storage.local.set(values),
  },
  session: {
    get: (keys) => api.storage.session.get(keys),
    set: (values) => api.storage.session.set(values),
    remove: (keys) => api.storage.session.remove(keys),
  },
};

const version = extensionVersion();
const stremioHook = createStremioHook({
  storage,
  fetchImpl: globalThis.fetch,
  log: console.warn,
  version,
  device: DEFAULT_STREMIO_DEVICE,
});
const router = createRouter({
  storage,
  extensionBase: extensionBaseUrl(),
  extensionVersion: version,
  isTest: __UTUBOT_TEST__,
  hasOrigin: (origin) => permissionsContains([originPattern(origin)]),
  openOptions: openOptionsPage,
  stremioHook,
});

onMessage((message, sender) => router.handleMessage(message, sender));

// The toolbar button opens the popup (manifest `action.default_popup`); the settings page stays reachable from the
// popup's footer and from here on install.
onInstalled((details) => {
  if (details.reason === "install") {
    openOptionsPage();
  }
});
