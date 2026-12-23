/**
 * The content script entry: marks the page and mounts the u·tubot host. The anchor selectors are temporary —
 * checkpoint e08 replaces this list with the site layer. In the test variant, ?utubot-host=off keeps the host off
 * the page (the screenshot tool's "before" scene).
 */
import { mount } from "./ui/host.js";

export const ready = true;

const HOST_ANCHORS = ["#primary", "body"];

function mark() {
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.dataset.utubot = "1";
    return true;
  }

  return false;
}

function hostWanted() {
  if (!__UTUBOT_TEST__) {
    return true;
  }

  return new URLSearchParams(window.location.search).get("utubot-host") !== "off";
}

function mountHost() {
  if (!hostWanted()) {
    return;
  }

  for (const selector of HOST_ANCHORS) {
    const anchor = document.querySelector(selector);

    if (anchor) {
      mount(anchor);
      return;
    }
  }
}

if (!mark() && typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", mark);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountHost, { once: true });
  } else {
    mountHost();
  }
}