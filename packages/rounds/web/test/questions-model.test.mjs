import assert from "node:assert/strict";
import test from "node:test";

import {
  FIGURE, KEY, namesWords, questionsReport, questionsWord, questionWords, WAITS,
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
    detail: "kestrel/ledger: Which name does the export keep? · "
      + "kestrel/billing-export: Should the ledger read archived rows too? · and 1 more",
  }]);
  assert.equal(KEY, "questions");
});

test("one question waits, and its detail is that question alone", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "Which name?")]));
  assert.deepEqual(report.items, [{ key: KEY, title: "1 question", words: "1 question waits on you",
                                    detail: "kestrel/ledger: Which name?" }]);
  assert.deepEqual(report.parts, [{ text: "1 question", heavy: true }, { text: " waits on you · kestrel/ledger" }]);
});

test("two questions show both, with no more after them", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1", "A?"), question("kestrel/ledger", "Q2", "B?")]));
  assert.equal(report.items[0].detail, "kestrel/ledger: A? · kestrel/ledger: B?");
});

test("the line names the rounds that hold questions once each, in the order their questions come", () => {
  const report = questionsReport(board([question("kestrel/ledger", "Q1"), question("kestrel/billing-export", "Q1"),
                                        question("kestrel/ledger", "Q2")]));
  assert.deepEqual(report.parts, [{ text: "3 questions", heavy: true },
                                  { text: " wait on you · kestrel/ledger and kestrel/billing-export" }]);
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
