// Captures the read-aloud selector of the phone page in a plain browser tab (no `UtubotNative.startVoice`, so no
// microphone and no app Settings around it): the ask bar at desktop (1440) and phone (390) width, and the row after
// a pick of Full. Every `/v1` call is answered here, so nothing leaves for a third host.
//
//   cd ai-backend && uv run python tests/webui_demo.py temp/webui-demo 8791 &
//   NODE_PATH=<dir with playwright> node docs/screenshots/phone-hear/capture.cjs http://127.0.0.1:8791 docs/screenshots/phone-hear
//
// Same orphan rule as docs/screenshots/phone-stand/capture.cjs: the whole run is budgeted below the shell timeout
// (BUDGET_MS, default 90 s), the browser is closed in a finally, and SIGTERM/SIGINT close it before exiting.
const { chromium } = require("playwright");
const path = require("node:path");

const base = process.argv[2] || "http://127.0.0.1:8791";
const out = path.resolve(process.argv[3] || "docs/screenshots/phone-hear");
const BUDGET_MS = Number(process.env.BROWSER_BUDGET_MS) || 90000;
const WAIT_MS = 10000;
const POLL_DELAY_MS = 200;
const problems = [];
let browser = null;
let reported = false;
let dying = false;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function fail(reason) {
  if (reason) problems.push(reason);
  if (reported) return;
  reported = true;
  console.error("PROBLEMS:\n" + problems.join("\n"));
  process.exitCode = 1;
}

function closeAndExit(why) {
  fail(why);
  const hard = setTimeout(() => process.exit(process.exitCode || 1), 5000);
  hard.unref();
  if (!browser) process.exit(process.exitCode || 1);
  browser.close().catch(() => {}).then(() => process.exit(process.exitCode || 1));
}

const budget = setTimeout(() => closeAndExit("the capture exceeded its own " + BUDGET_MS + " ms budget"), BUDGET_MS);
process.on("SIGTERM", () => (dying ? process.exit(1) : ((dying = true), closeAndExit("SIGTERM"))));
process.on("SIGINT", () => (dying ? process.exit(1) : ((dying = true), closeAndExit("SIGINT"))));

async function shot(page, name) {
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(out, name + ".png") });
  console.log("wrote", name);
}

// The shape of the row: what is marked, what the help line says, and that nothing overflows or overlaps.
async function shape(page) {
  return page.evaluate(() => {
    const box = (el) => el.getBoundingClientRect();
    const group = document.querySelector('[aria-label="Read answers aloud"]');
    const help = group && group.parentElement.querySelector("p");
    const compose = document.querySelector("#askbar .compose");
    const buttons = group ? [...group.querySelectorAll("button")] : [];
    return {
      built: !!group,
      wide: group ? group.className.includes("wide") : false,
      labels: buttons.map((b) => b.textContent),
      on: buttons.filter((b) => b.className.includes("on")).map((b) => b.textContent),
      help: help ? help.textContent : null,
      oneLine: new Set(buttons.map((b) => Math.round(box(b).top))).size === 1,
      ordered: help && compose ? box(help).bottom <= box(compose).top : false,
      mic: !!document.querySelector("#askbar .mic"),
      scrollX: document.documentElement.scrollWidth > window.innerWidth,
    };
  });
}

async function routeAll(page) {
  await page.route("**/*", (route) => (new URL(route.request().url()).origin !== new URL(base).origin ? route.abort() : route.continue()));
  await page.route("**/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p === "/v1/me") return route.fulfill({ json: { features: {} } });
    if (p === "/v1/me/screen/tvs") return route.fulfill({ json: { tvs: [] } });
    if (p === "/v1/me/screen") {
      await sleep(POLL_DELAY_MS);
      return route.fulfill({ json: { rev: 1, device: "demo-tv", age_s: 0, state: { screen: "player", title: "An evening broadcast", position_s: 1830, duration_s: 3600, sampled_ago_ms: 0, speed: 1 } } });
    }
    if (p === "/v1/me/research/sessions") return route.fulfill({ json: { items: [], next: null } });
    return route.fallback();
  });
}

(async () => {
  try {
    browser = await chromium.launch();
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: "dark", locale: "en-US", timezoneId: "UTC", reducedMotion: "reduce" });
    const page = await ctx.newPage();
    page.setDefaultTimeout(WAIT_MS);
    page.on("console", (m) => {
      if (m.type() === "error" && !/Failed to load resource/.test(m.text())) problems.push("console: " + m.text());
    });
    page.on("pageerror", (e) => problems.push("pageerror: " + e.message));

    await page.goto(base + "/");
    await page.waitForSelector("input[name=username]");
    await page.locator("input[name=username]").fill("owner");
    await page.locator("input[name=password]").fill("demo-password-123");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.waitForSelector("#nav:not([hidden])");
    await routeAll(page);

    await page.goto(base + "/phone/");
    await page.waitForSelector('[aria-label="Read answers aloud"]');
    await page.waitForTimeout(1200);
    const desktop = await shape(page);
    console.log("desktop", JSON.stringify(desktop));
    if (!desktop.built || !desktop.wide) problems.push("the selector is not a wide toggle group");
    if (desktop.labels.join() !== "Off,Short,Medium,Full") problems.push("the choices are not the four levels: " + desktop.labels);
    if (desktop.on.join() !== "Medium") problems.push("the level the page started with is not the one marked: " + desktop.on);
    if (desktop.mic) problems.push("a microphone is there without the phone app");
    if (!desktop.oneLine || !desktop.ordered || desktop.scrollX) problems.push("the row is not laid out: " + JSON.stringify(desktop));
    await shot(page, "desktop");

    await page.getByRole("button", { name: "Full", exact: true }).click();
    await page.waitForTimeout(300);
    const picked = await shape(page);
    if (picked.on.join() !== "Full" || picked.help !== "Reads the whole answer.") problems.push("the pick did not take: " + JSON.stringify(picked));
    await shot(page, "desktop-full");

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(400);
    const phone = await shape(page);
    console.log("phone", JSON.stringify(phone));
    if (phone.scrollX || !phone.oneLine || !phone.ordered) problems.push("the row does not fit a phone: " + JSON.stringify(phone));
    await shot(page, "phone");

    await ctx.close();
    if (problems.length) fail();
    else console.log("ok: the selector is built in a browser tab, the pick sticks, nothing overflows");
  } catch (e) {
    closeAndExit("script error: " + (e && e.message ? e.message : String(e)));
  } finally {
    clearTimeout(budget);
    if (browser) await browser.close().catch(() => {});
  }
})();