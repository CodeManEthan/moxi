import assert from "node:assert/strict";
import test from "node:test";

import {
  endedWords, highestPassed, LAST_MARK, markName, marksTitle, markTicks, passedMarks, pastLast, pastWords, tickText,
} from "../src/marks-model.ts";

const MARKS = [{ mark: "1x", tokens: 116_000 }, { mark: "1.5x", tokens: 220_000 }, { mark: "2x", tokens: 279_000 }];

test("a mark's name is written with a times sign", () => {
  assert.equal(markName("1x"), "1×");
  assert.equal(markName("1.5x"), "1.5×");
  assert.equal(markName(LAST_MARK), "2×");
  assert.equal(markName("odd"), "odd");
});

test("a context passes each mark it is at or over, and the highest is named", () => {
  assert.deepEqual(passedMarks(MARKS, 100_000), []);
  assert.deepEqual(passedMarks(MARKS, 116_000).map((mark) => mark.mark), ["1x"]);
  assert.deepEqual(passedMarks(MARKS, 250_000).map((mark) => mark.mark), ["1x", "1.5x"]);
  assert.equal(highestPassed(MARKS, 766_000)?.mark, "2x");
  assert.equal(highestPassed(MARKS, null), null);
  assert.equal(pastWords(MARKS, 100_000), null);
  assert.equal(pastWords(MARKS, 116_000), "past 1×");
  assert.equal(pastWords(MARKS, 230_000), "past 1.5×");
  assert.equal(pastWords(MARKS, 279_000), "past 2×");
  assert.equal(pastWords([], 900_000), null);
});

test("only a context at or over the 2× mark is past it", () => {
  assert.equal(pastLast(MARKS, 278_999), false);
  assert.equal(pastLast(MARKS, 279_000), true);
  assert.equal(pastLast(MARKS, null), false);
  assert.equal(pastLast(MARKS.slice(0, 2), 900_000), false, "a session with no 2× mark is never past it");
});

test("the ticks are the marks within the bar, and none without a whole", () => {
  assert.deepEqual(markTicks(MARKS, 1_000_000), [116_000, 220_000, 279_000]);
  assert.deepEqual(markTicks(MARKS, 250_000), [116_000, 220_000], "a mark past the bar's end has no tick");
  assert.deepEqual(markTicks(MARKS, null), []);
  assert.deepEqual(markTicks(MARKS, 0), []);
  assert.deepEqual(markTicks([], 1_000_000), []);
  assert.equal(tickText([116_000, 220_000]), "116000 220000");
  assert.equal(tickText([]), null);
  assert.equal(marksTitle(MARKS), "restart marks 1× 116k, 1.5× 220k, 2× 279k");
  assert.equal(marksTitle([]), null);
});

test("the ended-at sentence says the context against the 1× mark, and past 2× why it matters", () => {
  assert.deepEqual(endedWords(MARKS, 766_000, 1_000_000), {
    text: "Ended at 766k of 1.00M: 6.6× the restart point (116k for this session). "
      + "Past the 2× mark: a call's read cost is over twice the least it can be.",
    past: true,
  });
  assert.deepEqual(endedWords(MARKS, 150_000, null), {
    text: "Ended at 150k: 1.3× the restart point (116k for this session).", past: false,
  });
  assert.equal(endedWords([], 766_000, 1_000_000), null);
  assert.equal(endedWords(MARKS.slice(1), 766_000, 1_000_000), null, "no 1× mark, no sentence");
  assert.equal(endedWords(MARKS, null, 1_000_000), null);
});
