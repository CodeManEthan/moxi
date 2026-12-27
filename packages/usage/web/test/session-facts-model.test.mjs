import assert from "node:assert/strict";
import test from "node:test";

import { readFacts } from "../../../ui/web/src/home-model.ts";
import {
  claimOf, contextFigure, HOME_FACTS_EVENT, homeFacts, LABEL, markFigures, READ_EVERY_MS, RECENT_HOURS,
  SessionFactsReads, sessionsPath, TOP,
} from "../src/session-facts-model.ts";

const NOW = Date.parse("2026-12-24T19:00:00Z") / 1000;
const CLAUDE = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f";
const ROLLOUT = "019a2b3c-4d5e-7f60-8192-a3b4c5d6e7f8";

const MARKS = [{ mark: "1x", tokens: 120_000 }, { mark: "1.5x", tokens: 180_000 }, { mark: "2x", tokens: 240_000 }];
/** A row of `/api/sessions`, with `extra` laid over it. */
const row = (harness, id, extra = {}) => ({
  harness, session_id: id, name: null, folder: "/work/kestrel-web", started: NOW - 600, known: true,
  cwd: "/work/kestrel-web", project: null, models: ["claude-opus-5-6"], first_ts: NOW - 600, last_ts: NOW - 60,
  turns: 4, subagent_share: 0, context: { tokens: 82_000, window: 200_000, resume: null }, marks: MARKS,
  marks_reason: null, requests: 9, cost: 1.5, ...extra,
});
const report = (rows) => ({ since: NOW - 86_400, until: null, tz: "UTC", filters: [], rows, total: {}, index: {},
                            unpriced_models: [], rules: [], top: TOP, skip: 0, count: rows.length, more: 0 });

test("the read asks for the newest started sessions of the last day, at most 500", () => {
  assert.deepEqual([HOME_FACTS_EVENT, READ_EVERY_MS, RECENT_HOURS, TOP, LABEL],
                   ["moxi-home-facts", 60_000, 24, 500, "context"]);
  const url = new URL(sessionsPath(NOW), "http://usage.invalid/");
  assert.equal(url.pathname, "/api/sessions");
  assert.deepEqual(Object.fromEntries(url.searchParams),
                   { since: "2026-12-23T19:00:00.000Z", sort: "started", top: "500" });
});

test("a session's fact is its context over its window, its 1x mark the tick, keyed by its claim", () => {
  assert.deepEqual(homeFacts(report([row("claude", CLAUDE), row("codex", ROLLOUT, { marks: [] })])), { facts: [
    { key: `claude/${CLAUDE}`, figures: [{ label: "context", value: 82_000, max: 200_000, tick: 120_000 },
                                         { label: "context 1.5x", value: 180_000 }, { label: "context 2x", value: 240_000 }] },
    { key: `codex/${ROLLOUT}`, figures: [{ label: "context", value: 82_000, max: 200_000 }] },
  ] });
  assert.equal(claimOf(row("claude", CLAUDE)), `claude/${CLAUDE}`);
  assert.deepEqual(homeFacts(report([])), { facts: [] });
});

test("with no context, no tokens or no window, a session gets no fact, never a 0", () => {
  const unknown = {
    "no context": { context: null },
    "no window": { context: { tokens: 82_000, window: null, resume: null } },
    "a window of 0": { context: { tokens: 82_000, window: 0, resume: null } },
    "no tokens": { context: { tokens: null, window: 200_000, resume: null } },
  };
  for (const [why, extra] of Object.entries(unknown)) {
    assert.equal(contextFigure(row("claude", CLAUDE, extra)), null, why);
    assert.deepEqual(homeFacts(report([row("claude", CLAUDE, extra)])), { facts: [] }, why);
  }
  // A mark that isn't 1x is no tick.
  assert.equal("tick" in contextFigure(row("claude", CLAUDE, { marks: MARKS.slice(1) })), false);
});

test("the 1.5x and 2x marks follow the context as figures of their own, each only above 0 tokens", () => {
  // Three marks: the 1x one is the tick, the other two their own figures, as the session has them.
  assert.deepEqual(markFigures(row("claude", CLAUDE)),
                   [{ label: "context 1.5x", value: 180_000 }, { label: "context 2x", value: 240_000 }]);
  assert.deepEqual(homeFacts(report([row("claude", CLAUDE)])).facts[0].figures.map((f) => f.label),
                   ["context", "context 1.5x", "context 2x"]);
  // One mark: the 1x tick alone.
  const one = row("claude", CLAUDE, { marks: MARKS.slice(0, 1) });
  assert.deepEqual(homeFacts(report([one])).facts[0].figures,
                   [{ label: "context", value: 82_000, max: 200_000, tick: 120_000 }]);
  // No mark: the context alone, with no tick.
  assert.deepEqual(homeFacts(report([row("claude", CLAUDE, { marks: [] })])).facts[0].figures,
                   [{ label: "context", value: 82_000, max: 200_000 }]);
  // A mark of 0 tokens, or none known, gives no figure; the marks are the session's own, not
  // multiples of the 1x one.
  assert.deepEqual(markFigures(row("claude", CLAUDE, { marks: [{ mark: "1x", tokens: 100 }, { mark: "1.5x", tokens: 0 },
                                                               { mark: "2x", tokens: null }] })), []);
  assert.deepEqual(markFigures(row("claude", CLAUDE, { marks: [{ mark: "2x", tokens: 9 }] })),
                   [{ label: "context 2x", value: 9 }]);
  assert.deepEqual(markFigures(row("claude", CLAUDE, { marks: null })), []);
});

test("a row with no session id claims nothing, and a claim given twice keeps its first", () => {
  assert.equal(claimOf(row("claude", null)), null);
  const later = row("claude", CLAUDE, { cwd: "/work/other", context: { tokens: 1, window: 200_000, resume: null } });
  assert.deepEqual(homeFacts(report([row("claude", null), row("claude", CLAUDE), later])).facts.map((f) => f.figures[0].value),
                   [82_000]);
});

test("Home reads every fact usage sends as sent", () => {
  const sent = homeFacts(report([row("claude", CLAUDE), row("codex", ROLLOUT, { marks: [] })]));
  assert.deepEqual(readFacts(sent).map(({ key, figures }) => ({ key, figures: figures.map(
    ({ label, value, max, tick }) => ({ label, value, ...(max === null ? {} : { max }), ...(tick === null ? {} : { tick }) })) })),
  sent.facts);
  assert.equal(readFacts(homeFacts(null)), null);
});

/** Reads over `answers`, in order, with the timer and the reports it gave. */
function readsOver(answers) {
  let i = 0;
  const asked = [];
  const reports = [];
  const timer = { ms: null, call: null, stopped: 0 };
  const reads = new SessionFactsReads(async (path) => { asked.push(path); return answers[i++]; },
                                      (detail) => reports.push(detail), {
    repeat: (ms, call) => { timer.ms = ms; timer.call = call; return () => { timer.stopped += 1; }; },
    wait: async () => {}, clock: () => NOW,
  });
  return { reads, asked, reports, timer };
}

test("a failed, refused or gone read reports null, and the next good read puts the facts back", async () => {
  const ok = { status: 200, data: report([row("claude", CLAUDE)]) };
  for (const bad of [{ status: 500, data: null }, { status: 422, data: { error: "no" } }, { status: 404, data: null },
                     { status: 200, data: { rows: "none" } }]) {
    const { reads, reports, timer } = readsOver([ok, bad, ok]);
    await reads.start();
    assert.equal(timer.ms, READ_EVERY_MS);
    await reads.start();
    await reads.start();
    assert.deepEqual(reports, [homeFacts(ok.data), null, homeFacts(ok.data)], JSON.stringify(bad));
  }
});

test("it reports only when what it says changed, and nothing after close", async () => {
  const ok = { status: 200, data: report([row("claude", CLAUDE)]) };
  const { reads, asked, reports, timer } = readsOver([ok, ok, ok]);
  await reads.start();
  assert.equal(reads.running, true);
  await reads.start();
  assert.equal(reports.length, 1);
  assert.equal(asked[0], sessionsPath(NOW));
  reads.pause();
  assert.equal(reads.running, false);
  assert.equal(timer.stopped, 1);
  reads.close();
  await reads.start();
  assert.equal(asked.length, 2);
  assert.equal(reports.length, 1);
});
