// Captures the phone page's grace bar, Cancel control, Cancelled state and the cancel-run button at 412x915.
//
//   NODE_PATH=<dir with playwright> [CHROMIUM=<chrome binary>] node docs/screenshots/grace/capture.cjs <out dir>
//
// Serves ai-backend/src/utubot/web (phone.html and /ui/*) from this checkout on loopback and answers /v1/* from a
// stub with synthetic data: no backend, no YouTube, no model. Fails on a console error or a sideways scroll.
// WEB_REF=<commit> serves the page files of that commit instead of the checkout (the "before" set uses 37717ef9c, the commit before UTB-1091).
const { chromium } = require("playwright");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const out = path.resolve(process.argv[2] || "docs/screenshots/grace");
const root = path.resolve(__dirname, "../../..");
const web = path.join(root, "ai-backend/src/utubot/web");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png" };
const WAIT_MS = 10000;
const BUDGET_MS = Number(process.env.BROWSER_BUDGET_MS) || 120000;
const problems = [];

// The page renders created_at as Unix seconds (new Date(createdAt * 1000)); the stub answers with the same shape.
const nowS = () => Math.floor(Date.now() / 1000);

function session() {
  return { user: { id: "owner", name: "owner" }, admin: false, class: "normal", csrf: "csrf-demo", via: "cookie", has_password: true };
}

// One held question, one running answer, one cancelled answer; the phone's route decides what is drawn.
function stubApi(state) {
  return (method, url, body) => {
    const path = url.split("?")[0];
    if (path === "/v1/auth/session") return session();
    if (path === "/v1/me") return { features: {} };
    if (path === "/v1/me/screen") return new Promise(() => {});
    if (path === "/v1/me/research/sessions") return { items: [], next: null };
    if (path === "/v1/me/research" && method === "GET") return { items: state.history, next: null };
    if (path === "/v1/me/research" && method === "POST") {
      state.posted.push(body);
      const id = String(state.nextId++);
      state.tasks[id] = { id, question: body.question, mode: "quick", status: "working", steps: [], answer: null, seconds: 0, speech: "none", about: null, created_at: nowS(), session_id: null, parent_id: null };
      return { id, mode: "quick", status: "queued", held: false };
    }
    const cancel = /^\/v1\/me\/research\/([^/]+)\/cancel$/.exec(path);
    if (cancel && method === "POST") {
      const t = state.tasks[decodeURIComponent(cancel[1])];
      if (t) t.status = "cancelled";
      return t || { status: "cancelled" };
    }
    const one = /^\/v1\/me\/research\/([^/]+)$/.exec(path);
    if (one && method === "GET") return state.tasks[decodeURIComponent(one[1])] || { status: "cancelled", steps: [] };
    return { items: [], next: null };
  };
}

function serve(getFile, api, state) {
  return http.createServer((req, res) => {
    const url = req.url || "/";
    if (url.startsWith("/v1/")) {
      let raw = "";
      req.on("data", (c) => (raw += c));
      req.on("end", () => {
        const body = raw ? JSON.parse(raw) : undefined;
        const reply = api(req.method, url, body);
        Promise.resolve(reply).then((data) => {
          res.writeHead(200, { "Content-Type": "application/json", "Cache-Control": "no-store" });
          res.end(JSON.stringify(data));
        });
      });
      return;
    }
    const file = url === "/" || url.startsWith("/phone") ? "phone.html" : url.split("?")[0].replace(/^\//, "");
    const body = getFile(file);
    if (body === null) {
      res.writeHead(404);
      res.end();
      return;
    }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
    res.end(body);
  });
}

function fileFrom(ref) {
  return (file) => {
    if (!ref) {
      const p = path.join(web, file);
      return fs.existsSync(p) && fs.statSync(p).isFile() ? fs.readFileSync(p) : null;
    }
    try {
      return execFileSync("git", ["-C", root, "show", `${ref}:ai-backend/src/utubot/web/${file}`], { maxBuffer: 16 << 20 });
    } catch {
      return null;
    }
  };
}

async function shot(page, name, { settle = 300 } = {}) {
  await page.waitForTimeout(settle);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (overflow > 0) problems.push(`${name}: sideways scroll ${overflow}px`);
  await page.screenshot({ path: path.join(out, name), fullPage: false });
}

async function main() {
  fs.mkdirSync(out, { recursive: true });
  const state = { tasks: {}, posted: [], nextId: 1, history: [] };
  const server = serve(fileFrom(process.env.WEB_REF || null), stubApi(state), state);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const executablePath = process.env.CHROMIUM || undefined;
  const browser = await chromium.launch({ headless: true, executablePath });
  const timer = setTimeout(() => {
    console.error("budget exceeded");
    process.exit(2);
  }, BUDGET_MS);
  try {
    const context = await browser.newContext({ viewport: { width: 412, height: 915 }, deviceScaleFactor: 1 });
    const page = await context.newPage();
    page.on("console", (m) => {
      if (m.type() === "error") problems.push(`console: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
    page.on("requestfailed", (r) => problems.push(`requestfailed: ${r.url()}`));
    await page.goto(base + "/phone/", { waitUntil: "load" });
    await page.waitForSelector("#askbar textarea", { state: "attached", timeout: WAIT_MS }).catch(async (e) => {
      console.error("DOM:", (await page.content()).slice(0, 800), "\nERRORS:", problems.join(" | "));
      throw e;
    });

    const hasGrace = await page.evaluate(() => typeof window.utubotPhone.setSendAfter === "function");
    if (!hasGrace) {
      await page.evaluate(() => window.utubotPhone.ask("where was the film shot", "auto", { onset_ago_ms: 120, source: "typed" }));
      await page.waitForSelector(".answer, .doc, .steps, .stage *", { timeout: WAIT_MS }).catch(() => {});
      await shot(page, "03-running-no-cancel.png");
      if (problems.length) throw new Error(problems.join("\n"));
      return;
    }
    await page.evaluate(() => window.utubotPhone.setSendAfter(5));
    await page.fill("#askbar textarea", "who is this actor in the lighthouse scene");
    await page.evaluate(() => window.utubotPhone.ask("who is this actor in the lighthouse scene", "auto", { onset_ago_ms: 120, source: "voice" }));
    await page.waitForSelector(".grace-bar", { timeout: WAIT_MS });
    await shot(page, "01-grace-bar.png");
    await page.evaluate(() => document.querySelector(".grace-bar button").click());
    await shot(page, "02-cancelled-notice.png");

    await page.evaluate(() => window.utubotPhone.setSendAfter(0));
    await page.evaluate(() => window.utubotPhone.ask("where was the film shot", "auto", { onset_ago_ms: 120, source: "typed" }));
    await page.waitForSelector(".cancel-run", { timeout: WAIT_MS });
    await shot(page, "03-running-cancel-button.png");
    await page.evaluate(() => document.querySelector(".cancel-run").click());
    await page.waitForSelector(".cancel-run", { state: "detached", timeout: WAIT_MS });
    await page.evaluate(() => {
      location.hash = "#/r/1";
    });
    await page.waitForFunction(() => [...document.querySelectorAll("p.muted")].some((n) => n.textContent === "Cancelled"), null, { timeout: WAIT_MS });
    await shot(page, "04-cancelled-state.png");

    const wanted = await page.evaluate(() => [...document.querySelectorAll("p.muted")].filter((n) => n.textContent === "Cancelled").length);
    if (wanted !== 1) problems.push(`expected one Cancelled line on the answer page, found ${wanted}`);
    if (problems.length) throw new Error(problems.join("\n"));
  } finally {
    clearTimeout(timer);
    await browser.close();
    server.close();
  }
  console.log("ok", out);
}

main().catch((err) => {
  console.error("PROBLEMS:\n" + (err && err.message ? err.message : String(err)));
  process.exit(1);
});
