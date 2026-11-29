import assert from "node:assert/strict";
import test from "node:test";

import { marksSentence } from "../src/compare-model.ts";
import { pastLook } from "../src/overview-model.ts";

const one = (name, cold, resume) => ({ key: { harness: "claude", session: name }, name, cold, resume });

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
