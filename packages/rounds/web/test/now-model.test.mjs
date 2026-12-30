import assert from "node:assert/strict";
import test from "node:test";

import { duration } from "../../../ui/web/src/times.ts";

import { parseBoard } from "../src/feed.ts";
import { boardForProject } from "../src/boxes-model.ts";
import { openCount } from "../src/model.ts";
import {
  askButton, asksOf, buildName, holdsLine, nowCounts, runningOf, stepWords, stuckOf, stuckSentence, summaryParts, turnsOf,
  turnWhy, turnWords, alsoJob,
} from "../src/now-model.ts";

const COLUMNS = [
  { id: "design", label: "design", part: "round" }, { id: "verify-design", label: "verify", part: "round" },
  { id: "commission", label: "commission", part: "stage" }, { id: "build", label: "build", part: "stage" },
  { id: "check", label: "check", part: "stage" }, { id: "finish", label: "finish", part: "stage" },
  { id: "close", label: "close", part: "end" },
];
const NOW_ISO = "2026-12-26T12:00:00Z";
const LENGTHS = { now: Date.parse(NOW_ISO) / 1000, duration };

const cell = (state, more = {}) => ({ state, word: null, count: null, settled: state === "done", here: false, ...more });
const line = (stage, more = {}) => ({
  kind: stage ? "build" : "round", stage, branch: stage ? `${stage.toLowerCase()}-branch` : null, fold: null, phrase: [],
  cells: COLUMNS.map(() => cell("todo")), workers: [], started_in: null, ...more,
});
const round = (name, lines, more = {}) => ({
  name, project: name.split("/")[0], slug: name.split("/")[1], description: null, flow: "full", standing: null,
  version: 1, step: null, counts: { open: 1, parked: 0 }, stalls: [], group: "moving", phrase: [], mine: 0, last_at: null,
  rev: "1", lines, folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } }, started_in: null,
  ...more,
});
const doing = (roundName, stage, place, more = {}) => ({
  round: roundName, stage, place, step: "building", since_at: "2026-12-26T10:00:00Z", last_at: "2026-12-26T10:00:00Z",
  failed: null, held_by: [], ...more,
});

function board(more = {}) {
  return {
    today: "2026-12-26", home: null, read_at: NOW_ISO, state: "up", detail: null, columns: COLUMNS,
    waiting: { questions: [], decisions: [], waits: [], switches: [], parked: 0 },
    recent: [], rounds: [], closed: [], unreadable: [], notices: [], usual: {}, doing: [], ...more,
  };
}

test("the board keeps doing and switches as served, and doing is null until served", () => {
  const raw = { ...board(), doing: [doing("k/a", "B1", "running"), { round: "k/a" }, { round: "k/a", place: "stuck",
                                                                                         step: "to-fix" }],
                waiting: { questions: [], decisions: [], waits: [], parked: 0,
                           switches: [{ round: "k/a", id: "N1" }, { id: "N2" }] } };
  const parsed = parseBoard(raw);
  assert.equal(parsed.doing.length, 2);
  assert.deepEqual(parsed.doing[1].held_by, []);
  assert.deepEqual(parsed.waiting.switches.map((one) => one.id), ["N1"]);
  const { doing: _, ...older } = raw;
  assert.equal(parseBoard(older).doing, null);
});

test("each step in words; a design being built is being written", () => {
  const words = ["to-build", "building", "to-check", "checking", "to-fix", "fixing", "merging"]
    .map((step) => stepWords({ stage: "B1", step }));
  assert.deepEqual(words, ["waiting for a builder", "being built", "waiting for its check", "being checked",
                           "to be fixed", "being fixed", "waiting to be merged"]);
  assert.equal(stepWords({ stage: null, step: "building" }), "being written");
  assert.equal(stepWords({ stage: null, step: "checking" }), "being checked");
});

test("the running step keeps the served failure and its cause", () => {
  assert.equal(stepWords(doing("k/a", "B1", "running", { step: "to-fix", failed: "check" })),
    "to be fixed, check failed");
  assert.equal(stepWords(doing("k/a", "B2", "running", { step: "fixing", failed: "merge" })),
    "being fixed, sent back from the merge queue");
  assert.equal(stepWords(doing("k/a", "B3", "running")), "being built");
});

test("a build goes by its branch, a design by its words", () => {
  const value = board({ rounds: [round("k/a", [line(null), line("B1"), line("B2", { branch: null })])] });
  assert.equal(buildName(value, "k/a", "B1"), "b1-branch");
  assert.equal(buildName(value, "k/a", "B2"), "B2");
  assert.equal(buildName(value, "k/gone", "B3"), "B3");
  assert.equal(buildName(value, "k/a", null), "the design");
});

test("asks: questions that hold a build, decisions, other questions, jobs, switches, oldest first in each", () => {
  const value = board({
    rounds: [round("k/a", [line(null), line("B1", { waits: [{ kind: "question", subject: "Q2", reason: "", fix: null }] }),
                           line("B2")])],
    doing: [doing("k/a", "B2", "ask", { held_by: ["Q3"] })],
    waiting: {
      questions: [{ holder: "k/a", id: "Q1", text: "Free question?", at: "2026-12-20T00:00:00Z" },
                  { holder: "k/a", id: "Q2", text: "Holds B1?", at: "2026-12-25T00:00:00Z" },
                  { holder: "k/a", id: "Q3", text: "Holds B2?", at: "2026-12-24T00:00:00Z" }],
      decisions: [{ holder: "k/a", id: "B1.M1", text: "Accept?", at: "2026-12-26T00:00:00Z" },
                  { holder: "k/a", id: "B1.M2", text: "Not put", not_put: "lead's call" }],
      waits: [{ round: "k/a", id: "B2.J1", stage: "B2", text: "Restart the box", at: "2026-12-01T00:00:00Z" }],
      switches: [{ round: "k/a", id: "N4", key: "k:on", what: null, at: "2026-11-01T00:00:00Z" }],
      parked: 0,
    },
  });
  const asks = asksOf(value);
  assert.deepEqual(asks.map((one) => one.id), ["Q3", "Q2", "B1.M1", "Q1", "B2.J1", "N4"]);
  assert.deepEqual(asks[0].holds, ["b2-branch"]);
  assert.deepEqual(asks[1].holds, ["b1-branch"]);
  assert.equal(asks.at(-1).text, "k:on");
  assert.deepEqual(asks.map((one) => askButton(one.kind)), ["Answer", "Answer", "Decide", "Answer", "Open", "Open"]);
});

test("a question that holds a whole round holds every build while its design is open", () => {
  const value = board({ rounds: [round("k/a", [line(null)])], doing: [doing("k/a", null, "running")],
    waiting: { questions: [{ holder: "k/a", id: "Q1", text: "All?", blocks_word: "all" }], decisions: [], waits: [],
               switches: [], parked: 0 } });
  assert.deepEqual(asksOf(value)[0].holds, ["every build"]);
  assert.deepEqual(asksOf({ ...value, doing: [] })[0].holds, []);
});

test("what an ask holds, in words", () => {
  assert.equal(holdsLine([]), "");
  assert.equal(holdsLine(["phone-layout"]), "holds phone-layout");
  assert.equal(holdsLine(["a", "b"]), "holds a and b");
  assert.equal(holdsLine(["a", "b", "c", "d"]), "holds 4 builds");
});

test("stuck by the longest silence, running in the order served", () => {
  const list = [doing("k/a", "B1", "running"), doing("k/a", "B2", "stuck", { last_at: "2026-12-25T00:00:00Z" }),
                doing("k/b", null, "stuck", { last_at: "2026-12-20T00:00:00Z" }), doing("k/b", "B1", "parked"),
                doing("k/c", "B1", "running"), doing("k/c", "B2", "ask")];
  assert.deepEqual(stuckOf(list).map((one) => `${one.round}:${one.stage}`), ["k/b:null", "k/a:B2"]);
  assert.deepEqual(runningOf(list).map((one) => one.round), ["k/a", "k/c"]);
});

test("a stuck build's sentence by what sent it back, timed from last_at", () => {
  const last_at = "2026-12-26T00:00:00Z";
  assert.equal(stuckSentence({ failed: "check", last_at }, LENGTHS), "Its check failed 12h ago");
  assert.equal(stuckSentence({ failed: "merge", last_at }, LENGTHS), "It was sent back from the merge queue 12h ago");
  assert.equal(stuckSentence({ failed: null, last_at: "2026-12-21T12:00:00Z" }, LENGTHS), "Nothing has happened for 5d");
  assert.equal(stuckSentence({ failed: null, last_at: null }, LENGTHS), "Nothing has happened for 12 hours");
});

test("a job that names a stuck build without stopping it is said beside it", () => {
  const value = board({ waiting: { questions: [], decisions: [], switches: [], parked: 0,
    waits: [{ round: "k/a", id: "B1.J1", stage: "B1", text: "Look", at: null }] } });
  assert.equal(alsoJob(value, { round: "k/a", stage: "B1" }), true);
  assert.equal(alsoJob(value, { round: "k/a", stage: "B2" }), false);
  assert.equal(alsoJob(value, { round: "k/a", stage: null }), false);
});

test("waiting their turn: builds not started, less the parked, then the parked ones", () => {
  const started = COLUMNS.map((one) => cell(one.id === "commission" ? "done" : "todo"));
  const value = board({
    rounds: [
      round("k/a", [line(null), line("B1", { cells: started }), line("B2"),
                    line("B3", { waits: [{ kind: "after", subject: "B2", reason: "", fix: null }] }),
                    line("B4"), line("B5", { round: "k/child" })],
            { on_hold: [{ stage: "B4", whose: "stage", record: null, by: null, at: null, said: "" }] }),
      round("k/child", [line(null), line("B1")]),
    ],
    doing: [doing("k/a", "B1", "running"), doing("k/z", null, "parked")],
  });
  const turns = turnsOf(value);
  assert.deepEqual(turns.waiting.map((one) => `${one.round} ${one.name} ${one.why}`),
                   ["k/a b2-branch next", "k/a b3-branch after b2-branch", "k/child b1-branch next"]);
  assert.deepEqual(turns.parked.map((one) => one.name), ["b4-branch", "the design of z"]);
  assert.deepEqual(turnWords(turns), { waiting: "3 more are waiting their turn.", parked: "2 are parked." });
  assert.deepEqual(turnWords({ waiting: [turns.waiting[0]], parked: [] }),
                   { waiting: "1 more is waiting its turn.", parked: "" });
});

test("a child round counts once before its plan, by build after it, and never after closing", () => {
  const parent = round("k/parent", [line(null), line("B1", { round: "k/child" })]);
  const child = round("k/child", [line(null)]);
  const waiting = (...rounds) => turnsOf(board({ rounds: [parent, ...rounds] })).waiting.map((one) => one.round);
  assert.deepEqual(waiting(child), ["k/parent"]);
  assert.deepEqual(waiting({ ...child, lines: [line(null), line("B1"), line("B2")] }), ["k/child", "k/child"]);
  assert.deepEqual(turnsOf(board({ rounds: [parent], closed: [{ name: child.name }] })).waiting, []);
});

test("why a build waits its turn, from its commission's waits", () => {
  const prior = line("B2", { branch: "page-frame" });
  const why = (...waits) => {
    const build = line("B1", { repo: "k",
      waits: waits.map(([kind, subject, reason = "own words", fix = null]) => ({ kind, subject, reason, fix })) });
    return turnWhy(build, round("k/a", [line(null), build, prior]));
  };
  assert.equal(why(), "next");
  assert.equal(why(["question", "Q1"]), "waits on your answer");
  assert.equal(why(["after", "B2", "B1 waits for B2, which is not finished"]), "after page-frame");
  assert.equal(why(["after", "B3"]), "after B3");
  assert.equal(why(["repo", "B2", "B2 has an open or finished build in k", "move to a flow that verifies the design"]),
    "waits on page-frame, this flow's one build in k. Move to a flow that verifies the design.");
  assert.equal(why(["need-gone", "k/b:B1", "B1 needs k/b B1, which will not finish", "rule the need off"]),
    "needs k/b B1, which will not finish. Remove this need.");
  assert.equal(why(["need", "k/b:B1"]), "waits for another round");
  assert.equal(why(["moved", null]), "waits for its design");
  assert.equal(why(["odd", null]), "own words");
});

/** Two projects' rounds: kestrel with two asks, one stuck and two running; heron with one
 * ask, one running and one round that can't be read. */
function twoProjects(more = {}) {
  return board({
    rounds: [round("kestrel/a", [line(null), line("B1"), line("B2")]), round("kestrel/b", [line(null), line("B1")]),
             round("heron/c", [line(null), line("B1")])],
    unreadable: [{ name: "heron/d", why: "unreadable" }],
    waiting: { questions: [{ holder: "kestrel/a", id: "Q1", text: "Which?" }, { holder: "heron/c", id: "Q1", text: "Why?" }],
               decisions: [{ holder: "kestrel/b", id: "D1", text: "Pick" }], waits: [], switches: [], parked: 0 },
    doing: [doing("kestrel/a", "B1", "stuck"), doing("kestrel/a", "B2", "running"), doing("kestrel/b", "B1", "running"),
            doing("heron/c", "B1", "running")],
    ...more,
  });
}

const words = (parts) => parts.map((one) => `${one.n} ${one.words}`).join(" · ");

test("the summary line's counts are the lists' numbers, the open rounds first", () => {
  const whole = twoProjects();
  const counts = nowCounts(whole, false);
  assert.deepEqual(counts, { asks: asksOf(whole).length, stuck: stuckOf(whole.doing).length,
                             running: runningOf(whole.doing).length });
  assert.equal(words(summaryParts(whole, false)),
               `${openCount(whole)} open · 3 waiting on you · 1 stuck · 3 running`);
  assert.equal(openCount(whole), "4");
});

test("the summary line counts the picked project only, its unreadable rounds among the open", () => {
  const kestrel = boardForProject(twoProjects(), "kestrel");
  assert.equal(words(summaryParts(kestrel, false)), "2 open · 2 waiting on you · 1 stuck · 2 running");
  const heron = boardForProject(twoProjects(), "heron");
  assert.equal(words(summaryParts(heron, false)), "2 open · 1 waiting on you · 0 stuck · 1 running");
  assert.deepEqual(nowCounts(heron, false), { asks: 1, stuck: 0, running: 1 });
});

test("a list still being read is left out of the summary line, and so are the open rounds", () => {
  const unread = twoProjects({ doing: null });
  assert.deepEqual(nowCounts(unread, true), { asks: 3, stuck: null, running: null });
  assert.equal(words(summaryParts(unread, true)), "3 waiting on you");
  const none = twoProjects({ doing: null, waiting: { questions: [], decisions: [], waits: [], switches: [], parked: 0 } });
  assert.deepEqual(nowCounts(none, true), { asks: null, stuck: null, running: null });
  assert.deepEqual(summaryParts(none, true), []);
  assert.equal(words(summaryParts(none, false)), "4 open · 0 waiting on you");
});
