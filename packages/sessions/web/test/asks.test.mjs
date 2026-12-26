import assert from "node:assert/strict";
import test from "node:test";

import { askDetail, askWords, nextAskAt, orderByAsk, waitingAsks } from "../src/asks.ts";
import { parseLive } from "../src/live.ts";

const ask = (session_id, opened_at, over = {}) => ({
  session_id, opened_at, closed_at: null, title: "Run a command",
  detail: { title: "git push\r\nLonger explanation" }, ...over,
});

test("the desk words use the first line of the agent's title, up to 80 characters", () => {
  const words = (over) => askWords([ask("a", 10, over)]);
  assert.equal(words(), "asks: git push");
  assert.equal(words({ detail: { title: null } }), "asks: Run a command");
  assert.equal(words({ detail: { title: "   " } }), "asks: Run a command");
  assert.equal(words({ detail: { title: "x".repeat(80) } }), `asks: ${"x".repeat(80)}`);
  assert.equal(words({ detail: { title: "x".repeat(81) } }), `asks: ${"x".repeat(79)}…`);
  assert.equal(words({ detail: { title: "🧪".repeat(81) } }), `asks: ${"🧪".repeat(79)}…`);
  assert.equal(words({ title: "", detail: { title: null } }), "waiting on you");
  assert.equal(askWords([ask("a", 10), ask("a", 11)]), "has several requests");
  assert.equal(askWords([]), null);
});

test("only open requests that have stood for a second show, once per session", () => {
  const requests = [ask("a", 10.25), ask("a", 10), ask("c", 10, { closed_at: 10.75 }), ask(null, 10)];
  assert.equal(nextAskAt(requests, 10.99), 11);
  assert.equal(waitingAsks(requests, null, 10.99).size, 0);
  assert.deepEqual([...waitingAsks(requests, null, 11)], [["a", { words: "asks: git push", since: 10 }]]);
  const waiting = waitingAsks(requests, null, 11.25);
  assert.deepEqual([...waiting], [["a", { words: "has several requests", since: 10 }]]);
  assert.equal(askDetail(waiting.get("a"), (at) => `clock reads ${at}`), "has several requests · since clock reads 10");
  assert.equal(nextAskAt(requests, 11.25), null);
  assert.equal(waitingAsks([], null, 12).size, 0);
});

test("a failed read falls back to the count alone, and a successful empty read clears it", () => {
  const live = parseLive({ listed: true, sessions: [
    { key: "a", session_id: "a", facts: { turn_open: true, interactions: 1 } },
    { key: "b", session_id: "b", facts: { turn_open: true, interactions: 0 } },
    { key: "c", session_id: "c", facts: { turn_open: true } },
  ] });
  const waiting = waitingAsks(null, live, 11);
  assert.deepEqual([...waiting], [["a", { words: null, since: null }]]);
  assert.equal(askDetail(waiting.get("a"), () => "never shown"), null);
  assert.equal(waitingAsks(undefined, live, 11).size, 0);
  assert.equal(waitingAsks([], live, 11).size, 0);
  assert.equal(waitingAsks([ask("a", 10.25)], live, 11).size, 0);
});

test("waiting rows come first, oldest first, and ties keep their order", () => {
  const waiting = waitingAsks([ask("b", 11), ask("c", 10), ask("d", 10)], null, 12);
  waiting.set("e", { words: null, since: null });
  assert.deepEqual(orderByAsk(["a", "e", "b", "z", "d", "c"], (id) => waiting.get(id)),
                   ["d", "c", "b", "e", "a", "z"]);
});
