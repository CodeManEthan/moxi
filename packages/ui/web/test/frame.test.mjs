import assert from "node:assert/strict";
import test from "node:test";

import { backText, LIST_WIDTH_PX, NARROW_PX, PANE_CLOSE } from "../src/frame-model.ts";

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
