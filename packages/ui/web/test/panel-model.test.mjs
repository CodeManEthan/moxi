import assert from "node:assert/strict";
import * as fs from "node:fs";
import test from "node:test";

import {
  DOCK_FROM, GUTTER, LEFT_DEFAULT, LEFT_MAX, LEFT_MIN, MIN_PAGE, PHONE_PX, RIGHT_DEFAULT, RIGHT_MAX,
  RIGHT_MIN, STRIP_PX, bothKey, canOpen, clampWidth, defaultKept, intent, isTextField, keysOn, layout, nudge,
  panelKey, readKept, readSections, sectionShown, showsOf, stripCount, stripIndex, toggleTip, windowKind,
  writeKept,
} from "../src/panel-model.ts";

const both = { left: true, right: true };
const openBoth = { left: true, right: true };
const keptBoth = {
  left: { open: true, width: LEFT_DEFAULT },
  right: { open: true, width: RIGHT_DEFAULT },
};
const none = { left: false, right: false };

test("the defaults open the left side and close the right, and a bad store reads as them", () => {
  assert.deepEqual(defaultKept(), {
    left: { open: true, width: 280 }, right: { open: false, width: 340 },
  });
  assert.deepEqual(readKept(null), defaultKept());
  assert.deepEqual(readKept(""), defaultKept());
  assert.deepEqual(readKept("not json"), defaultKept());
  assert.deepEqual(readKept("[]"), defaultKept());
  // A width that is a number is brought inside the range; a side that is not an object,
  // and an open flag that is not a boolean, read as that side's default.
  assert.deepEqual(readKept(JSON.stringify({ left: { open: "yes", width: 10 }, right: 3 })), {
    left: { open: true, width: LEFT_MIN },
    right: { open: false, width: RIGHT_DEFAULT },
  });
  const wide = readKept(JSON.stringify({
    left: { open: false, width: 10 }, right: { open: true, width: 900 },
  }));
  assert.deepEqual(wide, { left: { open: false, width: LEFT_MIN }, right: { open: true, width: RIGHT_MAX } });
  assert.deepEqual(readKept(writeKept(wide)), wide);
});

test("a width stays inside its side's range, and an arrow moves it 16 px", () => {
  assert.equal(clampWidth("left", 100), LEFT_MIN);
  assert.equal(clampWidth("left", 500), LEFT_MAX);
  assert.equal(clampWidth("left", Number.NaN), LEFT_DEFAULT);
  assert.equal(clampWidth("right", 200), RIGHT_MIN);
  assert.equal(clampWidth("right", 480), RIGHT_MAX);
  assert.equal(nudge("left", 280, 16), 296);
  assert.equal(nudge("left", LEFT_MAX, 16), LEFT_MAX);
  assert.equal(nudge("right", 340, -16), 324);
  assert.equal(nudge("right", RIGHT_MIN, -16), RIGHT_MIN);
});

test("under 1024 the saved open state is not applied, and a phone draws neither side open", () => {
  const kept = defaultKept();
  assert.deepEqual(intent(1440, kept, { left: null, right: null }), { left: true, right: false });
  assert.deepEqual(intent(DOCK_FROM, kept, { left: null, right: null }), { left: true, right: false });
  assert.deepEqual(intent(900, kept, { left: null, right: null }), { left: false, right: false });
  assert.deepEqual(intent(900, kept, { left: true, right: null }), { left: true, right: false });
  assert.deepEqual(intent(PHONE_PX, kept, { left: true, right: true }), { left: false, right: false });
  assert.deepEqual(intent(1440, kept, { left: false, right: true }), { left: false, right: true });
});

function frame(windowPx, kept, open, fill = both) {
  return layout(windowPx, kept, open, fill);
}

test("the page area at the default widths", () => {
  // Both docked: 1920 leaves a room of 1236, 1440 of 756, 1280 of 596.
  for (const [windowPx, pageArea, room] of [[1920, 1300, 1236], [1440, 820, 756], [1280, 660, 596]]) {
    const laid = frame(windowPx, keptBoth, openBoth);
    assert.equal(laid.left.pose, "docked");
    assert.equal(laid.right.pose, "docked");
    assert.equal(laid.left.takes, 280);
    assert.equal(laid.right.takes, 340);
    assert.equal(laid.pageArea, pageArea);
    assert.equal(laid.room, room);
    assert.equal(laid.backdrop, false);
  }
  // At 1024 the left docks and the right, closed, is a strip: a 700 px page area, 636 of room.
  const closed = frame(1024, defaultKept(), { left: true, right: false });
  assert.equal(closed.left.pose, "docked");
  assert.equal(closed.right.pose, "strip");
  assert.equal(closed.right.width, STRIP_PX);
  assert.equal(closed.pageArea, 700);
  assert.equal(closed.room, 636);
  // Opening the right there leaves less than 560, so the right lies over and takes nothing.
  const over = frame(1024, keptBoth, openBoth);
  assert.equal(over.left.pose, "docked");
  assert.equal(over.right.pose, "over");
  assert.equal(over.right.takes, 0);
  assert.equal(over.pageArea, 744);
  assert.equal(over.backdrop, false);
  assert.equal(over.pageArea, 1024 - 280);
  assert.equal(over.room, over.pageArea - GUTTER);
});

test("from 721 to 1023 an opened side lies over the page, and 720 draws nothing", () => {
  const laid = frame(900, keptBoth, openBoth);
  assert.equal(laid.left.pose, "over");
  assert.equal(laid.right.pose, "over");
  assert.equal(laid.left.takes, 0);
  assert.equal(laid.pageArea, 900);
  assert.equal(laid.backdrop, true);
  const strips = frame(900, defaultKept(), { left: false, right: false });
  assert.equal(strips.left.pose, "strip");
  assert.equal(strips.right.pose, "strip");
  assert.equal(strips.pageArea, 900 - STRIP_PX - STRIP_PX);
  assert.equal(strips.backdrop, false);
  for (const width of [PHONE_PX, 390, 0]) {
    const gone = frame(width, keptBoth, openBoth);
    assert.equal(gone.left.pose, "none");
    assert.equal(gone.right.pose, "none");
    assert.equal(gone.pageArea, width);
  }
});

test("a side nothing fills is not drawn, and the page area takes its room", () => {
  const laid = frame(1440, keptBoth, openBoth, none);
  assert.equal(laid.left.pose, "none");
  assert.equal(laid.right.pose, "none");
  assert.equal(laid.pageArea, 1440);
  const left = frame(1440, defaultKept(), { left: true, right: false }, { left: true, right: false });
  assert.equal(left.left.pose, "docked");
  assert.equal(left.right.pose, "none");
  assert.equal(left.pageArea, 1440 - 280);
});

test("a drag that leaves less than 560 makes the right lie over", () => {
  const wide = {
    left: { open: true, width: 400 },
    right: { open: true, width: 480 },
  };
  const laid = frame(1280, wide, openBoth);
  assert.equal(laid.left.pose, "docked");
  assert.equal(laid.right.pose, "over");
  assert.equal(1280 - 400 - 480 < MIN_PAGE, true);
  assert.equal(laid.pageArea, 880);
});

test("shows is true only while the right side is docked open and has the section", () => {
  const base = { home: true, rightPose: "docked", optionsOpen: false, filter: "needs", rightFilled: true };
  assert.equal(showsOf(base, "needs"), true);
  assert.equal(showsOf(base, "live"), false);
  assert.equal(showsOf(base, "all"), false);
  assert.equal(showsOf({ ...base, filter: "all" }, "live"), true);
  assert.equal(showsOf({ ...base, filter: "all" }, "needs"), false);
  assert.equal(showsOf({ ...base, filter: "all" }, "all"), true);
  assert.equal(showsOf({ ...base, filter: "live" }, "live"), true);
  for (const patch of [
    { rightPose: "strip" }, { rightPose: "over" }, { rightPose: "none" },
    { optionsOpen: true }, { home: false }, { rightFilled: false },
  ]) {
    assert.equal(showsOf({ ...base, ...patch }, "needs"), false);
  }
  assert.equal(sectionShown("needs", "needs"), true);
  assert.equal(canOpen({ home: true, rightFilled: true, windowPx: 1440, optionsOpen: false }), true);
  assert.equal(canOpen({ home: true, rightFilled: true, windowPx: PHONE_PX, optionsOpen: false }), false);
  assert.equal(canOpen({ home: true, rightFilled: true, windowPx: 1440, optionsOpen: true }), false);
  assert.equal(canOpen({ home: false, rightFilled: true, windowPx: 1440, optionsOpen: false }), false);
  assert.equal(canOpen({ home: true, rightFilled: false, windowPx: 1440, optionsOpen: false }), false);
});

test("a section list keeps the good items, in order", () => {
  assert.equal(readSections(null), null);
  assert.equal(readSections({}), null);
  const read = readSections({
    sections: [
      { side: "right", id: "b", title: "Later", icon: "start", order: 20 },
      { side: "nope", id: "x", title: "No" },
      { side: "left", id: "a", title: "First", icon: "time", order: 0, count: 2 },
      { side: "left", id: "a", title: "Again", order: 0 },
      { side: "left", id: "", title: "No id" },
      null,
      { side: "right", id: "c", title: "Plain" },
    ],
  });
  assert.deepEqual(read.sections.map((item) => [item.side, item.id, item.order, item.count]), [
    ["left", "a", 0, 2], ["right", "b", 20, 0], ["right", "c", 500, 0],
  ]);
  assert.deepEqual(readSections({ sections: [] }).sections, []);
});

test("a section's icon is a name of the icon set, and any other name reads as none", () => {
  const icons = ["time", "chevron", "clock", "Time", 3, null].map((icon, at) => ({ side: "left", id: `s${at}`, title: "S", icon }));
  assert.deepEqual(readSections({ sections: icons }).sections.map((item) => item.icon), ["time", "", "", "", "", ""]);
});

test("the strip's arrows move between its items and wrap", () => {
  assert.equal(stripIndex(0, 3, "ArrowDown"), 1);
  assert.equal(stripIndex(2, 3, "ArrowDown"), 0);
  assert.equal(stripIndex(0, 3, "ArrowUp"), 2);
  assert.equal(stripIndex(1, 3, "ArrowLeft"), 0);
  assert.equal(stripIndex(0, 0, "ArrowDown"), null);
  assert.equal(stripIndex(0, 3, "Enter"), null);
  assert.equal(stripIndex(0, 3, "["), null);
});

test("a strip item's count reads 999+ above 999", () => {
  assert.deepEqual([1, 128, 999, 1000, 40_000].map(stripCount), ["1", "128", "999", "999+", "999+"]);
});

test("a window is a phone up to 720, narrow up to 1023, and wide from 1024", () => {
  assert.deepEqual([390, 720, 721, 1023, 1024, 1920, Number.NaN].map(windowKind),
    ["phone", "phone", "narrow", "narrow", "wide", "wide", "phone"]);
});

test("a closed side is as wide as the theme's strip", () => {
  const tokens = JSON.parse(fs.readFileSync(new URL("../tokens.json", import.meta.url), "utf8"));
  assert.equal(tokens["strip-width"].$value, `${STRIP_PX}px`);
});

/** A key press: `key` typed with the modifiers named, AltGraph on only when `altGraph`. */
function pressed(key, { ctrl = false, meta = false, alt = false, shift = false, altGraph = false, repeat = false } = {}) {
  return {
    key, ctrlKey: ctrl, metaKey: meta, altKey: alt, shiftKey: shift, repeat,
    getModifierState: (name) => name === "AltGraph" && altGraph,
  };
}

const on = { on: true, typing: false };

test("the four keys match the typed character, P with or without Shift", () => {
  assert.equal(panelKey(pressed("["), on), "left");
  assert.equal(panelKey(pressed("]"), on), "right");
  assert.equal(panelKey(pressed("\\"), on), "both");
  assert.equal(panelKey(pressed("p"), on), "pin");
  assert.equal(panelKey(pressed("P", { shift: true }), on), "pin");
  for (const key of ["{", "}", "|", "b", "Escape", "BracketLeft", "", "constructor"]) {
    assert.equal(panelKey(pressed(key), on), null, key);
  }
});

test("AltGr's Ctrl and Alt are taken while AltGraph is on, and Ctrl alone is refused", () => {
  // Windows reports AltGr as Ctrl and Alt, with AltGraph on.
  assert.equal(panelKey(pressed("[", { ctrl: true, alt: true, altGraph: true }), on), "left");
  assert.equal(panelKey(pressed("]", { ctrl: true, alt: true, altGraph: true }), on), "right");
  assert.equal(panelKey(pressed("\\", { ctrl: true, alt: true, altGraph: true }), on), "both");
  // Ctrl+[, Ctrl+B and Ctrl+Shift+B stay the browser's.
  assert.equal(panelKey(pressed("[", { ctrl: true }), on), null);
  assert.equal(panelKey(pressed("]", { ctrl: true, alt: true }), on), null);
  assert.equal(panelKey(pressed("P", { ctrl: true, shift: true }), on), null);
});

test("Alt and Shift are not read, so Option's characters act, and Meta is refused", () => {
  // macOS reports Option as Alt, not as AltGraph: Option+5 types [ on a German layout.
  assert.equal(panelKey(pressed("[", { alt: true }), on), "left");
  assert.equal(panelKey(pressed("]", { alt: true, shift: true }), on), "right");
  assert.equal(panelKey(pressed("\\", { alt: true, shift: true }), on), "both");
  assert.equal(panelKey(pressed("[", { meta: true }), on), null);
  assert.equal(panelKey(pressed("p", { meta: true, alt: true }), on), null);
  assert.equal(panelKey(pressed("]", { meta: true, ctrl: true, altGraph: true }), on), null);
});

test("a held key acts once: its repeats are refused", () => {
  for (const key of ["[", "]", "\\", "p", "P"]) {
    assert.notEqual(panelKey(pressed(key), on), null, key);
    assert.equal(panelKey(pressed(key, { repeat: true }), on), null, key);
  }
});

test("no key acts in a text field or with the setting off", () => {
  for (const key of ["[", "]", "\\", "p", "P"]) {
    assert.equal(panelKey(pressed(key), { on: true, typing: true }), null, key);
    assert.equal(panelKey(pressed(key), { on: false, typing: false }), null, key);
    assert.equal(panelKey(pressed(key, { ctrl: true, alt: true, altGraph: true }), { on: false, typing: false }), null);
  }
});

test("a text field is a text area, a list box, a text input or editable text", () => {
  for (const node of [{ localName: "textarea" }, { localName: "select" }, { localName: "input", type: "text" },
                      { localName: "input", type: "search" }, { localName: "input", type: "number" },
                      { localName: "input" }, { localName: "div", isContentEditable: true }]) {
    assert.equal(isTextField(node), true, JSON.stringify(node));
  }
  for (const node of [null, { localName: "input", type: "checkbox" }, { localName: "input", type: "button" },
                      { localName: "button" }, { localName: "li" }, { localName: "div", isContentEditable: false }]) {
    assert.equal(isTextField(node), false, JSON.stringify(node));
  }
});

test("the root turns the keys off with off alone, and the tooltips name a key only while on", () => {
  assert.equal(keysOn("on"), true);
  assert.equal(keysOn(undefined), true);
  assert.equal(keysOn(null), true);
  assert.equal(keysOn("off"), false);
  assert.equal(toggleTip("left", true), "Pinned panel  [");
  assert.equal(toggleTip("right", true), "Needs you panel  ]");
  assert.equal(toggleTip("left", false), "Pinned panel");
  assert.equal(toggleTip("right", false), "Needs you panel");
});

test("the both key closes what is open and brings it back, or opens every side there", () => {
  assert.deepEqual(bothKey(["left", "right"], ["left"], []), { open: [], kept: ["left"] });
  assert.deepEqual(bothKey(["left", "right"], [], ["left"]), { open: ["left"], kept: [] });
  assert.deepEqual(bothKey(["left", "right"], ["left", "right"], []), { open: [], kept: ["left", "right"] });
  assert.deepEqual(bothKey(["left", "right"], [], []), { open: ["left", "right"], kept: [] });
  // With the options panel over the right side, only the left is there.
  assert.deepEqual(bothKey(["left"], ["left"], []), { open: [], kept: ["left"] });
  assert.deepEqual(bothKey(["left"], [], ["left", "right"]), { open: ["left"], kept: [] });
  assert.deepEqual(bothKey(["left"], [], ["right"]), { open: ["left"], kept: [] });
});
