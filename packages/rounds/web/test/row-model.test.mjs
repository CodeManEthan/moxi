import assert from "node:assert/strict";
import test from "node:test";

import {
  CHILD, FAILED, HELD, IN_FLIGHT, isActive, LANDED, needWords, NEXT,
  splitRound, waitWords, WAITS,
} from "../src/row-model.ts";

const COLUMNS = [
  { id: "design", label: "design", part: "round" }, { id: "verify-design", label: "verify", part: "round" },
  { id: "docket", label: "docket", part: "round" },
  { id: "commission", label: "commission", part: "stage" }, { id: "build", label: "build", part: "stage" },
  { id: "check", label: "check", part: "stage" }, { id: "finish", label: "finish", part: "stage" },
  { id: "ratify", label: "ratify", part: "end" }, { id: "close", label: "close", part: "end" },
];

const cell = (state, more = {}) => ({ state, word: null, count: null, settled: state === "done" || state === "none",
                                      here: false, step_state: null, by: null, who: null, ...more });
const done = (at) => cell("done", { from_at: at, done_at: at });

/** A line of a stage: `cells` by column id; `round` cells added for a round line. */
function line(kind, stage, cells, more = {}) {
  return { kind, stage, branch: stage ? `${stage}-branch` : null, fold: null, phrase: [], workers: [],
           started_in: null, repo: "moxi", round: null, after: [], needs: [], waits: [],
           cells: COLUMNS.map((column) => cells[column.id] ?? null), ...more };
}

function round(lines, more = {}) {
  return { name: "moxi/a-round", project: "moxi", slug: "a-round", description: null, flow: "full",
           standing: "fold-first@v3", version: 3, step: null, counts: { open: 0, parked: 0 }, stalls: [],
           group: "moving", phrase: [], mine: 0, last_at: null, rev: "r", lines,
           folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } }, started_in: null,
           opened_at: "2026-12-01T10:00:00Z",
           versions: [{ n: 1, at: "2026-12-01T11:00:00Z" }, { n: 2, at: "2026-12-02T11:00:00Z" },
                      { n: 3, at: "2026-12-03T11:00:00Z" }],
           ...more };
}

const DESIGN = { design: done("2026-12-01T11:00:00Z"), "verify-design": done("2026-12-01T12:00:00Z"),
                 docket: cell("none") };
const landed = (at) => ({ commission: done(at), build: done(at), check: done(at), finish: done(at) });
const waitsOn = (...waits) => ({ commission: cell("waiting") , waits });
const wait = (kind, subject, reason = `rounds' words for ${kind}`) => ({ kind, subject, reason, fix: "moxi rounds next" });

function build(split, id) {
  return split.builds.find((one) => one.id === id);
}

// -- the split ----------------------------------------------------------------------------

test("a round splits into its design, its builds by id and its close", () => {
  const made = splitRound(round([
    line("round", "B2", { ...DESIGN, commission: done("2026-12-02T12:00:00Z"), build: cell("owed", { here: true }),
                          ratify: cell("todo"), close: cell("todo") }),
    line("stage", "B10", { commission: cell("owed") }, { fold: "more" }),
    line("stage", "B1", landed("2026-12-01T13:00:00Z"), { fold: "more" }),
  ]), COLUMNS);
  assert.deepEqual([...made.design.keys()], ["design", "verify-design", "docket"]);
  assert.deepEqual(made.builds.map((one) => one.id), ["B1", "B2", "B10"]);
  assert.deepEqual([...made.close.keys()], ["ratify", "close"]);
  assert.equal(build(made, "B2").here.column, "build");
  assert.deepEqual([...build(made, "B2").cells.keys()], ["commission", "build"]);
});

test("a fix round has no design step", () => {
  const made = round([line("round", "B1", { commission: cell("owed") })], { flow: "fix", version: null, versions: [] });
  assert.equal(splitRound(made, COLUMNS).design.size, 0);
});

test("a small round has a design cell and no verify cell", () => {
  const split = splitRound(round([line("round", "B1", { design: done("2026-12-01T11:00:00Z"),
                                                         commission: cell("owed") })], { flow: "small" }), COLUMNS);
  assert.equal(split.design.has("design"), true);
  assert.equal(split.design.has("verify-design"), false);
});

// -- the seven statuses -------------------------------------------------------------------

test("every build takes the first of the seven statuses that fits", () => {
  const split = splitRound(round([
    line("round", "B1", { ...DESIGN, ...landed("2026-12-01T13:00:00Z") }),
    line("build", "B2", { commission: done("2026-12-02T12:00:00Z"), build: done("2026-12-02T12:00:00Z"),
                          check: cell("failed", { here: false }), finish: cell("todo") }),
    line("build", "B3", { commission: done("2026-12-02T12:00:00Z"), build: cell("owed", { here: true }) }),
    line("stage", "B4", { commission: cell("child") }, { round: "moxi/a-child", repo: null,
                                                         waits: [wait("question", "Q5")] }),
    line("stage", "B5", { commission: cell("owed") }),
    line("stage", "B6", { commission: cell("waiting") }, { waits: [wait("after", "B3"), wait("question", "Q5")] }),
    line("stage", "B7", { commission: cell("waiting") }, { waits: [wait("verified", null)] }),
  ]), COLUMNS);
  assert.deepEqual(split.builds.map((one) => [one.id, one.status]), [
    ["B1", LANDED], ["B2", FAILED], ["B3", IN_FLIGHT], ["B4", CHILD], ["B5", NEXT], ["B6", HELD], ["B7", WAITS]]);
  assert.deepEqual(build(split, "B2").words, ["check failed"]);
  assert.equal(build(split, "B2").failed, "check");
  assert.deepEqual(build(split, "B4").words, ["built in moxi/a-child", "held by Q5"]);
  assert.deepEqual(build(split, "B5").words, ["next, ready to start"]);
  assert.deepEqual(build(split, "B6").words, ["held by Q5", "waits on B3 to land"]);
  assert.deepEqual(build(split, "B7").words, ["waits on the design: not verified, fold-first"]);
  assert.deepEqual(split.builds.filter(isActive).map((one) => one.id), ["B2", "B3"]);
});

const KINDS = [
  ["question", "Q5", "held by Q5", HELD],
  ["need-gone", "moxi/x:B7", "needs moxi/x B7, which will not finish", HELD],
  ["after", "B12", "waits on B12 to land", WAITS],
  ["need", "moxi/x:B7", "waits on moxi/x B7", WAITS],
  ["frozen", null, "waits on the design: no version frozen", WAITS],
  ["moved", null, "waits on the design: changed since it was frozen", WAITS],
  ["verified", null, "waits on the design: not verified, fold-first", WAITS],
  ["trace", "C12", "waits on the design: no row for C12", WAITS],
  ["repo", "B1", "waits on B1, this flow's one build in moxi", WAITS],
];

test("a verified wait reads the standing as served: the verdict word, or none before any verdict", () => {
  const verified = wait("verified", null);
  for (const [standing, words] of [["fold-first@v3", "waits on the design: not verified, fold-first"],
                                   ["publishable@v12", "waits on the design: not verified, publishable"],
                                   ["none", "waits on the design: not verified"],
                                   [null, "waits on the design: not verified"]]) {
    const made = round([line("stage", "B2", { commission: cell("waiting") }, { waits: [verified] })], { standing });
    assert.equal(waitWords(verified, made.lines[0], made), words);
  }
});

for (const [kind, subject, words, status] of KINDS) {
  test(`a ${kind} wait is worded by its kind and makes the build ${status}`, () => {
    const made = round([line("stage", "B2", { commission: cell("waiting") }, { waits: [wait(kind, subject)] })]);
    const [one] = splitRound(made, COLUMNS).builds;
    assert.equal(one.status, status);
    assert.deepEqual(one.words, [words]);
    assert.equal(waitWords(wait(kind, subject), one.line, made), words);
  });
}

test("a wait of a kind the row doesn't know, or of none, waits in rounds' own words", () => {
  const made = round([line("stage", "B2", { commission: cell("waiting") },
                           { waits: [wait("brand-new", "X", "a new reason"), wait(null, null, "no kind")] })]);
  const [one] = splitRound(made, COLUMNS).builds;
  assert.equal(one.status, WAITS);
  assert.deepEqual(one.words, ["a new reason", "no kind"]);
});

test("a build's needs are worded with how each reads", () => {
  const made = line("stage", "B2", {}, { needs: [{ need: "moxi/home-presets:B7", state: "waiting" },
                                                 { need: "moxi/home-presets:B8", state: "finished" },
                                                 { need: "moxi/home-presets:B9", state: "gone" }] });
  assert.deepEqual(needWords(made), ["needs moxi/home-presets B7", "needed moxi/home-presets B8, landed",
                                     "needs moxi/home-presets B9, which will not finish"]);
});
