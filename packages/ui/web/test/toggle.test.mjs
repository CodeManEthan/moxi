import assert from "node:assert/strict";
import test from "node:test";

import {
  askedOf,
  TOGGLE_ATTRIBUTES,
  TOGGLE_CHANGE_EVENT,
  TOGGLE_TONES,
  toggleKeyOf,
  toggleNameOf,
  toggleToneOf,
} from "../src/toggle-model.ts";

test("the toggle reads four attributes and sends one event", () => {
  assert.deepEqual([...TOGGLE_ATTRIBUTES], ["on", "disabled", "label", "tone"]);
  assert.equal(TOGGLE_CHANGE_EVENT, "moxi-toggle-change");
});

test("danger is the one tone, and any other word draws as unset", () => {
  assert.deepEqual([...TOGGLE_TONES], ["danger"]);
  assert.equal(toggleToneOf("danger"), "danger");
  for (const value of [null, "", "warn", "error", "Danger", "danger ", " danger"]) {
    assert.equal(toggleToneOf(value), null, String(value));
  }
});

test("a label names the toggle as given, and an unset or blank one names nothing", () => {
  assert.equal(toggleNameOf("Loud"), "Loud");
  assert.equal(toggleNameOf("Rows Backup"), "Rows Backup");
  assert.equal(toggleNameOf(" Loud "), " Loud ");
  for (const label of [null, "", " ", "\t\n"]) assert.equal(toggleNameOf(label), null, JSON.stringify(label));
});

test("Space or Enter pressed once alone asks for the change", () => {
  assert.equal(toggleKeyOf({ key: " " }), "ask");
  assert.equal(toggleKeyOf({ key: "Enter" }), "ask");
  assert.equal(toggleKeyOf({ key: "Enter", repeat: false }), "ask");
});

test("Space or Enter held down asks nothing more, and is still taken from the page", () => {
  assert.equal(toggleKeyOf({ key: " ", repeat: true }), "hold");
  assert.equal(toggleKeyOf({ key: "Enter", repeat: true }), "hold");
});

test("a key event's parts are read where it keeps them, as getters, as a browser's are", () => {
  class Key {
    #parts;
    constructor(parts) { this.#parts = parts; }
    get key() { return this.#parts.key; }
    get repeat() { return this.#parts.repeat ?? false; }
    get altKey() { return false; }
    get ctrlKey() { return this.#parts.ctrlKey ?? false; }
    get metaKey() { return false; }
    get shiftKey() { return false; }
  }
  assert.equal(toggleKeyOf(new Key({ key: " " })), "ask");
  assert.equal(toggleKeyOf(new Key({ key: " ", repeat: true })), "hold");
  assert.equal(toggleKeyOf(new Key({ key: "Enter", repeat: true })), "hold");
  assert.equal(toggleKeyOf(new Key({ key: " ", repeat: true, ctrlKey: true })), null);
});

test("a key with a modifier, or any other key, asks nothing and is left to the page", () => {
  for (const modifier of ["altKey", "ctrlKey", "metaKey", "shiftKey"]) {
    assert.equal(toggleKeyOf({ key: " ", [modifier]: true }), null, modifier);
    assert.equal(toggleKeyOf({ key: "Enter", [modifier]: true }), null, modifier);
    assert.equal(toggleKeyOf({ key: " ", repeat: true, [modifier]: true }), null, modifier);
  }
  for (const key of ["Spacebar", "Tab", "ArrowRight", "Escape", "a", "Space"]) assert.equal(toggleKeyOf({ key }), null, key);
});

test("a press asks for the other state, and a disabled toggle asks nothing", () => {
  assert.equal(askedOf(false, { disabled: false }), true);
  assert.equal(askedOf(true, { disabled: false }), false);
  assert.equal(askedOf(false, { disabled: true }), null);
  assert.equal(askedOf(true, { disabled: true }), null);
});
