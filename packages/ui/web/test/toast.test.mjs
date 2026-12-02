import assert from "node:assert/strict";
import test from "node:test";

import { crowdedOut, isActionLabel, TOAST_MAX, TOAST_MS } from "../src/toast-model.ts";

test("three toasts stand at once, each six seconds", () => {
  assert.equal(TOAST_MAX, 3);
  assert.equal(TOAST_MS, 6000);
});

test("a new toast past three sends the oldest away", () => {
  assert.deepEqual(crowdedOut([]), []);
  assert.deepEqual(crowdedOut(["a", "b"]), []);
  assert.deepEqual(crowdedOut(["a", "b", "c"]), ["a"]);
  assert.deepEqual(crowdedOut(["a", "b", "c", "d"]), ["a", "b"]);
});

test("an action's label is words", () => {
  assert.equal(isActionLabel("Undo"), true);
  assert.equal(isActionLabel("Show"), true);
  assert.equal(isActionLabel(" "), false);
  assert.equal(isActionLabel(3), false);
});
