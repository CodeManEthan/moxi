import assert from "node:assert/strict";
import test from "node:test";

import { readFacts } from "../../../ui/web/src/home-model.ts";
import { goodValue } from "../src/facts.ts";
import { Feed } from "../src/feed.ts";
import { HOME_FACTS_EVENT, homeFacts, NAMES_READ_MS, parseNames } from "../src/home-facts.ts";

const NOW = Date.parse("2026-11-18T19:00:00Z") / 1000;
const ONE = "claude/0190b000-0000-7000-8000-000000000001";
const TWO = "claude/0190b000-0000-7000-8000-000000000002";

const answer = (names, extra = {}) => ({ shape: 1, now: NOW, names, ...extra });

test("Home gets a fact per named session, by claim, in the answer's order", () => {
  assert.deepEqual([HOME_FACTS_EVENT, NAMES_READ_MS], ["moxi-home-facts", 60_000]);
  const found = homeFacts(parseNames(answer([{ claim: TWO, name: "planner" }, { claim: ONE, name: "release notes" }])));
  assert.deepEqual(found, { facts: [{ key: TWO, name: "planner" }, { key: ONE, name: "release notes" }] });
  assert.deepEqual(homeFacts(parseNames(answer([]))), { facts: [] });
});

test("a name that isn't one line, and a second name for a claim, are left out", () => {
  const found = homeFacts(parseNames(answer([
    { claim: ONE, name: "first" }, { claim: ONE, name: "second" }, { claim: TWO, name: "two\nlines" },
    { claim: TWO, name: "   " },
  ])));
  assert.deepEqual(found, { facts: [{ key: ONE, name: "first" }] });
});

test("an answer that isn't the route's shape is none, and an item that isn't a claim and a name is dropped", () => {
  for (const bad of [null, [], "names", answer([], { shape: 2 }), answer("x"), { shape: 1, names: [] }]) {
    assert.equal(parseNames(bad), null, JSON.stringify(bad));
  }
  const kept = parseNames(answer([{ claim: ONE, name: "kept" }, { claim: "", name: "no claim" }, { claim: TWO },
                                  { claim: TWO, name: 7 }, "x", null]));
  assert.deepEqual(kept.names, [{ claim: ONE, name: "kept" }]);
  assert.equal(homeFacts(null), null);
});

test("Home reads every fact sessions sends as sent", () => {
  const report = homeFacts(parseNames(answer([{ claim: ONE, name: "planner" }, { claim: TWO, name: "release notes" }])));
  assert.deepEqual(readFacts(report), report.facts);
});

test("a failed, refused or gone read reports nothing to Home, and the next good read puts the facts back", async () => {
  const ok = { status: 200, data: answer([{ claim: ONE, name: "planner" }]) };
  for (const bad of [{ status: 500, data: null }, { status: 422, data: { refused: "no" } }, { status: 404, data: null },
                     { status: 200, data: { shape: 1, names: "x" } }]) {
    let i = 0;
    const answers = [ok, bad, ok];
    const feed = new Feed(async () => answers[i++], parseNames, () => {}, { wait: async () => {} });
    const out = [];
    for (let n = 0; n < answers.length; n += 1) {
      await feed.refresh();
      out.push(homeFacts(goodValue(feed)));
    }
    assert.deepEqual(out[0], { facts: [{ key: ONE, name: "planner" }] });
    assert.equal(out[1], null, JSON.stringify(bad));
    assert.deepEqual(out[2], out[0]);
  }
});
