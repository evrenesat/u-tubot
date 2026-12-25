// Frontend tests for the devices page's version line (UTB-1764): the build a device runs next to the newest phone
// build; a phone is noticed by the flavor its report carried, not by its name. Runs with `node --test`.
import { test } from "node:test";
import assert from "node:assert/strict";

import "./dom-stub.mjs";
import { versionLine } from "../../src/utubot/web/ui/js/pages/devices.js";

const PHONE = { version_name: "0.3.17", version_code: 3017 };

test("a device that never reported says so, next to the newest phone build when there is one", () => {
  assert.equal(
    versionLine({ device: "Den TV" }, PHONE).textContent,
    "No version reported; the newest phone build is 0.3.17."
  );
  assert.equal(versionLine({ device: "Den TV" }, null).textContent, "No version reported.");
});

test("a device that is not a phone shows only its version", () => {
  assert.equal(
    versionLine({ device: "Den TV", app_version: "0.3.72" }, PHONE).textContent,
    "Version 0.3.72."
  );
});

test("a phone shows the newest build beside its own, and says so when it is the newest", () => {
  const phone = { device: "Phone", app_version: "0.3.6", app_flavor: "phone" };
  assert.equal(
    versionLine(phone, PHONE).textContent,
    "Version 0.3.6; the newest phone build is 0.3.17."
  );
  assert.equal(
    versionLine({ ...phone, app_version: "0.3.17" }, PHONE).textContent,
    "Version 0.3.17, the newest phone build."
  );
});

test("a phone is noticed by its reported flavor, not by its name", () => {
  assert.equal(
    versionLine({ device: "XCover7", app_version: "0.3.6", app_flavor: "phone" }, PHONE).textContent,
    "Version 0.3.6; the newest phone build is 0.3.17."
  );
});

test("a name that says phone still counts when no flavor was reported", () => {
  assert.equal(
    versionLine({ device: "Phone", app_version: "0.3.6" }, PHONE).textContent,
    "Version 0.3.6; the newest phone build is 0.3.17."
  );
});