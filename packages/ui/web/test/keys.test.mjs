import assert from "node:assert/strict";
import test from "node:test";

import { keyLine, keyMove, step } from "../src/keys-model.ts";

const press = (key, mods = {}) => ({ key, ctrlKey: false, metaKey: false, altKey: false, ...mods });
const free = { typing: false, onControl: false };

test("each key does its one thing", () => {
  assert.deepEqual(["j", "k", "Enter", "o", "/", "Escape", "x"].map((key) => keyMove(press(key), free)),
                   ["next", "previous", "read", "popOut", "find", "close", null]);
});

test("keys are quiet while typing, and Escape leaves the field", () => {
  const typing = { typing: true, onControl: false };
  assert.deepEqual(["j", "k", "Enter", "o", "/"].map((key) => keyMove(press(key), typing)), [null, null, null, null, null]);
  assert.equal(keyMove(press("Escape"), typing), "leave");
});

test("a held modifier, or Enter on a control, is left to the browser", () => {
  for (const mods of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    assert.equal(keyMove(press("j", mods), free), null);
    assert.equal(keyMove(press("Escape", mods), free), null);
  }
  assert.equal(keyMove(press("Enter"), { typing: false, onControl: true }), null);
  assert.equal(keyMove(press("j"), { typing: false, onControl: true }), "next");
});

test("the key line names only the keys given", () => {
  assert.equal(keyLine(["next", "previous", "read", "popOut", "find", "close"]),
               "j k move, Enter read, o pop out, / find, Esc close");
  assert.equal(keyLine(["next", "close"]), "j k move, Esc close");
  assert.equal(keyLine([]), "");
});

test("j and k step from none to the first, and hold at either end", () => {
  assert.equal(step(3, -1, 1), 0);
  assert.equal(step(3, -1, -1), 0);
  assert.equal(step(3, 0, 1), 1);
  assert.equal(step(3, 2, 1), 2);
  assert.equal(step(3, 0, -1), 0);
  assert.equal(step(3, 7, 1), 0);
  assert.equal(step(0, -1, 1), -1);
});
