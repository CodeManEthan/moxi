import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import { closedWords, sheetMarks } from "../src/model.ts";
import { parseCountedBoard, questionsReport } from "../src/questions-model.ts";
import {
  BOARD_ERROR, GONE, NO_BOARD, pinOptions, questionsOf, roundPin, stepFact,
} from "../src/round-pin-model.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });

const COLUMNS = [
  { id: "design", label: "design", part: "round" }, { id: "docket", label: "docket", part: "round" },
  { id: "build", label: "build", part: "stage" }, { id: "check", label: "check", part: "stage" },
  { id: "close", label: "close", part: "end" },
];

const cell = (state, more = {}) => ({ state, word: null, count: null, settled: state === "done", here: false,
                                      step_state: null, by: null, who: null, ...more });
const line = (kind, stage, cells) => ({ kind, stage, branch: null, fold: null, phrase: [], cells, workers: [],
                                        started_in: null });

/** An open round at `step` of `stage`, its build line's cells as given. */
function round(name, { step = "check", stage = "B7", cells = [cell("done"), cell("owed", { by: "builder" })],
                       phrase = [] } = {}) {
  const [project, slug] = name.split("/");
  return {
    name, project, slug, description: null, flow: "full", standing: null, version: 1,
    step: step === null ? null : { step, stage, state: "owed" }, counts: { open: 0, parked: 0 },
    group: "moving", phrase, mine: 0, last_at: null, rev: "r1",
    lines: [line("round", null, [cell("done"), cell("done"), null, null, cell("todo")]),
            line("build", stage, [null, null, ...cells, null])],
    folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } }, started_in: null,
  };
}

const question = (holder, id) => ({ holder, id, text: `Question ${id}`, at: "2026-12-25T09:00:00Z" });

/** The route's value: three open rounds of one project, two questions waiting on
 * billing-export, two closed rounds and one the board can't read. */
function route(more = {}) {
  return {
    today: "2026-12-26", home: null, read_at: "2026-12-26T10:00:00Z", state: "up", detail: null,
    columns: COLUMNS,
    waiting: { questions: [question("kestrel/billing-export", "Q1"), question("kestrel/billing-export", "Q2"),
                           question("kestrel", "Q3")],
               decisions: [], waits: [], parked: 0 },
    counted: { questions: [{ holder: "kestrel/billing-export", id: "Q1" }, { holder: "kestrel/billing-export", id: "Q2" },
                           { holder: "kestrel", id: "Q3" }],
               decisions: [], jobs: 0, switches: 0 },
    recent: [],
    rounds: [round("kestrel/billing-export"), round("kestrel/ledger", { cells: [cell("failed"), cell("todo")], step: "build" }),
             round("kestrel/quiet", { step: null, phrase: [{ text: "waits for its design", code: "", weight: "quiet" }] })],
    closed: [{ name: "kestrel/archive", project: "kestrel", flow: "full", ended_at: "2026-12-20T08:00:00Z", how: "closed" },
             { name: "kestrel/older", project: "kestrel", flow: "full", ended_at: "2026-11-02T08:00:00Z", how: "dropped" }],
    unreadable: [{ name: "kestrel/broken", reason: "Its log has a line that is not an event.", fix: null }],
    notices: [], usual: {},
    ...more,
  };
}

const feed = (value, more = {}) => ({ value: value === null ? null : parseCountedBoard(value), gone: false,
                                      failure: null, ...more });

test("a round with questions waiting is amber, counts them as Home does, and says its step", () => {
  const said = roundPin(feed(route()), "kestrel/billing-export", UTC);
  assert.deepEqual(said.state, { label: "billing-export", mark: "yours", count: 2, waits: true,
                                 words: "2 questions waiting on you", gone: false });
  assert.deepEqual(said.row, { mark: "yours", name: "billing-export", questions: "2 questions",
                               fact: "check of B7: owed by builder", closed: false });
  // Home's row counts the same questions for the round.
  const home = questionsReport(parseCountedBoard(route()), { desk: true });
  assert.equal(home.items.filter((one) => one.detail === "billing-export").length, said.state.count);
});

test("a round in a check says the step and state as the Rounds page's sheet does", () => {
  const board = parseCountedBoard(route());
  const busy = board.rounds[0];
  const sheet = sheetMarks(busy, board.columns).map((one) => one.attributes.label);
  const fact = stepFact(board, busy);
  assert.equal(fact, "check of B7: owed by builder");
  assert.ok(sheet.includes(fact), sheet.join(" | "));
  const ledger = roundPin(feed(route()), "kestrel/ledger", UTC);
  assert.deepEqual(ledger.state, { label: "ledger", mark: "failed", count: 0, waits: false,
                                   words: "build of B7: failed", gone: false });
  assert.equal(ledger.row.questions, null);
});

test("a round at no step says its phrase", () => {
  const said = roundPin(feed(route()), "kestrel/quiet", UTC);
  assert.equal(said.row.fact, "waits for its design");
  assert.equal(said.state.mark, "");
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-12-26T10:00:00Z");

test("a closed round is greyed and says closed as the Rounds page does, a dropped one how it ended", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const said = roundPin(feed(route()), "kestrel/archive", UTC);
  assert.deepEqual(said.state, { label: "archive", mark: "off", count: 0, waits: false, words: "closed Dec 20",
                                 gone: false });
  assert.deepEqual(said.row, { mark: "off", name: "archive", questions: null, fact: "closed Dec 20", closed: true });
  const board = parseCountedBoard(route());
  assert.equal(said.row.fact, closedWords(board.closed[0], UTC));
  assert.equal(roundPin(feed(route()), "kestrel/older", UTC).row.fact, "closed Nov 2, dropped");
});

test("a round the board no longer holds is gone, and one it can't read says so", () => {
  assert.equal(roundPin(feed(route()), "kestrel/never", UTC), GONE);
  assert.deepEqual(GONE.state, { label: "", mark: "", count: 0, waits: false, words: "", gone: true });
  const broken = roundPin(feed(route()), "kestrel/broken", UTC);
  assert.equal(broken.state.gone, false);
  assert.equal(broken.row.fact, "Moxi can't read this round");
  // A route that answers 404 has no round at all.
  assert.equal(roundPin(feed(null, { gone: true }), "kestrel/billing-export", UTC), GONE);
});

test("before the first board, and while the board can't be read, a pin says nothing new", () => {
  assert.equal(roundPin(feed(null), "kestrel/billing-export", UTC), null);
  assert.equal(roundPin(feed(route({ state: "error", detail: "no" })), "kestrel/billing-export", UTC), null);
  // A read that fails keeps the last board, and the row says what it said.
  const kept = roundPin(feed(route(), { failure: { why: "No answer." } }), "kestrel/ledger", UTC);
  assert.equal(kept.row.name, "ledger");
});

test("with rounds of two projects a round is named with its project", () => {
  const value = route();
  value.rounds.push(round("osprey/nest"));
  const said = roundPin(feed(value), "kestrel/billing-export", UTC);
  assert.equal(said.state.label, "kestrel/billing-export");
  assert.equal(roundPin(feed(value), "kestrel/archive", UTC).row.name, "kestrel/archive");
});

test("the finder offers the open rounds in the board's order, then the closed ones, newest first", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const options = pinOptions(feed(route()), UTC);
  assert.equal(options.error, "");
  assert.deepEqual(options.items.map((one) => one.key), [
    "kestrel/billing-export", "kestrel/ledger", "kestrel/quiet", "kestrel/archive", "kestrel/older"]);
  assert.deepEqual(options.items[0], { key: "kestrel/billing-export", label: "billing-export",
                                       words: "2 questions waiting on you", mark: "yours" });
  assert.deepEqual(options.items[3], { key: "kestrel/archive", label: "archive", words: "closed Dec 20", mark: "off" });
  const reversed = route();
  reversed.closed.reverse();
  assert.deepEqual(pinOptions(feed(reversed), UTC).items.slice(3).map((one) => one.key),
                   ["kestrel/archive", "kestrel/older"]);
});

test("the finder names a closed round with its project when its label matches another option's", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const value = route();
  value.rounds = ["one", "two", "three", "four", "five"].map((slug) => round(`kestrel/${slug}`));
  value.closed = [
    { name: "kestrel/archive", project: "kestrel", flow: "full", ended_at: "2026-12-20T08:00:00Z", how: "closed" },
    { name: "osprey/archive", project: "osprey", flow: "full", ended_at: "2026-12-20T09:00:00Z", how: "closed" },
  ];
  const options = pinOptions(feed(value), UTC);
  assert.deepEqual(options.items.slice(0, 5).map((one) => one.label),
                   ["one", "two", "three", "four", "five"]);
  assert.deepEqual(options.items.slice(5).map((one) => [one.key, one.label, one.words]), [
    ["osprey/archive", "osprey/archive", "closed Dec 20"],
    ["kestrel/archive", "kestrel/archive", "closed Dec 20"],
  ]);
  const readings = options.items.map((one) => `${one.label} ${one.words}`);
  assert.equal(new Set(readings).size, readings.length, readings.join(" | "));
});

test("a failed read is said in the finder, never as an empty list", () => {
  assert.equal(pinOptions(feed(null), UTC), null);
  assert.deepEqual(pinOptions(feed(null, { failure: { why: "The page server didn't answer." } }), UTC),
                   { items: [], error: "The page server didn't answer." });
  assert.deepEqual(pinOptions(feed(route(), { failure: { why: "No answer." } }), UTC),
                   { items: [], error: "No answer." });
  assert.deepEqual(pinOptions(feed(route({ state: "error", detail: "The rounds can't be listed." })), UTC),
                   { items: [], error: "The rounds can't be listed." });
  assert.deepEqual(pinOptions(feed(route({ state: "error", detail: null })), UTC), { items: [], error: BOARD_ERROR });
  assert.deepEqual(pinOptions(feed(null, { gone: true }), UTC), { items: [], error: NO_BOARD });
});

test("only the round's own counted questions count, and none without a count", () => {
  const board = parseCountedBoard(route());
  assert.equal(questionsOf(board, "kestrel/billing-export"), 2);
  assert.equal(questionsOf(board, "kestrel/ledger"), 0);
  assert.equal(questionsOf(parseCountedBoard(route({ counted: undefined })), "kestrel/billing-export"), 0);
});
