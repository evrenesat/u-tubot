// Captures the Research page of the web UI at desktop (1440) and phone (390) width, list and paged list and
// a session, from a running demo server with /v1/me/research routes answered from fixtures.
//
//   cd ai-backend && uv run python tests/webui_demo.py temp/webui-demo &
//   NODE_PATH=<dir with playwright> node docs/screenshots/research/capture.cjs http://127.0.0.1:8791 docs/screenshots/research
const { chromium } = require("playwright");
const path = require("node:path");

const base = process.argv[2] || "http://127.0.0.1:8791";
const out = path.resolve(process.argv[3] || "docs/screenshots/research");
const WAIT_MS = 10000;

const now = Math.floor(Date.now() / 1000);
const image = "/v1/me/research/image?u=https%3A%2F%2Fimg.example%2Fa.png";
const thumb = (id) => "https://i.ytimg.com/vi/" + id + "/mqdefault.jpg";

function sessionItem(id, kind, title, count, lastQuestion, age, subjectId) {
  return {
    id: String(id),
    subject_kind: kind,
    subject_id: subjectId,
    title,
    thumbnail: kind === "video" ? thumb(subjectId) : null,
    count,
    last_question: lastQuestion,
    updated_at: now - age,
    created_at: now - age - 3600,
  };
}

const TITLES = [
  ["video", "How the harbour bridge was built", "aaaaaaaaaaa", "Who designed it?"],
  ["film", "Arrival (2016)", "film-arrival", "Why does she see the future?"],
  ["other", "Other questions 2023-11-14", null, "Where am I?"],
  ["video", "The new router firmware changes Wi-Fi", "bbbbbbbbbbb", "Is it safe to update?"],
  ["film", "The Lord of the Rings: The Two Towers", "film-towers", "Who is that elf?"],
  ["video", "Slow TV: eight hours of canal boats", "ccccccccccc", "Where was this filmed?"],
  ["other", "Other questions 2023-11-13", null, "What is a sonar ping?"],
  ["video", "A history of the London Underground", "ddddddddddd", "When did it open?"],
  ["film", "Dune: Part Two", "film-dune2", "Who plays the emperor?"],
  ["video", "Why the 2026 election model broke", "eeeeeeeeeee", "What was the polling error?"],
  ["other", "Other questions 2023-11-12", null, "How tall is Everest?"],
  ["video", "The best chess openings for beginners", "fffffffffff", "What is the Italian game?"],
  ["film", "Spirited Away", "film-spirited", "What is the bathhouse?"],
  ["video", "Building a keyboard from scratch", "ggggggggggg", "Which switches did he use?"],
  ["video", "Live lecture: category theory, part 3", "hhhhhhhhhhh", "What is a functor?"],
  ["other", "Other questions 2023-11-11", null, "Who invented the telescope?"],
  ["film", "The Matrix", "film-matrix", "What is the red pill?"],
  ["video", "Unboxing the cheapest 4K TV", "iiiiiiiiiii", "Does it support HDR?"],
  ["video", "The history of the printing press", "jjjjjjjjjjj", "Who invented movable type?"],
  ["film", "Casablanca", "film-casablanca", "What does the piano song mean?"],
  ["other", "Other questions 2023-11-10", null, "How does a compass work?"],
  ["video", "How noise-cancelling headphones work", "kkkkkkkkkkk", "What is phase cancellation?"],
];

const LIST = TITLES.map(([kind, title, subjectId, lastQuestion], i) => {
  const age = (i + 1) * 1800;
  const count = 1 + (i % 4);
  return sessionItem(i + 1, kind, title, count, lastQuestion, age, subjectId);
});

const SESSION = {
  id: "1",
  subject_kind: "video",
  subject_id: "aaaaaaaaaaa",
  title: "How the harbour bridge was built",
  thumbnail: thumb("aaaaaaaaaaa"),
  count: 2,
  created_at: now - 7200,
  updated_at: now - 600,
  tasks: [
    {
      id: "101",
      parent_id: null,
      question: "Who designed it?",
      children: [{ id: "102", parent_id: "101", question: "When did it open?", children: [] }],
    },
  ],
};

const ENTRY_101 = {
  id: "101",
  question: "Who designed it?",
  mode: "quick",
  mode_reason: "cue:quick",
  status: "done",
  error: null,
  created_at: now - 7000,
  steps: [
    { seq: 1, kind: "context", text: 'Asked: "Who designed it?" . On screen: Video "Harbour bridge".' },
    { seq: 2, kind: "search", text: "Searched for harbour bridge designer" },
    { seq: 3, kind: "write", text: "Wrote the answer from 2 sources" },
  ],
  about: { text: 'Video "How the harbour bridge was built"', kind: "latest", onset_at: now - 7000, position_s: 42, device: "Living room TV" },
  answer: {
    spoken: "It was designed by John Bradfield.",
    document: {
      title: "The harbour bridge",
      subtitle: "A short history of its design and opening",
      hero_image: image,
      markdown:
        "The bridge was designed by **John Bradfield** [1]. He led the project from the first sketches to the opening.\n\n## Key facts\n\n| Fact | Value |\n| --- | --- |\n| Designer | John Bradfield |\n| Opened | 19 March 1932 |\n| Length | 1,149 m |\n\n## Why it matters\n\nThe bridge joined the two sides of the harbour and became a symbol of the city [2].\n\n![The harbour bridge](/v1/me/research/image?u=https%3A%2F%2Fimg.example%2Fa.png)",
    },
    blocks: [
      { type: "text", markdown: "The bridge was designed by **John Bradfield** [1]." },
      { type: "video", youtube_id: "aaaaaaaaaaa", start_s: 3, title: "The bridge in 1932" },
      { type: "spoiler", warning: "Details about the ending", markdown: "The last section mentions what happened to the bridge in 1999." },
      { type: "links", items: [
        { title: "Harbour bridge history", url: "https://news.example/story", site: "news.example", snippet: "" },
        { title: "Bridge facts", url: "https://facts.example/bridge", site: "facts.example", snippet: "" },
      ] },
    ],
  },
};

const ENTRY_102 = {
  id: "102",
  question: "When did it open?",
  mode: "accurate",
  mode_reason: "default",
  status: "done",
  error: null,
  created_at: now - 600,
  steps: [
    { seq: 1, kind: "context", text: "Follow-up about the same video" },
    { seq: 2, kind: "search", text: "Searched for opening date" },
    { seq: 3, kind: "read", text: "Read 2 pages" },
    { seq: 4, kind: "write", text: "Wrote the answer" },
  ],
  about: { text: 'Video "How the harbour bridge was built"', kind: "stale", onset_at: now - 600, position_s: 55, device: null },
  answer: {
    spoken: "It opened on 19 March 1932.",
    blocks: [
      { type: "text", markdown: "The harbour bridge opened on **19 March 1932** [1]. The opening ceremony drew a large crowd." },
      { type: "heading", text: "Quick facts" },
      { type: "card", title: "Harbour bridge", subtitle: "Sydney landmark", image: image, facts: [["Opened", "1932"], ["Length", "1,149 m"]], url: "https://facts.example/bridge" },
      { type: "timeline", items: [{ t: "1923", label: "Construction begins" }, { t: "1932", label: "Bridge opens" }] },
      { type: "links", items: [{ title: "Opening ceremony", url: "https://news.example/open", site: "news.example", snippet: "" }] },
    ],
  },
};

function json(res, body) {
  return res.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body), headers: { "Cache-Control": "no-store" } });
}

function svgImage(seed) {
  const hues = ["#2f6fd6", "#5aa2ff", "#8b5cf6", "#0f8a7a", "#d97706", "#be4b5f"];
  const hue = hues[seed % hues.length];
  return `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"><rect width="640" height="400" fill="${hue}"/><rect x="40" y="300" width="560" height="100" fill="rgba(0,0,0,.22)"/><circle cx="480" cy="120" r="60" fill="rgba(255,255,255,.35)"/><text x="40" y="60" fill="white" font-family="sans-serif" font-size="28">${seed}</text></svg>`;
}

async function installRoutes(page) {
  await page.route("**/v1/me/research/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname;
    if (p === "/v1/me/research/image") {
      return route.fulfill({ status: 200, contentType: "image/svg+xml", body: svgImage(1) });
    }
    if (p === "/v1/me/research/sessions") {
      const limit = Number(url.searchParams.get("limit") || 20);
      const before = url.searchParams.get("before");
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      let items = LIST;
      if (q) items = items.filter((s) => s.title.toLowerCase().includes(q) || s.last_question.toLowerCase().includes(q));
      const start = before ? Number(before) : 0;
      const pageItems = items.slice(start, start + limit);
      const next = start + limit < items.length ? String(start + limit) : null;
      return json(route, { next, items: pageItems });
    }
    if (/^\/v1\/me\/research\/sessions\/\d+\.md$/.test(p)) {
      return route.fulfill({ status: 200, contentType: "text/markdown; charset=utf-8", body: "# How the harbour bridge was built\n\n**Entries:** 2\n" });
    }
    if (/^\/v1\/me\/research\/sessions\/\d+$/.test(p)) {
      return json(route, SESSION);
    }
    if (/^\/v1\/me\/research\/\d+$/.test(p)) {
      const id = p.split("/").pop();
      return json(route, id === "102" ? ENTRY_102 : ENTRY_101);
    }
    return route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: "no such research" }) });
  });
  await page.route("https://i.ytimg.com/**", async (route) => {
    const url = new URL(route.request().url());
    const id = url.pathname.split("/")[2] || "video";
    return route.fulfill({ status: 200, contentType: "image/svg+xml", body: svgImage(id.length + id.charCodeAt(0)) });
  });
}

async function signIn(page) {
  await page.goto(base + "/");
  await page.waitForSelector("input[name=username]");
  await page.locator("input[name=username]").fill("owner");
  await page.locator("input[name=password]").fill("demo-password-123");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForSelector("#nav:not([hidden])");
}

async function go(page, hash, waitText) {
  await page.evaluate((h) => {
    if (location.hash === h) window.dispatchEvent(new HashChangeEvent("hashchange"));
    else location.hash = h;
  }, "#/" + hash);
  await page.getByText(waitText).first().waitFor({ timeout: WAIT_MS });
  await page.waitForTimeout(400);
}

async function shot(page, name, fullPage = false) {
  await page.screenshot({ path: path.join(out, name + ".png"), fullPage });
  console.log("wrote", name);
}

(async () => {
  const browser = await chromium.launch();
  try {
    const desktop = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      deviceScaleFactor: 1,
      colorScheme: "dark",
      locale: "en-US",
      timezoneId: "UTC",
      reducedMotion: "reduce",
    });
    const dpage = await desktop.newPage();
    dpage.setDefaultTimeout(WAIT_MS);
    await installRoutes(dpage);
    await signIn(dpage);
    await go(dpage, "research", "Sessions");
    await shot(dpage, "research-list-desktop");
    await dpage.getByRole("button", { name: "Older sessions" }).click();
    await dpage.getByText("How noise-cancelling headphones work").waitFor({ timeout: WAIT_MS });
    await shot(dpage, "research-list-desktop-paged");
    await go(dpage, "research/1", "Who designed it?");
    await shot(dpage, "research-session-desktop", true);
    await desktop.close();

    const phone = await browser.newContext({
      viewport: { width: 390, height: 844 },
      deviceScaleFactor: 2,
      colorScheme: "dark",
      locale: "en-US",
      timezoneId: "UTC",
      reducedMotion: "reduce",
      hasTouch: true,
      isMobile: true,
    });
    const ppage = await phone.newPage();
    ppage.setDefaultTimeout(WAIT_MS);
    await installRoutes(ppage);
    await signIn(ppage);
    await go(ppage, "research", "Sessions");
    await shot(ppage, "research-list-phone");
    await ppage.getByRole("button", { name: "Older sessions" }).click();
    await ppage.getByText("How noise-cancelling headphones work").waitFor({ timeout: WAIT_MS });
    await shot(ppage, "research-list-phone-paged");
    await go(ppage, "research/1", "Who designed it?");
    await shot(ppage, "research-session-phone", true);
    const overflow = await ppage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (overflow > 0) throw new Error(overflow + "px horizontal scroll at 390px");
    await phone.close();
  } finally {
    await browser.close();
  }
})();
