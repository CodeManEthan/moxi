import assert from "node:assert/strict";
import test from "node:test";

import { goodValue, HOME_FACTS_EVENT, homeFacts, PAGE, parseWork, workHref } from "../src/facts-model.ts";

const claim = { key: "claude/0190b000-0000-7000-8000-000000000001", text: "billing-export B3 · building",
                round: "kestrel/billing-export", column: "build", stage: "B3" };
const lead = { key: "@planner", text: "billing-export · 2 builds", round: "kestrel/billing-export", column: null,
               stage: null };
const many = { key: "@scout", text: "3 rounds · 5 builds", round: null, column: null, stage: null };

const value = (work, state = "up") => ({ today: "2026-11-21", state, waiting: {}, rounds: [], work });

test("each entry of work is a fact by its key, linked to its step, its round or the Rounds page", () => {
  assert.equal(HOME_FACTS_EVENT, "moxi-home-facts");
  assert.deepEqual(homeFacts(parseWork(value([claim, lead, many]))), { facts: [
    { key: claim.key, work: { text: "billing-export B3 · building",
                              href: "/m/rounds/step/kestrel/billing-export/build/B3" } },
    { key: "@planner", work: { text: "billing-export · 2 builds", href: "/m/rounds/round/kestrel/billing-export" } },
    { key: "@scout", work: { text: "3 rounds · 5 builds", href: PAGE } },
  ] });
  assert.equal(PAGE, "/m/rounds/");
  assert.equal(workHref({ ...claim, stage: null }), "/m/rounds/step/kestrel/billing-export/build");
});

test("no work is no facts, and a board rounds could not read or no board reports null", () => {
  assert.deepEqual(homeFacts(parseWork(value([]))), { facts: [] });
  assert.deepEqual(homeFacts(parseWork({ state: "up" })), { facts: [] });
  assert.equal(homeFacts(parseWork(value([claim], "error"))), null);
  assert.equal(homeFacts(null), null);
  assert.equal(parseWork(null), null);
  assert.equal(parseWork({ work: [] }), null);
});

test("an entry with no key or text is left out, and a second entry for a key", () => {
  const parsed = parseWork(value([{ text: "x" }, { key: "k" }, "x", claim, { ...claim, text: "other" },
                                  { key: "@x", text: "y", round: 3 }]));
  assert.deepEqual(homeFacts(parsed).facts.map((one) => [one.key, one.work.text, one.work.href]), [
    [claim.key, claim.text, "/m/rounds/step/kestrel/billing-export/build/B3"], ["@x", "y", PAGE]]);
});

test("a read that failed or found rounds gone gives no value", () => {
  const board = parseWork(value([claim]));
  assert.equal(goodValue({ value: board, failure: null, gone: false }), board);
  assert.equal(goodValue({ value: board, failure: { status: 500, why: "x" }, gone: false }), null);
  assert.equal(goodValue({ value: board, failure: null, gone: true }), null);
});
