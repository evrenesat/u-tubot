// Frontend tests for the TV picker of the phone strip: open and close, the keyboard, aria-expanded and the switch hint.
import { test } from "node:test";
import assert from "node:assert/strict";

import { focusState } from "./dom-stub.mjs";
const { createTvPicker } = await import("../../src/utubot/web/ui/js/phone/tvpicker.js");
const { pickerModel } = await import("../../src/utubot/web/ui/js/phone/tvlogic.js");

const MIN = 60;
const tv = (device, name, over = {}) => ({ device, name, age_s: 10, active: true, screen: "player", title: "A video", ...over });
const DEN = tv("den", "Den TV");
const BED = tv("bed", "Bedroom TV", { age_s: 40, screen: "browse", title: "Menu" });

function* walk(node) {
  yield node;
  for (const c of node.children || []) yield* walk(c);
}
const all = (node) => [...walk(node)];
const byClass = (node, name) => all(node).filter((n) => n.className && n.className.split(" ").includes(name));
const buttonsIn = (node) => all(node).filter((n) => n.tagName === "BUTTON");

function fakeDocument() {
  const listeners = {};
  focusState.node = null;
  const doc = {
    get activeElement() {
      return focusState.node;
    },
    set activeElement(node) {
      focusState.node = node;
    },
    addEventListener: (type, fn) => {
      (listeners[type] = listeners[type] || []).push(fn);
    },
    fire: (type, event) => (listeners[type] || []).forEach((fn) => fn(event)),
  };
  return doc;
}

function focusable(el, doc) {
  el.focus = () => {
    doc.activeElement = el;
  };
  el.contains = (other) => other === el || all(el).includes(other);
  return el;
}

function mountPicker(options = {}) {
  const doc = fakeDocument();
  const host = focusable(document.createElement("div"), doc);
  const chosen = [];
  let opened = 0;
  const picker = createTvPicker({ host, doc, onChoose: (device) => chosen.push(device), onOpen: () => (opened += 1), ...options });
  for (const el of all(picker.root)) focusable(el, doc);
  for (const el of all(picker.hint)) focusable(el, doc);
  return { picker, doc, host, chosen, opened: () => opened };
}

const model = (over = {}) => pickerModel({ tvs: [DEN, BED], choice: null, followed: "den", fetchedAt: 1000, now: 1000, ...over });

test("a single TV shows the name and no button", () => {
  const { picker } = mountPicker();
  picker.update(model({ tvs: [DEN] }));
  const trigger = buttonsIn(picker.root)[0];
  assert.equal(trigger.hidden, true);
  assert.equal(picker.isOpen(), false);
});

test("the trigger opens the list, asks the page to refresh it and sets aria-expanded", () => {
  const { picker, doc, opened } = mountPicker();
  picker.update(model());
  const trigger = buttonsIn(picker.root)[0];
  assert.equal(trigger.hidden, false);
  assert.equal(trigger.attributes["aria-expanded"], "false");
  trigger.dispatch("click");
  assert.equal(picker.isOpen(), true);
  assert.equal(trigger.attributes["aria-expanded"], "true");
  assert.equal(opened(), 1);
  assert.equal(doc.activeElement, byClass(picker.root, "tv-item")[0]);
  trigger.dispatch("click");
  assert.equal(picker.isOpen(), false);
  assert.equal(trigger.attributes["aria-expanded"], "false");
});

test("Escape closes the list and returns focus to the trigger", () => {
  const { picker, doc } = mountPicker();
  picker.update(model());
  const trigger = buttonsIn(picker.root)[0];
  trigger.dispatch("click");
  doc.fire("keydown", { key: "Escape", preventDefault() {} });
  assert.equal(picker.isOpen(), false);
  assert.equal(doc.activeElement, trigger);
});

test("a press outside or a focus outside closes the list without moving focus", () => {
  const { picker, doc, host } = mountPicker();
  picker.update(model());
  buttonsIn(picker.root)[0].dispatch("click");
  doc.fire("pointerdown", { target: document.createElement("p") });
  assert.equal(picker.isOpen(), false);
  buttonsIn(picker.root)[0].dispatch("click");
  doc.fire("focusin", { target: host });
  assert.equal(picker.isOpen(), false);
});

test("arrows, Home and End move between the items and wrap", () => {
  const { picker, doc } = mountPicker();
  picker.update(model());
  buttonsIn(picker.root)[0].dispatch("click");
  const items = byClass(picker.root, "tv-item");
  assert.equal(items.length, 3);
  const key = (k) => picker.root.dispatch("keydown", { key: k, preventDefault() {} });
  key("ArrowDown");
  assert.equal(doc.activeElement, items[1]);
  key("ArrowDown");
  assert.equal(doc.activeElement, items[2]);
  key("ArrowDown");
  assert.equal(doc.activeElement, items[0]);
  key("ArrowUp");
  assert.equal(doc.activeElement, items[2]);
  key("Home");
  assert.equal(doc.activeElement, items[0]);
  key("End");
  assert.equal(doc.activeElement, items[2]);
});

test("choosing an item closes the list and reports the device, Auto as null", () => {
  const { picker, chosen } = mountPicker();
  picker.update(model());
  buttonsIn(picker.root)[0].dispatch("click");
  byClass(picker.root, "tv-item")[1].dispatch("click");
  assert.deepEqual(chosen, ["den"]);
  assert.equal(picker.isOpen(), false);
  buttonsIn(picker.root)[0].dispatch("click");
  byClass(picker.root, "tv-item")[0].dispatch("click");
  assert.deepEqual(chosen, ["den", null]);
});

test("the switch hint names the active TV and reports its device", () => {
  const { picker, chosen } = mountPicker();
  const quiet = { ...DEN, active: false, age_s: 2 * 3600 };
  picker.update(model({ tvs: [BED, quiet], choice: "den", followed: "den" }));
  assert.equal(picker.hint.hidden, false);
  const button = buttonsIn(picker.hint)[0];
  assert.equal(button.textContent, "Switch to Bedroom TV");
  button.dispatch("click");
  assert.deepEqual(chosen, ["bed"]);
});

test("the strip's trigger names the followed TV and says Auto under Auto", () => {
  const { picker } = mountPicker();
  picker.update(model());
  const trigger = buttonsIn(picker.root)[0];
  assert.equal(trigger.attributes["aria-label"], "Den TV, chosen automatically. Choose which TV to follow");
  picker.update(model({ choice: "bed" }));
  assert.equal(buttonsIn(picker.root)[0].attributes["aria-label"], "Bedroom TV. Choose which TV to follow");
});
