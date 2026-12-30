import assert from "node:assert/strict";
import test from "node:test";

import { parseLiveSessions } from "../src/acp-model.ts";
import {
  askDetail, askKey, askWords, inWindow, orderByAsk, phoneWaitingLine, waitingAsks, waitingCards, windowPlace,
} from "../src/asks.ts";

const ask = (session_id, opened_at, over = {}) => ({
  interaction: String(opened_at), session_id, opened_at, closed_at: null, title: "Run a command",
  detail: { title: "git push\r\nLonger explanation" }, ...over,
});
const liveRow = (session_id, harness = "grok", interactions, asks) => ({
  key: `${harness}/${session_id}`, session_id, harness, capabilities: ["interactions"],
  facts: { turn_open: true, interactions }, asks,
});
const liveOf = (...rows) => parseLiveSessions({ sessions: rows });
const waits = (interactions, live, now) =>
  waitingAsks(live, waitingCards(live, interactions ?? [], new Map()), new Map(), interactions, now);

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
  const live = liveOf(liveRow("a"), liveRow("c"));
  assert.equal(waits(requests, live, 10.99).next, 11);
  assert.equal(waits(requests, live, 10.99).rows.size, 0);
  assert.deepEqual([...waits(requests, live, 11).rows], [["grok/a", { words: "asks: git push", since: 10 }]]);
  const waiting = waits(requests, live, 11.25).rows;
  assert.deepEqual([...waiting], [["grok/a", { words: "has several requests", since: 10 }]]);
  assert.equal(askDetail(waiting.get("grok/a"), (at) => `clock reads ${at}`), "has several requests · since clock reads 10");
  assert.equal(waits(requests, live, 11.25).next, null);
  assert.equal(waits([], [], 12).rows.size, 0);
});

test("a failed read falls back to the count alone, and a successful empty read clears it", () => {
  const live = liveOf(liveRow("a", "grok", 1), liveRow("a", "opencode", 0), liveRow("c"));
  const waiting = waits(null, live, 11).rows;
  assert.deepEqual([...waiting], [["grok/a", { words: null, since: null }]]);
  assert.equal(askDetail(waiting.get("grok/a"), () => "never shown"), null);
  assert.equal(waits(undefined, live, 11).rows.size, 0);
  assert.equal(waits([], live, 11).rows.size, 0);
  assert.equal(waits([ask("a", 10.25)], live, 11).rows.size, 0);
});

test("waiting rows come first, oldest first, and ties keep their order", () => {
  const live = liveOf(liveRow("b"), liveRow("c"), liveRow("d"));
  const waiting = waits([ask("b", 11), ask("c", 10), ask("d", 10)], live, 12).rows;
  waiting.set("grok/e", { words: null, since: null });
  assert.deepEqual(orderByAsk(["a", "e", "b", "z", "d", "c"], (id) => waiting.get(`grok/${id}`)),
                   ["d", "c", "b", "e", "a", "z"]);
});

test("a bare request id needs a single live owner before its words can join a row", () => {
  const request = [ask("same", 10)];
  assert.equal(waits(request, [], 12).rows.size, 0);
  const grok = liveRow("same", "grok", 1);
  const opencode = liveRow("same", "opencode", 0);
  assert.equal(waits(request, liveOf(grok, opencode), 12).rows.size, 0);
  assert.deepEqual([...waits(request, liveOf(grok), 12).rows], [["grok/same", { words: "asks: git push", since: 10 }]]);
});

test("listed IDs take precedence over the legacy count and tie text to the owning endpoint", () => {
  const live = liveOf(liveRow("same", "claude", null, ["first"]),
                      liveRow("same", "opencode", 1, []), liveRow("legacy", "grok", 1, null));
  const first = ask("same", 10, { interaction: "first", session_key: "claude/same" });
  const other = ask("same", 10, { interaction: "first", session_key: "opencode/same" });
  const legacy = ask("legacy", 10);
  const records = new Map([first, other].map((one) => [askKey(one.session_key, one.interaction), one]));
  const cards = waitingCards(live, [other, legacy], records);
  assert.deepEqual(cards.map(({ request, session }) => [request, session.harness]),
    [[legacy, "grok"], [first, "claude"]]);
  assert.deepEqual([...waitingAsks(live, cards, new Map(), [other, legacy], 11).rows.keys()],
    ["claude/same", "grok/legacy"]);
  assert.deepEqual([...waitingAsks(live, cards, new Map(), null, 11).rows.keys()],
    ["claude/same", "grok/legacy"]);
});

test("a replacement ID blocks stale text and waits one second if its opening time is unknown", () => {
  const first = ask("a", 10, { interaction: "first", session_key: "claude/a" });
  const second = ask("a", 12, { interaction: "second", session_key: "claude/a", detail: { title: "Second" } });
  const live = liveOf(liveRow("a", "claude", null, ["second"]));
  const records = new Map([[askKey("claude/a", "first"), first]]);
  const seen = new Map([[askKey("claude/a", "second"), 12]]);
  const read = (now) => waitingAsks(live, waitingCards(live, [], records), seen, [], now);
  assert.deepEqual(waitingCards(live, [], records), []);
  assert.deepEqual(read(12.5), { rows: new Map(), next: 13 });
  assert.deepEqual(read(13).rows.get("claude/a"), { words: null, since: null });
  records.set(askKey("claude/a", "second"), second);
  assert.deepEqual(read(13).rows.get("claude/a"), { words: "asks: Second", since: 12 });
  records.clear();
  assert.deepEqual(read(13).rows.get("claude/a"), { words: null, since: null });
});

test("a window-only card uses launcher's place if one launch identifies its session", () => {
  const [session] = liveOf(liveRow("a", "claude", null, ["first"]));
  const launch = { harness: "claude", session_id: "a", where: { target: "slot", slot: "2", project_key: "atlas" } };
  assert.equal(windowPlace(session, [launch]), "slot 2 · atlas");
  assert.equal(windowPlace(session, []), "");
  assert.equal(windowPlace(session, [launch, { ...launch, request_id: "other" }]), "");
  assert.equal(inWindow({ options: [], schema: null }), true);
  assert.equal(inWindow({ options: [{}], schema: null }), false);
  assert.equal(inWindow({ options: [], schema: "{}" }), false);
});

test("a phone with no card says no agent waits, or that the read failed, and nothing before an answer", () => {
  assert.equal(phoneWaitingLine(undefined, 0), null);
  assert.equal(phoneWaitingLine([], 0), "No agent is waiting on you.");
  assert.equal(phoneWaitingLine(null, 0), "Can't read what is waiting on you right now.");
  // A closed request is no card: the list is empty though turns named one.
  const closed = [ask("a", 10, { closed_at: 11 })];
  assert.equal(waitingCards([], closed, new Map()).length, 0);
  assert.equal(phoneWaitingLine(closed, 0), "No agent is waiting on you.");
  const open = [ask("a", 10)];
  assert.equal(phoneWaitingLine(open, waitingCards([], open, new Map()).length), null);
  assert.equal(phoneWaitingLine(null, 1), null);
});
