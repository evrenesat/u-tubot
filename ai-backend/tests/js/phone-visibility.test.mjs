// The visibility watch: the phone page stops its screen loop when hidden and starts it again when shown.
import { test } from "node:test";
import assert from "node:assert/strict";

import { watchVisibility } from "../../src/utubot/web/ui/js/phone/visibility.js";

function fakeDoc(hidden = false) {
  const doc = {
    hidden,
    listeners: [],
    addEventListener(type, fn) {
      if (type === "visibilitychange") doc.listeners.push(fn);
    },
    removeEventListener(type, fn) {
      if (type === "visibilitychange") doc.listeners = doc.listeners.filter((f) => f !== fn);
    },
  };
  doc.fire = () => {
    for (const fn of [...doc.listeners]) fn();
  };
  return doc;
}

test("hidden then visible calls onHidden once then onVisible once", () => {
  const doc = fakeDoc(false);
  const calls = [];
  watchVisibility(doc, { onHidden: () => calls.push("hidden"), onVisible: () => calls.push("visible") });
  doc.hidden = true;
  doc.fire();
  doc.hidden = false;
  doc.fire();
  assert.deepEqual(calls, ["hidden", "visible"]);
});

test("two visibilitychange events with the same hidden value call nothing the second time", () => {
  const doc = fakeDoc(false);
  let calls = 0;
  watchVisibility(doc, { onHidden: () => calls++, onVisible: () => calls++ });
  doc.hidden = true;
  doc.fire();
  doc.fire();
  assert.equal(calls, 1);
  doc.hidden = false;
  doc.fire();
  doc.fire();
  assert.equal(calls, 2);
});

test("a page that starts hidden does not call onHidden until it becomes visible and hidden again", () => {
  const doc = fakeDoc(true);
  const calls = [];
  watchVisibility(doc, { onHidden: () => calls.push("hidden"), onVisible: () => calls.push("visible") });
  doc.fire();
  assert.deepEqual(calls, []);
  doc.hidden = false;
  doc.fire();
  doc.hidden = true;
  doc.fire();
  assert.deepEqual(calls, ["visible", "hidden"]);
});

test("the returned function removes the listener", () => {
  const doc = fakeDoc(false);
  let calls = 0;
  const stop = watchVisibility(doc, { onHidden: () => calls++, onVisible: () => calls++ });
  assert.equal(doc.listeners.length, 1);
  stop();
  assert.equal(doc.listeners.length, 0);
  doc.hidden = true;
  doc.fire();
  assert.equal(calls, 0);
});