/**
 * The Stremio content script: watches Stremio web playback and reports a finished episode to the background through
 * the `stremio.report` message. The background writes the progress to the server; this script holds no backend address
 * or token. A page without an episode address, or a video that does not finish, sends nothing.
 */
import { api, sendMessage } from "../shared/api.js";
import { createStremioWatcher } from "./site.js";

export const ready = true;

if (typeof document !== "undefined" && typeof window !== "undefined" && api?.runtime?.id) {
  createStremioWatcher({
    document,
    location: window.location,
    send: (message) => sendMessage(message),
    now: () => Date.now(),
  }).start();
}
