import assert from "node:assert/strict";
import test from "node:test";

import { GAP_PX, placePopover, POPOVER_CLOSE_EVENT, revealBy } from "../src/popover-model.ts";

test("the popover asks to close by one event", () => {
  assert.equal(POPOVER_CLOSE_EVENT, "moxi-popover-close");
  assert.equal(GAP_PX, 6);
});

test("a popover goes under its line, else over it, else beside its anchor", () => {
  const anchor = { top: 100, left: 500, width: 20, height: 20 };
  const line = { top: 95, left: 0, width: 1200, height: 34 };
  const view = { width: 1280, height: 800 };
  assert.deepEqual(placePopover(anchor, line, { width: 460, height: 300 }, view), { top: 135, left: 280 });
  const low = { ...anchor, top: 600 };
  assert.deepEqual(placePopover(low, { ...line, top: 595 }, { width: 460, height: 300 }, view), { top: 289, left: 280 });
  const tall = placePopover({ ...anchor, top: 300 }, { ...line, top: 295 }, { width: 460, height: 500 }, view);
  assert.deepEqual(tall, { top: 60, left: 526 });
  // Beside on the left when the right has no room.
  const right = placePopover({ ...anchor, top: 300, left: 1000 }, { ...line, top: 295 }, { width: 460, height: 500 }, view);
  assert.deepEqual(right, { top: 60, left: 534 });
});

test("a popover is kept inside the window's width", () => {
  const anchor = { top: 100, left: 1250, width: 20, height: 20 };
  const view = { width: 1280, height: 800 };
  assert.equal(placePopover(anchor, anchor, { width: 460, height: 300 }, view).left, 814);
  assert.equal(placePopover({ ...anchor, left: 2 }, anchor, { width: 460, height: 300 }, view).left, GAP_PX);
  // Wider than the window, it starts at the gap.
  assert.equal(placePopover(anchor, anchor, { width: 1400, height: 300 }, view).left, GAP_PX);
});

test("with the anchor as its line, the popover opens just under the anchor", () => {
  const anchor = { top: 40, left: 100, width: 80, height: 28 };
  assert.deepEqual(placePopover(anchor, anchor, { width: 200, height: 100 }, { width: 800, height: 600 }),
                   { top: 74, left: 40 });
});

test("an anchor near the window's foot scrolls up so its popover opens under it", () => {
  const anchor = { top: 300, left: 380, width: 24, height: 24 };
  assert.equal(revealBy(anchor, 300, 800), 0);
  assert.equal(revealBy({ ...anchor, top: 556 }, 560, 800), 406);
  assert.equal(revealBy({ ...anchor, top: 500 }, 200, 800), 0);
  assert.equal(revealBy({ ...anchor, top: 40 }, 200, 800), -110);
});
