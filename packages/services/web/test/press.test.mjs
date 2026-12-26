import assert from "node:assert/strict";
import test from "node:test";

import { movedAway } from "../src/press.ts";

const down = { left: 100, top: 200, right: 180, bottom: 228 };
const lower = { ...down, top: 318, bottom: 346 };

test("a press held still counts once its control has moved off the point", () => {
  assert.equal(movedAway(down, lower, 140, 214), true);
  assert.equal(movedAway(down, lower, 180, 228), true);
});

test("a press dragged off the box it went down on does not count", () => {
  assert.equal(movedAway(down, lower, 140, 174), false);
  assert.equal(movedAway(down, lower, 181, 214), false);
  assert.equal(movedAway(down, lower, 140, 330), false);
});

test("a control still under the point is left to the browser's click", () => {
  assert.equal(movedAway(down, down, 140, 214), false);
  assert.equal(movedAway(down, { ...down, top: 210, bottom: 238 }, 140, 214), false);
});
