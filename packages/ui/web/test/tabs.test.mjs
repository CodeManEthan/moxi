import assert from "node:assert/strict";
import test from "node:test";

import {
  CLOSE_EVENT, EDGE_SLACK_PX, MOVE_KEYS, SELECT_EVENT, TAB_ATTRIBUTES, TAB_FLAG_ATTRIBUTES, TAB_OBSERVED_ATTRIBUTES,
  TAB_TEXT_ATTRIBUTES,
  afterClose, closeName, fadedEdges, gapBefore, isCloseKey, isSelectKey, moveTo, pressHeld, scrollToShow, stopIndex,
} from "../src/tabs-model.ts";

const key = (name, extra = {}) => ({ key: name, ...extra });

test("a tab reads two text attributes and two flags, and the strip sends two events", () => {
  assert.deepEqual([...TAB_TEXT_ATTRIBUTES], ["key", "label"]);
  assert.deepEqual([...TAB_FLAG_ATTRIBUTES], ["selected", "closable"]);
  assert.deepEqual(TAB_ATTRIBUTES, [...TAB_TEXT_ATTRIBUTES, ...TAB_FLAG_ATTRIBUTES]);
  // The native hidden lays the strip out again too, as it takes a tab out of it.
  assert.deepEqual(TAB_OBSERVED_ATTRIBUTES, [...TAB_ATTRIBUTES, "hidden"]);
  assert.equal(SELECT_EVENT, "moxi-tab-select");
  assert.equal(CLOSE_EVENT, "moxi-tab-close");
  assert.deepEqual([...MOVE_KEYS], ["ArrowLeft", "ArrowRight", "Home", "End"]);
});

test("the arrows move one tab and wrap at the ends", () => {
  assert.equal(moveTo(key("ArrowRight"), 0, 4), 1);
  assert.equal(moveTo(key("ArrowRight"), 3, 4), 0);
  assert.equal(moveTo(key("ArrowLeft"), 2, 4), 1);
  assert.equal(moveTo(key("ArrowLeft"), 0, 4), 3);
  assert.equal(moveTo(key("ArrowRight"), 0, 1), 0);
});

test("Home and End go to the first tab and the last", () => {
  assert.equal(moveTo(key("Home"), 3, 5), 0);
  assert.equal(moveTo(key("End"), 0, 5), 4);
});

test("from outside the strip the arrows start before the first tab", () => {
  assert.equal(moveTo(key("ArrowRight"), -1, 3), 0);
  assert.equal(moveTo(key("ArrowLeft"), -1, 3), 2);
  assert.equal(moveTo(key("ArrowRight"), 7, 3), 0);
});

test("another key, a key held with a modifier, or no tabs moves nothing", () => {
  for (const name of ["ArrowUp", "ArrowDown", "Tab", "Enter", " ", "a"]) assert.equal(moveTo(key(name), 1, 3), null, name);
  for (const mod of ["altKey", "ctrlKey", "metaKey", "shiftKey"]) {
    assert.equal(moveTo(key("ArrowRight", { [mod]: true }), 1, 3), null, mod);
  }
  assert.equal(moveTo(key("End"), 0, 0), null);
});

test("Enter or Space alone selects; held down or with a modifier, nothing", () => {
  assert.equal(isSelectKey(key("Enter")), true);
  assert.equal(isSelectKey(key(" ")), true);
  assert.equal(isSelectKey(key("Enter", { repeat: true })), false);
  assert.equal(isSelectKey(key(" ", { shiftKey: true })), false);
  assert.equal(isSelectKey(key("Enter", { ctrlKey: true })), false);
  assert.equal(isSelectKey(key("Delete")), false);
});

test("Delete alone closes; held down, with a modifier, or Backspace, nothing", () => {
  assert.equal(isCloseKey(key("Delete")), true);
  assert.equal(isCloseKey(key("Delete", { repeat: true })), false);
  assert.equal(isCloseKey(key("Delete", { shiftKey: true })), false);
  assert.equal(isCloseKey(key("Backspace")), false);
});

test("the tab stop is the first selected tab, else the first, and none with no tabs", () => {
  assert.equal(stopIndex([false, true, true]), 1);
  assert.equal(stopIndex([false, false]), 0);
  assert.equal(stopIndex([]), -1);
});

test("after a close the focus goes to the tab in its place, else the new last", () => {
  assert.equal(afterClose(1, 3), 1);
  assert.equal(afterClose(3, 3), 2);
  assert.equal(afterClose(0, 0), -1);
  assert.equal(afterClose(-2, 2), 0);
});

test("a gap goes before each closable tab that follows one that isn't", () => {
  assert.deepEqual(gapBefore([false, false, true, true]), [false, false, true, false]);
  assert.deepEqual(gapBefore([true, true]), [false, false]);
  assert.deepEqual(gapBefore([false, true, false, true]), [false, true, false, true]);
  assert.deepEqual(gapBefore([]), []);
});

test("a close button is named for its tab", () => {
  assert.equal(closeName("billing-export"), "Close billing-export");
  assert.equal(closeName("  Compare 2 "), "Close Compare 2");
  assert.equal(closeName(" "), "Close");
});

test("the strip scrolls as little as it can to show a tab whole", () => {
  // A view 300 wide at 100: a tab inside it stays put.
  assert.equal(scrollToShow(100, 300, 150, 80), 100);
  // Past the right edge: its end meets the view's end.
  assert.equal(scrollToShow(100, 300, 380, 80), 160);
  // Before the left edge: its start meets the view's start.
  assert.equal(scrollToShow(100, 300, 40, 80), 40);
  // Wider than the view: shown from its start.
  assert.equal(scrollToShow(0, 300, 200, 400), 200);
  // Never before the content's start.
  assert.equal(scrollToShow(100, 300, -5, 50), 0);
  // A new position is a whole pixel rounded away from the tab, as WebKit drops a fraction:
  // the last tab's end at 1211.64 in a 420 px view scrolls to 792, not 791.64 (kept as 791).
  assert.equal(scrollToShow(0, 420, 1135.75, 75.890625), 792);
  // Its start at 40.75 scrolls to 40.
  assert.equal(scrollToShow(100, 300, 40.75, 80), 40);
  // Already whole in a view of fractional width: the scroll stays.
  assert.equal(scrollToShow(791, 230.39, 944.75, 75.890625), 791);
});

test("an edge fades only with more than its slack of tabs out of sight past it", () => {
  // WebKit's whole-pixel readings with the last tab scrolled flush to the end: 791 + 230
  // falls 1 short of 1022 by rounding alone, so the end edge doesn't fade.
  assert.deepEqual(fadedEdges(791, 230, 1022), { before: true, after: false });
  // The same strip with the last tab 3 px out of sight: it fades.
  assert.deepEqual(fadedEdges(788, 230, 1021), { before: true, after: true });
  // Unscrolled, and so short a scroll that rounding could make it: no start fade.
  assert.deepEqual(fadedEdges(0, 230, 1022), { before: false, after: true });
  assert.deepEqual(fadedEdges(1, 230, 1022), { before: false, after: true });
  // Scrolled 3 px: the start edge fades.
  assert.deepEqual(fadedEdges(3, 230, 1022), { before: true, after: true });
  // Fractional readings, as Chromium gives its scroll position, at the end.
  assert.deepEqual(fadedEdges(791.25, 230, 1022), { before: true, after: false });
  // Content that fits: neither edge.
  assert.deepEqual(fadedEdges(0, 230, 230), { before: false, after: false });
  assert.equal(EDGE_SLACK_PX, 2);
});

test("a press a tab moved away from counts only where the pointer stayed inside its old box", () => {
  const down = { left: 164, top: 197, right: 251, bottom: 237 };
  // Came up where it went down, the tab 44 px lower by then: it counts.
  assert.equal(pressHeld(down, 207, 217), true);
  // On the old box's edges: it counts.
  assert.equal(pressHeld(down, 164, 197), true);
  assert.equal(pressHeld(down, 251, 237), true);
  // Dragged off the old box on any side first: it doesn't.
  assert.equal(pressHeld(down, 163, 217), false);
  assert.equal(pressHeld(down, 252, 217), false);
  assert.equal(pressHeld(down, 207, 196), false);
  assert.equal(pressHeld(down, 207, 238), false);
});
