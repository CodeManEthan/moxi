import assert from "node:assert/strict";
import test from "node:test";

import { buildStep, layoutPath, pathState, roundSteps, START } from "../src/path-model.ts";
import { splitRound } from "../src/row-model.ts";

const columns = [
  { id: "design", part: "round" },
  { id: "verify-design", part: "round" },
  { id: "docket", part: "round" },
  { id: "commission", part: "stage" },
  { id: "build", part: "stage" },
  { id: "check", part: "stage" },
  { id: "finish", part: "stage" },
  { id: "close", part: "end" },
];
const cell = (state, props) => ({ state, settled: state === "done", ...props });
const done = cell("done");
const line = (stage, after = [], { facts, ...props } = {}) => ({
  kind: "stage", stage, after, branch: stage ? `work-${stage.toLowerCase()}` : null,
  cells: columns.map(({ id }) => facts?.[id] ?? null), ...props,
});
const first = line(null, [], { kind: "round", facts: { design: done, "verify-design": done, docket: done, close: done } });
const round = (lines, props) => ({ name: "example/parent", lines: [first, ...lines], ...props });
const board = (rounds, props) => ({ rounds, columns, doing: [], closed: [], unreadable: [], ...props });
const builds = (one) => splitRound(one, columns).builds;
const layout = (one) => layoutPath(builds(one));
const keys = (path) => path.columns.map((column) => column.map((lane) => lane.key));
const wait = (kind, subject) => ({ kind, subject, reason: "wait", fix: null });

test("a long line has a lane in each column it skips, beside its builds", () => {
  const made = round([line("B1"), line("B2", ["B1"]), line("B3", ["B2"]), line("B4", ["B1", "B3"])]);
  const path = layout(made);
  assert.deepEqual(path.columns.map((column) => column.map((lane) => lane.kind)),
    [["build"], ["build"], ["build", "line"], ["build", "line"], ["build"]]);
  assert.deepEqual(path.lines.map(({ from, to }) => [from, to]),
    [[START, "B1"], ["B1", "B2"], ["B2", "B3"], ["B1", "B4"], ["B3", "B4"]]);
  assert.deepEqual(path.lines[3].via, ["B1:B4:2", "B1:B4:3"]);
});

test("the crossing sort keeps the earliest order that reaches zero crossings", () => {
  const made = round([line("B1"), line("B2"), line("B3", ["B2"]), line("B4", ["B1"])]);
  const path = layout(made);
  assert.deepEqual(keys(path), [[START], ["B1", "B2"], ["B4", "B3"]]);
  made.lines[1].cells[6] = done;
  made.lines[4].cells[3] = cell("failed");
  assert.deepEqual(layout(made), path);
});

test("a loop-closing line is drawn without placing a column and unknown stages are ignored", () => {
  const made = round([line("B1", ["B2"]), line("B2", ["B1"]), line("B3", ["B20"])]);
  const path = layout(made);
  assert.deepEqual(keys(path), [[START], ["B2", "B3"], ["B1"]]);
  assert.deepEqual(path.lines.map(({ from, to, loops }) => [from, to, loops]),
    [["B2", "B1", false], ["B1", "B2", true], [START, "B3", false]]);
});

test("a stage gets exactly the word and marks its board facts call for", () => {
  const mine = round([
    line("B1", [], { facts: { finish: done } }),
    line("B2", [], { facts: { commission: done } }),
    line("B3", [], { facts: { commission: done, check: cell("failed") } }),
    line("B4"),
    line("B5", ["B4"], { waits: [wait("after", "B4"), wait("question", "Q1")] }),
    line("B6", [], { needs: [{ need: "example/other:B1", state: "waiting" }] }),
    line("B7"),
    line("B8", [], { facts: { commission: done } }),
    line("B9", [], { needs: [{ need: "example/other:B1", state: "gone" }] }),
    line("B10", [], { facts: { commission: done } }),
  ], { on_hold: [{ stage: "B6" }, { stage: "B7" }] });
  const other = round([line("B1", [], { branch: "other-work" })], { name: "example/other" });
  const doing = [["B2", "running"], ["B3", "stuck"], ["B8", "ask"], ["B10", "parked"]]
    .map(([stage, place]) => ({ round: mine.name, stage, place, held_by: stage === "B8" ? ["Q2"] : [] }));
  const states = builds(mine).map((build) => pathState(build, mine, board([mine, other], { doing })));
  assert.deepEqual(states.map(({ state, stuck, marks }) => [state, stuck, marks]), [
    ["done", false, []],
    ["under way", false, []],
    ["started", true, []],
    ["next", false, []],
    ["later", false, ["needs you"]],
    ["later", false, ["other round", "parked"]],
    ["later", false, ["parked"]],
    ["started", false, ["needs you"]],
    ["later", false, ["needs you"]],
    ["started", false, ["parked"]],
  ]);
  assert.deepEqual(states[4].details, ["waits on work-b4 to land", "held by Q1"]);
  assert.deepEqual(states[5].details, ["waits for other-work in example/other"]);
  assert.deepEqual(states[7].details, ["held by Q2"]);
  assert.deepEqual(states[8].details, ["needs other-work in example/other, which will not finish"]);
  assert.equal(pathState(builds(mine)[1], mine, board([mine], { doing: null })).state, "started");
});

test("a child can be closed, dropped, running, stuck, unreadable or yet to open", () => {
  const child = "example/child";
  const parent = round([line("B1", [], { round: child }), line("B2", [], { round: "example/parent" })]);
  const [stage, loop] = builds(parent);
  const status = (boards, extras) => pathState(stage, parent, board([parent, ...boards], extras));
  const childRound = round([], { name: child });
  assert.equal(status([], { closed: [{ name: child, how: "closed" }] }).state, "done");
  const gone = status([], { closed: [{ name: child, how: "dropped" }] });
  assert.equal(gone.state, "later");
  assert.deepEqual(gone.marks, ["needs you", "other round"]);
  assert.equal(status([]).state, "next");
  assert.equal(status([childRound]).state, "started");
  assert.deepEqual(status([childRound]).marks, ["other round"]);
  assert.equal(status([childRound], { doing: [{ round: child, stage: null, place: "running" }] }).state, "under way");
  const stuck = { round: child, stage: "B1", place: "stuck" };
  assert.equal(status([childRound], { doing: [stuck] }).stuck, true);
  const running = { round: child, stage: "B2", place: "running" };
  assert.equal(status([childRound], { doing: [stuck, running] }).stuck, false);
  assert.match(status([], { unreadable: [{ name: child, reason: "missing log" }] }).details.join(" "), /missing log/);
  assert.equal(pathState(loop, parent, board([parent])).state, "started");
  const settled = round([line("B1", [], { facts: { finish: done } })], { name: child });
  assert.equal(status([settled]).state, "done");
});

test("a child round that has yet to open reads its plan even without a commission wait", () => {
  const made = round([
    line("B1"),
    line("B2", ["B1", "B20"], { round: "example/child" }),
  ]);
  const read = () => pathState(builds(made)[1], made, board([made]));
  assert.equal(read().state, "later");
  assert.deepEqual(read().marks, ["other round"]);
  assert.deepEqual(read().details, ["waits on work-b1 to land", "a round of its own, example/child"]);
  made.lines[1].cells[6] = done;
  assert.equal(read().state, "next");
});

test("record doors keep the round's own steps and the build's failure or current step", () => {
  const made = round([
    line("B1", [], { facts: { commission: done, build: cell("waiting", { here: true }), check: cell("failed") } }),
    line("B2", [], { facts: { commission: done, build: cell("owed") } }),
    line("B3", [], { facts: { commission: done, finish: done } }),
  ]);
  assert.deepEqual(roundSteps(made, columns).map((column) => column.id), ["design", "verify-design", "docket", "close"]);
  assert.deepEqual(builds(made).map(buildStep), ["check", "build", "finish"]);
});
