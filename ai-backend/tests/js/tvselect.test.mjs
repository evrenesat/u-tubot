// Frontend tests for the TV choice of the phone page: the stored choice, the labels, the freshness words and the quiet notice.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  AUTO_LABEL,
  CHOICE_KEY,
  OFF_AFTER_S,
  TVS_STALE_MS,
  ageNow,
  askDevice,
  createTurnDevice,
  deviceQuery,
  duration,
  followText,
  freshness,
  listIsStale,
  needsListRefresh,
  pickerModel,
  quietLine,
  readChoice,
  resolveChoice,
  saveChoice,
  tier,
  tvName,
} from "../../src/utubot/web/ui/js/phone/tvlogic.js";

const MIN = 60;
const HOUR = 3600;

const tv = (device, name, over = {}) => ({ device, name, age_s: 10, active: true, screen: "player", title: "A video", ...over });
const DEN = tv("den", "Den TV");
const BED = tv("bed", "Bedroom TV", { age_s: 40, screen: "browse", title: "Menu" });
const memory = () => {
  const data = new Map();
  return { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), removeItem: (k) => data.delete(k), data };
};
const blocked = {
  getItem: () => {
    throw new Error("blocked");
  },
  setItem: () => {
    throw new Error("blocked");
  },
  removeItem: () => {
    throw new Error("blocked");
  },
};

test("the choice is stored and read back; Auto removes it", () => {
  const storage = memory();
  assert.equal(readChoice(storage), null);
  assert.equal(saveChoice(storage, "den"), true);
  assert.equal(storage.data.get(CHOICE_KEY), "den");
  assert.equal(readChoice(storage), "den");
  assert.equal(saveChoice(storage, null), true);
  assert.equal(readChoice(storage), null);
  assert.equal(storage.data.size, 0);
});

test("storage that is missing or throws never breaks the page", () => {
  assert.equal(readChoice(blocked), null);
  assert.equal(saveChoice(blocked, "den"), false);
  assert.equal(readChoice(null), null);
  assert.equal(saveChoice(null, "den"), false);
  assert.equal(readChoice(undefined), null);
});

test("the screen poll sends no device under Auto, the choice when there is one", () => {
  assert.deepEqual(deviceQuery(null), {});
  assert.deepEqual(deviceQuery("den"), { device: "den" });
});

test("an ask names the choice, or under Auto the TV the strip shows, never nothing while a TV is shown", () => {
  assert.equal(askDevice("bed", DEN), "bed");
  assert.equal(askDevice(null, { device: "den" }), "den");
  assert.equal(askDevice(null, null), undefined);
  assert.equal(askDevice(null, { device: "" }), undefined);
  assert.equal(JSON.stringify({ device: askDevice(null, { device: "den" }), q: 1 }), '{"device":"den","q":1}');
});

test("a stored TV that is not listed any more falls back to Auto, but only for a list that loaded", () => {
  assert.deepEqual(resolveChoice(null, [DEN], true), { choice: null, dropped: false });
  assert.deepEqual(resolveChoice("den", [DEN, BED], true), { choice: "den", dropped: false });
  assert.deepEqual(resolveChoice("gone", [DEN, BED], true), { choice: null, dropped: true });
  assert.deepEqual(resolveChoice("gone", [], true), { choice: null, dropped: true });
  assert.deepEqual(resolveChoice("gone", [], false), { choice: "gone", dropped: false });
  assert.deepEqual(resolveChoice("gone", undefined, true), { choice: "gone", dropped: false });
});

test("durations use one unit, rounded down, at least a minute", () => {
  assert.equal(duration(0), "1 min");
  assert.equal(duration(30), "1 min");
  assert.equal(duration(5 * MIN), "5 min");
  assert.equal(duration(5 * MIN + 59), "5 min");
  assert.equal(duration(59 * MIN + 59), "59 min");
  assert.equal(duration(HOUR), "1 h");
  assert.equal(duration(2 * HOUR + 40 * MIN), "2 h");
  assert.equal(duration(24 * HOUR), "1 d");
  assert.equal(duration(3 * 24 * HOUR + 5), "3 d");
  assert.equal(duration(-5), "1 min");
  assert.equal(duration("junk"), "1 min");
});

test("the age grows with the time since the list arrived", () => {
  assert.equal(ageNow({ age_s: 30 }, 1_000_000, 1_000_000), 30);
  assert.equal(ageNow({ age_s: 30 }, 1_000_000, 1_020_000), 50);
  assert.equal(ageNow({ age_s: 30 }, 0, 5_000_000), 30);
  assert.equal(ageNow({ age_s: 30 }, 1_020_000, 1_000_000), 30);
  assert.equal(ageNow(null, 0, 0), 0);
});

test("freshness says playing now, idle for a while or off for a long time", () => {
  assert.equal(tier(DEN, 10), "live");
  assert.equal(freshness(DEN, 10), "playing now");
  assert.equal(freshness({ ...DEN, screen: "film" }, 10), "playing now");
  assert.equal(freshness(BED, 40), "on now");
  const quiet = { ...DEN, active: false };
  assert.equal(tier(quiet, 5 * MIN), "idle");
  assert.equal(freshness(quiet, 5 * MIN), "idle 5 min");
  assert.equal(tier(quiet, OFF_AFTER_S - 1), "idle");
  assert.equal(tier(quiet, OFF_AFTER_S), "off");
  assert.equal(freshness(quiet, 2 * HOUR), "off for 2 h");
  // a list that is old: a TV that was active when the list arrived is off once it has been quiet long enough
  assert.equal(tier(DEN, OFF_AFTER_S + 1), "off");
});

test("a TV has a name even when its pairing name is empty", () => {
  assert.equal(tvName(DEN), "Den TV");
  assert.equal(tvName({ name: "  " }), "TV");
  assert.equal(tvName(null), "TV");
});

const model = (over = {}) => pickerModel({ tvs: [DEN, BED], choice: null, followed: "den", fetchedAt: 1000, now: 1000, ...over });

test("with Auto the button names the TV being followed and the menu starts with Auto", () => {
  const m = model();
  assert.equal(m.auto, true);
  assert.equal(m.label, "Den TV");
  assert.equal(m.interactive, true);
  assert.equal(m.count, 2);
  assert.deepEqual(m.items.map((i) => i.id), [null, "den", "bed"]);
  assert.equal(m.items[0].name, AUTO_LABEL);
  assert.equal(m.items[0].detail, "Following Den TV");
  assert.deepEqual(m.items.map((i) => i.selected), [true, false, false]);
  assert.equal(m.items[1].fresh, "playing now");
  assert.equal(m.items[1].detail, "A video");
  assert.equal(m.items[2].fresh, "on now");
  assert.equal(model({ followed: "bed" }).label, "Bedroom TV");
  assert.equal(model({ followed: null }).label, "Den TV");
  assert.equal(model({ followed: "unknown" }).label, "Den TV");
});

test("a chosen TV is named, selected and followed whatever the server picks", () => {
  const m = model({ choice: "bed", followed: "den" });
  assert.equal(m.auto, false);
  assert.equal(m.label, "Bedroom TV");
  assert.equal(m.shownDevice, "bed");
  assert.deepEqual(m.items.map((i) => i.selected), [false, false, true]);
  assert.equal(m.items[0].detail, "Currently Den TV");
});

test("one TV, or none, shows no menu", () => {
  const one = model({ tvs: [DEN] });
  assert.equal(one.interactive, false);
  assert.equal(one.label, "Den TV");
  assert.equal(one.count, 1);
  const none = model({ tvs: [], followed: null });
  assert.equal(none.interactive, false);
  assert.equal(none.count, 0);
  assert.equal(none.label, "");
  assert.equal(none.quiet, null);
  assert.equal(none.items.length, 1);
});

test("freshness in the menu moves on with the clock", () => {
  const later = model({ tvs: [{ ...DEN, active: false, age_s: 130 }, BED], now: 1000 + 4 * MIN * 1000 });
  assert.equal(later.items[1].fresh, "idle 6 min");
  assert.equal(later.items[1].level, "idle");
  const gone = model({ tvs: [{ ...DEN, active: false, age_s: 130 }], fetchedAt: 1000, now: 1000 + 2 * HOUR * 1000 });
  assert.equal(gone.items[1].fresh, "off");
  const fresh = model({ tvs: [{ ...DEN, active: false, age_s: 2 * HOUR }], now: 1000 });
  assert.equal(fresh.items[1].fresh, "off for 2 h");
});

test("a chosen TV that went quiet says so and offers the active one, never switching by itself", () => {
  const quiet = { ...DEN, active: false, age_s: 2 * HOUR };
  const m = model({ tvs: [BED, quiet], choice: "den", followed: "den" });
  assert.deepEqual(m.quiet, { name: "Den TV", ago: "2 h", switchTo: { device: "bed", name: "Bedroom TV" } });
  assert.equal(m.auto, false);
  assert.equal(m.label, "Den TV");
  assert.equal(quietLine(m.quiet), "No report for 2 h");
});

test("a quiet TV with no active one to offer has no hint", () => {
  const quiet = { ...DEN, active: false, age_s: 2 * HOUR };
  const other = { ...BED, active: false, age_s: 3 * HOUR };
  assert.equal(model({ tvs: [quiet, other], choice: "den" }).quiet.switchTo, null);
  const auto = model({ tvs: [quiet], choice: null, followed: "den" });
  assert.equal(auto.quiet.switchTo, null);
  assert.equal(auto.quiet.name, "Den TV");
});

test("a TV that is live or only idle is not quiet", () => {
  assert.equal(model({ choice: "den" }).quiet, null);
  const idle = { ...DEN, active: false, age_s: 5 * MIN };
  assert.equal(model({ tvs: [BED, idle], choice: "den" }).quiet, null);
});

test("a TV that left the app is never the one to switch to", () => {
  const away = { ...BED, active: true, screen: "away", age_s: 5 };
  const quiet = { ...DEN, active: false, age_s: 2 * HOUR };
  const m = model({ tvs: [away, quiet], choice: "den", followed: "den" });
  assert.equal(m.quiet.switchTo, null);
  assert.equal(tier(away, 5), "idle");
});

test("when the list is older than the stale limit no quiet notice is shown", () => {
  assert.equal(TVS_STALE_MS, 60_000);
  const young = model({ tvs: [{ ...DEN, active: false, age_s: OFF_AFTER_S + 5 }, BED], choice: "den", fetchedAt: 1000, now: 1000 + TVS_STALE_MS });
  assert.equal(young.quiet.name, "Den TV");
  const old = model({ tvs: [{ ...DEN, active: true, age_s: 100 }, BED], choice: "den", fetchedAt: 1000, now: 1000 + (OFF_AFTER_S + 5) * 1000 });
  assert.equal(old.quiet, null);
  assert.equal(old.items[1].level, "off");
});

test("the words said after a choice", () => {
  assert.equal(followText("Den TV"), "Following Den TV");
  assert.equal(followText(""), "Following the active TV");
  assert.equal(followText(undefined), "Following the active TV");
});

test("a poll that finds a quiet TV or a list too old to trust asks for the list again", () => {
  const quiet = { ...DEN, active: false, age_s: 2 * HOUR };
  assert.equal(needsListRefresh(model({ tvs: [quiet, BED], choice: "den" })), true);
  assert.equal(needsListRefresh(model({ tvs: [DEN, BED], choice: null })), false);
  assert.equal(needsListRefresh(model({ tvs: [DEN, BED], fetchedAt: 1000, now: 1000 + TVS_STALE_MS + 1 })), true);
  assert.equal(needsListRefresh(null), false);
  assert.equal(listIsStale(0, 5_000_000), false);
  assert.equal(listIsStale(1000, 1000 + TVS_STALE_MS), false);
  assert.equal(listIsStale(1000, 1001 + TVS_STALE_MS), true);
});

test("a playing TV that is paused is not called playing, and Auto does not follow it over a menu TV", () => {
  const paused = { ...DEN, paused: true };
  assert.equal(freshness(paused, 10), "on now");
  assert.equal(freshness({ ...DEN, paused: false }, 10), "playing now");
  const m = model({ tvs: [paused, BED], choice: null, followed: null });
  assert.equal(m.items[1].fresh, "on now");
  assert.equal(m.label, "Den TV");
  const playing = { ...BED, screen: "player", title: "Other video", age_s: 5 };
  const chosen = model({ tvs: [paused, playing], choice: "bed", followed: "bed" });
  assert.equal(chosen.items[0].detail, "Currently Bedroom TV");
  const first = model({ tvs: [paused, playing], choice: "den", followed: "den" });
  assert.equal(first.items[0].detail, "Currently Bedroom TV");
});

test("a voice turn names the TV shown when the speech started, and a turn that ends without an ask names none", () => {
  let shown = "den";
  const turn = createTurnDevice(() => shown);
  turn.mark();
  shown = "bed";
  assert.equal(turn.take(), "den");
  assert.equal(turn.take(), "bed");
  shown = null;
  turn.mark();
  turn.drop();
  shown = "bed";
  assert.equal(turn.take(), "bed");
  const again = createTurnDevice(() => undefined);
  again.mark();
  assert.equal(again.take(), undefined);
});
