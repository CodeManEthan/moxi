import assert from "node:assert/strict";
import test from "node:test";

import { REVIEW_EVENT, reviewLine, reviewOf } from "../src/review-model.ts";

test("the review is read from the route's answer, and anything else reads as none", () => {
  assert.deepEqual(reviewOf(200, { count: 3, module: "turns" }), { count: 3, module: "turns" });
  assert.deepEqual(reviewOf(200, { count: 0, module: null }), { count: 0, module: null });
  assert.equal(reviewOf(403, { count: 3, module: "turns" }), null);
  assert.equal(reviewOf(200, null), null);
  assert.equal(reviewOf(200, { count: "3" }), null);
  assert.equal(reviewOf(200, { count: -1 }), null);
  assert.equal(reviewOf(200, { count: 1.5 }), null);
  assert.deepEqual(reviewOf(200, { count: 2, module: 7 }), { count: 2, module: null });
});

test("the line counts the choices and links to the first module holding one; none, no line", () => {
  assert.deepEqual(reviewLine({ count: 3, module: "turns" }),
                   { text: "3 install choices to review", route: "settings/turns" });
  assert.deepEqual(reviewLine({ count: 1, module: "usage" }),
                   { text: "1 install choice to review", route: "settings/usage" });
  assert.deepEqual(reviewLine({ count: 2, module: null }), { text: "2 install choices to review", route: "settings" });
  assert.equal(reviewLine({ count: 0, module: null }), null);
  assert.equal(reviewLine(null), null);
  assert.equal(REVIEW_EVENT, "moxi-install-choices");
});
