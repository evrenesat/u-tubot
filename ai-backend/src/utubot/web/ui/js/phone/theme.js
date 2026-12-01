// The phone page's theme: `?theme=auto|light|dark` from the page address (the native app passes it). Light and dark
// force the scheme through `data-theme` on <html>; auto leaves it to `prefers-color-scheme`, which is followed live.

import { THEME_COLOR, effectiveTheme, themeFromSearch } from "./logic.js";

export function applyPhoneTheme(doc = document, win = window) {
  const theme = themeFromSearch(win.location && win.location.search);
  const root = doc.documentElement;
  if (theme === "auto") delete root.dataset.theme;
  else root.dataset.theme = theme;
  const query = typeof win.matchMedia === "function" ? win.matchMedia("(prefers-color-scheme: dark)") : null;
  const paint = () => {
    const shown = effectiveTheme(theme, !!(query && query.matches));
    const meta = doc.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", THEME_COLOR[shown]);
  };
  paint();
  if (query && typeof query.addEventListener === "function") query.addEventListener("change", paint);
  return theme;
}
