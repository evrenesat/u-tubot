// The briefing page: loads one briefing (by the ?id= query or the id in a /b/<id> view path, or the embedded dev fixture),
// fits the 1920x1080 stage to the viewport, and moves between pages with the remote keys or touch gestures. Left and Right
// flip, Escape or Backspace goes back a page, Home and End jump to the ends; a touch swipe right or left flips and a tap goes
// to the next page. The embedded fixture is shown only with ?demo=1. Nothing here calls out: the only requests are the
// briefing JSON and its pictures.

import { fitScale, normalise } from "./model.js";
import { renderPages } from "./render.js";

const FIT_EVENT = "resize";
const KEYS = Object.freeze({ ArrowRight: 1, ArrowDown: 1, Enter: 1, ArrowLeft: -1, ArrowUp: -1, PageDown: 1, PageUp: -1 });
const SWIPE_MIN_PX = 60;
const TAP_MAX_PX = 12;

export function swipeStep(dx, dy) {
  if (Math.abs(dx) >= SWIPE_MIN_PX && Math.abs(dx) > Math.abs(dy)) return dx > 0 ? 1 : -1;
  return 0;
}

export function briefingId(search, pathname = "") {
  const queryId = new URLSearchParams(search).get("id") || "";
  if (/^[A-Za-z0-9_-]{1,64}$/.test(queryId)) return queryId;
  const pathId = /^\/b\/([A-Za-z0-9_-]{1,64})\/?$/.exec(pathname || "");
  return pathId ? pathId[1] : "";
}

export function briefingToken(search) {
  const token = new URLSearchParams(search).get("token") || "";
  return /^[A-Za-z0-9_-]{1,128}$/.test(token) ? token : "";
}

export function demoRequested(search) {
  return new URLSearchParams(search).get("demo") === "1";
}

export function currentIndex(index, step, total) {
  if (total <= 0) return 0;
  return Math.min(total - 1, Math.max(0, index + step));
}

export function fit(stage, viewport) {
  const scale = fitScale(viewport.width, viewport.height);
  stage.style.setProperty("--scale", String(scale));
  return scale;
}

export function showPage(sections, index) {
  sections.forEach((section, i) => {
    section.hidden = i !== index;
    section.setAttribute("aria-current", i === index ? "page" : "false");
  });
  return index;
}

export function keyStep(key) {
  if (Object.hasOwn(KEYS, key)) return KEYS[key];
  if (key === "Home") return "start";
  if (key === "End") return "end";
  return 0;
}

export function assetUrlFor(search, pathname = "") {
  const id = briefingId(search, pathname);
  if (!id) return null;
  const token = briefingToken(search);
  const suffix = token ? `?token=${encodeURIComponent(token)}` : "";
  return (assetId) =>
    `/v1/me/briefings/${encodeURIComponent(id)}/assets/${encodeURIComponent(assetId)}${suffix}`;
}

export function startBriefing({ doc = document, win = window, source }) {
  const stage = doc.getElementById("stage");
  const briefing = normalise(source);
  const assetUrl = assetUrlFor(win.location.search, win.location.pathname);
  const sections = renderPages(stage, briefing, win.location.href, assetUrl);
  let index = 0;
  const go = (next) => {
    index = showPage(sections, next);
    doc.getElementById("counter").textContent = sections.length ? `${index + 1} / ${sections.length}` : "";
  };
  go(0);
  const resize = () => fit(stage, { width: win.innerWidth, height: win.innerHeight });
  resize();
  win.addEventListener(FIT_EVENT, resize);
  doc.addEventListener("keydown", (event) => {
    const step = keyStep(event.key);
    if (step === "start") go(0);
    else if (step === "end") go(sections.length - 1);
    else if (step) go(currentIndex(index, step, sections.length));
    else if (event.key === "Escape" || event.key === "Backspace") go(currentIndex(index, -1, sections.length));
    else return;
    event.preventDefault();
  });
  let touchStart = null;
  doc.addEventListener("touchstart", (event) => {
    const touch = event.changedTouches && event.changedTouches[0];
    touchStart = touch ? { x: touch.clientX, y: touch.clientY } : null;
  }, { passive: true });
  doc.addEventListener("touchend", (event) => {
    const touch = event.changedTouches && event.changedTouches[0];
    const start = touchStart;
    touchStart = null;
    if (!touch || !start) return;
    const dx = touch.clientX - start.x;
    const dy = touch.clientY - start.y;
    const step = swipeStep(dx, dy);
    if (step) go(currentIndex(index, step, sections.length));
    else if (Math.abs(dx) <= TAP_MAX_PX && Math.abs(dy) <= TAP_MAX_PX) go(currentIndex(index, 1, sections.length));
  }, { passive: true });
  return { go, count: sections.length };
}

export const FIXTURE_URL = "/ui/briefing/fixtures/demo.json";

export async function loadSource(win = window) {
  const id = briefingId(win.location.search, win.location.pathname);
  if (!id && !demoRequested(win.location.search)) throw new Error("no briefing id");
  const token = briefingToken(win.location.search);
  const query = token ? `?token=${encodeURIComponent(token)}` : "";
  const url = id ? `/v1/me/briefings/${encodeURIComponent(id)}${query}` : FIXTURE_URL;
  const res = await win.fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`briefing ${res.status}`);
  return res.json();
}

export async function boot(win = window, doc = document) {
  try {
    const source = await loadSource(win);
    startBriefing({ doc, win, source });
  } catch {
    doc.getElementById("counter").textContent = "This briefing could not be loaded.";
  }
}

if (typeof document !== "undefined" && document.getElementById("stage")) boot();
