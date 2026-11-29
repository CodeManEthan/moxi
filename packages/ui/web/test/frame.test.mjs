import assert from "node:assert/strict";
import test from "node:test";

import { backText, LIST_WIDTH_PX, NARROW_PX, PANE_CLOSE, paneWidth } from "../src/frame-model.ts";

test("the frame's event and widths", () => {
  assert.equal(PANE_CLOSE, "moxi-pane-close");
  assert.equal(LIST_WIDTH_PX, 432);
  assert.equal(NARROW_PX, 720);
});

test("the back link names the list, or says Back", () => {
  assert.equal(backText("Loadout"), "‹ Loadout");
  assert.equal(backText("  Sessions "), "‹ Sessions");
  assert.equal(backText(""), "‹ Back");
  assert.equal(backText(null), "‹ Back");
});

test("a page's pane width is a whole number of px over 0", () => {
  assert.equal(paneWidth("540"), 540);
  assert.equal(paneWidth(" 600 "), 600);
  for (const value of [null, "", "0", "-5", "540px", "54.5", "wide", "999999"]) assert.equal(paneWidth(value), null, value);
});
