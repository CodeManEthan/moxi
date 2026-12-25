import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import test from "node:test";

import {
  cacheState, cacheWords, clockOf, coldAt, isCold, lengthWords, NO_COST, NO_PRICE, parseClocks, resumeCell, resumeOf, timed,
} from "../src/cache-model.ts";

const NOW = 1_800_000_000;
const record = (extra = {}) => ({ session: "s-1", harness: "claude", kind: "warm", last_request: NOW - 240, ttl: 3600,
  warn_before: 300, seen_at: NOW - 10, stale_after: 120, code: null, ...extra });
const cases = [
  record(), record({ session: "s-2", kind: "cold", last_request: NOW - 7200 }), record({ session: "s-3", kind: "idle" }),
  record({ session: "s-4", ttl: null }), record({ session: "s-5", last_request: null }), record({ session: "s-6", warn_before: null }),
  record({ session: "s-7", stale_after: null }), record({ session: "s-8", kind: "unknown", ttl: null }),
];

test("the records are read by harness and session, and an errored value holds none", () => {
  const rows = parseClocks({ state: "up", now: NOW, clocks: [record(), { harness: "codex" }, "x"] });
  assert.deepEqual([...rows.keys()], ["claude/s-1"]);
  assert.equal(parseClocks({ state: "error", detail: "down" }).size, 0);
  assert.equal(parseClocks({ state: "up" }), null);
  assert.equal(parseClocks(null), null);
});

test("a timed record goes cold at its last request plus its lifetime", () => {
  assert.equal(coldAt(cases[0]), NOW - 240 + 3600);
  assert.equal(isCold(cases[0], NOW), false);
  assert.equal(isCold(cases[0], NOW + 3360), true);
  assert.equal(isCold(cases[1], NOW), true);
  for (const one of cases.slice(2)) assert.equal(timed(one), false, one.session);
});

test("the rules are cache's own, where its source sits beside usage's", async () => {
  const theirs = new URL("../../../cache/web/src/model.ts", import.meta.url);
  if (!existsSync(theirs)) return;
  const cache = await import(theirs.href);
  for (const now of [NOW - 3600, NOW, NOW + 3359, NOW + 3360, NOW + 7200]) {
    for (const one of cases) {
      const name = `${one.session} at ${now}`;
      assert.equal(timed(one), cache.timed(one), name);
      assert.equal(coldAt(one), cache.coldAt(one), name);
      assert.equal(isCold(one, now), cache.isCold(one, now), name);
    }
  }
});

test("a length is minutes below an hour, hours below two days, then days; warm rounds up, cold down", () => {
  assert.equal(lengthWords(3359, true), "56 m");
  assert.equal(lengthWords(10, true), "1 m");
  assert.equal(lengthWords(0, false), "0 m");
  assert.equal(lengthWords(9 * 3600 + 1800, false), "9 h");
  assert.equal(lengthWords(50 * 3600, false), "2 d");
});

test("the Cache cell: warm for the time left, cold for the time since; launcher's fact wins on a running launch", () => {
  assert.equal(cacheWords(cacheState(cases[0], null, NOW), NOW), "warm 56 m more");
  assert.equal(cacheWords(cacheState(cases[1], null, NOW), NOW), "cold 1 h");
  assert.equal(cacheWords(cacheState(record({ last_request: NOW - 36000 }), null, NOW), NOW), "cold 9 h");
  assert.equal(cacheState(cases[3], null, NOW), null);
  assert.equal(cacheState(null, null, NOW), null);
  const launch = { state: "cold", until: NOW - 600, estimated: false };
  assert.equal(cacheWords(cacheState(cases[0], launch, NOW), NOW), "cold 10 m");
  assert.equal(cacheWords(cacheState(null, { state: "warm", until: NOW + 900, estimated: true }, NOW), NOW),
               "warm 15 m more, est.");
  assert.equal(cacheWords(cacheState(null, { state: "cold", until: null, estimated: false }, NOW), NOW), "cold");
});

test("To resume: the resume's dollars once cold, no price with why, warm with no cost, nothing without a state", () => {
  const priced = resumeOf({ tokens: 404000, window: 1000000, resume: { dollars: 3.25, write: "1h", model: "opus", reason: null } });
  const unpriced = resumeOf({ tokens: 1, window: null, resume: { dollars: null, write: "5m", model: null, reason: "the newest request names no model" } });
  const cold = { cold: true, at: NOW - 60, estimated: false };
  assert.deepEqual(resumeCell(cold, priced), { text: "$3.25", title: "The context written again at the 1-hour cache-write price of opus" });
  assert.deepEqual(resumeCell(cold, unpriced), { text: NO_PRICE, title: "the newest request names no model" });
  assert.deepEqual(resumeCell({ cold: false, at: NOW + 60, estimated: false }, priced), { text: "no cost", title: null });
  assert.equal(NO_COST, "no cost");
  assert.equal(resumeCell(null, priced), null);
  assert.equal(resumeCell(cold, resumeOf({ tokens: 1, window: null })), null);
  assert.equal(resumeOf(null), null);
});

test("a session takes the record of its own harness and id, warm before its cold time and cold from it", () => {
  const records = parseClocks({ state: "up", clocks: [
    { session: "s1", harness: "claude", kind: "warm", last_request: 100, ttl: 3600, warn_before: 60, stale_after: 600 },
    { session: "s2", harness: "claude", kind: "unknown", last_request: null, ttl: null, warn_before: null, stale_after: null },
  ] });
  assert.deepEqual(cacheState(clockOf(records, "claude", "s1"), null, 200), { cold: false, at: 3700, estimated: false });
  assert.deepEqual(cacheState(clockOf(records, "claude", "s1"), null, 3700), { cold: true, at: 3700, estimated: false });
  assert.equal(cacheState(clockOf(records, "claude", "s2"), null, 200), null);
  assert.equal(clockOf(records, "codex", "s1"), null);
  assert.equal(clockOf(null, "claude", "s1"), null);
});
