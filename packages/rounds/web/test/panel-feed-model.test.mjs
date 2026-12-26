import assert from "node:assert/strict";
import test from "node:test";

import {
  actItem, entryItem, isManyFeed, LIVE_KEY, LIVE_LABEL, liveTile, liveWords, panelFeed, parseFeedBoard,
} from "../src/panel-feed-model.ts";

const act = (round, n, kind = "build", words = "handed in", stage = "B2", at = `2026-12-25T10:0${n % 10}:00Z`) =>
  ({ round, project: round.split("/")[0], stage, n, at, kind, act: words });

/** The feed route's value: a board of two rounds of one project, one with a build open,
 * one question and one decision waiting. */
function route(overrides = {}) {
  return {
    now: 1766656800, mark: "abc.4", behind: false, reading: null, read_at: "2026-12-25T10:30:00Z", state: "up",
    acts: [act("kestrel/ledger", 41, "landing", "landed by the queue"), act("kestrel/ledger", 39),
           act("kestrel/billing-export", 7, "build", "commissioned", "B1")],
    questions: [{ holder: "kestrel/ledger", id: "Q1", text: "Which  name\ndoes the export keep?",
                  at: "2026-12-25T09:00:00Z" }],
    decisions: [{ holder: "kestrel/billing-export", id: "B1.M1", text: "Exports drop the old format.",
                  at: "2026-12-25T08:00:00Z" }],
    live: 1,
    ...overrides,
  };
}

test("the route's value reads as a board, and what holds no board as null", () => {
  const board = parseFeedBoard(route());
  assert.equal(board.state, "up");
  assert.equal(board.live, 1);
  assert.equal(board.acts.length, 3);
  // Before the first whole board the route gives the mark's keys alone.
  assert.equal(parseFeedBoard({ now: 1, mark: "abc.0", behind: false, reading: { done: 2, of: 9 } }), null);
  assert.equal(parseFeedBoard(null), null);
  assert.equal(parseFeedBoard([]), null);
  // An act or an entry that isn't one is left out; a live count that isn't one reads 0.
  const odd = parseFeedBoard(route({ acts: [act("kestrel/ledger", 3), { round: "x" }, null, act("k/l", 2, "other")],
                                     questions: [{ holder: "kestrel/ledger" }], live: -2 }));
  assert.deepEqual(odd.acts.map((one) => one.n), [3]);
  assert.deepEqual(odd.questions, []);
  assert.equal(odd.live, 0);
});

test("the Live tile counts the lines with an open build and opens the Live filter", () => {
  const board = parseFeedBoard(route({ live: 3 }));
  assert.deepEqual(liveTile(board), { key: LIVE_KEY, label: LIVE_LABEL, count: 3, words: "builds", opens: "live" });
  assert.equal(LIVE_LABEL, "Live");
  assert.equal(liveWords(1), "build");
  assert.equal(liveWords(0), "builds");
});

test("the feed holds the questions, the decisions and the build events, each keyed and linked", () => {
  const sent = panelFeed(parseFeedBoard(route()));
  assert.deepEqual(sent.tiles, [{ key: "live", label: "Live", count: 1, words: "build", opens: "live" }]);
  assert.deepEqual(sent.items, [
    { key: "question/kestrel/ledger/Q1", at: "2026-12-25T09:00:00Z", kind: "question", title: "ledger",
      words: "Which name does the export keep?", href: "/m/rounds/question/kestrel/ledger/Q1" },
    { key: "decision/kestrel/billing-export/B1.M1", at: "2026-12-25T08:00:00Z", kind: "decision",
      title: "billing-export", words: "Exports drop the old format.",
      href: "/m/rounds/decision/kestrel/billing-export/B1.M1" },
    { key: "act/kestrel/ledger#41", at: "2026-12-25T10:01:00Z", kind: "landing", title: "ledger B2",
      words: "landed by the queue", href: "/m/rounds/round/kestrel/ledger" },
    { key: "act/kestrel/ledger#39", at: "2026-12-25T10:09:00Z", kind: "build", title: "ledger B2",
      words: "handed in", href: "/m/rounds/round/kestrel/ledger" },
    { key: "act/kestrel/billing-export#7", at: "2026-12-25T10:07:00Z", kind: "build", title: "billing-export B1",
      words: "commissioned", href: "/m/rounds/round/kestrel/billing-export" },
  ]);
});

test("a build event keeps its key over every push, and a new one adds one item", () => {
  const first = panelFeed(parseFeedBoard(route()));
  const moved = panelFeed(parseFeedBoard(route({
    acts: [act("kestrel/ledger", 42, "build", "check passed"), ...route().acts], live: 1 })));
  const keys = new Set(first.items.map((one) => one.key));
  const added = moved.items.filter((one) => !keys.has(one.key));
  assert.deepEqual(added.map((one) => [one.key, one.words]), [["act/kestrel/ledger#42", "check passed"]]);
  for (const one of first.items) assert.deepEqual(moved.items.find((other) => other.key === one.key), one);
});

test("rounds of more than one project are named whole", () => {
  const board = parseFeedBoard(route({ acts: [act("osprey/nest", 2)] }));
  assert.equal(isManyFeed(board), true);
  const sent = panelFeed(board);
  assert.deepEqual(sent.items.map((one) => one.title), ["kestrel/ledger", "kestrel/billing-export", "osprey/nest B2"]);
  assert.equal(isManyFeed(parseFeedBoard(route())), false);
  // A project's own question reads as the project, and its route as the project's.
  const own = entryItem("question", { holder: "kestrel", id: "P1", text: "Which repo?", at: "2026-12-25T01:00:00Z" },
                        false);
  assert.equal(own.title, "kestrel");
  assert.equal(own.href, "/m/rounds/question/kestrel/-/P1");
});

test("an entry with no time is left out, and one with no text says its id", () => {
  assert.equal(entryItem("question", { holder: "kestrel/ledger", id: "Q1", text: "Why?", at: null }, false), null);
  assert.equal(entryItem("decision", { holder: "kestrel/ledger", id: "B1.M1", text: " ", at: "2026-12-25T01:00:00Z" },
                         false).words, "B1.M1");
  assert.equal(actItem(act("kestrel/ledger", 5, "build", "dropped"), true).title, "kestrel/ledger B2");
});

test("a board with no rounds sends the tile at 0 and no item; a board rounds couldn't read sends nothing", () => {
  const empty = panelFeed(parseFeedBoard(route({ acts: [], questions: [], decisions: [], live: 0 })));
  assert.deepEqual(empty, { tiles: [{ key: "live", label: "Live", count: 0, words: "builds", opens: "live" }],
                            items: [] });
  assert.equal(panelFeed(parseFeedBoard(route({ state: "error" }))), null);
  assert.equal(panelFeed(null), null);
});
