import assert from "node:assert/strict";
import test from "node:test";

import {
  alsoWords, DECISION_WORDS, EXCERPT_CHARS, excerpt, FIGURE, holderName, isDesk, lastGood, namesWords, PAGE,
  parseCount, parseCountedBoard, projectOf, QUESTION_WORDS, questionsReport, questionsWord, questionWords, WAITS,
} from "../src/questions-model.ts";

const question = (holder, id, text = `Question ${id}?`) => ({ holder, id, text });

const decision = (holder, id, text = `Decision ${id}.`, notPut = null) => ({ holder, id, text, not_put: notPut });

const round = (name) => ({ name, project: name.split("/")[0], slug: name.split("/")[1], lines: [{}] });

const address = ({ holder, id }) => ({ holder, id });

/** A board as the route gives it: `counted` holds every open question and every decision
 * put to the operator, as the summary counts them, unless `counted` is given. */
function board(questions, { state = "up", rounds = ["kestrel/billing-export", "kestrel/ledger"], decisions = [],
                            jobs = 0, switches = 0, counted } = {}) {
  return {
    today: "2026-11-21", home: null, read_at: "2026-11-21T12:00:00Z", state, detail: null, columns: [],
    waiting: { questions, decisions, waits: [], parked: 0 },
    counted: counted ?? { questions: questions.map(address),
                          decisions: decisions.filter((one) => one.not_put === null).map(address), jobs, switches },
    recent: [], rounds: rounds.map(round), closed: [], unreadable: [], notices: [],
  };
}

const DESK = { desk: true };

test("no board, a board rounds could not read, and no open question report nothing", () => {
  assert.equal(questionsReport(null), null);
  assert.equal(questionsReport(board([])), null);
  assert.equal(questionsReport(board([question("kestrel/ledger", "Q1")], { state: "error" })), null);
});

test("open questions need the user, with their count as the one figure", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1"), question("kestrel/ledger", "Q2"),
                                        question("kestrel/billing-export", "Q1")]));
  assert.equal(report.needs, WAITS);
  assert.equal(WAITS, 20);
  assert.deepEqual(report.figures, [{ label: FIGURE, value: 3 }]);
  assert.equal(FIGURE, "open questions");
});

test("each counted question is an item, then each counted decision, keyed and linked by its address", () => {
  const report = questionsReport(board([
    question("kestrel/ledger", "Q1", "Which name does the export keep?"),
    question("kestrel/billing-export", "Q3", "Should the ledger read archived rows too?"),
    question("kestrel", "P1", "Which repo keeps the ledgers?"),
  ], { decisions: [decision("kestrel/billing-export", "B1.M1", "Exports drop the old format."),
                   decision("kestrel/ledger", "B2.M1", "Not put.", "stage B2 is not finished")] }), DESK);
  assert.deepEqual(report.items, [
    { key: "question/kestrel/ledger/Q1", title: "Which name does the export keep?", words: QUESTION_WORDS,
      detail: "ledger", href: "/m/rounds/question/kestrel/ledger/Q1", noun: { one: "question", many: "questions" } },
    { key: "question/kestrel/billing-export/Q3", title: "Should the ledger read archived rows too?",
      words: QUESTION_WORDS, detail: "billing-export", href: "/m/rounds/question/kestrel/billing-export/Q3",
      noun: { one: "question", many: "questions" } },
    { key: "question/kestrel/-/P1", title: "Which repo keeps the ledgers?", words: QUESTION_WORDS,
      detail: "kestrel", href: "/m/rounds/question/kestrel/-/P1", noun: { one: "question", many: "questions" } },
    { key: "decision/kestrel/billing-export/B1.M1", title: "Exports drop the old format.", words: DECISION_WORDS,
      detail: "billing-export", href: "/m/rounds/decision/kestrel/billing-export/B1.M1", noun: { one: "decision", many: "decisions" } },
  ]);
  assert.equal(QUESTION_WORDS, "waits for your answer");
  assert.equal(DECISION_WORDS, "waits for your ruling");
  assert.equal(PAGE, "/m/rounds/");
  assert.equal(report.needs, WAITS);
  // The line and the figure speak of the questions alone.
  assert.equal(report.parts[0].text, "3 questions");
  assert.deepEqual(report.figures, [{ label: FIGURE, value: 3 }]);
});

test("the items follow counted, in its order, and leave out what waiting doesn't hold", () => {
  const listed = [question("kestrel/ledger", "Q1"), question("kestrel/ledger", "Q2")];
  const report = questionsReport(board(listed, { counted: {
    questions: [{ holder: "kestrel/ledger", id: "Q2" }, { holder: "kestrel/ledger", id: "Q9" },
                { holder: "kestrel/ledger", id: "Q1" }], decisions: [], jobs: 0, switches: 0 } }), DESK);
  assert.deepEqual(report.items.map((one) => one.key), ["question/kestrel/ledger/Q2", "question/kestrel/ledger/Q1"]);
});

test("one question waits, and its item is that question alone", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "Which name?")]));
  assert.deepEqual(report.items, [{ key: "question/kestrel/ledger/Q1", title: "Which name?", words: QUESTION_WORDS,
                                    detail: "ledger", href: "/m/rounds/question/kestrel/ledger/Q1",
                                    noun: { one: "question", many: "questions" } }]);
  assert.deepEqual(report.parts, [{ text: "1 question", heavy: true }, { text: " waits on you · ledger" }]);
});

test("also says the jobs and switches held and not counted, a kind with none left out", () => {
  assert.equal(alsoWords(125, 66), "125 jobs and 66 switches also wait on the Rounds page");
  assert.equal(alsoWords(1, 0), "1 job also waits on the Rounds page");
  assert.equal(alsoWords(1, 1), "1 job and 1 switch also wait on the Rounds page");
  assert.equal(alsoWords(0, 1), "1 switch also waits on the Rounds page");
  assert.equal(alsoWords(0, 3), "3 switches also wait on the Rounds page");
  assert.equal(alsoWords(0, 0), null);
  const report = questionsReport(board([question("kestrel/ledger", "Q1")], { jobs: 125, switches: 66 }), DESK);
  assert.deepEqual(report.also, { text: "125 jobs and 66 switches also wait on the Rounds page", href: "/m/rounds/" });
  assert.equal(questionsReport(board([question("kestrel/ledger", "Q1")]), DESK).also, undefined);
});

test("with only jobs or switches the desk report is also alone: no line, no needs, no items", () => {
  assert.deepEqual(questionsReport(board([], { jobs: 1 }), DESK),
                   { parts: [], also: { text: "1 job also waits on the Rounds page", href: "/m/rounds/" } });
  assert.equal(questionsReport(board([]), DESK), null);
});

test("decisions alone are items with no line and no figure", () => {
  const report = questionsReport(board([], { decisions: [decision("kestrel/ledger", "B1.M1")] }), DESK);
  assert.deepEqual(report.parts, []);
  assert.equal(report.figures, undefined);
  assert.equal(report.needs, WAITS);
  assert.deepEqual(report.items.map((one) => [one.key, one.words]), [["decision/kestrel/ledger/B1.M1", DECISION_WORDS]]);
});

test("a decision's holder names rounds with their project in the items alone", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1")], {
    rounds: ["kestrel/ledger"], decisions: [decision("osprey/nest", "B1.M1")] }), DESK);
  assert.deepEqual(report.items.map((one) => one.detail), ["kestrel/ledger", "osprey/nest"]);
  assert.equal(report.parts[1].text, " waits on you · ledger");
});

test("unread on the desk: the last good report with unread, or unread alone, gone after a good read", () => {
  const good = board([question("kestrel/ledger", "Q1")], { jobs: 2 });
  const wanted = questionsReport(good, DESK);
  assert.equal(wanted.unread, undefined);
  // A read that failed keeps the last value it read.
  assert.deepEqual(questionsReport(good, { desk: true, failed: true, good }), { ...wanted, unread: true });
  // A board rounds could not read: the last good board's report.
  const failed = board([], { state: "error" });
  assert.deepEqual(questionsReport(failed, { desk: true, good: lastGood(good, failed) }), { ...wanted, unread: true });
  // With no good board before.
  assert.deepEqual(questionsReport(failed, { desk: true, good: lastGood(null, failed) }), { parts: [], unread: true });
  assert.deepEqual(questionsReport(null, { desk: true, failed: true }), { parts: [], unread: true });
  // While the first board is read, the desk says the row is unread, never that nothing waits.
  assert.deepEqual(questionsReport(null, { desk: true, reading: true }), { parts: [], unread: true });
  assert.equal(questionsReport(null, { desk: true }), null);
  // The next good read takes it away.
  const next = board([question("kestrel/ledger", "Q1"), question("kestrel/ledger", "Q2")]);
  assert.equal(questionsReport(next, { desk: true, good: lastGood(good, next) }).unread, undefined);
  assert.equal(lastGood(good, next), next);
  assert.equal(lastGood(good, failed), good);
});

test("on the rows a report goes out only with an open question, with today's line, needs and figure", () => {
  const open = [question("kestrel/ledger", "Q1"), question("kestrel/billing-export", "Q2")];
  const rows = questionsReport(board(open, { jobs: 3, decisions: [decision("kestrel/ledger", "B1.M1")] }));
  assert.deepEqual(rows.parts, [{ text: "2 questions", heavy: true }, { text: " wait on you · ledger and billing-export" }]);
  assert.equal(rows.needs, WAITS);
  assert.deepEqual(rows.figures, [{ label: FIGURE, value: 2 }]);
  assert.equal(rows.unread, undefined);
  // Nothing goes out there for a report with no line of its own.
  assert.equal(questionsReport(board([], { jobs: 1 })), null);
  assert.equal(questionsReport(board([], { decisions: [decision("kestrel/ledger", "B1.M1")] })), null);
  // A board rounds could not read and a failed read are not unread there.
  assert.equal(questionsReport(board(open, { state: "error" }), { failed: true, good: board(open) }), null);
  assert.equal(questionsReport(board(open), { failed: true }).unread, undefined);
  // The desk's report has the same line, needs and figure.
  const desk = questionsReport(board(open, { jobs: 3, decisions: [decision("kestrel/ledger", "B1.M1")] }), DESK);
  assert.deepEqual([desk.parts, desk.needs, desk.figures], [rows.parts, rows.needs, rows.figures]);
});

test("the desk layout is on while a present module declares a tools component", () => {
  const module = (state, ...homeAs) => ({ name: "m", state, components: homeAs.map((one) => ({ name: one, home_as: one })) });
  assert.equal(isDesk(undefined), false);
  assert.equal(isDesk({ modules: [] }), false);
  assert.equal(isDesk([module("present", "tools")]), false);
  assert.equal(isDesk({ modules: [module("present", "row", "main")] }), false);
  assert.equal(isDesk({ modules: [module("broken", "tools")] }), false);
  assert.equal(isDesk({ modules: [module("present", "row"), module("present", "tools")] }), true);
});

test("the counted board is parseBoard's with what is counted, nothing where it isn't", () => {
  const raw = board([question("kestrel/ledger", "Q1")], { jobs: 2, switches: 1 });
  const parsed = parseCountedBoard({ ...raw, counted: { ...raw.counted, decisions: [{ holder: 1 }, "x"] } });
  assert.deepEqual(parsed.counted, { questions: [{ holder: "kestrel/ledger", id: "Q1" }], decisions: [], jobs: 2,
                                     switches: 1 });
  assert.deepEqual(parseCount(undefined), { questions: [], decisions: [], jobs: 0, switches: 0 });
  assert.deepEqual(parseCount({ jobs: -1, switches: "2" }), { questions: [], decisions: [], jobs: 0, switches: 0 });
  assert.equal(parseCountedBoard({ state: "up" }), null);
});

test("the line names the rounds that hold questions once each, in the order their questions come", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1"), question("kestrel/billing-export", "Q1"),
                                        question("kestrel/ledger", "Q2")]));
  assert.deepEqual(report.parts, [{ text: "3 questions", heavy: true },
                                  { text: " wait on you · ledger and billing-export" }]);
});

test("rounds of more than one project are named as project/slug, in the line and the detail", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "A?"), question("osprey/ledger", "Q1", "B?")],
                                       { rounds: ["kestrel/ledger", "osprey/ledger"] }));
  assert.deepEqual(report.items.map((one) => one.detail), ["kestrel/ledger", "osprey/ledger"]);
  assert.equal(report.parts[1].text, " wait on you · kestrel/ledger and osprey/ledger");
});

test("a round is named by its slug while every open round is of one project, a project by its name", () => {
  assert.equal(holderName("kestrel/ledger", false), "ledger");
  assert.equal(holderName("kestrel/ledger", true), "kestrel/ledger");
  assert.equal(holderName("kestrel", false), "kestrel");
  assert.equal(holderName("kestrel", true), "kestrel");
  const report = questionsReport(board([question("kestrel", "Q4", "Keep the ledger?")]));
  assert.equal(report.items[0].detail, "kestrel");
});

test("a project's own question counts its project, so a round beside it is named as project/slug", () => {
  const rounds = { rounds: ["alpha/beta", "alpha/ledger"] };
  const report = questionsReport(board([question("beta", "P1", "Keep it?"), question("alpha/beta", "Q1", "Rename it?")],
                                       rounds));
  assert.deepEqual(report.items.map((one) => one.detail), ["beta", "alpha/beta"]);
  assert.equal(report.parts[1].text, " wait on you · beta and alpha/beta");
  const alone = questionsReport(board([question("beta", "P1", "Keep it?"), question("alpha/ledger", "Q1", "A?")],
                                      rounds));
  assert.deepEqual(alone.items.map((one) => one.detail), ["beta", "alpha/ledger"]);
  const same = questionsReport(board([question("alpha", "P1", "Keep it?"), question("alpha/ledger", "Q1", "A?")],
                                     rounds));
  assert.deepEqual(same.items.map((one) => one.detail), ["alpha", "ledger"]);
  assert.equal(projectOf("alpha/ledger"), "alpha");
  assert.equal(projectOf("beta"), "beta");
});

test("a question's words are its text on one line, else its id", () => {
  assert.equal(questionWords(question("kestrel/ledger", "Q1", "Which\n  name\tstays?  ")), "Which name stays?");
  assert.equal(questionWords(question("kestrel/ledger", "Q1", null)), "Q1");
  assert.equal(questionWords(question("kestrel/ledger", "Q1", "   ")), "Q1");
});

test("counts and names are worded as one, two, three and more", () => {
  assert.equal(questionsWord(1), "1 question");
  assert.equal(questionsWord(4), "4 questions");
  assert.equal(namesWords([]), "");
  assert.equal(namesWords(["a"]), "a");
  assert.equal(namesWords(["a", "b"]), "a and b");
  assert.equal(namesWords(["a", "b", "c"]), "a, b and c");
  assert.equal(namesWords(["a", "b", "c", "d", "e"]), "a, b and 3 more");
});

test("a long question is cut to an excerpt at a word, ending in an ellipsis", () => {
  assert.equal(EXCERPT_CHARS, 120);
  assert.equal(excerpt("short enough"), "short enough");
  assert.equal(excerpt("x".repeat(120)), "x".repeat(120));
  assert.equal(excerpt("one two three", 9), "one two…");
  assert.equal(excerpt("abcdefghij", 4), "abcd…");
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "Why? ".repeat(900))]));
  const title = report.items[0].title;
  assert.ok(title.startsWith("Why? Why?") && title.endsWith("Why?…"), title);
  assert.ok(title.length <= EXCERPT_CHARS + 1, title.length);
});
