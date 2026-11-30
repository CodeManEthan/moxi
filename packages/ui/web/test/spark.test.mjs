import assert from "node:assert/strict";
import test from "node:test";

import { SPARK_ATTRIBUTES, sparkLine, sparkValues } from "../src/spark-model.ts";

const xy = (line) => line.runs.map((run) => run.map(({ x, y }) => [x, y]));

test("a spark reads four attributes", () => {
  assert.deepEqual([...SPARK_ATTRIBUTES], ["values", "min", "max", "label"]);
});

test("values are separated by commas or spaces, and an entry that isn't a number is a gap", () => {
  assert.deepEqual(sparkValues("1, 2 3,4"), [1, 2, 3, 4]);
  assert.deepEqual(sparkValues(" 5 - 7 none 1.5 "), [5, null, 7, null, 1.5]);
  assert.deepEqual(sparkValues(""), []);
  assert.deepEqual(sparkValues(null), []);
});

test("the values spread from left to right, the lowest at the bottom and the highest at the top", () => {
  const line = sparkLine([0, 10, 5]);
  assert.deepEqual(xy(line), [[[0, 1], [0.5, 0], [1, 0.5]]]);
  assert.deepEqual(line.last, { x: 1, y: 0.5 });
});

test("min and max fix the scale, and a value past either is held to it", () => {
  assert.deepEqual(xy(sparkLine([5, 15], "0", "10")), [[[0, 0.5], [1, 0]]]);
  assert.deepEqual(xy(sparkLine([-5, 5], "0", "10")), [[[0, 1], [1, 0.5]]]);
  // A bad bound is the values' own.
  assert.deepEqual(xy(sparkLine([2, 4], "low", "")), [[[0, 1], [1, 0]]]);
});

test("equal values sit halfway up, and one value alone sits at the right", () => {
  assert.deepEqual(xy(sparkLine([3, 3, 3])), [[[0, 0.5], [0.5, 0.5], [1, 0.5]]]);
  const one = sparkLine([7]);
  assert.deepEqual(xy(one), [[[1, 0.5]]]);
  assert.deepEqual(one.last, { x: 1, y: 0.5 });
});

test("a gap breaks the line into runs, and the last number is the last point", () => {
  const line = sparkLine([0, 4, null, 2, null, 4, null]);
  assert.deepEqual(xy(line), [[[0, 1], [1 / 6, 0]], [[0.5, 0.5]], [[5 / 6, 0]]]);
  assert.deepEqual(line.last, { x: 5 / 6, y: 0 });
});

test("no numbers draw nothing", () => {
  assert.deepEqual(sparkLine([]), { runs: [], last: null });
  assert.deepEqual(sparkLine([null, null]), { runs: [], last: null });
});
