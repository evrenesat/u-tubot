// Battery guard for the phone page (plan phone-battery-wakeword.md, section B): every timer and long-poll of the page is listed
// in phone/app/src/test/resources/idle-inventory.txt with what it is and when it stops. A new one fails until it is added.
// Regenerate the list with `python3 phone/scripts/idle-inventory.py` after a change that adds or removes a loop.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";

const PAGE_DIR = new URL("../../src/utubot/web/ui/js/phone/", import.meta.url);
const INVENTORY = new URL("../../../phone/app/src/test/resources/idle-inventory.txt", import.meta.url);

const PROBES = [
  { name: "setInterval", rx: /\bsetInterval\b/ },
  { name: "wait_ms", rx: /\bwait_ms\b/ },
  { name: "EventSource", rx: /\bEventSource\b/ },
  { name: "WebSocket", rx: /\bWebSocket\b/ },
  { name: "setTimeout(", rx: /\bsetTimeout\(/, inLoopOnly: true },
];
const LOOP_WORD = /\b(while|for|do)\b/;

// Counts probe hits per name. A line counts as in a loop when a `{` opened on a loop line is still open.
export function scanSource(source, probes = PROBES) {
  const counts = {};
  const stack = [];
  for (const raw of source.split("\n")) {
    const code = raw.split("//")[0].trim();
    const opensLoop = LOOP_WORD.test(code);
    const inLoop = opensLoop || stack.some(Boolean);
    for (const p of probes) {
      if (p.rx.test(code) && (inLoop || !p.inLoopOnly)) counts[p.name] = (counts[p.name] ?? 0) + 1;
    }
    for (const ch of code) {
      if (ch === "{") stack.push(opensLoop);
      else if (ch === "}" && stack.length) stack.pop();
    }
  }
  return counts;
}

export function readInventory(text) {
  const out = new Map();
  for (const line of text.split("\n")) {
    if (!line.trim() || line.startsWith("#")) continue;
    const [domain, file, probe, count] = line.split("|");
    if (domain === "page") out.set(`${file}|${probe}`, Number(count));
  }
  return out;
}

export function problems(found, inventory) {
  const out = [];
  for (const [key, n] of [...found].sort()) {
    const known = inventory.get(key) ?? 0;
    const [file, probe] = key.split("|");
    if (n > known) {
      out.push(`New background loop in ${file}: add it to the battery inventory (idle-inventory.txt) and say when it stops. (${probe}: ${known} in the inventory, ${n} now)`);
    } else if (n < known) {
      out.push(`Battery inventory is out of date for ${file}: ${probe} is ${n}, the inventory says ${known}. Run python3 phone/scripts/idle-inventory.py`);
    }
  }
  for (const [key, known] of inventory) {
    if (!found.has(key)) {
      const [file, probe] = key.split("|");
      out.push(`Battery inventory is out of date for ${file}: ${probe} is gone (the inventory says ${known}). Run python3 phone/scripts/idle-inventory.py`);
    }
  }
  return out;
}

function pageFound() {
  const found = new Map();
  for (const name of readdirSync(PAGE_DIR).filter((f) => f.endsWith(".js")).sort()) {
    const counts = scanSource(readFileSync(new URL(name, PAGE_DIR), "utf8"));
    for (const [probe, n] of Object.entries(counts)) found.set(`${name}|${probe}`, n);
  }
  return found;
}

test("the phone page's timers and long-polls match the battery inventory", () => {
  const inventory = readInventory(readFileSync(INVENTORY, "utf8"));
  assert.deepEqual(problems(pageFound(), inventory), []);
});

test("a setInterval added to a page file is reported as a new background loop", () => {
  const inventory = readInventory(readFileSync(INVENTORY, "utf8"));
  const probe = "function f() {\n  setInterval(() => poll(), 1000);\n}\n";
  const found = new Map(pageFound());
  found.set("probe.js|setInterval", (found.get("probe.js|setInterval") ?? 0) + scanSource(probe).setInterval);
  const issues = problems(found, inventory);
  assert.equal(issues.length, 1);
  assert.match(issues[0], /^New background loop in probe\.js: add it to the battery inventory \(idle-inventory\.txt\) and say when it stops\./);
});

test("a setTimeout that repeats inside a loop counts, a one-shot one does not", () => {
  assert.deepEqual(scanSource("while (run) {\n  setTimeout(next, 3000);\n}\n"), { "setTimeout(": 1 });
  assert.deepEqual(scanSource("function once() {\n  setTimeout(next, 3000);\n}\n"), {});
});

test("the inventory parses the page rows and nothing else", () => {
  const inventory = readInventory("# note\nphone|a.kt|delay(|3\npage|main.js|wait_ms|2\n");
  assert.deepEqual([...inventory], [["main.js|wait_ms", 2]]);
});
