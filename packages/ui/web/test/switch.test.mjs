import assert from "node:assert/strict";
import test from "node:test";

import { pickOf, stepTo, stopOf, SWITCH_CHANGE_EVENT } from "../src/switch-model.ts";

test("the switch sends one event", () => {
  assert.equal(SWITCH_CHANGE_EVENT, "moxi-switch-change");
});

test("the arrows step the choice both ways and wrap; Home and End go to the ends", () => {
  assert.equal(stepTo({ key: "ArrowRight" }, 0, 3), 1);
  assert.equal(stepTo({ key: "ArrowDown" }, 2, 3), 0);
  assert.equal(stepTo({ key: "ArrowLeft" }, 0, 3), 2);
  assert.equal(stepTo({ key: "ArrowUp" }, 1, 3), 0);
  assert.equal(stepTo({ key: "Home" }, 2, 3), 0);
  assert.equal(stepTo({ key: "End" }, 0, 3), 2);
});

test("a key that is not a step, one held with a modifier, or no segments steps nowhere", () => {
  assert.equal(stepTo({ key: "a" }, 0, 3), null);
  assert.equal(stepTo({ key: "Enter" }, 0, 3), null);
  assert.equal(stepTo({ key: "ArrowRight", shiftKey: true }, 0, 3), null);
  assert.equal(stepTo({ key: "ArrowDown", ctrlKey: true }, 0, 3), null);
  assert.equal(stepTo({ key: "ArrowRight" }, 0, 0), null);
});

test("the tab stop is the chosen segment, else the first", () => {
  assert.equal(stopOf(["cost", "tokens"], "tokens"), 1);
  assert.equal(stopOf(["cost", "tokens"], "other"), 0);
  assert.equal(stopOf(["cost", "tokens"], null), 0);
  assert.equal(stopOf([], "cost"), -1);
});

test("a pick sends its value only when it changes the choice of a switch that is on", () => {
  assert.equal(pickOf("tokens", "cost", { disabled: false }), "tokens");
  assert.equal(pickOf("cost", "cost", { disabled: false }), null);
  assert.equal(pickOf("tokens", "cost", { disabled: true }), null);
  assert.equal(pickOf(null, "cost", { disabled: false }), null);
  assert.equal(pickOf("cost", null, { disabled: false }), "cost");
});
