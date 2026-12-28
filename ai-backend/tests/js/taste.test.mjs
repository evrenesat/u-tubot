import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  EXCLUDE_KINDS,
  MAX_EXCLUDE,
  MAX_KEY_CHARS,
  clearBody,
  enabledBody,
  excludeBody,
  excludedList,
  keysError,
  parseKeys,
  tasteBrief,
  tasteHeading,
  tasteLists,
  tasteSummary,
} from "../../src/utubot/web/ui/js/taste.js";
import { parseRoute } from "../../src/utubot/web/ui/js/phone/logic.js";

const profile = {
  enabled: true,
  profile: {
    genres: [{ name: "Drama" }, { name: "" }],
    languages: [{ name: "English" }],
    series_in_progress: [{ name: "Show A" }],
    finished_recent: [],
    abandoned: [{ name: "Film B" }],
    liked: [],
    disliked: [{ name: "Film C" }],
  },
  brief: "Likes drama.",
  source_counts: { titles: 4 },
  exclude: { title: ["tt1"], channel: [] },
};

test("heading and summary follow the switch and the profile", () => {
  assert.equal(tasteHeading({ enabled: false }), "Taste is off");
  assert.equal(tasteHeading({ enabled: true, profile: null }), "No profile yet");
  assert.equal(tasteHeading(profile), "Built from your watching");
  assert.match(tasteSummary(profile), /From 4 titles/);
  assert.match(tasteSummary({ enabled: true, profile: { genres: [] }, source_counts: { titles: 1 } }), /From 1 title,/);
});

test("the off summary names no TV", () => {
  const off = tasteSummary({ enabled: false });
  assert.match(off, /Your taste is not used until you turn it back on\./);
  assert.doesNotMatch(off, /TV|phone/i);
});

test("the titles editor is the only exclusion kind", () => {
  assert.deepEqual(EXCLUDE_KINDS, ["title"]);
});

test("the web admin routes to the taste page", () => {
  const main = readFileSync(new URL("../../src/utubot/web/ui/js/main.js", import.meta.url), "utf8");
  const page = readFileSync(new URL("../../src/utubot/web/ui/js/pages/taste.js", import.meta.url), "utf8");
  assert.ok(main.includes('import * as taste from "./pages/taste.js"'));
  assert.ok(main.includes('{ path: "taste", label: "Taste", icon: "films", page: taste }'));
  assert.ok(page.includes('"/v1/me/taste"'));
});

test("the phone route #/t opens the taste view", () => {
  assert.deepEqual(parseRoute("#/t"), { view: "taste", id: null });
  assert.deepEqual(parseRoute("#/t/"), { view: "taste", id: null });
  assert.deepEqual(parseRoute("#/tx"), { view: "home", id: null });
});

test("the brief is shown only while taste is on", () => {
  assert.equal(tasteBrief(profile), "Likes drama.");
  assert.equal(tasteBrief({ ...profile, enabled: false }), "");
});

test("lists keep only the non-empty groups and drop blank names", () => {
  const rows = tasteLists(profile);
  assert.deepEqual(rows.map(([label]) => label), ["Genres", "Languages", "In progress", "Stopped early", "Disliked"]);
  assert.deepEqual(rows[0][1], ["Drama"]);
});

test("parseKeys splits on commas and lines, trims and drops duplicates", () => {
  assert.deepEqual(parseKeys(" tt1, tt2\n tt1 ,, \n tt3 "), ["tt1", "tt2", "tt3"]);
  assert.deepEqual(parseKeys(""), []);
});

test("keysError caps the count and the length", () => {
  assert.equal(keysError("title", ["tt1"]), "");
  assert.match(keysError("title", Array.from({ length: MAX_EXCLUDE + 1 }, (_, i) => "k" + i)), /Up to 500 titles/);
  assert.match(keysError("title", ["x".repeat(MAX_KEY_CHARS + 1)]), /200 characters/);
});

test("request bodies match the PUT contract", () => {
  assert.deepEqual(excludeBody("title", ["tt1"]), { exclude: { title: ["tt1"] } });
  assert.deepEqual(enabledBody(0), { enabled: false });
  assert.deepEqual(clearBody(), { clear: true });
  assert.deepEqual(excludedList(profile, "title"), ["tt1"]);
  assert.deepEqual(excludedList({}, "title"), []);
});