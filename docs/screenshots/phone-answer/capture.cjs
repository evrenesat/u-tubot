// Captures the phone answer page's reading order (UTB-998): the answer, the gallery, the held cards, the follow-up
// box, then the Sources last. Desktop (1440) and phone (390) width, full page. The backend serves the static page;
// every /v1 call is answered here from one fixture, so nothing leaves for a third host and no YouTube is involved.
// With a before dir holding main.js and article.js from the old main, those two modules are served from it instead,
// which shows the old order (Sources above the follow-up box).
//
//   cd ai-backend && UTUBOT_CONFIG=temp/config.dev.toml uv run utubot serve &
//   NODE_PATH=<dir with playwright> node docs/screenshots/phone-answer/capture.cjs http://127.0.0.1:8797 docs/screenshots/phone-answer [before-dir]
//
// Same orphan rule as docs/screenshots/phone-hear/capture.cjs: the whole run is budgeted below the shell timeout
// (BUDGET_MS, default 90 s), the browser is closed in a finally, and SIGTERM/SIGINT close it before exiting.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");

const base = process.argv[2] || "http://127.0.0.1:8797";
const out = path.resolve(process.argv[3] || "docs/screenshots/phone-answer");
const beforeDir = process.argv[4] || null;
const BUDGET_MS = Number(process.env.BROWSER_BUDGET_MS) || 90000;
const problems = [];
let browser = null;
let reported = false;
let dying = false;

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

const TASK_ID = "424242";
const LINKS = [
  { title: "Tides explained: why the oceans rise", site: "ocean.example", url: "https://ocean.example/tides" },
  { title: "The Moon's pull, step by step", site: "sky.example", url: "https://sky.example/moon" },
  { title: "Spring and neap tides", site: "coast.example", url: "https://coast.example/neap" },
  { title: "How tide tables are made", site: "ports.example", url: "https://ports.example/tables" },
  { title: "Tides on the Great Lakes", site: "lakes.example", url: "https://lakes.example/great-lakes" },
  { title: "A short history of tide science", site: "history.example", url: "https://history.example/tides" },
];
const VIEW = {
  id: TASK_ID,
  question: "How do tides work?",
  mode: "accurate",
  status: "done",
  error: null,
  steps: [],
  mode_reason: null,
  session_id: null,
  parent_id: null,
  speech: "none",
  speech_reason: null,
  answer_lang: "en",
  screen: {},
  about: null,
  frame_url: null,
  created_at: Date.now() / 1000 - 3600,
  seconds: 41.2,
  cached: true,
  answer: {
    spoken: "Tides are the slow rise and fall of the sea. They come from the Moon's pull on the ocean and from the Earth's turn beneath it.",
    blocks: [
      { type: "text", markdown: "Tides are the slow rise and fall of the sea. They come from the Moon's pull on the ocean and from the Earth's turn beneath it [1]." },
      { type: "links", items: LINKS },
    ],
    document: {
      subtitle: null,
      hero_image: null,
      markdown: [
        "## Why the sea rises and falls",
        "",
        "The Moon's gravity pulls on the ocean, hardest on the side facing it [1]. The Earth turns beneath that bulge once a day, so a coast meets high water about every twelve hours and twenty-five minutes [2].",
        "",
        "## Spring and neap tides",
        "",
        "When the Sun joins the Moon on one line, at new and full Moon, the two pulls add and the range is largest [3].",
      ].join("\n"),
    },
  },
};

async function serveRoutes(context) {
  await context.route("**/v1/**", async (route) => {
    const p = new URL(route.request().url()).pathname;
    let body = {};
    if (p === "/v1/auth/session") body = { user: { id: "dev", name: "dev" }, admin: false, class: "normal", csrf: "stub", via: "stub", has_password: false };
    else if (p === "/v1/me") body = { features: {} };
    else if (p === "/v1/me/research/sessions") body = { items: [], next: null };
    else if (p === "/v1/me/screen/tvs") body = { tvs: [] };
    else if (p === "/v1/me/research/" + TASK_ID) body = VIEW;
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });
  if (beforeDir) {
    for (const file of ["main.js", "article.js"]) {
      await context.route("**/ui/js/phone/" + file, (route) =>
        route.fulfill({ status: 200, contentType: "text/javascript", body: fs.readFileSync(path.join(beforeDir, file), "utf8") }),
      );
    }
  }
}

async function shots(prefix, wantFollowUpBeforeSources) {
  for (const [name, width, height] of [["desktop", 1440, 900], ["phone", 390, 844]]) {
    const context = await browser.newContext({ viewport: { width, height } });
    await serveRoutes(context);
    const page = await context.newPage();
    page.on("pageerror", (err) => problems.push(prefix + " " + name + ": " + err.message));
    await page.goto(base + "/phone/#/r/" + TASK_ID);
    await page.waitForSelector("article.doc .followup", { timeout: 15000 });
    await page.waitForSelector("article.doc .art-sources", { timeout: 15000 });
    const classes = await page.evaluate(() => [...document.querySelector("article.doc").children].map((n) => n.className.split(/\s+/)[0] || n.tagName));
    const followUp = classes.indexOf("followup");
    const sources = classes.indexOf("art-sources");
    if (followUp === -1 || sources === -1) problems.push(prefix + " " + name + ": no follow-up or sources on the page: " + classes.join(","));
    else if (wantFollowUpBeforeSources ? followUp > sources : followUp < sources) {
      problems.push(prefix + " " + name + ": wrong order, follow-up at " + followUp + ", sources at " + sources + ": " + classes.join(","));
    }
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(out, prefix + "-" + name + ".png"), fullPage: true });
    console.log("wrote", prefix + "-" + name + ".png", "order:", classes.join(" > "));
    await context.close();
  }
}

(async () => {
  fs.mkdirSync(out, { recursive: true });
  browser = await chromium.launch();
  try {
    await shots(beforeDir ? "before" : "after", !beforeDir);
  } catch (err) {
    fail(String((err && err.message) || err));
  } finally {
    clearTimeout(budget);
    if (browser) await browser.close().catch(() => {});
    if (problems.length) fail("the run finished with problems above");
    process.exit(problems.length ? 1 : 0);
  }
})();