import assert from "node:assert/strict";
import test from "node:test";

import { ICON_NAMES, ICON_SVG, iconShapes } from "../src/icon.ts";

/** The set's names, in the order the kit page shows them. A name added later is one line here. */
const NAMES = [
  "home",
  "session",
  "round",
  "project",
  "service",
  "hook",
  "mail",
  "cache",
  "usage",
  "time",
  "settings",
  "secret",
  "find",
  "add",
  "open",
  "elsewhere",
  "copy",
  "reset",
  "problem",
  "about",
  "done",
  "remove",
  "start",
  "hold",
  "pin",
];

/** The geometry each shape may carry; a shape sets no colour, so it draws in currentColor. */
const GEOMETRY = {
  path: ["d"],
  circle: ["cx", "cy", "r"],
  rect: ["x", "y", "width", "height", "rx"],
};

test("the set's names, in order; chevron is drawn but is not one of them", () => {
  assert.deepEqual([...ICON_NAMES], NAMES);
  assert.equal(ICON_NAMES.includes("chevron"), false);
  assert.ok(Object.isFrozen(ICON_NAMES));
});

test("every glyph is one SVG on a 16 px grid in a 1.6 px stroke of currentColor, with no fill", () => {
  assert.deepEqual({ ...ICON_SVG }, {
    viewBox: "0 0 16 16", fill: "none", stroke: "currentColor", "stroke-width": "1.6",
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false",
  });
});

test("each name and chevron draws shapes that set only their geometry, inside the grid", () => {
  for (const name of [...NAMES, "chevron"]) {
    const shapes = iconShapes(name);
    assert.ok(shapes !== null && shapes.length > 0, name);
    for (const [tag, attributes] of shapes) {
      assert.ok(Object.hasOwn(GEOMETRY, tag), `${name}: ${tag}`);
      assert.deepEqual(Object.keys(attributes), GEOMETRY[tag], `${name}: ${tag}`);
      const numbers = Object.values(attributes).join(" ").match(/-?\d*\.?\d+/g) ?? [];
      for (const number of numbers) assert.ok(Math.abs(Number(number)) <= 16, `${name}: ${number}`);
    }
  }
});

test("no two names draw the same glyph, but for open, which is the chevron's arrow", () => {
  const drawn = new Map();
  for (const name of [...NAMES, "chevron"]) {
    const key = JSON.stringify(iconShapes(name));
    if (drawn.has(key)) assert.deepEqual([drawn.get(key), name], ["open", "chevron"]);
    else drawn.set(key, name);
  }
});

test("a name it doesn't know draws nothing", () => {
  for (const name of [null, "", "Home", "home ", "pins", "constructor", "__proto__", "toString", "hasOwnProperty"]) {
    assert.equal(iconShapes(name), null, String(name));
  }
});
