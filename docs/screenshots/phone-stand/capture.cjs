// Captures the stand view screenshots of the phone page (360x800 portrait and 800x360 landscape)
// from a running demo server, with the screen and research replies pinned through page.route.
//
//   cd ai-backend && uv run python tests/webui_demo.py temp/webui-demo &
//   NODE_PATH=<dir with playwright> node docs/screenshots/phone-stand/capture.cjs http://127.0.0.1:8791 docs/screenshots/phone-stand
//
// Same orphan rule as docs/screenshots/webui/capture.cjs: the whole run is budgeted below the
// shell timeout (BUDGET_MS, default 90 s), the browser is closed in a finally, and SIGTERM/SIGINT
// close the browser before exiting. No request leaves for a host outside the demo server.
const { chromium } = require("playwright");
const path = require("node:path");

const base = process.argv[2] || "http://127.0.0.1:8791";
const out = path.resolve(process.argv[3] || "docs/screenshots/phone-stand");
const BUDGET_MS = Number(process.env.BROWSER_BUDGET_MS) || 90000;
const WAIT_MS = 10000;
const POLL_DELAY_MS = 200; // the pinned long polls answer at once; a little delay keeps the page's loops sane
const DRIFT_WAIT_MS = 11500; // STAND_DRIFT_MS (10 s) plus the 1 s move transition and a margin
const problems = [];
let browser = null;
let reported = false;
let dying = false;

const PLAYING_STATE = { screen: "player", title: "An evening broadcast", position_s: 1830, duration_s: 3600, sampled_ago_ms: 0, speed: 1, next: { season: 2, episode: 5 } };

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

const budget = setTimeout(
  () =>
    closeAndExit(
      "the capture exceeded its own " + BUDGET_MS + " ms budget; give the shell a longer timeout or raise BROWSER_BUDGET_MS",
    ),
  BUDGET_MS,
);

function onSignal(sig) {
  if (dying) process.exit(process.exitCode || 1);
  dying = true;
  closeAndExit(sig + " received; closing the browser before exiting");
}
process.on("SIGTERM", () => onSignal("SIGTERM"));
process.on("SIGINT", () => onSignal("SIGINT"));

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function shot(page, name) {
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(out, name + ".png") });
  console.log("wrote", name);
}

// One scenario: pin the data, load the page fresh, enter the stand and shoot both orientations.
async function standScene(page, name, scenario, { ask = null, settleMs = 1600, contains = null } = {}) {
  Object.assign(state, scenario);
  await page.goto(base + "/phone/");
  await page.waitForSelector("#stand", { state: "attached" });
  if (ask) {
    await page.evaluate(() => window.utubotPhone.setSendAfter(0));
    await page.evaluate((q) => window.utubotPhone.ask(q, "auto"), ask);
    await page.waitForTimeout(1500);
  }
  await page.evaluate(() => window.utubotPhone.setStand(true));
  await page.waitForTimeout(settleMs);
  const shape = await page.evaluate(() => {
    const block = document.querySelector(".stand-block");
    const rect = block.getBoundingClientRect();
    return {
      shellHidden: getComputedStyle(document.getElementById("phone")).display === "none",
      portrait: getComputedStyle(block).flexDirection,
      fits: rect.width <= window.innerWidth * 0.71 && rect.height <= window.innerHeight * 0.71,
      text: document.getElementById("stand").textContent,
    };
  });
  if (!shape.shellHidden) problems.push(name + ": the shell is still visible in stand");
  if (!shape.fits) problems.push(name + ": the block is bigger than 70% of the screen");
  if (shape.text.includes("KILLER_DIES_AT_THE_END")) problems.push(name + ": the spoiler markdown reached the stand");
  for (const wanted of contains || []) if (!shape.text.includes(wanted)) problems.push(name + ": the stand is missing " + JSON.stringify(wanted));
  await page.setViewportSize({ width: 360, height: 800 });
  await shot(page, name + "-portrait");
  if (shape.portrait !== "column") problems.push(name + ": the portrait block is not stacked (" + shape.portrait + ")");
  await page.setViewportSize({ width: 800, height: 360 });
  await shot(page, name + "-landscape");
  const landscape = await page.evaluate(() => getComputedStyle(document.querySelector(".stand-block")).flexDirection);
  if (landscape !== "row") problems.push(name + ": the landscape block is not side by side (" + landscape + ")");
  await page.setViewportSize({ width: 360, height: 800 });
}

const state = { screen: null, research: null };

async function routeAll(page) {
  // Registered first, so it is checked last: anything not answered below and not from the demo
  // server itself is aborted — no request ever leaves for a third host (YouTube included).
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(base).origin) return route.abort();
    return route.continue();
  });
  await page.route("**/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    const method = route.request().method();
    if (p === "/v1/me") return route.fulfill({ json: { features: {} } });
    if (p === "/v1/me/screen/tvs") return route.fulfill({ json: { tvs: [] } });
    if (p === "/v1/me/screen") {
      await sleep(POLL_DELAY_MS);
      return route.fulfill({ json: state.screen ? { rev: 1, device: "demo-tv", age_s: 0, state: state.screen } : { rev: 0, device: null, age_s: 0, state: null } });
    }
    if (p === "/v1/me/research" && method === "POST") return route.fulfill({ json: { id: "900000000001", status: "queued", mode: "accurate" } });
    if (p.startsWith("/v1/me/research/900000000001")) {
      await sleep(POLL_DELAY_MS);
      return route.fulfill({ json: state.research });
    }
    return route.fallback();
  });
}

const WORKING = { id: "900000000001", status: "working", mode: "accurate", steps: [{ seq: 1, kind: "context", text: "Reading the screen" }, { seq: 2, kind: "vision", text: "Looking at the picture" }], answer: null, error: null, seconds: 0, cached: false, speech: "none", speech_reason: null };
const DONE_SPOILER = { id: "900000000001", status: "done", mode: "accurate", steps: [{ seq: 1, kind: "context", text: "Reading the screen" }, { seq: 2, kind: "write", text: "Writing the answer" }], answer: { spoken: "The person on the left is the presenter of the evening broadcast.", blocks: [{ type: "text", markdown: "Safe text." }, { type: "spoiler", warning: "The season finale", markdown: "KILLER_DIES_AT_THE_END" }] }, error: null, seconds: 12, cached: false, speech: "none", speech_reason: null };

(async () => {
  try {
    browser = await chromium.launch();
    const ctx = await browser.newContext({
      viewport: { width: 360, height: 800 },
      deviceScaleFactor: 2,
      colorScheme: "dark",
      locale: "en-US",
      timezoneId: "UTC",
      reducedMotion: "reduce",
      hasTouch: true,
      isMobile: true,
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(WAIT_MS);
    page.setDefaultNavigationTimeout(WAIT_MS);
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

    // The normal page, before the stand: both sizes.
    Object.assign(state, { screen: PLAYING_STATE, research: null });
    await page.goto(base + "/phone/");
    await page.waitForSelector("#strip");
    await page.waitForTimeout(1200);
    await shot(page, "before-portrait");
    await page.setViewportSize({ width: 800, height: 360 });
    await shot(page, "before-landscape");
    await page.setViewportSize({ width: 360, height: 800 });

    await standScene(page, "clock", { screen: null, research: null }, { contains: [":"] });
    await standScene(page, "playing", { screen: PLAYING_STATE, research: null }, { contains: ["An evening broadcast", "30 min of 60", "Next: S2 E5"] });
    await standScene(page, "answer", { screen: PLAYING_STATE, research: WORKING }, { ask: "Who is this?", contains: ["Who is this?", "Picture"] });
    await standScene(page, "spoiler", { screen: PLAYING_STATE, research: DONE_SPOILER }, { ask: "What happens next?", contains: ["Spoiler hidden: The season finale", "presenter of the evening broadcast"] });

    // The drift: two pictures 10 s apart, the block must have moved between them.
    Object.assign(state, { screen: PLAYING_STATE, research: null });
    await page.goto(base + "/phone/");
    await page.waitForSelector("#stand", { state: "attached" });
    await page.evaluate(() => window.utubotPhone.setStand(true));
    await page.waitForTimeout(DRIFT_WAIT_MS);
    const first = await page.evaluate(() => document.querySelector(".stand-block").style.transform);
    await shot(page, "drift-a");
    await page.waitForTimeout(DRIFT_WAIT_MS);
    const second = await page.evaluate(() => document.querySelector(".stand-block").style.transform);
    await shot(page, "drift-b");
    if (!first || !second || first === second) problems.push("the stand block did not move between the drift pictures: " + first + " / " + second);

    await ctx.close();
    if (problems.length) fail();
    else console.log("ok: no console errors, the block moved between the drift pictures");
  } catch (e) {
    fail("script error: " + (e && e.message ? e.message : String(e)));
  } finally {
    clearTimeout(budget);
    if (browser) await browser.close().catch(() => {});
  }
})();