import assert from "node:assert/strict";
import test from "node:test";

import { METER_ATTRIBUTES, TONES, meterReach, numberOf, toneOf } from "../src/meter-model.ts";

test("a meter reads five attributes and takes three tones", () => {
  assert.deepEqual([...METER_ATTRIBUTES], ["value", "max", "tick", "label", "tone"]);
  assert.deepEqual([...TONES], ["warn", "error", "faint"]);
  for (const tone of TONES) assert.equal(toneOf(tone), tone);
  for (const value of [null, "", "ok", "Warn", "warn "]) assert.equal(toneOf(value), null, String(value));
});

test("a number is read from text, and blank or not a number is none", () => {
  assert.equal(numberOf("62"), 62);
  assert.equal(numberOf(" 12.5 "), 12.5);
  assert.equal(numberOf("-3"), -3);
  for (const text of [null, "", " ", "abc", "NaN", "Infinity", "12%"]) assert.equal(numberOf(text), null, String(text));
});

test("the fill and the tick are their values over max, out of 100 when max is unset", () => {
  assert.deepEqual(meterReach("62", null, "70"), { fill: 0.62, tick: 0.7, now: 62, max: 100 });
  assert.deepEqual(meterReach("3", "4", null), { fill: 0.75, tick: null, now: 3, max: 4 });
});

test("a value or a tick past either end is held to the bar", () => {
  assert.deepEqual(meterReach("130", null, "-5"), { fill: 1, tick: 0, now: 100, max: 100 });
  assert.deepEqual(meterReach("-1", "10", "12"), { fill: 0, tick: 1, now: 0, max: 10 });
});

test("no value is an empty bar with nothing to report, and a bad max is 100", () => {
  assert.deepEqual(meterReach(null, null, null), { fill: 0, tick: null, now: null, max: 100 });
  assert.deepEqual(meterReach("x", "0", "y"), { fill: 0, tick: null, now: null, max: 100 });
  assert.equal(meterReach("50", "-4", null).max, 100);
});
