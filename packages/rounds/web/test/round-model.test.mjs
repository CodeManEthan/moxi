import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import {
  firstOpened, foldFor, holdsOpened, nextApart, notOpenWords, questionLines,
} from "../src/round-model.ts";

const COLUMNS = [
  { id: "design", label: "design", part: "round" }, { id: "docket", label: "docket", part: "round" },
  { id: "commission", label: "commission", part: "stage" }, { id: "build", label: "build", part: "stage" },
  { id: "check", label: "check", part: "stage" }, { id: "finish", label: "finish", part: "stage" },
  { id: "close", label: "close", part: "end" },
];

const cell = (state, more = {}) => ({ state, word: null, count: null, settled: state === "done" || state === "none",
                                      here: false, step_state: null, by: null, who: null, ...more });
const line = (kind, stage, cells, more = {}) => ({ kind, stage, branch: stage ? `${stage}-branch` : null, fold: null,
                                                   phrase: [], cells, ...more });

function round(lines) {
  return {
    name: "kestrel/billing-export", project: "kestrel", slug: "billing-export", description: null, flow: "full",
    standing: null, version: 1, step: null, counts: { open: 0, parked: 0 }, group: "moving", phrase: [],
    mine: 0, last_at: null, rev: "r1", lines, folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } },
  };
}

function board(more = {}) {
  return {
    today: "2026-11-21", home: null, read_at: "2026-11-21T12:00:00Z", state: "up", detail: null, columns: COLUMNS,
    waiting: { questions: [], decisions: [], waits: [], parked: 0 },
    recent: [], rounds: [], closed: [], unreadable: [], ...more,
  };
}

const ROUND_LINE = line("round", "B1", [cell("done"), cell("done"), cell("done"), cell("done", { here: false }),
                                        cell("failed", { here: true }), cell("todo"), cell("todo")]);
const B2 = line("build", "B2", [null, null, cell("done"), cell("owed"), cell("todo"), cell("todo"), null]);
const B3 = line("stage", "B3", [null, null, cell("done"), cell("done"), cell("done"), cell("done"), null],
                { fold: "landed" });

test("placed with a stage, the block opens the step its line is at, else its first not settled, else its last", () => {
  const one = round([ROUND_LINE, B2, B3]);
  assert.deepEqual(firstOpened(one, COLUMNS, "B1"), { column: "check", stage: "B1" });
  assert.deepEqual(firstOpened(one, COLUMNS, "B2"), { column: "build", stage: "B2" });
  assert.deepEqual(firstOpened(one, COLUMNS, "B3"), { column: "finish", stage: "B3" });
  assert.equal(firstOpened(one, COLUMNS, "B9"), null);
  assert.equal(firstOpened(one, COLUMNS, null), null);
});

test("a stage folded away is unfolded so its line shows", () => {
  const one = round([ROUND_LINE, B2, B3]);
  assert.equal(foldFor(one, "B3"), "kestrel/billing-export|landed");
  assert.equal(foldFor(one, "B2"), null);
  assert.equal(foldFor(one, null), null);
});

test("a stage's step is open on its stage's line, any other on the round line", () => {
  const one = round([ROUND_LINE, B2]);
  assert.equal(holdsOpened(one, COLUMNS, 1, { column: "build", stage: "B2" }), true);
  assert.equal(holdsOpened(one, COLUMNS, 0, { column: "build", stage: "B2" }), false);
  assert.equal(holdsOpened(one, COLUMNS, 0, { column: "docket", stage: null }), true);
  assert.equal(holdsOpened(one, COLUMNS, 1, { column: "docket", stage: null }), false);
  assert.equal(holdsOpened(one, COLUMNS, 0, null), false);
});

test("the round's open questions are lines with what each holds", () => {
  const value = board({ waiting: { questions: [
    { holder: "kestrel/billing-export", id: "Q1", text: "Which name?", blocks: ["B1"], blocks_word: null },
    { holder: "kestrel/billing-export", id: "Q2", text: "Why?", blocks: [], blocks_word: "all" },
    { holder: "kestrel/ledger", id: "Q1", text: "Elsewhere", blocks: [], blocks_word: null },
  ], decisions: [], waits: [], parked: 0 } });
  assert.deepEqual(questionLines(value, "kestrel/billing-export"), [
    { id: "Q1", text: "Which name?", holds: "Holds B1" }, { id: "Q2", text: "Why?", holds: "Holds every stage" }]);
});

test("the next step's section is set apart to fold", () => {
  const facts = { head: null, rows: [], folds: [], wells: [] };
  const next = { head: "Next: build of B1, ready", rows: [], folds: [], wells: [] };
  assert.deepEqual(nextApart([facts, next]), { rest: [facts], next });
  assert.deepEqual(nextApart([facts]), { rest: [facts], next: null });
});

test("a round not open says how it ended, or that it is not open", () => {
  const value = board({ closed: [{ name: "kestrel/archive", project: "kestrel", flow: null,
                                   ended_at: "2026-11-20T20:00:00Z", how: "closed" }] });
  const clock = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  assert.equal(notOpenWords(value, "kestrel/archive", clock), "archive closed Nov 21.");
  assert.equal(notOpenWords(value, "kestrel/gone", clock), "gone is not an open round.");
});
