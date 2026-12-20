import assert from "node:assert/strict";
import test from "node:test";

import { marksSentence } from "../src/compare-model.ts";
import { pastLook, pastSession } from "../src/overview-model.ts";

const one = (name, cold, resume, over = 1.1) => ({ key: { harness: "claude", session: name }, name, cold, resume, over });

test("the running sessions past 2x rise with their names heavy, cold and the resume cost where cache says so", () => {
  assert.equal(pastLook([]), null);
  assert.deepEqual(pastLook([one("a", null, null)]),
                   { key: "past", lead: "a", rest: " is running past its 2× restart mark.", compare: null });
  const two = pastLook([one("a", true, 3.25), one("b", true, 2.1)]);
  assert.equal(two.lead, "a and b");
  assert.equal(two.rest, " are running past their 2× restart mark and went cold. Resuming them costs $3.25 and $2.10.");
  assert.deepEqual(two.compare, [{ harness: "claude", session: "a" }, { harness: "claude", session: "b" }]);
  const some = pastLook([one("a", true, 3.25), one("b", false, null), one("c", null, null)]);
  assert.equal(some.lead, "a, b and c");
  assert.equal(some.rest, " are running past their 2× restart mark; a went cold. Resuming it costs $3.25.");
  assert.equal(some.compare, null, "Compare them only for two");
  const mixed = pastLook([one("a", true, 3.25, 1.5), one("b", true, null, 1.2)]);
  assert.equal(mixed.rest, " are running past their 2× restart mark and went cold. Resuming a costs $3.25; b has no price.",
               "one session's resume cost never reads as both sessions'");
  const three = pastLook([one("a", true, 3.25, 1.5), one("b", true, null, 1.4), one("c", true, null, 1.2)]);
  assert.equal(three.rest, " are running past their 2× restart mark and went cold. Resuming a costs $3.25; b and c have no price.");
  assert.equal(pastLook([one("a", true, null), one("b", true, null)]).rest,
               " are running past their 2× restart mark and went cold.");
  const furthest = pastLook([one("a", null, null, 1.2), one("b", null, null, 1.5)]);
  assert.equal(furthest.lead, "b and a", "the furthest past its mark first");
  assert.deepEqual(furthest.compare, [{ harness: "claude", session: "b" }, { harness: "claude", session: "a" }]);
});

test("Compare's sentence names the side past its 2x mark, or both", () => {
  const MARKS = [{ mark: "1x", tokens: 100 }, { mark: "2x", tokens: 300 }];
  const side = (tokens, cold) => ({ harness: "claude", id: "x", requests: null, cache: cold === null ? null : { cold, at: 1, estimated: false },
                                    session: { marks: MARKS, context: { tokens, window: null } } });
  assert.equal(marksSentence(side(400, true), side(350, true), ["a", "b"]), "Both are past their 2× restart mark and cold.");
  assert.equal(marksSentence(side(400, null), side(350, true), ["a", "b"]), "Both are past their 2× restart mark.");
  assert.equal(marksSentence(side(100, null), side(350, true), ["a", "b"]), "b is past its 2× restart mark and cold.");
  assert.equal(marksSentence(side(100, null), side(200, null), ["a", "b"]), null);
});

test("a running session joins the row only at or past its 2x mark, its resume cost only where cache says cold", () => {
  const key = { harness: "claude", session: "s" };
  const MARKS = [{ mark: "1x", tokens: 100 }, { mark: "1.5x", tokens: 150 }, { mark: "2x", tokens: 200 }];
  const report = (tokens, marks = MARKS) => ({ marks, context: { tokens, window: 1000, resume: { dollars: 1.5, write: "1h", model: "m" } } });
  const warm = { cold: false, at: 1, estimated: false };
  const cold = { cold: true, at: 1, estimated: false };
  assert.equal(pastSession(key, "s", null, null), null, "no read, no row");
  assert.equal(pastSession(key, "s", report(199), cold), null, "past 1.5x is not past 2x");
  assert.equal(pastSession(key, "s", report(500, []), cold), null, "no marks, nothing stands in");
  assert.deepEqual(pastSession(key, "s", report(200), null), { key, name: "s", cold: null, resume: null, over: 1 });
  assert.deepEqual(pastSession(key, "s", report(300), warm), { key, name: "s", cold: false, resume: null, over: 1.5 });
  assert.deepEqual(pastSession(key, "s", report(200), cold), { key, name: "s", cold: true, resume: 1.5, over: 1 });
});
