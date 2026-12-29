import assert from "node:assert/strict";
import test from "node:test";

import {
  boardForProject, boxesOf, doneLine, keepOrder, PIN_KIND, sentenceOf, stallWords,
  walkClosedWords, walkItems,
} from "../src/boxes-model.ts";
import { designSettled, roundDone } from "../src/path-model.ts";

const COLUMNS = [
  { id: "design", label: "design", part: "round" }, { id: "verify-design", label: "verify", part: "round" },
  { id: "docket", label: "docket", part: "round" },
  { id: "commission", label: "commission", part: "stage" }, { id: "build", label: "build", part: "stage" },
  { id: "check", label: "check", part: "stage" }, { id: "finish", label: "finish", part: "stage" },
  { id: "ratify", label: "ratify", part: "end" }, { id: "retro", label: "retro", part: "end" },
  { id: "close", label: "close", part: "end" },
];

const cell = (state, more = {}) => ({ state, word: null, count: null, settled: state === "done" || state === "none",
                                      here: false, step_state: null, by: null, who: null, ...more });
const done = () => cell("done");
const cells = (map) => COLUMNS.map((column) => map[column.id] ?? null);
const landed = { commission: done(), build: done(), check: done(), finish: done() };
const openBuild = { commission: cell("owed") };

function line(stage, map, more = {}) {
  return { kind: stage ? "build" : "round", stage, branch: stage ? `${stage}-branch` : null, fold: null,
           phrase: [], cells: cells({ ...map }), workers: [], started_in: null, repo: "moxi", round: null,
           after: [], needs: [], waits: [], ...more };
}

function round(name, lines, more = {}) {
  const [project, slug] = name.split("/");
  return { name, project, slug: slug ?? name, description: null, flow: "full", standing: null, version: 1,
           step: null, counts: { open: 0, parked: 0 }, stalls: [], group: "moving", phrase: [], mine: 0,
           last_at: null, rev: "r", lines, folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } },
           started_in: null, on_hold: [], ...more };
}

const designDone = { design: done(), "verify-design": done() };

function board(rounds, more = {}) {
  return { today: "2026-12-27", home: null, read_at: "2026-12-27T00:00:00Z", state: "up", detail: null,
           columns: COLUMNS, waiting: { questions: [], decisions: [], waits: [], switches: [], parked: 0 },
           recent: [{ round: "keep", project: "keep", stage: "B1" }], rounds, closed: [], unreadable: [],
           notices: [], usual: {}, doing: [], ...more };
}

const doing = (roundName, stage) => ({ round: roundName, stage, place: "running", step: "building",
                                        since_at: null, last_at: null, failed: null, held_by: [] });

function row(view, name) {
  return view.rows.find((one) => one.name === name)
    ?? view.designingRows.find((one) => one.name === name)
    ?? view.doneRows.find((one) => one.name === name);
}

test("a round with a build left is a row, done boxes first, in path order", () => {
  const made = board([round("moxi/home", [
    line("B1", { ...designDone, ...landed }, { kind: "round", after: [] }),
    line("B2", openBuild, { after: ["B1"] }),
    line("B4", landed, { after: ["B3"] }),
    line("B3", openBuild, { after: ["B1"] }),
  ])]);
  const view = boxesOf(made, new Set());
  assert.deepEqual(view.rows.map((one) => one.name), ["moxi/home"]);
  assert.deepEqual(row(view, "moxi/home").boxes.map((one) => [one.stage, one.done]), [
    ["B1", true], ["B4", true], ["B2", false], ["B3", false],
  ]);
  assert.equal(row(view, "moxi/home").left, 2);
  assert.equal(row(view, "moxi/home").label, "home, 2 of 4 builds done, 2 left");
  assert.equal(view.sentence, "2 of 4 builds are done. 2 are left.");
});

test("the compact boxes follow the same crossing sort inside the done and left groups", () => {
  const name = "moxi/home";
  const made = round(name, [
    line("B1", { ...designDone, ...landed }, { kind: "round" }),
    line("B2", openBuild),
    line("B3", openBuild, { after: ["B2"] }),
    line("B4", openBuild, { after: ["B1"] }),
  ]);
  assert.deepEqual(row(boxesOf(board([made]), new Set()), name).boxes.map((box) => box.stage),
    ["B1", "B2", "B4", "B3"]);
  made.lines[2].cells = cells(landed);
  made.lines[3].cells = cells(landed);
  assert.deepEqual(row(boxesOf(board([made]), new Set()), name).boxes.map((box) => box.stage),
    ["B1", "B4", "B3", "B2"]);
});

test("a loop's closing line adds no column, and a dropped build still planned is empty", () => {
  const made = board([round("moxi/loop", [
    line("B1", openBuild, { kind: "round", after: ["B2"] }),
    line("B2", { ...landed, finish: cell("todo") }, { after: ["B1"] }),
  ])]);
  // B2's finish is not done, so the dropped-but-planned build is an empty box. B2 waits
  // on B1 and B1 waits on B2: the edge back to the build already being placed is dropped,
  // so one of them is column 1 and the other follows it.
  const boxes = row(boxesOf(made, new Set()), "moxi/loop").boxes;
  assert.deepEqual(boxes.map((one) => one.done), [false, false]);
  assert.deepEqual(boxes.map((one) => one.stage), ["B2", "B1"]);
});

test("a build that left the plan has no box", () => {
  const made = board([round("moxi/short", [line("B1", openBuild, { kind: "round" })])]);
  assert.equal(row(boxesOf(made, new Set()), "moxi/short").boxes.length, 1);
});

test("rows sort by fewest left, then most done, then the name", () => {
  const made = board([
    round("moxi/zeta", [line("B1", openBuild, { kind: "round" }), line("B2", openBuild), line("B3", landed)]),
    round("moxi/alpha", [line("B1", openBuild, { kind: "round" }), line("B2", landed), line("B3", landed)]),
    round("moxi/mid", [line("B1", openBuild, { kind: "round" }), line("B2", openBuild)]),
  ]);
  assert.deepEqual(boxesOf(made, new Set()).rows.map((one) => one.slug), ["alpha", "zeta", "mid"]);
});

test("a round with no build, and one whose builds are done while the design is unfinished, share a line", () => {
  const fresh = round("moxi/fresh", [line(null, { design: cell("owed") }, { kind: "round" })]);
  const again = round("moxi/again", [line("B1", { ...designDone, ...landed }, { kind: "round" })]);
  const made = board([fresh, again], { doing: [doing("moxi/again", null), doing("moxi/fresh", null)] });
  const view = boxesOf(made, new Set());
  assert.deepEqual(view.rows, []);
  assert.deepEqual(view.designing.map((one) => one.slug), ["again", "fresh"]);
  assert.equal(view.sentence, "1 of 1 build is done. 0 are left.");
});

test("rounds without planned builds add nothing unless they are stages", () => {
  const fresh = round("moxi/fresh", [line(null, { design: cell("owed") })]);
  const drafting = round("moxi/drafting", [line(null, { design: cell("owed") })]);
  const work = round("moxi/work", [
    line("B1", { ...designDone, ...landed }, { kind: "round" }),
    line("B2", openBuild),
  ]);
  const view = boxesOf(board([fresh, work, drafting]), new Set());
  assert.equal(view.rows[0].left, 1);
  assert.equal(view.sentence, "1 of 2 builds are done. 1 is left.");

  work.lines.push(line("B3", openBuild, { round: fresh.name }));
  assert.equal(sentenceOf(board([fresh, work, drafting])), "1 of 3 builds are done. 2 are left.");
});

test("before doing is served, an unsettled design cell keeps the round on the designing line", () => {
  const again = round("moxi/again", [line("B1", { design: cell("owed"), ...landed }, { kind: "round" })]);
  const made = board([again], { doing: null });
  assert.equal(designSettled(again, made), false);
  assert.deepEqual(boxesOf(made, new Set()).designing.map((one) => one.slug), ["again"]);
});

test("every build done and the design settled is the all-done line, and an opened name becomes a row there", () => {
  const settled = round("moxi/settled", [
    line("B1", { ...designDone, ...landed, retro: cell("todo"), close: cell("todo") }, { kind: "round" }),
  ], { description: "a settled round" });
  const quiet = round("moxi/quiet", [line("B1", { ...designDone, ...landed }, { kind: "round" })]);
  const made = board([settled, quiet], {
    waiting: { questions: [{ holder: "moxi/settled", id: "Q1", text: "Which?", at: null }],
               decisions: [], waits: [{ round: "moxi/settled", id: "W1", text: "fix it", stage: null,
                                       report: null, by: null, at: null }],
               switches: [{ round: "moxi/settled", id: "N1", key: null, what: "the export setting", how: null,
                            needs: null, stage: null, at: null, asks: null, once_done: null }],
               parked: 0 },
  });
  const shut = boxesOf(made, new Set());
  assert.equal(shut.doneCount, 2);
  assert.equal(shut.doneWaiting, 1);
  assert.equal(doneLine(shut.doneCount, shut.doneWaiting),
               "All done, not closed yet: 2, 1 of them waits for you.");
  assert.deepEqual(shut.doneNames.map((one) => one.slug), ["quiet", "settled"]);
  const open = boxesOf(made, new Set(["moxi/settled"]));
  assert.deepEqual(open.doneNames.map((one) => one.slug), ["quiet"]);
  assert.equal(open.doneCount, 2);
  assert.equal(open.doneWaiting, 1);
  const shown = row(open, "moxi/settled");
  assert.equal(shown.left, 0);
  assert.equal(shown.label, "settled, 1 of 1 build done, 0 left");
  assert.deepEqual(shown.notes.closeWaits, ["retro", "close", "a fix", "a switch"]);
  assert.deepEqual(shown.notes.off, ["the export setting"]);
});

test("zero rounds waiting drops the second count", () => {
  assert.equal(doneLine(4, 0), "All done, not closed yet: 4.");
  assert.equal(doneLine(4, 1), "All done, not closed yet: 4, 1 of them waits for you.");
});

test("a stage that is a round of its own is one box, done only when that round is done", () => {
  const childDone = round("moxi/child", [line("B1", { ...designDone, ...landed }, { kind: "round" })]);
  const childOpen = round("moxi/open-child", [line("B1", { ...designDone, ...openBuild }, { kind: "round" })]);
  const childFresh = round("moxi/fresh-child", [line(null, designDone, { kind: "round" })]);
  const childRedesign = round("moxi/redo", [line("B1", { ...designDone, ...landed }, { kind: "round" })]);
  const parent = round("moxi/parent", [
    line("B1", landed, { kind: "round" }),
    line("B2", openBuild, { round: "moxi/child" }),
    line("B3", openBuild, { round: "moxi/open-child" }),
    line("B4", openBuild, { round: "moxi/fresh-child" }),
    line("B5", openBuild, { round: "moxi/redo" }),
    line("B6", openBuild, { round: "moxi/closed-child" }),
    line("B7", openBuild, { round: "moxi/unread" }),
    line("B8", openBuild, { round: "moxi/missing" }),
  ]);
  const made = board([parent, childDone, childOpen, childFresh, childRedesign], {
    doing: [doing("moxi/redo", null)],
    closed: [{ name: "moxi/closed-child", project: "moxi", flow: null, ended_at: null, how: null }],
    unreadable: [{ name: "moxi/unread", reason: "the log broke", fix: "fix the log" }],
  });
  assert.equal(roundDone("moxi/child", made), true);
  assert.equal(roundDone("moxi/open-child", made), false);
  assert.equal(roundDone("moxi/fresh-child", made), false);
  assert.equal(roundDone("moxi/redo", made), false);
  assert.equal(roundDone("moxi/closed-child", made), true);
  assert.equal(roundDone("moxi/unread", made), false);
  assert.equal(roundDone("moxi/missing", made), false);
  const boxes = row(boxesOf(made, new Set()), "moxi/parent").boxes;
  assert.deepEqual(boxes.map((one) => [one.stage, one.done]), [
    ["B1", true], ["B2", true], ["B6", true],
    ["B3", false], ["B4", false], ["B5", false], ["B7", false], ["B8", false],
  ]);
});

test("two rounds that name each other are not done, and the sentence counts the mention once", () => {
  const first = round("moxi/a", [line("B1", openBuild, { kind: "round", round: "moxi/b" })]);
  const second = round("moxi/b", [line("B1", openBuild, { kind: "round", round: "moxi/a" })]);
  const made = board([first, second]);
  assert.equal(roundDone("moxi/a", made), false);
  assert.equal(roundDone("moxi/b", made), false);
  assert.equal(sentenceOf(made), "0 of 1 build is done. 1 is left.");
  assert.equal(row(boxesOf(made, new Set()), "moxi/a").boxes[0].done, false);
});

test("a child's builds count, and one left when they are done but the round is not", () => {
  const child = round("moxi/child", [line("B1", { ...landed }, { kind: "round" }), line("B2", landed)]);
  const parent = round("moxi/parent", [line("B1", openBuild, { kind: "round", round: "moxi/child" })]);
  const made = board([child, parent], { doing: [doing("moxi/child", null)] });
  // The child's two builds are done and its design is not, so the sentence counts them
  // plus one left, which is the parent's one empty box.
  assert.equal(sentenceOf(made), "2 of 3 builds are done. 1 is left.");
  assert.equal(row(boxesOf(made, new Set()), "moxi/parent").left, 1);
});

test("a child the project picker hides counts as one build, not its hidden builds", () => {
  const child = round("osprey/child", [line("B1", openBuild, { kind: "round" }), line("B2", openBuild)]);
  const parent = round("moxi/parent", [line("B1", openBuild, { kind: "round", round: "osprey/child" })]);
  const made = boardForProject(board([parent, child]), "moxi");
  assert.deepEqual(made.rounds.map((one) => one.name), ["moxi/parent"]);
  assert.equal(sentenceOf(made), "0 of 1 build is done. 1 is left.");
  assert.equal(made.recent.length, 1);
});

test("the same slug in two projects shows the project, and an unreadable round is not a plan row", () => {
  const made = board([
    round("moxi/nest", [line("B1", openBuild, { kind: "round" })]),
    round("osprey/nest", [line("B1", openBuild, { kind: "round" })]),
  ], { unreadable: [{ name: "moxi/broken", reason: "the log broke", fix: "fix the log" }] });
  const view = boxesOf(made, new Set());
  assert.deepEqual(view.rows.map((one) => one.label), [
    "moxi/nest, 0 of 1 build done, 1 left",
    "osprey/nest, 0 of 1 build done, 1 left",
  ]);
  assert.equal(view.unreadable[0].showProject, false);
  assert.equal(view.unreadable[0].reason, "the log broke");
});

test("every drawn row carries a pin of the round, keyed by its name and labelled as the row names it", () => {
  const settled = round("moxi/settled", [line("B1", { ...designDone, ...landed, close: cell("todo") }, { kind: "round" })]);
  const made = board([
    round("moxi/home", [line("B1", openBuild, { kind: "round" })]),
    round("moxi/nest", [line("B1", openBuild, { kind: "round" })]),
    round("osprey/nest", [line("B1", openBuild, { kind: "round" })]),
    round("moxi/later", []),
    settled,
  ], { unreadable: [{ name: "moxi/broken", reason: "the log broke", fix: "fix the log" }] });
  assert.equal(PIN_KIND, "round");
  const shut = boxesOf(made, new Set());
  assert.deepEqual(shut.rows.map((one) => one.pin), [
    { key: "moxi/home", label: "home" },
    { key: "moxi/nest", label: "moxi/nest" },
    { key: "osprey/nest", label: "osprey/nest" },
  ]);
  // A name on a shared line is no row, and a round that can't be read has no pin.
  assert.deepEqual([shut.designingRows, shut.doneRows], [[], []]);
  assert.equal("pin" in shut.designing[0], false);
  assert.equal("pin" in shut.unreadable[0], false);
  // Opened, each is a row of its line, with its pin.
  const open = boxesOf(made, new Set(["moxi/later", "moxi/settled"]));
  assert.deepEqual(open.designingRows.map((one) => one.pin), [{ key: "moxi/later", label: "later" }]);
  assert.deepEqual(open.doneRows.map((one) => one.pin), [{ key: "moxi/settled", label: "settled" }]);
});

test("an opened designing name leaves the line and becomes a row in its place", () => {
  const made = board([round("moxi/fresh", [line(null, { design: cell("owed") }, { kind: "round" })])],
                     { doing: [doing("moxi/fresh", null)] });
  const view = boxesOf(made, new Set(["moxi/fresh"]));
  assert.deepEqual(view.designing, []);
  assert.equal(view.designingRows[0].name, "moxi/fresh");
  assert.equal(view.designingRows[0].boxes.length, 0);
});

test("while something is open, a new round joins the kept order at the end", () => {
  const rows = [{ name: "b" }, { name: "a" }, { name: "c" }];
  assert.deepEqual(keepOrder(rows, ["a", "b"]).map((one) => one.name), ["a", "b", "c"]);
  assert.deepEqual(keepOrder(rows, null).map((one) => one.name), ["b", "a", "c"]);
});

test("the open part says what is parked, what nobody took, and what is still off", () => {
  const made = board([round("moxi/home", [line("B1", openBuild, { kind: "round" })], {
    on_hold: [{ stage: "B1", whose: "project", record: null, by: null, at: null, said: "project's mark, record comms:4" }],
    stalls: [{ name: "moxi/home", scope: "B1", step: "check", since: null, delivery: [
      { to: "owner-a", delivery: "error", owner: true, why: "socket broke", message_id: null }] }],
  })], { waiting: { questions: [], decisions: [], waits: [], parked: 0,
                   switches: [{ round: "moxi/home", id: "N2", key: "export", what: "the export setting",
                                how: "turn it on", needs: "operator", stage: "B1", at: null, asks: null,
                                once_done: null }] } });
  const notes = row(boxesOf(made, new Set()), "moxi/home").notes;
  assert.deepEqual(notes.holds, ["B1 parked (project's mark, record comms:4)"]);
  assert.deepEqual(notes.stalls, [{ key: "B1:check",
    text: "Nobody has taken the check of B1. Its lead was told: owner-a error (socket broke)." }]);
  assert.deepEqual(notes.off, ["the export setting"]);
  assert.deepEqual(notes.closeWaits, []);
  assert.equal(stallWords({ name: "moxi/plain", scope: "plain", step: "build", since: null, delivery: [] }),
               "Nobody has taken the build of plain.");
});

test("the walk follows the asks and leaves switches out", () => {
  const made = board([], { waiting: {
    questions: [{ holder: "moxi/a", id: "Q1", text: "a question", at: "2026-12-01T00:00:00Z" }],
    decisions: [{ holder: "moxi/a", id: "D1", text: "a decision", at: "2026-12-02T00:00:00Z" }],
    waits: [{ round: "moxi/a", id: "W1", text: "a job", stage: null, report: null, by: null, at: "2026-12-03T00:00:00Z" }],
    switches: [{ round: "moxi/a", id: "N1", key: null, what: "a switch", how: null, needs: null, stage: null,
                 at: "2026-12-01T00:00:00Z", asks: null, once_done: null }],
    parked: 0 } });
  // A question that holds no build follows the decisions. Switches are not in the walk.
  assert.deepEqual(walkItems(made).map((one) => one.kind), ["decision", "question", "wait"]);
  assert.equal(walkClosedWords(made), "The walk is no longer open");
  assert.equal(walkClosedWords(board([])), "Nothing waits on you; the walk is no longer open");
});

test("a question that holds a build comes before a decision in the walk", () => {
  const made = board([round("moxi/a", [line("B1", openBuild, { kind: "round", waits: [
    { kind: "question", subject: "Q9", reason: "held", fix: null }] })])], { waiting: {
    questions: [{ holder: "moxi/a", id: "Q9", text: "held", at: "2026-12-02T00:00:00Z" }],
    decisions: [{ holder: "moxi/a", id: "D1", text: "decide", at: "2026-12-01T00:00:00Z" }],
    waits: [], switches: [], parked: 0 } });
  assert.deepEqual(walkItems(made).map((one) => one.id), ["Q9", "D1"]);
  assert.equal(walkItems(made)[0].round, "moxi/a");
});
