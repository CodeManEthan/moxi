import assert from "node:assert/strict";
import test from "node:test";

import {
  EXCERPT_CHARS, excerpt, FIGURE, holderName, KEY, namesWords, projectOf, questionsReport, questionsWord, questionWords,
  WAITS,
} from "../src/questions-model.ts";

const question = (holder, id, text = `Question ${id}?`) => ({ holder, id, text });

const round = (name) => ({ name, project: name.split("/")[0], slug: name.split("/")[1], lines: [{}] });

function board(questions, { state = "up", rounds = ["kestrel/billing-export", "kestrel/ledger"] } = {}) {
  return {
    today: "2026-11-21", home: null, read_at: "2026-11-21T12:00:00Z", state, detail: null, columns: [],
    waiting: { questions, decisions: [], waits: [], parked: 0 },
    recent: [], rounds: rounds.map(round), closed: [], unreadable: [], notices: [],
  };
}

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

test("one item stands for every question: the count, the need, the first two and how many more", () => {
  const report = questionsReport(board([
    question("kestrel/ledger", "Q1", "Which name does the export keep?"),
    question("kestrel/billing-export", "Q3", "Should the ledger read archived rows too?"),
    question("kestrel/ledger", "Q2", "Keep the old format?"),
  ]));
  assert.deepEqual(report.items, [{
    key: KEY, title: "3 questions", words: "3 questions wait on you",
    detail: "ledger: Which name does the export keep? · "
      + "billing-export: Should the ledger read archived rows too? · and 1 more",
  }]);
  assert.equal(KEY, "questions");
});

test("one question waits, and its detail is that question alone", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "Which name?")]));
  assert.deepEqual(report.items, [{ key: KEY, title: "1 question", words: "1 question waits on you",
                                    detail: "ledger: Which name?" }]);
  assert.deepEqual(report.parts, [{ text: "1 question", heavy: true }, { text: " waits on you · ledger" }]);
});

test("two questions show both, with no more after them", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "A?"), question("kestrel/ledger", "Q2", "B?")]));
  assert.equal(report.items[0].detail, "ledger: A? · ledger: B?");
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
  assert.equal(report.items[0].detail, "kestrel/ledger: A? · osprey/ledger: B?");
  assert.equal(report.parts[1].text, " wait on you · kestrel/ledger and osprey/ledger");
});

test("a round is named by its slug while every open round is of one project, a project by its name", () => {
  assert.equal(holderName("kestrel/ledger", false), "ledger");
  assert.equal(holderName("kestrel/ledger", true), "kestrel/ledger");
  assert.equal(holderName("kestrel", false), "kestrel");
  assert.equal(holderName("kestrel", true), "kestrel");
  const report = questionsReport(board([question("kestrel", "Q4", "Keep the ledger?")]));
  assert.equal(report.items[0].detail, "kestrel: Keep the ledger?");
});

test("a project's own question counts its project, so a round beside it is named as project/slug", () => {
  const rounds = { rounds: ["alpha/beta", "alpha/ledger"] };
  const report = questionsReport(board([question("beta", "P1", "Keep it?"), question("alpha/beta", "Q1", "Rename it?")],
                                       rounds));
  assert.equal(report.items[0].detail, "beta: Keep it? · alpha/beta: Rename it?");
  assert.equal(report.parts[1].text, " wait on you · beta and alpha/beta");
  const alone = questionsReport(board([question("beta", "P1", "Keep it?"), question("alpha/ledger", "Q1", "A?")],
                                      rounds));
  assert.equal(alone.items[0].detail, "beta: Keep it? · alpha/ledger: A?");
  const same = questionsReport(board([question("alpha", "P1", "Keep it?"), question("alpha/ledger", "Q1", "A?")],
                                     rounds));
  assert.equal(same.items[0].detail, "alpha: Keep it? · ledger: A?");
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
  const detail = report.items[0].detail;
  assert.ok(detail.startsWith("ledger: Why? Why?") && detail.endsWith("Why?…"), detail);
  assert.ok(detail.length <= "ledger: ".length + EXCERPT_CHARS + 1, detail.length);
});
