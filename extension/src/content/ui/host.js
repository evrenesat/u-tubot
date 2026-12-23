/**
 * One host element with a closed shadow root attached to the document, sitting above Up next on the watch page.
 * While fullscreen is open the host moves into document.fullscreenElement and comes back when it ends.
 */
import styles from "./styles.css";
import { panelAnchor } from "../site.js";

export function createHost({ isAlive }) {
  const host = document.createElement("utubot-panel");
  const shadow = host.attachShadow({ mode: "closed" });
  const style = document.createElement("style");
  style.textContent = styles;
  shadow.append(style);
  const root = document.createElement("div");
  root.className = "utubot-root";
  shadow.append(root);
  let onFullscreen = null;

  function attach() {
    if (!isAlive()) {
      destroy();
      return false;
    }

    const fullscreen = document.fullscreenElement;
    if (fullscreen) {
      if (host.parentNode !== fullscreen) {
        fullscreen.append(host);
      }
      return true;
    }

    const anchor = panelAnchor();
    if (!anchor) {
      host.remove();
      return false;
    }

    if (host.parentNode !== anchor || anchor.firstChild !== host) {
      anchor.insertBefore(host, anchor.firstChild);
    }
    return true;
  }

  onFullscreen = () => {
    if (!isAlive()) {
      destroy();
      return;
    }
    attach();
  };
  document.addEventListener("fullscreenchange", onFullscreen);

  function destroy() {
    document.removeEventListener("fullscreenchange", onFullscreen);
    host.remove();
  }

  return { host, root, attach, destroy };
}
