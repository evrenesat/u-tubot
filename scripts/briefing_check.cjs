// Playwright check of the briefing template (G2a) against a running backend that serves /briefing/.
// It walks the embedded fixture at 1920x1080 and 1280x720: every page type renders, no page overflows its
// stage, the remote keys move between pages, no request leaves the origin, and no console error or CSP
// violation is logged. With a directory argument it also writes one screenshot per page there.
//
//   cd ai-backend && uv run python tests/webui_demo.py temp/webui-demo &
//   NODE_PATH=<dir with playwright> node scripts/briefing_check.cjs http://127.0.0.1:8791 docs/briefing-mock
// The page is opened with ?demo=1, which shows the embedded fixture.
//
// Same orphan rule as scripts/webui_cuts_check.cjs: the whole run is budgeted below the shell timeout, the
// browser is closed in a finally, and signals close it before exiting.
const { chromium } = require("playwright");
const path = require("node:path");

const base = process.argv[2] || "http://127.0.0.1:8791";
const shots = process.argv[3] ? path.resolve(process.argv[3]) : "";
const BUDGET_MS = Number(process.env.BROWSER_BUDGET_MS) || 120000;
const WAIT_MS = 10000;
const SIZES = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1280x720", width: 1280, height: 720 },
];
const PAGE_TYPES = ["cover", "text", "quote", "image", "gallery", "numbers", "timeline", "video", "related", "sources"];
const problems = [];
let checks = 0;
let browser = null;
let fixturePages = 0;
let reported = false;
let dying = false;

function check(ok, reason) {
  checks += 1;
  if (!ok) problems.push(reason);
}

function fail(reason) {
  if (reason) problems.push(reason);
  if (reported) return;
  reported = true;
  console.error("FAIL (" + checks + " checks)");
  for (const p of problems) console.error(" - " + p);
  process.exitCode = 1;
}

async function stop(why) {
  if (dying) return;
  dying = true;
  fail(why);
  try {
    if (browser) await browser.close();
  } catch {
    // the browser may already be gone
  }
  process.exit(1);
}

process.on("SIGTERM", () => stop("terminated"));
process.on("SIGINT", () => stop("interrupted"));
const budget = setTimeout(() => stop("budget of " + BUDGET_MS + " ms used up"), BUDGET_MS);

// WCAG 2.x contrast ratio of two sRGB hex colours.
function luminance(hex) {
  const n = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = n.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

async function fixturePageCount() {
  const res = await fetch(base + "/ui/briefing/fixtures/demo.json");
  const pages = res.ok ? ((await res.json()).pages || []) : [];
  return pages.length;
}

async function runSize(size) {
  const context = await browser.newContext({ viewport: { width: size.width, height: size.height } });
  const page = await context.newPage();
  const origin = new URL(base).origin;
  const external = [];
  const consoleErrors = [];
  page.on("request", (req) => {
    if (!req.url().startsWith(origin)) external.push(req.url());
  });
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => consoleErrors.push(String(err)));
  try {
    await page.goto(base + "/briefing/?demo=1", { waitUntil: "load", timeout: WAIT_MS });
    await page.waitForFunction(() => document.querySelectorAll("#stage > section").length > 0, null, { timeout: WAIT_MS });
    const total = await page.locator("#stage > section").count();
    check(total === fixturePages, `${size.name}: expected ${fixturePages} pages from the fixture, found ${total}`);

    const types = await page.$$eval("#stage > section", (nodes) => nodes.map((n) => n.dataset.type));
    for (const type of PAGE_TYPES) check(types.includes(type), `${size.name}: no ${type} page`);

    const stageBox = await page.locator("#stage").boundingBox();
    check(
      stageBox && Math.abs(stageBox.width - size.width) <= 1,
      `${size.name}: stage ${stageBox && stageBox.width} wide, not fitted to the viewport`,
    );

    for (let i = 0; i < total; i++) {
      await page.waitForTimeout(40);
      const info = await page.evaluate((index) => {
        const section = document.querySelectorAll("#stage > section")[index];
        const box = section.getBoundingClientRect();
        const offenders = [...section.querySelectorAll("*")]
          .filter((n) => {
            const r = n.getBoundingClientRect();
            return r.width > 0 && (r.right > box.right + 1 || r.bottom > box.bottom + 1);
          })
          .slice(0, 3)
          .map((n) => n.className || n.tagName);
        return {
          type: section.dataset.type,
          sw: section.scrollWidth,
          cw: section.clientWidth,
          sh: section.scrollHeight,
          ch: section.clientHeight,
          offenders,
          shown: !section.hidden,
        };
      }, i);
      check(info.shown, `${size.name}: page ${i + 1} is not shown when it is the current page`);
      check(info.sw <= info.cw && info.sh <= info.ch, `${size.name}: page ${i + 1} (${info.type}) overflows ${info.sw}x${info.sh} in ${info.cw}x${info.ch}: ${info.offenders.join(", ")}`);
      if (shots) {
        await page.screenshot({ path: path.join(shots, `${size.name}-${String(i + 1).padStart(2, "0")}-${info.type}.png`) });
      }
      if (i < total - 1) {
        await page.keyboard.press("ArrowRight");
        await page.waitForFunction((n) => {
          const sections = [...document.querySelectorAll("#stage > section")];
          return !sections[n].hidden && sections.filter((s) => !s.hidden).length === 1;
        }, i + 1, { timeout: WAIT_MS });
      }
    }
    const counter = await page.textContent("#counter");
    check(counter === `${total} / ${total}`, `${size.name}: counter after the last Right reads "${counter}"`);

    await page.keyboard.press("ArrowRight");
    check((await page.textContent("#counter")) === `${total} / ${total}`, `${size.name}: Right past the end left the range`);
    await page.keyboard.press("Escape");
    check((await page.textContent("#counter")) === `${total - 1} / ${total}`, `${size.name}: Escape did not go back a page`);
    await page.keyboard.press("Home");
    check((await page.textContent("#counter")) === `1 / ${total}`, `${size.name}: Home did not go to page 1`);
    await page.keyboard.press("End");
    check((await page.textContent("#counter")) === `${total} / ${total}`, `${size.name}: End did not go to the last page`);

    const captions = page.locator('#stage > section[data-type="image"] .caption');
    check((await captions.count()) >= 1, `${size.name}: the image page shows no caption`);

    check(external.length === 0, `${size.name}: requests left the origin: ${external.slice(0, 3).join(", ")}`);
    const csp = consoleErrors.filter((t) => /Content.Security.Policy|Refused to|violates/i.test(t));
    check(csp.length === 0, `${size.name}: CSP violations: ${csp.slice(0, 2).join(" | ")}`);
    check(consoleErrors.length === 0, `${size.name}: console errors: ${consoleErrors.slice(0, 2).join(" | ")}`);
  } finally {
    await context.close();
  }
}

async function main() {
  if (shots) require("node:fs").mkdirSync(shots, { recursive: true });
  fixturePages = await fixturePageCount();
  check(fixturePages > 0, "the fixture has no pages");
  browser = await chromium.launch();
  for (const size of SIZES) await runSize(size);
  // Palette contrast (body text and the accent on the paper and the card), WCAG AA 4.5:1 for text.
  const palette = { paper: "#121110", card: "#201d1a", ink: "#f5efe4", muted: "#c4bcae", accent: "#f08a5d" };
  for (const [fg, bg] of [["ink", "paper"], ["muted", "paper"], ["accent", "paper"], ["ink", "card"], ["muted", "card"], ["accent", "card"]]) {
    const ratio = contrast(palette[fg], palette[bg]);
    check(ratio >= 4.5, `contrast ${fg} on ${bg} is ${ratio.toFixed(2)}:1, below 4.5:1`);
  }
  if (problems.length === 0) console.log(`briefing check ok (${checks} checks, ${SIZES.map((s) => s.name).join(" and ")})`);
}

main()
  .catch((err) => fail(String(err && err.stack ? err.stack : err)))
  .finally(async () => {
    clearTimeout(budget);
    try {
      if (browser) await browser.close();
    } catch {
      // closed already
    }
    if (problems.length && !reported) fail("");
  });
