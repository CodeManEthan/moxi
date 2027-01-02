import assert from "node:assert/strict";
import test from "node:test";

import { duration, noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import {
  addressRoute, ageWord, arrange, cellTimes, lineAge, markWord, stepCell, timesSection, failedWords, onWords, partCode, cardView, cellLabel, chips, closedWords, foldsOf, footWords, readingWords, holdLines, holdOf, isOpenNow,
  currentWorker, headingWorker, isShown, itemsOf, itemView, lineWorker, linesShown, liveMotion, markAttributes,
  markKey, moreLabel, noLongerOpen,
  parseAddress, parseMarkKey, switchesOf, lineBreak, passageText, phoneWaiting, phraseParts, pointerPath, popoverWidth,
  recentMotion, recordQuery, revealing, roundSession, rulingQuery, seeWords, sessionRoute, sinceWords, sheetMarks,
  sheetQuestions,
  stepHead, stepSections, stripCard, stripKey, stripStep,
  landedUsage, landedWords, plannedWords, roundLanded, savedUsage, stageLanded, usageSection, timeWord, usageOf, usualWords, waitingCounts,
  walkFoot, walkStep,
} from "../src/model.ts";

/** The shared forms pinned to UTC and a 24-hour clock. */
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const NOW = Date.parse("2026-11-21T12:00:00Z") / 1000;
/** The shared formatter's forms, in UTC on a 24-hour clock, as the page passes them. */
const FORMS = { times: timesFor({ zone: "UTC", clock: "24-hour" }), duration };
const LENGTHS = { now: NOW, duration };

const COLUMNS = [
  { id: "design", label: "design", part: "round" }, { id: "verify-design", label: "verify", part: "round" },
  { id: "docket", label: "docket", part: "round" }, { id: "commission", label: "commission", part: "stage" },
  { id: "build", label: "build", part: "stage" }, { id: "check", label: "check", part: "stage" },
  { id: "verify-build", label: "verify", part: "stage" }, { id: "finish", label: "finish", part: "stage" },
  { id: "ratify", label: "ratify", part: "end" }, { id: "retro", label: "retro", part: "end" },
  { id: "close", label: "close", part: "end" },
];

const cell = (state, more = {}) => ({ state, word: null, count: null, settled: state === "done" || state === "none",
                                      here: false, step_state: null, by: null, who: null, ...more });
const line = (kind, stage, cells, more = {}) => ({ kind, stage, branch: stage ? `${stage}-branch` : null, fold: null,
                                                   phrase: [], cells, workers: [], started_in: null, ...more });
const stageCells = (states) => [null, null, null, ...states.map((one) => (one ? cell(one) : null)), null, null, null];

function round(name, group, more = {}) {
  const [project, slug] = name.split("/");
  return {
    name, project, slug, description: null, flow: "full", standing: null, version: 1,
    step: { step: "docket", stage: null, state: "ready" }, counts: { open: 0, parked: 0 },
    group, phrase: [], mine: 0, last_at: "2026-11-21T10:00:00Z", rev: "r1",
    lines: [line("round", "B1", [cell("done", { word: "v2" }), cell("done", { word: "pub" }),
                                 cell("yours", { count: 2, here: true }), ...stageCells(["waiting", "todo", "todo", "todo", "todo"]).slice(3, 8),
                                 cell("todo"), cell("todo"), cell("todo")])],
    folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } }, started_in: null, ...more,
  };
}

function board(more = {}) {
  return {
    today: "2026-11-21", home: "/home/u", read_at: "2026-11-21T12:00:00Z", state: "up", detail: null,
    columns: COLUMNS,
    waiting: { questions: [], decisions: [], waits: [], parked: 0 },
    recent: [], rounds: [], closed: [], unreadable: [], ...more,
  };
}

test("times: a clock time today, a date before, and ages in the shared form", () => {
  assert.equal(timeWord("2026-11-21T11:40:00Z", "2026-11-21", UTC), "11:40");
  assert.equal(timeWord("2026-11-03T08:52:00Z", "2026-11-21", UTC), "Nov 3 08:52");
  assert.equal(timeWord(null, "2026-11-21", UTC), "-");
  assert.equal(ageWord("2026-11-21T11:53:00Z", LENGTHS), "7m");
  assert.equal(ageWord(null, LENGTHS), "");
  assert.equal(ageWord("2026-11-21T11:00:00Z", { now: null, duration }), "");
});

test("shown times follow the shared zone and each clock", () => {
  for (const [clock, expected] of [["12-hour", "7:33 PM"], ["24-hour", "19:33"]]) {
    const shown = timeWord("2026-11-21T14:03:00Z", "2026-11-21",
                           timesFor({ zone: "Asia/Kolkata", clock }));
    assert.equal(shown, expected);
    noRawTimes(shown, clock);
  }
});

test("today stays today east of UTC+12", () => {
  for (const [zone, expected] of [["Pacific/Auckland", "16:00"], ["Pacific/Kiritimati", "17:00"]]) {
    const shown = timeWord("2026-12-01T03:00:00Z", "2026-12-01", timesFor({ zone, clock: "24-hour" }));
    assert.equal(shown, expected);
  }
});

test("a marker's accessible name says the step, stage, round and state", () => {
  const check = COLUMNS[5];
  assert.equal(cellLabel(check, "B1", "billing-export", cell("failed", { word: "red" })),
               "check of B1, billing-export: failed, red");
  assert.equal(cellLabel(COLUMNS[0], null, "ledger", cell("done", { word: "v8" })), "design, ledger: done, v8");
  assert.equal(cellLabel(COLUMNS[2], null, "ledger", cell("yours", { count: 3 })), "docket, ledger: waiting on you, 3");
  assert.equal(cellLabel(check, "B2", "ledger", cell("owed", { word: "owed", by: "builder", who: "builder-1" })),
               "check of B2, ledger: owed by builder (builder-1)");
  assert.equal(cellLabel(COLUMNS[1], null, "ledger", cell("none", { word: "skipped" })), "verify, ledger: skipped");
  assert.equal(cellLabel(COLUMNS[3], "B3", "ledger", cell("child", { word: "child" })),
               "commission of B3, ledger: built in a round of its own, child");
  assert.equal(cellLabel(COLUMNS[4], "B3", "ledger", cell("todo", { word: "not built" })),
               "build of B3, ledger: not reached yet, not built");
});

test("a mark's attributes: flags set or left off, the key with its stage, nothing for a null cell", () => {
  const made = markAttributes(COLUMNS[5], "B1", "ledger", cell("done", { word: "green", here: true }), { open: true });
  assert.deepEqual(made, { state: "done", word: "green", count: null, label: "check of B1, ledger: done, green",
                           key: "check|B1", settled: "", here: "", open: "", quiet: null, wide: null,
                           moving: null, stalled: null });
  assert.equal(markAttributes(COLUMNS[2], null, "ledger", cell("yours", { count: 4 })).count, "4");
  assert.equal(markAttributes(COLUMNS[2], null, "ledger", null).state, null);
  assert.equal(markKey("docket", null), "docket");
  assert.deepEqual(parseMarkKey("check|B1"), { column: "check", stage: "B1" });
  assert.deepEqual(parseMarkKey("close"), { column: "close", stage: null });
});

test("a phrase shows every part, and nothing owed when it has none", () => {
  const phrase = ["15 questions", "1 decision", "CI linux red on B13", "check owed (builder)"]
    .map((text) => ({ text, weight: "moves" }));
  assert.deepEqual(phraseParts(phrase), phrase);
  assert.deepEqual(phraseParts([]), [{ text: "nothing owed", code: "-", weight: "quiet" }]);
  assert.deepEqual(phraseParts([], { roundLine: false }), []);
});

test("a part shows its code, and its words only where it has no code", () => {
  assert.equal(partCode({ text: "21 questions", code: "21Q", weight: "yours" }), "21Q");
  assert.equal(partCode({ text: "check owed (builder)", code: "", weight: "moves" }), "check owed (builder)");
});

test("a name over forty characters breaks once, after the hyphen nearest its middle", () => {
  assert.deepEqual(lineBreak("billing-export"), ["billing-export"]);
  assert.deepEqual(lineBreak("a".repeat(40)), ["a".repeat(40)]);
  const long = "the-quarterly-billing-export-with-its-ledger-and-header-rows";
  assert.equal(long.length, 60);
  assert.deepEqual(lineBreak(long), ["the-quarterly-billing-export-", "with-its-ledger-and-header-rows"]);
  assert.equal(lineBreak(long).join(""), long);
  // With no hyphen there is nowhere to break: it stays whole on one line.
  assert.deepEqual(lineBreak("x".repeat(60)), ["x".repeat(60)]);
});

test("groups draw in order, none empty, unreadable rounds under stuck", () => {
  const value = board({ rounds: [round("kestrel/a", "moving"), round("kestrel/b", "yours"), round("kestrel/c", "wrapping")],
                        unreadable: [{ name: "kestrel/broken", reason: "its log can't be read", fix: null }] });
  const groups = arrange(value);
  assert.deepEqual(groups.map((one) => [one.label, one.rounds.map((r) => r.slug), one.unreadable.length]),
                   [["Your turn", ["b"], 0], ["Stuck or red", [], 1], ["Moving", ["a"], 0], ["Wrapping up", ["c"], 0]]);
  assert.deepEqual(chips(value).map((one) => one.label),
                   ["All", "Your turn 1", "Stuck 1", "Moving 1", "Wrapping up 1"]);
});

test("while a popover is open the groups and order hold; cells are the new value's", () => {
  const before = board({ rounds: [round("kestrel/a", "yours"), round("kestrel/b", "yours"), round("kestrel/c", "moving")] });
  const held = holdOf(arrange(before));
  const moved = round("kestrel/a", "moving", { rev: "r2" });
  const after = board({ rounds: [round("kestrel/b", "yours"), round("kestrel/d", "yours"), round("kestrel/c", "moving"), moved] });
  const groups = arrange(after, held);
  assert.deepEqual(groups.map((one) => [one.group, one.rounds.map((r) => r.slug)]),
                   [["yours", ["a", "b", "d"]], ["moving", ["c"]]]);
  assert.equal(groups[0].rounds[0].rev, "r2");
  const gone = arrange(board({ rounds: [round("kestrel/c", "moving")] }), held);
  assert.deepEqual(gone.map((one) => one.rounds.map((r) => r.slug)), [["c"]]);
  assert.deepEqual(arrange(after).map((one) => [one.group, one.rounds.map((r) => r.slug)]),
                   [["yours", ["b", "d"]], ["moving", ["c", "a"]]]);
});

test("filters hide lines, and revealing sets each one that hides a round to the value that shows it", () => {
  const a = round("kestrel/a", "stuck");
  assert.equal(isShown(a, "all", null), true);
  assert.equal(isShown(a, "yours", null), false);
  assert.equal(isShown(a, "stuck", "atlas"), false);
  assert.deepEqual(revealing(a, "yours", "atlas"), { filter: "all", project: null });
  assert.deepEqual(revealing(a, "stuck", "kestrel"), { filter: "stuck", project: "kestrel" });
  assert.deepEqual(revealing(a, "all", "atlas"), { filter: "all", project: null });
});

test("folds: +N for four or fewer, landed and not started for more, each unfolding its lines", () => {
  const more = round("kestrel/a", "moving", {
    folds: { more: 2, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } },
  });
  more.lines.push(line("stage", "B2", stageCells(["done", "done", "done", "done", "done"]), { fold: "more" }),
                  line("stage", "B3", stageCells(["todo", "todo", "todo", "todo", "todo"]), { fold: "more" }));
  assert.equal(linesShown(more, new Set()).length, 1);
  assert.equal(linesShown(more, new Set(["kestrel/a|more"])).length, 3);
  assert.deepEqual(moreLabel(more, new Set()), { text: "+2", label: "Show 2 other stages of a" });
  assert.equal(moreLabel(more, new Set(["kestrel/a|more"])).label, "Fold 2 other stages of a");
  assert.equal(moreLabel(round("kestrel/b", "moving"), new Set()), null);

  const busy = round("kestrel/busy", "moving", {
    folds: { more: 0, landed: 1, not_started: { n: 16, ready: 14, held: 0, child: 2 } },
  });
  busy.lines.push(line("stage", "B2", stageCells(["done", "done", "done", "done", "done"]), { fold: "landed" }));
  for (let n = 0; n < 16; n += 1) {
    busy.lines.push(line("stage", `B${n + 3}`, stageCells([n < 14 ? "owed" : "child", "todo", "todo", "todo", "todo"]),
                         { fold: "not-started" }));
  }
  const folds = foldsOf(busy, COLUMNS);
  assert.deepEqual(folds.map((one) => [one.fold, one.text, one.cells.length, one.more]),
                   [["landed", "1 build landed", 1, 0],
                    ["not-started", "16 stages not started: 14 ready to start, 2 built in child rounds", 14, 2]]);
  assert.equal(folds[1].cells[0].state, "owed");
  assert.equal(linesShown(busy, new Set(["kestrel/busy|landed"])).length, 2);
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-21T12:00:00Z");

test("a closed round's words: when it closed, and how when it wasn't a close", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.equal(closedWords({ name: "a/b", project: "a", flow: "full", ended_at: "2026-11-20T10:00:00Z", how: "closed" }, UTC),
               "closed Nov 20");
  assert.equal(closedWords({ name: "a/b", project: "a", flow: "full", ended_at: "2026-11-20T10:00:00Z", how: "dropped" }, UTC),
               "closed Nov 20, dropped");
});

function waitingBoard() {
  return board({
    rounds: [round("kestrel/b", "yours"), round("kestrel/a", "yours")],
    waiting: {
      questions: [{ holder: "kestrel/a", id: "Q1", text: "Which?" }, { holder: "kestrel/b", id: "Q3", text: "Where?" },
                  { holder: "kestrel", id: "Q9", text: "Project?" }, { holder: "kestrel/a", id: "Q2", text: "Why?" }],
      decisions: [{ holder: "kestrel/a", id: "B1.M1", text: "kept" }],
      waits: [{ round: "kestrel/b", id: "B1.W1", stage: "B1", text: "restart", report: null, by: null, at: null }],
      parked: 2,
    },
  });
}

test("the walk's order: rounds in the board's order, each its questions, decisions, jobs; then the project's", () => {
  const items = itemsOf(waitingBoard());
  assert.deepEqual(items.map((one) => `${one.kind}:${one.holder}:${one.id}`), [
    "question:kestrel/b:Q3", "wait:kestrel/b:B1.W1",
    "question:kestrel/a:Q1", "question:kestrel/a:Q2", "decision:kestrel/a:B1.M1",
    "question:kestrel:Q9",
  ]);
  assert.deepEqual(items.map((one) => one.round), [
    "kestrel/b", "kestrel/b", "kestrel/a", "kestrel/a", "kestrel/a", null,
  ]);
  assert.deepEqual(itemsOf(waitingBoard(), ["kestrel/a", "kestrel/b"]).map((one) => one.id).slice(0, 2), ["Q1", "Q2"]);
  assert.equal(walkFoot(0, 38), "1 of 38");
  assert.equal(walkStep(0, -1, 7), 0);
  assert.equal(walkStep(5, 1, 7), 6);
  assert.equal(walkStep(6, 1, 7), 6);
});

test("the waiting line counts each kind, leaving out a kind with none", () => {
  assert.deepEqual(waitingCounts(waitingBoard()), [
    { n: "4", words: "questions in 3 rounds" }, { n: "1", words: "decision" }, { n: "1", words: "job" },
  ]);
  assert.deepEqual(waitingCounts(board()), []);
  assert.equal(phoneWaiting(waitingBoard()), "6 wait on you in 3 rounds");
  assert.equal(phoneWaiting(board()), "Nothing waits on you.");
});

test("a decision not put to the operator is neither walked nor counted", () => {
  const made = waitingBoard();
  made.waiting.decisions.push({ holder: "kestrel/a", id: "B1.M2", text: "skipped", not_put: "ratify is off" });
  assert.deepEqual(itemsOf(made).filter((one) => one.kind === "decision").map((one) => one.id), ["B1.M1"]);
  assert.deepEqual(waitingCounts(made)[1], { n: "1", words: "decision" });
});

test("addresses both ways, each segment encoded", () => {
  const cases = [
    [{ kind: "round", round: "kestrel/billing-export" }, "round/kestrel/billing-export"],
    [{ kind: "card", round: "kestrel/billing-export" }, "card/kestrel/billing-export"],
    [{ kind: "switch", round: "kestrel/billing-export", switch: "N19" }, "switch/kestrel/billing-export/N19"],
    [{ kind: "step", round: "kestrel/a", column: "check", stage: "B1" }, "step/kestrel/a/check/B1"],
    [{ kind: "step", round: "kestrel/a", column: "design", stage: null }, "step/kestrel/a/design"],
    [{ kind: "question", holder: "kestrel/a", id: "Q2" }, "question/kestrel/a/Q2"],
    [{ kind: "wait", holder: "kestrel/a", id: "B2.M1" }, "wait/kestrel/a/B2.M1"],
    [{ kind: "question", holder: "kestrel", id: "Q9" }, "question/kestrel/-/Q9"],
    [{ kind: "ruling", holder: "kestrel/a b", id: "C1" }, "ruling/kestrel/a%20b/C1"],
    [{ kind: "ruling", holder: "kestrel", id: "S2" }, "ruling/kestrel/-/S2"],
    [{ kind: "walk", item: null }, "walk"],
    [{ kind: "walk", item: { kind: "decision", holder: "kestrel/a", id: "B1.M1" } }, "walk/decision/kestrel/a/B1.M1"],
    [{ kind: "key" }, "key"],
  ];
  for (const [address, route] of cases) {
    assert.equal(addressRoute(address), route);
    assert.deepEqual(parseAddress(route), address, route);
  }
  assert.equal(addressRoute(null), "");
  for (const bad of ["", "nothing", "round/kestrel", "round/kestrel/-", "step/kestrel/a", "question/kestrel/a",
                     "walk/round/kestrel/a", "walk/nothing", "walk/ruling/kestrel/a/C1", "key/x", "round/%E0%A4%A"]) {
    assert.equal(parseAddress(bad), null, bad);
  }
  // A ruling's older `shown/` address opens the same view.
  assert.deepEqual(parseAddress("shown/kestrel/a/C1"), { kind: "ruling", holder: "kestrel/a", id: "C1" });
});

test("an address's record query, and what the foot says when it is no longer open", () => {
  assert.equal(recordQuery({ kind: "step", round: "kestrel/a", column: "check", stage: "B1" }),
               "api/record?what=step&round=kestrel%2Fa&column=check&stage=B1");
  assert.equal(recordQuery({ kind: "round", round: "kestrel/a" }), null);
  assert.equal(recordQuery({ kind: "card", round: "kestrel/a" }), "api/record?what=card&round=kestrel%2Fa");
  assert.equal(recordQuery({ kind: "switch", round: "kestrel/a", switch: "N1" }), "api/record?what=card&round=kestrel%2Fa");
  assert.equal(recordQuery({ kind: "question", holder: "kestrel", id: "Q9" }), "api/record?what=question&round=kestrel&id=Q9");
  assert.equal(recordQuery({ kind: "key" }), null);
  assert.equal(rulingQuery("kestrel/billing-export", "C3"), "api/record?what=ruling&round=kestrel%2Fbilling-export&id=C3");
  assert.equal(rulingQuery("kestrel", "S2"), "api/record?what=ruling&round=kestrel&id=S2");
  // A ruling's address reads the same record its correction does.
  assert.equal(recordQuery({ kind: "ruling", holder: "kestrel/a", id: "C3" }), rulingQuery("kestrel/a", "C3"));
  assert.equal(noLongerOpen({ kind: "ruling", holder: "kestrel/a", id: "C3" }), "Ruling C3 of kestrel/a is no longer open");
  assert.equal(noLongerOpen({ kind: "step", round: "kestrel/a", column: "check", stage: "B1" }),
               "check of B1 on kestrel/a is no longer open");
  assert.equal(noLongerOpen({ kind: "question", holder: "kestrel/a", id: "Q2" }), "Question Q2 of kestrel/a is no longer open");
  assert.equal(noLongerOpen({ kind: "round", round: "kestrel/a" }), "kestrel/a is no longer open");
  assert.equal(noLongerOpen({ kind: "card", round: "kestrel/a" }), "The card of kestrel/a is no longer open");
  const value = waitingBoard();
  assert.equal(isOpenNow({ kind: "question", holder: "kestrel/a", id: "Q2" }, value), true);
  assert.equal(isOpenNow({ kind: "question", holder: "kestrel/a", id: "Q7" }, value), false);
  assert.equal(isOpenNow({ kind: "round", round: "kestrel/gone" }, value), false);
  assert.equal(isOpenNow({ kind: "walk", item: null }, board()), false);
  // A ruling is on no list of what waits: its address opens, and its record says if it is there.
  assert.equal(isOpenNow({ kind: "ruling", holder: "kestrel/a", id: "C9" }, board()), true);
});

test("a former Key address is closed and has a foot line", () => {
  const address = parseAddress("key/");
  assert.deepEqual(address, { kind: "key" });
  assert.equal(isOpenNow(address, waitingBoard()), false);
  assert.equal(noLongerOpen(address), "The key is no longer open");
});

test("a step record's sections in order, with CI red first and green folded", () => {
  const record = {
    round: "kestrel/a", column: "check", stage: "B1", state: "failed", word: "red",
    facts: [{ key: "builder", value: "builder-1" }, { key: "worktree", value: "/home/u/w/a" },
            { key: "commissioned", value: "2026-11-21T11:40:00Z" }],
    ci: { commit: "0123456789ab", at: "2026-11-21T11:00:00Z", reading: "red",
          jobs: [{ name: "lint", reading: "green" },
                 { name: "linux", reading: "red", url: "https://github.com/o/r/actions/runs/446/job/135" },
                 { name: "mac", reading: "pending" }] },
    runs: [{ step: "check.local", exit_code: 0, duration_s: 12, commit: "0123456789ab", at: "2026-11-21T09:00:00Z",
             output: null },
           { step: "check", exit_code: 1, duration_s: 29.4, commit: "0123456789ab", at: "2026-11-21T11:00:00Z",
             output: "/home/u/.cache/check-1.log" },
           { step: "check", exit_code: 0, duration_s: 31, commit: "0123456789ab", at: "2026-11-21T10:00:00Z",
             output: null, lane: "far" }],
    verdicts: [], findings: null, drift: null, gates: null, decisions: null, items: [], settled: [], close: [], fixes: [],
    next: { state: "ready", by: "builder", who: "builder-1", waits: [{ reason: "CI is red", fix: "push a fix" }],
            then: ["moxi rounds check kestrel/a B1"], reads: [], write: null, questions: [] },
    events: [1, 2, 3, 4, 5, 6].map((n) => ({ n, at: "2026-11-21T10:0" + n + ":00Z", by: "lead", type: "check.ran", words: "check ran", of: `B1 #${n}` })),
  };
  record.started_in = { harness: "claude", session: "lead-1", agent: null, known: true, at: "2026-11-21T08:00:00Z" };
  record.workers = [
    { role: "builder", harness: "claude", session: "lead-1", agent: "agent-1", known: true,
      at: "2026-11-21T08:01:00Z", ended: null },
    { role: "checker", harness: "codex", session: "host-1", agent: "thread-1", known: true,
      at: "2026-11-21T08:02:00Z", ended: { why: "moved", at: "2026-11-21T09:00:00Z" } },
  ];
  const ctx = { today: "2026-11-21", home: "/home/u", now: NOW, clock: UTC, ...FORMS, hasSessions: true };
  const sections = stepSections(record, ctx);
  assert.deepEqual(sections.map((one) => one.head),
                   ["Started in", "Worked on in", null, "CI at 0123456, read 11:00: red", "Checks run", "Next: check of B1, ready, owed by builder (builder-1)",
                    "What happened"]);
  assert.equal(sections[0].rows[0][0].session, "claude/lead-1");
  assert.equal(sections[1].rows[0][1].session, "claude/lead-1/agent-1");
  assert.equal(sections[1].rows[1].map((one) => one.text).join(""), "checker codex/thread-1; ended: moved");
  const plain = stepSections(record, { ...ctx, hasSessions: false });
  assert.equal(plain[0].rows[0][0].session, undefined);
  assert.equal(plain[1].rows[0][1].session, undefined);
  assert.equal(sections[2].rows[1][1].text, "~/w/a");
  assert.equal(sections[2].rows[2][1].text, "11:40");
  assert.deepEqual(sections[3].rows.map((row) => row.map((one) => one.text).join("")),
                   ["red linux  run 446 job 135", "pending mac"]);
  assert.deepEqual(sections[3].folds.map((one) => one.label), ["1 green job"]);
  assert.equal(sections[4].rows[0].map((one) => one.text).join(""), "check failed (exit 1) in <1m at 0123456, 11:00");
  assert.equal(sections[4].rows[1][0].text, "~/.cache/check-1.log");
  assert.equal(sections[4].rows[2].map((one) => one.text).join(""), "check passed in <1m at 0123456 on lane far, 10:00");
  assert.deepEqual(sections[4].folds.map((one) => [one.label, one.rows.length]), [["1 earlier run", 1]]);
  assert.deepEqual(sections[5].wells, ["moxi rounds check kestrel/a B1"]);
  assert.equal(sections[6].rows.length, 4);
  assert.equal(sections[6].rows[0][1].text, "check ran B1 #3");
  assert.deepEqual(sections[6].folds.map((one) => [one.label, one.rows.length]), [["All 6 events", 2]]);
  assert.deepEqual(stepHead(record, cell("failed", { word: "red" })), { title: "check of B1", sub: "kestrel/a, failed, red" });
});

test("the drift section shows the paths both changed and the ignored ones, and no ignored row with none", () => {
  const ctx = { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS };
  const drift = { why: "the target changed 1 path the build changes", owed: true, moved: 2,
                  meeting: ["README"], shared: [], ignored: ["docs/ledger.tsv"] };
  const [owed] = stepSections({ round: "kestrel/a", column: "verify-build", stage: "B1", drift }, ctx);
  assert.equal(owed.head, "Drift: a re-check is owed");
  assert.deepEqual(owed.rows.map((row) => row.map((one) => one.text).join("")),
                   ["the target changed 1 path the build changes", "The target moved 2 commits.",
                    "Both changed: README", "Ignored: docs/ledger.tsv"]);
  const [apart] = stepSections({ round: "kestrel/a", column: "verify-build", stage: "B1",
                                 drift: { ...drift, why: null, owed: false, meeting: [], ignored: [] } }, ctx);
  assert.equal(apart.head, "Drift");
  assert.deepEqual(apart.rows.map((row) => row.map((one) => one.text).join("")), ["The target moved 2 commits."]);
});

test("pending CI jobs fold past three; findings open first by severity; docket items open their own popover", () => {
  const jobs = [1, 2, 3, 4].map((n) => ({ name: `j${n}`, reading: "pending" }));
  const ctx = { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS, kindOf: (_r, id) => (id.startsWith("Q") ? "question" : "decision") };
  const [ci] = stepSections({ round: "kestrel/a", column: "check", stage: "B1", ci: { commit: null, at: null, reading: "pending", jobs } }, ctx);
  assert.deepEqual(ci.folds.map((one) => one.label), ["4 jobs pending"]);
  const [findings] = stepSections({ round: "kestrel/a", findings: { rest: 2, open: [
    { id: "F2", severity: "minor", text: "small" }, { id: "F1", severity: "blocker", text: "big" }] } }, ctx);
  assert.equal(findings.head, "2 open findings");
  assert.deepEqual(findings.rows.map((row) => row[0].text.trim()), ["F1", "F2", "and 2 not open"]);
  const [items] = stepSections({ round: "kestrel/a", column: "docket", items: ["Q1", "B1.M1"] }, ctx);
  assert.deepEqual(items.rows.map((row) => row[0].open), [{ kind: "question", holder: "kestrel/a", id: "Q1" },
                                                         { kind: "decision", holder: "kestrel/a", id: "B1.M1" }]);
});

test("a question's popover: holds and age, its options, its passage and the command", () => {
  const view = itemView({
    what: "question", answer: "moxi rounds rule kestrel/a Q2 --chose K --record PTR", passage: "1. Compare with main.",
    item: { holder: "kestrel/a", id: "Q2", text: "Keep landing?", blocks: ["B1"], at: "2026-11-21T01:00:00Z",
            from: "file:versions/design-v3.md#Q2", options: [{ key: "a", text: "keep" }, { key: "b", text: "pause" }] },
  }, { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS });
  assert.deepEqual(view, {
    title: "Question Q2", sub: "a", text: "Keep landing?", lines: ["Holds B1; asked 11h ago."],
    options: [{ key: "a", text: "keep" }, { key: "b", text: "pause" }],
    passage: { from: "From versions/design-v3.md", text: "1. Compare with main." }, see: "",
    answer: "moxi rounds rule kestrel/a Q2 --chose K --record PTR",
  });
  assert.equal(pointerPath("file:versions/design-v1.md#Q1"), "versions/design-v1.md");
});

test("a question's popover says the reply not yet paired and the rulings made since", () => {
  const view = itemView({
    what: "question", answer: "x",
    item: { holder: "kestrel/a", id: "Q2", text: "Keep landing?", blocks: ["B1"], at: "2026-11-21T01:00:00Z",
            replied: { record: "comms:12" },
            since: { count: 5, newest: [{ holder: "kestrel/a", id: "C9", text: "t" },
                                        { holder: "kestrel/a", id: "C8", text: "t" },
                                        { holder: "kestrel", id: "S4", text: "t" }] } },
  }, { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS });
  assert.deepEqual(view.lines, ["Holds B1; asked 11h ago.", "You replied (comms:12); not yet paired.",
                                "Ruled since it was asked: a C9, C8, kestrel S4 (and 2 more)."]);
  assert.equal(sinceWords({ count: 0, newest: [] }), "");
});

test("a question's popover gives its references apart, to be drawn after the origin", () => {
  const view = itemView({
    what: "question", answer: "x", passage: "1. Compare with main.",
    item: { holder: "kestrel/a", id: "Q2", text: "Keep landing?", blocks: ["B1"], at: "2026-11-21T01:00:00Z",
            from: "file:design.md#landing", replied: { record: "comms:12" },
            see: ["file:design.md#rule", "comms:41", "0a1b2c3d@2026-01-02T03:04Z"] },
  }, { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS });
  assert.deepEqual(view.lines, ["Holds B1; asked 11h ago.", "You replied (comms:12); not yet paired."]);
  assert.equal(view.see, "See: file:design.md#rule, comms:41, 0a1b2c3d@2026-01-02T03:04Z.");
  assert.equal(view.passage?.from, "From design.md");
  assert.equal(seeWords([]), "");
  assert.equal(seeWords(undefined), "");
});

test("a decision's, a job's and a ruling's popover words", () => {
  const ctx = { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS };
  const decision = itemView({ what: "decision", answer: "x", item: { holder: "kestrel/a", id: "B1.M1", text: "kept",
                                                                     from: "verify-1.md", by: "checker", forecloses: true } }, ctx);
  assert.equal(decision.title, "Decision B1.M1");
  assert.deepEqual(decision.lines, ["A decision the build made that its design didn't, for you to accept or reject.",
                                    "From verify-1.md, found by checker.", "It closes off a capability."]);
  const job = itemView({ what: "wait", answer: "x", item: { round: "kestrel/a", id: "B1.W1", text: "restart",
                                                            by: "B1 build checker", report: "build/v1.md", at: null } }, ctx);
  assert.deepEqual([job.title, job.sub, job.lines], ["Job B1.W1", "a", ["Asked by B1 build checker in build/v1.md.",
                                                                       "It holds the round's close."]]);
  const one = { id: "C1", text: "ruled", record: "abc@2026", actor: "lead", at: "2026-11-21T09:00:00Z",
                said: "yes, both", answers: { id: "P1", text: "Both?", chose: null, line: null } };
  const ruling = itemView({ what: "ruling", holder: "kestrel", ruling: one, replaced_by: null }, ctx);
  assert.deepEqual([ruling.title, ruling.sub, ruling.text, ruling.lines],
                   ["Ruling C1", "kestrel, the project", "ruled",
                    ["Said: yes, both", "Answers P1: Both?", "Recorded abc@2026.", "Ruled 09:00."]]);
  const replaced = itemView({ what: "ruling", holder: "kestrel/a", ruling: one,
                              replaced_by: { ...one, id: "C4", text: "ruled again",
                                             said: "replacement words,\nin two lines",
                                             answers: { id: "Q4", text: "Which form?", chose: "new",
                                                        line: "the new form" } } }, ctx);
  assert.deepEqual([replaced.title, replaced.sub, replaced.lines.slice(-4)],
                   ["Ruling C1", "a", ["Replaced by C4: ruled again",
                                          "Said: replacement words,\nin two lines",
                                          "Answers Q4: Which form?", "Chose new: the new form"]]);
});

test("a round's card, open and closed", () => {
  const ctx = { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS };
  const open = cardView({ name: "kestrel/a", project: "kestrel", description: "a thing", flow: "full", opened: null,
                          standing: "none", stages: { finished: 1, building: 1, not_started: 2 }, rulings: 3,
                          newest_rulings: [{ id: "C3", text: "keep it", at: "2026-11-21T09:00:00Z" }],
                          phrase: [{ text: "2 questions", weight: "yours" }, { text: "check owed", weight: "moves" }],
                          ended: null, ends: [], events: [] }, ctx);
  assert.equal(open.title, "a");
  assert.deepEqual(open.sections.map((one) => one.head), [null, null, "Where it is", "Newest rulings"]);
  assert.equal(open.sections[2].rows[0].map((one) => one.text).join(""), "2 questions, check owed");
  // Each of the newest rulings opens its own view, which offers its correction.
  const [ruling] = open.sections[3].rows;
  assert.deepEqual(ruling[0], { text: "C3", tone: "strong", open: { kind: "ruling", holder: "kestrel/a", id: "C3" } });
  assert.equal(ruling.slice(1).map((one) => one.text).join(""), "keep it 09:00");
  const closed = cardView({ name: "kestrel/b", project: "kestrel", ended: { how: "closed", at: "2026-11-20T09:00:00Z" },
                            ends: [{ stage: "B1", how: "landed" }, { stage: "B2", how: "dropped" }] }, ctx);
  assert.equal(closed.sections[1].head, "Ended Nov 20 09:00, closed");
  assert.deepEqual(closed.sections[1].rows.map((row) => row.map((one) => one.text).join("")), ["B1 landed", "B2 dropped"]);
  const facts = (card) => card.sections[1].rows.map((row) => row.map((one) => one.text).join(""));
  assert.ok(!facts(open).some((one) => one.startsWith("left at finish")));
  const left = cardView({ name: "kestrel/c", project: "kestrel", description: "c", kept: 2, rulings: 0 }, ctx);
  assert.ok(facts(left).includes("left at finish 2 (moxi rounds show lists each)"));
});

test("a round's card prints each newest ruling with the operator's words and what it answers", () => {
  const ctx = { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS };
  const card = cardView({ name: "kestrel/a", project: "kestrel", rulings: 3, newest_rulings: [
    { id: "C3", text: "Times follow the settings in prose.", at: "2026-11-21T09:00:00Z",
      said: "prose yes,\nparsed rows no", answers: { id: "Q2", text: "Do times follow the settings?", chose: null, line: null } },
    { id: "C2", text: "new", at: "2026-11-21T08:00:00Z", said: null,
      answers: { id: "Q1", text: "Which name?", chose: "new", line: "the new name" } },
    { id: "C1", text: "Exports keep a header row.", at: "2026-11-21T07:00:00Z", said: null, answers: null },
  ] }, ctx);
  const rulings = card.sections.find((one) => one.head === "Newest rulings");
  assert.deepEqual(rulings.rows.map((row) => row.map((one) => one.text)), [
    ["C3", "Times follow the settings in prose.", " 09:00"],
    ["Said: prose yes,\nparsed rows no"], ["Answers Q2: Do times follow the settings?"],
    ["C2", "new", " 08:00"], ["Answers Q1: Which name?"], ["Chose new: the new name"],
    ["C1", "Exports keep a header row.", " 07:00"],
  ]);
  assert.deepEqual([rulings.rows[0][0].open, rulings.rows[3][0].open, rulings.rows[6][0].open], [
    { kind: "ruling", holder: "kestrel/a", id: "C3" },
    { kind: "ruling", holder: "kestrel/a", id: "C2" },
    { kind: "ruling", holder: "kestrel/a", id: "C1" },
  ]);
  assert.deepEqual(rulings.rows[1], [{ text: "Said: prose yes,\nparsed rows no", tone: "dim", keepsBreaks: true }]);
});

test("a strip card: its words and the step it opens", () => {
  const entry = { round: "kestrel/a", project: "kestrel", stage: "B2", build: 7, closed: false, act_at: "2026-11-21T09:00:00Z",
                  act: "CI green", builder: "builder-1", branch: "b2", steps: ["commission", "build", "check", "verify-build", "finish"],
                  cells: [cell("done"), cell("done"), cell("done", { word: "green" }), cell("owed"), cell("waiting")] };
  assert.deepEqual(stripCard(entry, LENGTHS), { slug: "a", stage: "B2", age: "3h", on: "", label: "a B2, 3h ago" });
  const on = { ...entry, on: { step: "verify-build", state: "ready" } };
  assert.deepEqual(stripCard(on, LENGTHS), { slug: "a", stage: "B2", age: "3h", on: "verify owed", label: "a B2, verify owed, 3h ago" });
  assert.equal(stripStep(entry), "verify-build");
  assert.equal(stripStep({ ...entry, cells: entry.cells.map(() => cell("done")) }), "finish");
});

test("a strip card says the step its build is on, never its last act", () => {
  assert.equal(onWords({ step: "check", state: "ready" }), "check owed");
  assert.equal(onWords({ step: "verify-build", state: "waiting" }), "verify waits");
  assert.equal(onWords({ step: "finish", state: "not-due" }), "finish not due");
  assert.equal(onWords({ step: "landed", state: "done" }), "landed");
  assert.equal(onWords({ step: "dropped", state: "done" }), "dropped");
  assert.equal(onWords({ step: "staging", state: "ready" }), "staging owed");
  assert.equal(onWords(undefined), "");
});

test("a strip card says a failed or sent-back step in place of the step its build is on", () => {
  const steps = ["commission", "build", "check", "verify-build", "finish"];
  const entry = (cells, on) => ({ round: "kestrel/a", project: "kestrel", stage: "B2", build: 7, closed: false,
                                  act_at: "2026-11-21T09:00:00Z", act: "check failed", builder: null, branch: "b2",
                                  steps, cells, on });
  const failed = entry([cell("done"), cell("done"), cell("failed", { word: "failed" }), cell("waiting"), cell("waiting")],
                       { step: "check", state: "ready" });
  assert.equal(failedWords(failed), "check failed");
  assert.deepEqual(stripCard(failed, LENGTHS), { slug: "a", stage: "B2", age: "3h", on: "check failed",
                                             label: "a B2, check failed, 3h ago" });
  const red = entry([cell("done"), cell("done"), cell("failed", { word: "red" }), cell("waiting"), cell("waiting")],
                    { step: "check", state: "ready" });
  assert.equal(stripCard(red, LENGTHS).on, "CI red");
  const back = entry([cell("done"), cell("owed"), cell("waiting"), cell("failed", { word: "back" }), cell("waiting")],
                     { step: "build", state: "ready" });
  assert.equal(stripCard(back, LENGTHS).on, "sent back");
  // The first failed step in the stage's order is the one said.
  const both = entry([cell("done"), cell("done"), cell("failed", { word: "red" }), cell("failed", { word: "back" }),
                      cell("waiting")], { step: "check", state: "ready" });
  assert.equal(failedWords(both), "CI red");
  // A step of the user's flow that failed reads as its own name.
  const own = { ...entry([cell("done"), cell("failed", { word: "failed" })], { step: "lint", state: "ready" }),
                steps: ["build", "lint"] };
  assert.equal(failedWords(own), "lint failed");
  // Nothing failed, or the build has ended: the card reads the step as before.
  const owed = entry([cell("done"), cell("done"), cell("owed"), cell("waiting"), cell("waiting")],
                     { step: "check", state: "ready" });
  assert.equal(failedWords(owed), null);
  assert.equal(stripCard(owed, LENGTHS).on, "check owed");
  const landed = { ...red, on: { step: "landed", state: "done" } };
  assert.equal(stripCard(landed, LENGTHS).on, "landed");
});

test("a strip card is known by its build, not by where it sits in the strip", () => {
  const card = (round, stage, build) => ({ round, project: "kestrel", stage, build, closed: false, act_at: null, act: "commissioned",
                                           builder: null, branch: null, steps: [], cells: [] });
  const before = [card("kestrel/a", "B1", 4), card("kestrel/a", "B2", 9)];
  const after = [card("kestrel/b", "B1", 2), ...before];
  assert.deepEqual(after.map(stripKey).slice(1), before.map(stripKey));
  assert.equal(new Set(after.map(stripKey)).size, 3);
  // A stage commissioned again after a drop is a second build: its own card.
  assert.notEqual(stripKey(card("kestrel/a", "B2", 9)), stripKey(card("kestrel/a", "B2", 12)));
});

test("the foot: when it was read, the parked questions, and a failed read after a good one", () => {
  const at = Date.parse("2026-11-21T11:40:00Z") / 1000;
  assert.deepEqual(footWords(waitingBoard(), at, null, "2026-11-21", UTC), ["Read 11:40", "2 parked questions"]);
  assert.deepEqual(footWords(board(), at, "no answer from the shell", "2026-11-21", UTC),
                   ["Read 11:40; the last read failed: no answer from the shell"]);
  assert.deepEqual(footWords(null, null, null, "2026-11-21", UTC), []);
  assert.deepEqual(footWords(board(), at, null, "2026-11-21", UTC, true), ["Read 11:40, reading again"]);
});

test("the one line while the first board is read", () => {
  assert.equal(readingWords({ done: 120, of: 222 }), "Reading 120 of 222 rounds");
  assert.equal(readingWords({ done: 0, of: 1 }), "Reading 0 of 1 round");
  assert.equal(readingWords({ done: 216, of: 217 }), "Reading 216 of 217 rounds");
  assert.equal(readingWords({ done: 217, of: 217 }), "Read 217 rounds, putting the page together");
  assert.equal(readingWords({ done: 1, of: 1 }), "Read 1 round, putting the page together");
  // Before the server has counted the rounds, nothing is read yet.
  assert.equal(readingWords({ done: 0, of: 0 }), "Reading 0 of 0 rounds");
});

test("a question's or a decision's popover is wide, any other's is not", () => {
  assert.equal(popoverWidth({ kind: "question", holder: "a/b", id: "Q1" }), 560);
  assert.equal(popoverWidth({ kind: "step", round: "a/b", column: "check", stage: null }), 460);
});

test("workers link by their recorded session and agent", () => {
  assert.equal(sessionRoute({ harness: "claude", session: "s1", agent: "a1", known: true }), "claude/s1/a1");
  assert.equal(sessionRoute({ harness: "codex", session: "host", agent: "thread", known: true }), "codex/thread");
  assert.equal(sessionRoute({ harness: "opencode", session: "host", agent: "child", known: true }), "opencode/child");
  assert.equal(sessionRoute({ harness: "codex", session: "host", agent: null, known: true }), "codex/host");
  assert.equal(sessionRoute({ harness: "claude", session: "s1", agent: null, known: false }), "claude/s1");
  assert.equal(sessionRoute({ harness: null, session: null, agent: null, known: false }), null);
});

test("moving and stalled read only the owing role's known current worker", () => {
  const worker = (more = {}) => ({ role: "builder", harness: "codex", session: "host", agent: "thread", known: true,
                                   at: null, ended: null, ...more });
  const session = (more = {}) => ({ harness: "codex", session_id: "host", facts: { turn_open: false },
    agents: { complete: true, entries: [{ id: "thread", kind: "teammate", state: "running", final: false }] },
    read_error: null, ...more });
  assert.equal(liveMotion(worker(), [session()]), "moving");
  assert.equal(liveMotion(worker(), [session({ agents: { complete: true,
    entries: [{ id: "thread", kind: "teammate", state: "idle", final: false }] } })]), "stalled");
  assert.equal(liveMotion(worker(), [session({ agents: { complete: true,
    entries: [{ id: "thread", kind: "teammate", state: "running", final: true }] } })]), "stalled");
  assert.equal(liveMotion(worker(), [session({ agents: { complete: true, entries: [] } })]), "stalled");
  assert.equal(liveMotion(worker(), [session({ agents: { complete: false, entries: [] } })]), null);
  assert.equal(liveMotion(worker(), []), null);
  assert.equal(liveMotion(worker(), [session({ session_id: "other" })]), null);
  assert.equal(liveMotion(worker(), [session({ read_error: "watch-only" })]), null);
  assert.equal(liveMotion(worker({ known: false }), [session()]), null);
  assert.equal(liveMotion(worker({ ended: { why: "moved", at: null } }), [session()]), "moving");
  assert.equal(currentWorker([worker({ ended: { why: "moved", at: null } })], "builder"), null);
  assert.equal(headingWorker([worker({ ended: { why: "moved", at: null } })]).session, "host");

  const main = worker({ agent: null });
  assert.equal(liveMotion(main, [session({ facts: { turn_open: true } })]), "moving");
  assert.equal(liveMotion(main, [session({ agents: { complete: true, entries: [] } })]), "stalled");
  assert.equal(liveMotion(main, [session({ agents: { complete: true,
    entries: [{ id: "sh-1", kind: "shell", state: "running", final: false }] } })]), null);
  assert.equal(liveMotion(main, [session({ read_error: "watch-only", facts: { turn_open: true } })]), null);
  assert.equal(liveMotion({ ...main, harness: "claude" }, [{ ...session(), harness: "claude",
    facts: { turn_open: false }, agents: { complete: true, entries: [] } }]), null);

  const owed = line("build", "B1", stageCells(["done", "done", "owed", "todo", "todo"]), {
    workers: [worker()],
  });
  owed.cells[5] = cell("owed", { here: true, by: "builder" });
  assert.equal(liveMotion(lineWorker(owed, COLUMNS), [session()]), "moving");
  const otherRole = line("build", "B1", stageCells(["done", "done", "owed", "todo", "todo"]), {
    workers: [worker({ role: "checker" })],
  });
  otherRole.cells[5] = cell("owed", { here: true, by: "builder" });
  assert.equal(liveMotion(lineWorker(otherRole, COLUMNS), [session()]), null);
  const notOwed = line("build", "B1", stageCells(["done", "done", "failed", "todo", "todo"]), {
    workers: [worker()],
  });
  notOwed.cells[5] = cell("failed", { here: true, by: "builder" });
  assert.equal(liveMotion(lineWorker(notOwed, COLUMNS), [session()]), null);
  const waiting = line("build", "B1", stageCells(["done", "done", "waiting", "todo", "todo"]), {
    workers: [worker()],
  });
  waiting.cells[5] = cell("waiting", { here: true, by: "builder" });
  assert.equal(liveMotion(lineWorker(waiting, COLUMNS), [session()]), null);

  const recent = (more = {}) => ({ round: "k/a", project: "k", stage: "B1", build: 1, closed: false,
    act_at: null, act: "claimed", on: { step: "check", state: "ready" }, builder: null, branch: null,
    workers: [worker()], steps: ["commission", "build", "check"],
    cells: [cell("done"), cell("done"), cell("owed", { by: "builder" })], ...more });
  assert.equal(recentMotion(recent(), [session()]), "moving");
  assert.equal(recentMotion(recent({ workers: [worker({ role: "checker" })] }), [session()]), null);
  assert.equal(recentMotion(recent({ cells: [cell("done"), cell("done"), cell("waiting", { by: "builder" })] }), [session()]), null);
});

test("a round links to its live lead, then its newest build's start", () => {
  const one = round("kestrel/a", "moving", { lead: { name: "kestrel-lead", from: "round" },
    started_in: { harness: "codex", session: "starter", agent: null, known: true, at: "2026-11-21T10:00:00Z" } });
  one.lines[0].started_in = one.started_in;
  assert.deepEqual(roundSession(one, [{ qualified: "kestrel-lead", live: true, harness: "claude", session: "lead" }]),
                   { route: "claude/lead", title: "kestrel-lead's live session" });
  assert.deepEqual(roundSession(one, []), { route: "codex/starter", title: "the session that started B1" });
});

test("the phone sheet: one vertical rail, here only at the round's step, and its questions as text", () => {
  const one = round("kestrel/a", "yours");
  one.lines.push(line("build", "B2", stageCells(["done", "owed", null, "todo", "todo"])));
  const marks = sheetMarks(one, COLUMNS);
  assert.deepEqual(marks.map((m) => m.attributes.label.split(":")[0]), [
    "design", "verify", "docket", "commission of B1", "build of B1", "check of B1", "verify of B1", "finish of B1",
    "ratify", "retro", "close", "commission of B2", "build of B2", "verify of B2", "finish of B2"]);
  assert.deepEqual(marks.filter((m) => m.attributes.here !== null).map((m) => m.attributes.label.split(":")[0]), ["docket"]);
  assert.ok(marks.every((m) => m.attributes.quiet === ""));
  assert.deepEqual(sheetQuestions(waitingBoard(), "kestrel/a"), ["Q1 Which?", "Q2 Why?"]);
});

test("a passage joins the source's wrapped lines and keeps its paragraphs, lists and code", () => {
  const source = "Whether it also lives in a file is open. Every setting is a\nvariable\nalone.\n\n"
    + "- one item\n  wrapped\n- two\n1. first\n\n```\ncode line\nkept\n```\nafter";
  assert.equal(passageText(source),
               "Whether it also lives in a file is open. Every setting is a variable alone.\n\n"
               + "- one item wrapped\n- two\n1. first\n\n```\ncode line\nkept\n```\nafter");
});

// --- acting ---------------------------------------------------------------------------------

import { dropLines, dropReceipt, hasOpenBuild, leadOf, parkedGroups, parkedOf, parkedWords, parkingWords,
         preparedView } from "../src/model.ts";

test("a holder's lead: a round's own, a project's from a round its project's lead leads, else unknown", () => {
  const value = board({ rounds: [round("kestrel/a", "yours", { lead: { name: "atlas", from: "project" } }),
                                 round("kestrel/b", "moving", { lead: null })] });
  const of = leadOf(value);
  assert.equal(of("kestrel/a"), "atlas");
  assert.equal(of("kestrel/b"), null);
  assert.equal(of("kestrel"), "atlas");
  assert.equal(of("heron"), undefined);
  assert.equal(of("kestrel/gone"), undefined);
  // A round with no lead would read its project's lead if it had one, so its project has none.
  const bare = leadOf(board({ rounds: [round("heron/a", "moving", { lead: null }),
                                       round("heron/b", "moving", { lead: { name: "builder-1", from: "round" } }),
                                       round("wren/a", "moving", { lead: { name: "builder-1", from: "round" } })] }));
  assert.equal(bare("heron"), null);
  assert.equal(bare("wren"), undefined);
});

test("a prepared answer marks its option and says who recommends it, the lead by that name", () => {
  const prepared = { by: "atlas", model: "m", recommend: "b", sure: "high", why: "It keeps the old export.",
                     flips: null, read: [], options: [], actor: "atlas", at: null, current: true };
  assert.deepEqual(preparedView(prepared, "atlas"),
                   { recommend: "b", line: "The lead recommends b, sure: high. It keeps the old export." });
  assert.equal(preparedView(prepared, "kestrel-lead").line.startsWith("atlas recommends b"), true);
  assert.equal(preparedView({ ...prepared, current: false }, "atlas"), null);
  assert.equal(preparedView(null, "atlas"), null);
});

test("parked questions: listed round by round, each with what it waits for, and opened by address", () => {
  const value = waitingBoard();
  value.waiting.parked_questions = [{ holder: "kestrel/a", id: "Q5", text: "Later?", until: "B1 finished" },
                                    { holder: "kestrel/b", id: "Q4", text: "Park?", until: null }];
  assert.deepEqual(parkedGroups(value, ["kestrel/b", "kestrel/a"]), [
    { holder: "kestrel/b", rows: [{ id: "Q4", text: "Park?", until: null }] },
    { holder: "kestrel/a", rows: [{ id: "Q5", text: "Later?", until: "until B1 finished" }] }]);
  assert.equal(parkedWords(value), "2 parked questions");
  assert.equal(parkedOf(value, "kestrel/a", "Q5").id, "Q5");
  assert.equal(isOpenNow({ kind: "question", holder: "kestrel/a", id: "Q5" }, value), true);
  assert.equal(isOpenNow({ kind: "decision", holder: "kestrel/a", id: "Q5" }, value), false);
  const record = { what: "question", item: { holder: "kestrel/a", id: "Q5", state: "parked", until: "B1 finished" },
                   ruling: { id: "C3", text: "park:Q5", record: "page:rounds/x@t", actor: "atlas",
                             at: "2026-11-21T11:40:00Z" } };
  assert.equal(parkingWords(record, "2026-11-21", UTC), "Parked by C3 at 11:40, until B1 finished");
  assert.equal(parkingWords({ ...record, item: { ...record.item, state: "open" } }, "2026-11-21", UTC), "");
});

test("a stage has an open build to drop while its commission is done and its finish is not", () => {
  const building = round("kestrel/a", "moving", { lines: [
    line("round", "B1", [null, null, null, cell("done"), cell("waiting"), cell("todo"), cell("todo"), cell("todo"),
                         null, null, null]),
    line("build", "B2", [null, null, null, cell("done"), cell("done"), cell("done"), cell("done"), cell("done"),
                         null, null, null])] });
  assert.equal(hasOpenBuild(building, COLUMNS, "B1"), true);
  assert.equal(hasOpenBuild(building, COLUMNS, "B2"), false);
  assert.equal(hasOpenBuild(building, COLUMNS, "B3"), false);
  assert.equal(hasOpenBuild(building, COLUMNS, null), false);
});

test("the drop's confirm names what ends, what goes, what stays and what is recorded", () => {
  const facts = { round: "kestrel/a", stage: "B1", open: true, reason: null, branch: "b1-branch", builder: "builder-1",
                  at: "2026-11-21T10:00:00Z", tip: "0123456789abcdef",
                  folders: [{ kind: "worktree", path: "/home/u/wt/b1", goes: false, why: "it holds work that is not committed (notes.txt)" },
                            { kind: "scratch folder", path: "/home/u/scratch/b1", goes: true, why: null }],
                  refs: ["refs/ci/b1"] };
  const made = dropLines(facts, "2026-11-21", "/home/u", UTC);
  assert.deepEqual(made.map((one) => one.head), ["Ends", "Removes, if nothing in them would be lost",
                                                 "Removes from the remote", "Keeps", "Records"]);
  assert.equal(made[0].rows[0], "The open build of B1 on branch b1-branch, commissioned 10:00 by builder-1.");
  assert.deepEqual(made[1].rows, ["The worktree ~/wt/b1: will be kept: it holds work that is not committed (notes.txt)",
                                  "The scratch folder ~/scratch/b1: will be removed"]);
  assert.match(made[3].rows[0], /^The branch b1-branch at 0123456/);
  assert.deepEqual(dropReceipt({ state: "recorded", record: "page:rounds/x@t", removed: ["/home/u/scratch/b1"],
                                 kept: [{ path: "/home/u/wt/b1", why: "it holds work that is not committed (notes.txt)" }],
                                 not_told: "no lead for kestrel/a, so no one is told" },
                               "2026-11-21", "/home/u", UTC),
                   ["Dropped.", "Recorded with page:rounds/x@t", "Removed ~/scratch/b1", "Kept ~/wt/b1: it holds work that is not committed (notes.txt)",
                    "Not told: no lead for kestrel/a, so no one is told"]);
  assert.deepEqual(dropReceipt({ state: "refused", reason: "no open build of B1" }, "2026-11-21", null, UTC),
                   ["no open build of B1"]);
});

// --- step times ------------------------------------------------------------------------------

/** An ISO moment `seconds` before NOW. */
const before = (seconds) => new Date((NOW - seconds) * 1000).toISOString();

test("an owed here mark shows the time on its step in every form the shared formatter gives", () => {
  const forms = [
    [-60, "0m"], [0, "0m"], [59, "<1m"], [14 * 60, "14m"], [3 * 3600 + 5 * 60 + 59, "3h 05m"], [3 * 3600, "3h"],
    [13 * 3600 + 59 * 60, "13h"], [2 * 86400 + 4 * 3600 + 59 * 60, "2d 4h"], [2 * 86400, "2d"], [12 * 86400 + 23 * 3600, "12d"],
  ];
  for (const [seconds, form] of forms) {
    const owed = cell("owed", { word: "owed", here: true, by: "builder", from_at: before(seconds) });
    const made = markAttributes(COLUMNS[5], "B1", "ledger", owed, { lengths: LENGTHS });
    assert.equal(made.word, form, `${seconds} s`);
    assert.equal(made.label, `check of B1, ledger: owed by builder for ${form}`);
  }
});

test("only an owed here mark trades its word for its time; other marks keep their words", () => {
  const from_at = before(14 * 60);
  const word = (one) => markAttributes(COLUMNS[5], "B1", "ledger", one, { lengths: LENGTHS }).word;
  assert.equal(word(cell("owed", { word: null, here: true, from_at })), "14m");
  assert.equal(word(cell("owed", { word: "owed", here: false, from_at })), "owed");
  assert.equal(word(cell("owed", { word: "building", here: true, from_at })), "14m");
  assert.equal(word(cell("owed", { word: "ready", here: true, from_at })), "14m");
  assert.equal(word(cell("owed", { word: "pending", here: true, from_at })), "pending");
  assert.equal(word(cell("owed", { word: "drift", here: true, from_at })), "drift");
  assert.equal(word(cell("waiting", { word: "waits", here: true, from_at })), "waits");
  assert.equal(word(cell("owed", { word: "owed", here: true, from_at: null })), "owed");
  assert.equal(markAttributes(COLUMNS[5], "B1", "ledger", cell("owed", { word: "owed", here: true, from_at })).word, "owed");
  assert.equal(markWord(cell("owed", { word: "owed", here: true, from_at }), undefined), "owed");
});

test("every mark's name carries its times: done ago and took, or due for", () => {
  const done = cell("done", { word: "green", from_at: before(2 * 3600 + 14 * 60), done_at: before(2 * 3600) });
  assert.equal(cellLabel(COLUMNS[5], "B1", "ledger", done, LENGTHS), "check of B1, ledger: done 2h ago, took 14m, green");
  assert.equal(cellLabel(COLUMNS[5], "B1", "ledger", done), "check of B1, ledger: done, green");
  assert.equal(cellTimes(cell("done", { done_at: before(90) }), LENGTHS), " 1m ago");
  assert.equal(cellTimes(cell("failed", { word: "red", from_at: before(3600) }), LENGTHS), " for 1h");
  assert.equal(cellLabel(COLUMNS[5], "B1", "ledger", cell("failed", { word: "red", from_at: before(3600) }), LENGTHS),
               "check of B1, ledger: failed for 1h, red");
  assert.equal(cellTimes(cell("todo", { from_at: before(60) }), LENGTHS), "");
  assert.equal(cellTimes(cell("done"), LENGTHS), "");
  assert.equal(cellTimes(cell("owed", { from_at: before(60) }), { now: null, duration }), "");
});

test("a line's age: the round line since its newest event, a build's since its commission", () => {
  const commission = cell("done", { done_at: before(3 * 3600) });
  const build = line("build", "B2", [null, null, null, commission, cell("owed"), null, null, null, null, null, null]);
  const folded = { ...build, kind: "stage" };
  const one = round("kestrel/a", "moving", { last_at: before(7 * 60) });
  one.lines.push(build, folded);
  assert.deepEqual(lineAge(one, one.lines[0], COLUMNS, LENGTHS), { text: "7m", title: "7m since the round's newest event" });
  assert.deepEqual(lineAge(one, build, COLUMNS, LENGTHS), { text: "3h", title: "3h since B2 was commissioned" });
  assert.deepEqual(lineAge(one, folded, COLUMNS, LENGTHS), { text: "", title: "" });
  const unknown = { ...build, cells: build.cells.map((one, i) => (i === 3 ? cell("done") : one)) };
  assert.deepEqual(lineAge(one, unknown, COLUMNS, LENGTHS), { text: "", title: "" });
});

test("a strip card shows the time on its build's owed step", () => {
  const entry = { round: "kestrel/a", project: "kestrel", stage: "B2", build: 7, closed: false, act_at: before(3 * 3600),
                  act: "checked", builder: "builder-1", branch: "b2", steps: ["commission", "build", "check"],
                  cells: [cell("done"), cell("done"), cell("owed", { word: "owed", from_at: before(14 * 60) })],
                  on: { step: "check", state: "ready" } };
  assert.deepEqual(stripCard(entry, LENGTHS),
                   { slug: "a", stage: "B2", age: "3h", on: "check 14m", label: "a B2, check owed for 14m, 3h ago" });
  const waits = { ...entry, on: { step: "check", state: "waiting" } };
  assert.equal(stripCard(waits, LENGTHS).on, "check waits");
  assert.equal(stripCard(waits, LENGTHS).label, "a B2, check waits for 14m, 3h ago");
  const unknown = { ...entry, cells: [cell("done"), cell("done"), cell("owed")] };
  assert.equal(stripCard(unknown, LENGTHS).on, "check owed");
  const landed = { ...entry, on: { step: "landed", state: "done" } };
  assert.equal(stripCard(landed, LENGTHS).on, "landed");
});

test("a step's record gives its Times: due from, done at and took", () => {
  const ctx = { today: "2026-11-21", home: null, now: NOW, clock: UTC, ...FORMS };
  const done = cell("done", { from_at: "2026-11-20T21:30:00Z", done_at: "2026-11-21T09:05:00Z" });
  const [times] = stepSections({ round: "kestrel/a", column: "check", stage: "B1" }, ctx, done);
  assert.equal(times.head, "Times");
  assert.deepEqual(times.rows.map((row) => row.map((one) => one.text).join("")),
                   ["Due from yesterday 21:30", "Done at 09:05", "Took 11h"]);
  const owed = timesSection(cell("owed", { from_at: "2026-11-21T11:46:00Z" }), ctx);
  assert.deepEqual(owed.rows.map((row) => row.map((one) => one.text).join("")), ["Due from 11:46"]);
  assert.equal(timesSection(cell("todo"), ctx), null);
  assert.equal(timesSection(null, ctx), null);
  assert.equal(stepSections({ round: "kestrel/a", column: "check", stage: "B1" }, ctx).length, 0);
  const twelve = { ...ctx, times: timesFor({ zone: "UTC", clock: "12-hour" }) };
  assert.equal(timesSection(done, twelve).rows[1].map((one) => one.text).join(""), "Done at 9:05 AM");
});

test("a step's cell is found on its round's line, else on its strip card", () => {
  const check = cell("owed", { from_at: before(60) });
  const build = line("build", "B2", [null, null, null, cell("done"), cell("done"), check, null, null, null, null, null]);
  const one = round("kestrel/a", "moving");
  one.lines.push(build);
  const value = board({ rounds: [one], recent: [{ round: "kestrel/b", stage: "B1", steps: ["check"], cells: [check] }] });
  assert.equal(stepCell(value, { round: "kestrel/a", column: "check", stage: "B2" }), check);
  assert.equal(stepCell(value, { round: "kestrel/a", column: "design", stage: null }), one.lines[0].cells[0]);
  assert.equal(stepCell(value, { round: "kestrel/b", column: "check", stage: "B1" }), check);
  assert.equal(stepCell(value, { round: "kestrel/c", column: "check", stage: "B1" }), null);
});

test("the phone's sheet names each mark with its times", () => {
  const one = round("kestrel/a", "moving");
  one.lines[0].cells[0] = cell("done", { word: "v2", from_at: before(5 * 3600), done_at: before(4 * 3600) });
  const [design] = sheetMarks(one, COLUMNS, LENGTHS);
  assert.equal(design.attributes.label, "design: done 4h ago, took 1h");
  assert.equal(sheetMarks(one, COLUMNS)[0].attributes.label, "design: done");
});

test("the phone's sheet names each mark's state, so waiting, failed and owed steps read apart", () => {
  const one = round("kestrel/a", "moving");
  one.lines[0].cells[0] = cell("waiting", { from_at: before(3 * 3600) });
  one.lines[0].cells[1] = cell("failed", { word: "red", from_at: before(3600) });
  one.lines[0].cells[2] = cell("owed", { by: "builder", from_at: before(14 * 60) });
  const labels = sheetMarks(one, COLUMNS, LENGTHS).slice(0, 3).map((m) => m.attributes.label);
  assert.deepEqual(labels, ["design: waiting for 3h", "verify: failed for 1h", "docket: owed by builder for 14m"]);
});

test("parked stages are said once for each thing that parks them, with its pointer", () => {
  const held = (stage, whose, record) => ({ stage, whose, record, by: "planner", at: null,
                                            said: `${whose === "stage" ? "own" : `${whose}'s`} mark, record ${record}` });
  const level = { stage: "B4", whose: "level", record: "comms:7", by: "lead", at: null,
                  said: "level parked, kind backlog, record comms:7" };
  assert.deepEqual(holdLines([held("B1", "project", "comms:4"), held("B2", "stage", "comms:9"),
                              held("B3", "project", "comms:4"), level]),
    ["B1, B3 parked (project's mark, record comms:4)", "B2 parked (own mark, record comms:9)",
     "B4 parked (level parked, kind backlog, record comms:7)"]);
  assert.deepEqual(holdLines(undefined), []);
});

// --- how long building usually takes --------------------------------------------------------

const ago = (minutes) => new Date((NOW - minutes * 60) * 1000).toISOString().replace(".000Z", "Z");
const RANGE = { low_s: 600, high_s: 9000, builds: 40, needed: 20, guess: false };
const GUESS = { low_s: 300, high_s: 2700, builds: 7, needed: 20, guess: true };
const FEW = { low_s: null, high_s: null, builds: 7, needed: 20, guess: false };
/** A build's line of B2 in `repo`, commissioned three hours ago, with `building`. */
const building = (started, handed = null, repo = "Moxi") => {
  const cells = stageCells(["done", "owed", "todo", "todo", "todo"]);
  cells[3] = cell("done", { done_at: ago(180) });
  return line("build", "B2", cells, {
    repo, building: { started_at: started === null ? null : ago(started), handed_over_at: handed === null ? null : ago(handed) },
  });
};

test("an open build's words follow what its records hold, in every row", () => {
  const usual = { moxi: RANGE, wren: GUESS, osprey: FEW };
  const words = (one) => usualWords(one, usual, COLUMNS, LENGTHS)?.text ?? null;
  assert.equal(words(building(20)), "B2 started 20m ago, usually built in 10m to 2h 30m");
  assert.equal(words(building(20, null, "wren")), "B2 started 20m ago, a guess: built in 5m to 45m");
  assert.equal(words(building(20, null, "osprey")), "B2 started 20m ago, usual time not known yet");
  // Past its range, and past its guess: the same words, no mark.
  assert.equal(words(building(300)), "B2 started 5h ago, usually built in 10m to 2h 30m");
  assert.equal(words(building(60, null, "wren")), "B2 started 1h ago, a guess: built in 5m to 45m");
  assert.equal(words(building(180, 30)), "B2 started 3h ago");
  assert.equal(words(building(null)), "B2 commissioned 3h ago, no start recorded, usually built in 10m to 2h 30m");
  assert.equal(words({ ...building(20), building: null }), null);
  const { building: _left, ...older } = building(20);
  assert.equal(words(older), null);
});

test("a line whose repo has no entry reads its usual time as not known, and equal ends as one length", () => {
  assert.deepEqual(usualWords(building(20, null, "heron"), { moxi: RANGE }, COLUMNS, LENGTHS),
                   { text: "B2 started 20m ago, usual time not known yet", title: "" });
  assert.equal(usualWords(building(20), { moxi: { ...RANGE, low_s: 900, high_s: 900 } }, COLUMNS, LENGTHS).text,
               "B2 started 20m ago, usually built in 15m");
  assert.equal(usualWords(building(20), { moxi: RANGE }, COLUMNS, { now: null, duration }).text,
               "B2 started, usually built in 10m to 2h 30m");
});

test("the words' title says what the range is, too few builds, and what a guess is", () => {
  const title = (usual, repo = "moxi") => usualWords(building(20, null, repo), usual, COLUMNS, LENGTHS).title;
  assert.equal(title({ moxi: RANGE }), "Building usually takes 10m to 2h 30m in moxi, from the builder's start to the "
    + "hand-over for review, by its last 40 builds. Fixes, checks and landing come after.");
  assert.equal(title({ moxi: FEW }), "moxi shows a usual time after 20 builds; it has 7.");
  assert.equal(title({ moxi: GUESS }), "moxi shows a usual time after 20 builds; it has 7. Until then this is a guess "
    + "for a project of its size, not from its own builds.");
  assert.equal(usualWords(building(180, 30), { moxi: RANGE }, COLUMNS, LENGTHS).title, "");
});

/** Usage words as the server gives them for a repo. */
const USAGE = { moxi: { text: "usually 0.1 to 0.5 of the 100 points of Backup's week, if it all ran there; cloud checks not counted",
                        title: "Usual usage from 40 of the last 93 landed builds." } };
/** A line of B4 in `repo` whose commission is in `state`, with no build. */
const planned = (state = "owed", repo = "Moxi") => {
  const cells = stageCells([state, "todo", "todo", "todo", "todo"]);
  return line("stage", "B4", cells, { repo, fold: "not-started", building: null });
};

test("a stage not yet commissioned reads its repo's usual time and usage as they stand today", () => {
  const words = plannedWords(planned(), { moxi: RANGE }, USAGE, COLUMNS, LENGTHS);
  assert.equal(words.text, "B4 not commissioned yet, usually built in 10m to 2h 30m · usually 0.1 to 0.5 of the 100 points "
    + "of Backup's week, if it all ran there; cloud checks not counted");
  assert.equal(words.title, "Building usually takes 10m to 2h 30m in Moxi, from the builder's start to the hand-over for "
    + "review, by its last 40 builds. Fixes, checks and landing come after. Usual usage from 40 of the last 93 landed builds.");
  // Ready, waiting or held: every state but done, skipped and a child round's.
  for (const state of ["todo", "waiting", "failed", "yours"]) {
    assert.ok(plannedWords(planned(state), { moxi: RANGE }, USAGE, COLUMNS, LENGTHS));
  }
});

test("a stage's words keep the time where the board gives no usage, and say what is not known", () => {
  assert.equal(plannedWords(planned(), { moxi: RANGE }, undefined, COLUMNS, LENGTHS).text,
               "B4 not commissioned yet, usually built in 10m to 2h 30m");
  assert.equal(plannedWords(planned("owed", "osprey"), { osprey: FEW }, {
    osprey: { text: "usual usage not known yet", title: "" } }, COLUMNS, LENGTHS).text,
               "B4 not commissioned yet, usual time not known yet · usual usage not known yet");
  assert.equal(plannedWords(planned("owed", "wren"), { wren: GUESS }, {}, COLUMNS, LENGTHS).text,
               "B4 not commissioned yet, a guess: built in 5m to 45m");
});

test("a commissioned, skipped or child stage, and a line with a build or no repo, have no planned words", () => {
  for (const state of ["done", "none", "child"]) {
    assert.equal(plannedWords(planned(state), { moxi: RANGE }, USAGE, COLUMNS, LENGTHS), null);
  }
  assert.equal(plannedWords(building(20), { moxi: RANGE }, USAGE, COLUMNS, LENGTHS), null);
  assert.equal(plannedWords({ ...planned(), repo: null }, { moxi: RANGE }, USAGE, COLUMNS, LENGTHS), null);
  assert.equal(plannedWords({ ...planned(), stage: null }, { moxi: RANGE }, USAGE, COLUMNS, LENGTHS), null);
  const noCommission = planned();
  noCommission.cells[3] = null;
  assert.equal(plannedWords(noCommission, { moxi: RANGE }, USAGE, COLUMNS, LENGTHS), null);
});

/** A range saved for an open build, as the server words it. */
const SAVED = { text: "usually 0.2 to 0.8 of the 100 points of Spare's week, if it all ran there; cloud checks not counted",
                title: "Usual usage from 30 of the last 31 landed builds." };

test("a commissioned build, started or not, reads the range saved for it after its time", () => {
  const words = (one, saved = SAVED) => usualWords(one, { moxi: RANGE }, COLUMNS, LENGTHS, saved);
  assert.equal(words(building(null)).text, "B2 commissioned 3h ago, no start recorded, usually built in 10m to 2h 30m · "
    + SAVED.text);
  assert.equal(words(building(20)).text, `B2 started 20m ago, usually built in 10m to 2h 30m · ${SAVED.text}`);
  assert.equal(words(building(180, 30)).text, `B2 started 3h ago · ${SAVED.text}`);
  assert.equal(words(building(180, 30)).title, SAVED.title);
  assert.ok(words(building(20)).title.endsWith(`Fixes, checks and landing come after. ${SAVED.title}`));
  // The server's words for a build with no guess, too few builds or no steady rate, as they are.
  for (const text of ["no guess was saved", "usual usage not known yet", "Spare: rate not steady yet; cloud checks not counted"]) {
    assert.equal(words(building(20), { text, title: "" }).text, `B2 started 20m ago, usually built in 10m to 2h 30m · ${text}`);
  }
  assert.equal(words(building(20), null).text, "B2 started 20m ago, usually built in 10m to 2h 30m");
  assert.equal(words({ ...building(20), building: null }), null);
});

test("the range saved for a build is found by its round and stage", () => {
  const board = { build_usage: { "kestrel/a:B2": SAVED } };
  assert.equal(savedUsage(board, "kestrel/a", "B2"), SAVED);
  assert.equal(savedUsage(board, "kestrel/a", "B3"), null);
  assert.equal(savedUsage(board, "kestrel/a", null), null);
  assert.equal(savedUsage({}, "kestrel/a", "B2"), null);
});

test("usage words are found by their key, a repo's in any letter case", () => {
  assert.equal(usageOf(USAGE, "MOXI"), USAGE.moxi);
  assert.equal(usageOf(USAGE, "heron"), null);
  assert.equal(usageOf(undefined, "moxi"), null);
  assert.equal(usageOf(USAGE, null), null);
});

test("a build claimed for its builder with no session gives no link and neither mark", () => {
  const owed = building(20);
  owed.cells[4] = cell("owed", { here: true, by: "builder" });
  owed.workers = [{ role: "builder", harness: null, session: null, agent: null, known: false, at: ago(20), ended: null }];
  const live = [{ harness: "codex", session_id: "host", facts: { turn_open: true }, agents: { complete: true, entries: [] } }];
  assert.equal(sessionRoute(headingWorker(owed.workers)), null);
  assert.equal(liveMotion(lineWorker(owed, COLUMNS), live), null);
  assert.equal(usualWords(owed, { moxi: RANGE }, COLUMNS, LENGTHS).text, "B2 started 20m ago, usually built in 10m to 2h 30m");
});

test("a switch's address opens its round's card and stays open while the switch waits", () => {
  const value = board({ waiting: { questions: [], decisions: [], waits: [], parked: 0, switches: [
    { round: "kestrel/a", id: "N19", key: "rounds:render", what: "Turn on the render step", how: "Set render.command",
      once_done: "moxi rounds switch kestrel/a --done N19" },
    { round: "kestrel/b", id: "N2", key: "ui:theme", what: null, how: null, once_done: null }] } });
  const address = { kind: "switch", round: "kestrel/a", switch: "N19" };
  assert.equal(recordQuery(address), "api/record?what=card&round=kestrel%2Fa");
  assert.equal(isOpenNow(address, value), true);
  assert.equal(isOpenNow({ ...address, switch: "N20" }, value), false);
  assert.equal(isOpenNow(address, board()), false);
  assert.equal(noLongerOpen(address), "Switch N19 of kestrel/a no longer waits on you");
  assert.deepEqual(switchesOf(value, "kestrel/a"), [{ id: "N19", what: "Turn on the render step",
    how: "Set render.command", command: "moxi rounds switch kestrel/a --done N19" }]);
  assert.deepEqual(switchesOf(value, "kestrel/b").map((one) => one.what), ["ui:theme"]);
  assert.deepEqual(switchesOf(board(), "kestrel/a"), []);
  for (const bad of ["switch/kestrel/-/N1", "switch/kestrel/a", "switch/kestrel/a/N1/x"]) {
    assert.equal(parseAddress(bad), null, bad);
  }
});

const LANDED = { text: "inside its usual range: about 0.3 of the 100 points of Acct A's week, if it had all run there "
                   + "(usual: 0.1 to 0.5)", title: "Judged by its size against the usual range saved at its commission." };
const recentBuild = (stage, build, step, more = {}) => ({
  round: "kestrel/a", project: "kestrel", stage, build, closed: false, act_at: null, act: "landed",
  on: step === null ? null : { step, state: step === "landed" ? "done" : "owed" }, builder: null, branch: null,
  workers: [], steps: [], cells: [], ...more });

test("a landed build's usage words are found by its round, stage and line, and only once it has landed", () => {
  const board = { landed_usage: { "kestrel/a:B2:7": LANDED } };
  assert.equal(landedUsage(board, recentBuild("B2", 7, "landed")), LANDED);
  assert.equal(landedUsage(board, recentBuild("B2", 8, "landed")), null);
  assert.equal(landedUsage(board, recentBuild("B2", 7, "check")), null);
  assert.equal(landedUsage(board, recentBuild("B2", 7, null)), null);
  assert.equal(landedUsage({}, recentBuild("B2", 7, "landed")), null);
});

test("a stage reads the words of its newest recent build, none while that build is open", () => {
  const landedOnly = { recent: [recentBuild("B2", 3, "landed"), recentBuild("B2", 7, "landed")],
                       landed_usage: { "kestrel/a:B2:3": { text: "above its usual range", title: "" },
                                       "kestrel/a:B2:7": LANDED } };
  assert.equal(stageLanded(landedOnly, "kestrel/a", "B2"), LANDED);
  assert.equal(stageLanded(landedOnly, "kestrel/a", "B3"), null);
  assert.equal(stageLanded(landedOnly, "kestrel/b", "B2"), null);
  assert.equal(stageLanded(landedOnly, "kestrel/a", null), null);
  // Commissioned again: the open build's saved range stands, never both.
  const again = { ...landedOnly, recent: [...landedOnly.recent, recentBuild("B2", 12, "build")] };
  assert.equal(stageLanded(again, "kestrel/a", "B2"), null);
  assert.equal(stageLanded({ recent: landedOnly.recent }, "kestrel/a", "B2"), null);
});

test("a landed build off the strip keeps its words on its open round's line", () => {
  const board = { recent: [], landed_usage: { "kestrel/a:B2:3": { text: "above its usual range", title: "" },
                                              "kestrel/a:B2:7": LANDED,
                                              "kestrel/a:B3:9": { text: "below its usual range", title: "" } } };
  assert.equal(stageLanded(board, "kestrel/a", "B2"), LANDED);
  assert.deepEqual(roundLanded(board, "kestrel/a").map((one) => [one.stage, one.build]),
                   [["B3", 9], ["B2", 7], ["B2", 3]]);
  assert.deepEqual(roundLanded(board, "kestrel/b"), []);
  assert.deepEqual(roundLanded({ recent: [] }, "kestrel/a"), []);
});

test("a landed build's usage section gives its words as text and its longer form behind the section's button", () => {
  const found = usageSection("B2", LANDED);
  assert.equal(found.head, "Usage of B2");
  assert.deepEqual(found.rows, [[{ text: `B2 landed: ${LANDED.text}` }]]);
  assert.deepEqual(found.folds, [{ label: "How to read this figure", rows: [[{ text: LANDED.title, tone: "dim" }]] }]);
  assert.deepEqual(usageSection("B2", { text: "no guess was saved", title: "" }).folds, []);
});

test("a landed build's line names it and gives the server's words and their longer form as they are", () => {
  assert.deepEqual(landedWords("B2", LANDED), { text: `B2 landed: ${LANDED.text}`, title: LANDED.title });
  assert.deepEqual(landedWords(null, { text: "no guess was saved", title: "" }),
                   { text: "The build landed: no guess was saved", title: "" });
});
