// The grace bar and its Cancel must be reachable in every view: the document and watch-along views hide the ask bar,
// so the slot lives in the dock next to it and no rule may hide the slot, the dock or the bar in those views.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../../src/utubot/web/ui/phone.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const html = readFileSync(new URL("../../src/utubot/web/phone.html", import.meta.url), "utf8");

function rules() {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ selector: m[1].trim(), body: m[2] }));
}
const hidden = () => rules().filter((r) => /display:\s*none/.test(r.body));

test("the grace slot is not inside the ask bar", () => {
  const askbar = html.indexOf('<footer id="askbar"');
  const grace = html.indexOf('<div id="grace"');
  assert.ok(askbar >= 0 && grace >= 0, "both elements are in the page");
  assert.ok(grace < askbar, "the slot comes before the ask bar, as a sibling in the dock");
  assert.match(html, /<div class="dock">[\s\S]*?<div id="grace"[\s\S]*?<footer id="askbar"[\s\S]*?<\/div>/, "the dock holds both");
});

for (const view of ["doc", "watch"]) {
  test(`the ${view} view hides the ask bar but never the grace slot, the dock or the bar`, () => {
    const scoped = hidden().filter((r) => r.selector.includes(`[data-view="${view}"]`));
    assert.ok(scoped.length > 0, `the ${view} view has rules that hide something`);
    assert.ok(scoped.some((r) => r.selector.includes(".askbar")), `the ${view} view still hides the ask bar`);
    for (const rule of scoped) {
      for (const name of [".grace", ".grace-bar", ".dock", "#grace"]) {
        assert.ok(!rule.selector.includes(name), `${view}: "${rule.selector}" hides ${name}`);
      }
    }
  });
}

test("the dock is the one sticky bottom strip and the ask bar is not", () => {
  const dock = rules().find((r) => r.selector === ".dock");
  const askbar = rules().find((r) => r.selector === ".askbar");
  assert.match(dock.body, /position:\s*sticky/);
  assert.match(dock.body, /bottom:\s*0/);
  assert.doesNotMatch(askbar.body, /position:\s*sticky/);
});

test("a held question gives the dock its background in the views that hide the ask bar", () => {
  const rule = rules().find((r) => r.selector.includes('.shell[data-grace="1"] .dock'));
  assert.ok(rule, "the shell marks a held question");
  assert.match(rule.body, /background:/);
  assert.match(rule.body, /border-top:/);
});
