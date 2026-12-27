import assert from "node:assert/strict";
import test from "node:test";

import { parseOwed } from "../src/mail-model.ts";
import { sessionFacts, WAITING_WORDS } from "../src/session-facts-model.ts";

const ask = (message_id, author, at, kept_by = null) =>
  ({ message_id, author, at, text: "Which way?", kept_by });
const facts = (...owed) => sessionFacts(parseOwed({ state: "up", detail: null, owed }));

test("each name whose ask waits says waiting on you, whoever keeps its questions", () => {
  assert.deepEqual(facts(ask("9", "reviewer@proj-a", 20), ask("7", "planner@proj-a", 10, "rounds")), {
    facts: [{ key: "@planner@proj-a", words: "waiting on you" }, { key: "@reviewer@proj-a", words: "waiting on you" }],
  });
  assert.equal(WAITING_WORDS, "waiting on you");
});

test("a name with two asks has one fact; with none there are no facts", () => {
  assert.deepEqual(facts(ask("7", "planner", 10), ask("8", "planner", 20)),
                   { facts: [{ key: "@planner", words: "waiting on you" }] });
  assert.deepEqual(facts(), { facts: [] });
});

test("a read in error reports nothing, and a fact holds no text", () => {
  assert.equal(sessionFacts(parseOwed({ state: "error", detail: "x", owed: [] })), null);
  assert.ok(!JSON.stringify(facts(ask("7", "planner", 10))).includes("Which way"));
});
