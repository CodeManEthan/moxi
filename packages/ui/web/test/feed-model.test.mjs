import assert from "node:assert/strict";
import test from "node:test";

import { arrivals, DAY_MS, emptyWords, FEED_MAX, feedItems, feedLink, filtered, FOLD_FROM, foldLines, mergeFeed, needsItems,
         readFeed, waitingTile } from "../src/feed-model.ts";
import { countOf } from "../src/home-count-model.ts";
import { readReport } from "../src/home-model.ts";

const NOW = Date.parse("2026-12-24T12:00:00Z");
const at = (minutes, seconds = 0) => new Date(NOW - minutes * 60_000 + seconds * 1000).toISOString();
const item = (key, minutes, extra = {}) => ({ key, at: at(minutes), kind: "job", title: `job ${key}`, words: "started", ...extra });

test("a feed keeps its first good tile and its good items, a later key replacing an earlier one", () => {
  assert.equal(readFeed("rounds", null), null);
  const feed = readFeed("rounds", {
    tiles: [{ key: "", label: "No key" }, { key: "live", label: "Live", count: 3.7, words: "builds", opens: "live" },
            { key: "two", label: "Second" }],
    items: [
      item("a", 5), item("b", 4, { kind: "nope" }), item("c", 3, { at: "not a time" }), item("d", 2, { title: "" }),
      item("a", 1, { title: "again" }), { key: "e" }, null,
      item("f", 1, { href: "//elsewhere", harness: "claude" }), item("g", 1, { href: "/m/rounds/x" }),
    ],
  });
  assert.deepEqual(feed.tile, { key: "rounds:live", label: "Live", count: 3, words: "builds", opens: "live", waits: false });
  assert.equal(feed.tiled, true);
  assert.deepEqual(feed.items.map((one) => [one.key, one.title]), [["rounds:a", "again"], ["rounds:f", "job f"], ["rounds:g", "job g"]]);
  assert.equal(feed.items[1].href, null);
  assert.equal(feed.items[1].harness, "claude");
  assert.equal(feed.items[2].href, "/m/rounds/x");
  assert.equal(readFeed("x", { tiles: [{ key: "k", label: "L", count: -1, opens: "javascript:x" }] }).tile.count, null);
  assert.equal(readFeed("x", { tiles: [{ key: "k", label: "L", opens: "/m/sessions/" }] }).tile.opens, "/m/sessions/");
  assert.equal(feedLink("https://example.com/a"), "https://example.com/a");
  assert.equal(feedLink("javascript:alert(1)"), null);
});

test("the feed is every module's items of the last day in time order, newest first, at most 100", () => {
  const one = readFeed("rounds", { items: [item("old", 24 * 60 + 1), item("r1", 30), item("r2", 2)] });
  const two = readFeed("launcher", { items: [item("l1", 10), item("l2", 1), item("edge", DAY_MS / 60_000)] });
  assert.deepEqual(feedItems([one, two], NOW).map((one) => one.key),
                   ["launcher:l2", "rounds:r2", "launcher:l1", "rounds:r1", "launcher:edge"]);
  const many = readFeed("launcher", { items: Array.from({ length: 150 }, (_, n) => item(`k${n}`, n)) });
  const shown = feedItems([many], NOW);
  assert.equal(shown.length, FEED_MAX);
  assert.equal(shown[0].key, "launcher:k0");
});

test("Live is builds, landings, jobs and launches; All is every item; Needs you is no list of events", () => {
  const feed = readFeed("m", { items: ["question", "decision", "ask", "build", "landing", "job", "launch", "ended"]
    .map((kind, n) => item(kind, n, { kind })) });
  const items = feedItems([feed], NOW);
  assert.deepEqual(filtered(items, "live").map((one) => one.kind), ["build", "landing", "job", "launch"]);
  assert.equal(filtered(items, "all").length, 8);
  assert.deepEqual(filtered(items, "needs"), []);
  assert.equal(emptyWords("all"), "Nothing has happened in the last day.");
});

test("thirty items of one kind in one minute fold to one line, which unfolds", () => {
  const thirty = Array.from({ length: 30 }, (_, n) => ({ ...item(`j${n}`, 5), at: at(5, n) }));
  const feed = readFeed("launcher", { items: [...thirty, item("launch", 5, { kind: "launch" }), item("late", 1)] });
  const items = feedItems([feed], NOW);
  const lines = foldLines(items);
  assert.equal(lines.length, 3);
  assert.deepEqual(lines.map((line) => line.fold), [false, true, false]);
  assert.equal(lines[1].words, "30 jobs started");
  assert.equal(lines[1].items.length, 30);
  const open = foldLines(items, new Set([lines[1].key]));
  assert.equal(open.length, 32);
  // Words that differ are left out of the folded line; fewer than FOLD_FROM stay apart.
  const mixed = readFeed("m", { items: [item("a", 3, { words: "started" }), item("b", 3, { words: "queued" }),
                                        item("c", 3, { words: "held" })] });
  assert.equal(foldLines(feedItems([mixed], NOW))[0].words, "3 jobs");
  const few = readFeed("m", { items: Array.from({ length: FOLD_FROM - 1 }, (_, n) => item(`f${n}`, 3)) });
  assert.equal(foldLines(feedItems([few], NOW)).filter((line) => line.fold).length, 0);
  // Two modules' runs in one minute stay apart.
  const other = readFeed("rounds", { items: Array.from({ length: 3 }, (_, n) => item(`o${n}`, 5)) });
  const both = foldLines(feedItems([feed, other], NOW)).filter((line) => line.fold);
  assert.equal(both.length, 2);
});

test("what arrives over the drawn list is only what is newer and new", () => {
  const first = feedItems([readFeed("m", { items: [item("a", 5), item("b", 4)] })], NOW);
  const later = feedItems([readFeed("m", { items: [item("a", 5), item("b", 4), item("c", 1), item("old", 9)] })], NOW);
  assert.deepEqual(arrivals(first, later).map((one) => one.key), ["m:c"]);
  assert.deepEqual(arrivals([], later).length, 4);
});

test("the Waiting tile is blank until a sender reports, then the list's number, its parts and what wasn't read", () => {
  const empty = countOf([]);
  assert.equal(waitingTile(empty, false).count, null);
  assert.equal(waitingTile(empty, true).count, 0);
  assert.equal(waitingTile(empty, true).waits, false);
  const count = countOf([
    { key: "rounds", title: "Rounds", order: 1, page: null, tools: false, section: false, failed: false,
      report: readReport({ parts: [], needs: 20, items: [
        { key: "q1", title: "Q", words: "waits", noun: { one: "question", many: "questions" } },
        { key: "q2", title: "Q", words: "waits", noun: { one: "question", many: "questions" } }] }) },
    { key: "comms", title: "Comms", order: 2, page: null, tools: false, section: false, failed: true, report: null },
  ]);
  const tile = waitingTile(count, true);
  assert.deepEqual([tile.count, tile.words, tile.waits, tile.opens], [2, "2 questions · couldn't read Comms", true, "needs"]);
  assert.deepEqual(needsItems(count).map((one) => one.key), ["q1", "q2"]);
});

test("what a module sends later joins what it sent, a key replacing its item, and tiles only with a list", () => {
  const first = readFeed("m", { tiles: [{ key: "t", label: "Live", count: 1 }], items: [item("a", 5), item("b", 4)] });
  const later = mergeFeed(first, readFeed("m", { items: [item("b", 1, { title: "again" }), item("c", 2)] }));
  assert.deepEqual(feedItems([later], NOW).map((one) => [one.key, one.title]),
                   [["m:b", "again"], ["m:c", "job c"], ["m:a", "job a"]]);
  assert.equal(later.tile.count, 1);
  assert.equal(mergeFeed(later, readFeed("m", { tiles: [] })).tile, null);
  assert.equal(mergeFeed(null, first), first);
});
