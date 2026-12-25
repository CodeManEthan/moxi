import assert from "node:assert/strict";
import test from "node:test";

import { countedItems, countOf, GROUP_SHOWN, NeedsList, needsWords, nothingAtAll, nounWords, readHanded, runningWords,
         shownItems, unreadWords } from "../src/home-count-model.ts";
import { readReport } from "../src/home-model.ts";

const sender = (key, detail, extra = {}) => ({ key, title: key, order: 500, page: `/m/${key}/`, tools: false, failed: false,
                                               report: readReport(detail), ...extra });
const item = (key, extra = {}) => ({ key, title: key, words: "waits for you", ...extra });
const listed = (count) => count.groups.flatMap((group) => group.items.map((one) => `${group.key}:${one.key}`));

test("the number is the list: every item at needs 20, a line with no items as one item, by sender order", () => {
  const count = countOf([
    sender("mail", { parts: [{ text: "Mail for 2 names", heavy: true }], needs: 20 }, { order: 300 }),
    sender("questions", { parts: [{ text: "3 questions" }], needs: 20, items: [item("q1"), item("q2"), item("q3", { needs: 40 })] },
           { order: 150 }),
    sender("health", { parts: [{ text: "1 check failing", heavy: true }, { text: " · detail" }], needs: 30, opens: true },
           { order: 900 }),
    sender("usage", { parts: [{ text: "runs out" }], needs: 40, items: [item("w", { harness: "codex" })] }, { order: 200 }),
    sender("quiet", null),
  ]);
  assert.deepEqual(listed(count), ["questions:q1", "questions:q2", "mail:line"]);
  assert.equal(count.needs, 3);
  assert.equal(count.needs, count.groups.reduce((sum, group) => sum + group.items.length, 0));
  const [line] = count.groups[1].items;
  assert.deepEqual([line.title, line.words, line.href], ["mail", "Mail for 2 names", "/m/mail/"]);
  assert.deepEqual(count.failing, [{ key: "health", words: "1 check failing", opens: true, page: "/m/health/" }]);
});

test("a section's failing words never open it, since it stands on the page already", () => {
  const detail = { parts: [{ text: "1 lane down", heavy: true }], needs: 30, opens: true };
  assert.equal(countOf([sender("health", detail)]).failing[0].opens, true);
  assert.equal(countOf([sender("agents", detail, { section: true })]).failing[0].opens, false);
});

test("needs 30 and 40 are never counted, as a report's needs or an item's", () => {
  for (const needs of [30, 39, 40, 50]) {
    assert.deepEqual(countedItems(sender("x", { parts: [{ text: "line" }], needs })), []);
    assert.deepEqual(countedItems(sender("x", { parts: [], needs: 20, items: [item("a", { needs })] })), []);
  }
  assert.equal(countOf([sender("x", { parts: [{ text: "broken" }], needs: 30 })]).failing[0].words, "broken");
  assert.deepEqual(countOf([sender("x", { parts: [{ text: "runs out" }], needs: 40 })]).failing, []);
});

test("what could not be read is named: a failed or refused sender, a report with unread; a silent one is not", () => {
  const count = countOf([
    sender("comms", { parts: [{ text: "Mail" }], needs: 20, unread: true }, { title: "Comms" }),
    sender("silent", null),
    sender("rounds", null, { failed: true, title: "Questions" }),
  ]);
  assert.deepEqual(count.unread, ["Comms", "Questions"]);
  assert.equal(unreadWords(count.unread), "couldn't read Comms, Questions");
  assert.equal(count.needs, 1);
  assert.deepEqual(countOf([sender("comms", { parts: [{ text: "Mail" }], needs: 20 })]).unread, []);
  assert.equal(unreadWords([]), "");
});

test("also stands apart: it changes neither the number nor any group's count", () => {
  const also = { text: "125 jobs and 66 switches also wait on the Rounds page", href: "/m/rounds/" };
  const plain = countOf([sender("rounds", { parts: [], needs: 20, items: [item("q1")] })]);
  const more = countOf([sender("rounds", { parts: [], needs: 20, items: [item("q1")], also })]);
  assert.deepEqual(more.also, [also]);
  assert.deepEqual([more.needs, more.groups], [plain.needs, plain.groups]);
  const alone = countOf([sender("rounds", { parts: [], also })]);
  assert.deepEqual([alone.needs, alone.groups, alone.also], [0, [], [also]]);
});

test("running and jobs come from the tools section's count figures only", () => {
  const figures = [{ label: "Claude Code", value: 9, harness: "claude" }, { label: "Codex", value: 3, harness: "codex" },
                   { label: "Codex weekly", value: 92, max: 100, harness: "codex" },
                   { label: "jobs running", value: 2 }, { label: "held", value: 0 }, { label: "waiting", value: 110 }];
  const count = countOf([sender("tools", { parts: [], figures }, { tools: true }),
                         sender("row", { parts: [], figures: [{ label: "x", value: 5, harness: "claude" }] })]);
  assert.equal(count.running, 12);
  assert.equal(count.jobs, "2 jobs running, 110 waiting");
  assert.equal(runningWords(count.running), "12 running");
  assert.equal(nothingAtAll(count), false);
});

test("with nothing at all the line says nothing runs and nothing needs you", () => {
  const count = countOf([sender("tools", { parts: [] }, { tools: true }), sender("quiet", null)]);
  assert.equal(runningWords(count.running), "Nothing running");
  assert.equal(nothingAtAll(count), true);
  assert.equal(needsWords(0), "");
  assert.equal(needsWords(1), "1 needs you");
  assert.equal(needsWords(6), "6 need you");
});

test("a group of more than ten shows ten and says how many more, and opened shows them all", () => {
  const items = Array.from({ length: 45 }, (_, at) => item(`q${at}`));
  const [group] = countOf([sender("rounds", { parts: [], needs: 20, items })]).groups;
  const closed = shownItems(group, false);
  assert.equal(closed.items.length, GROUP_SHOWN);
  assert.equal(closed.left, 35);
  assert.deepEqual(shownItems(group, true), { items: group.items, left: 0 });
  const small = countOf([sender("rounds", { parts: [], needs: 20, items: items.slice(0, 10) })]).groups[0];
  assert.equal(shownItems(small, false).left, 0);
});

test("the tile's parts add up to the count: by noun, first seen first, and the rest as other", () => {
  const question = { one: "question", many: "questions" };
  const count = countOf([
    sender("rounds", { parts: [], needs: 20, items: [item("q1", { noun: question }), item("q2", { noun: question }),
                                                    item("d1", { noun: { one: "decision", many: "decisions" } })] }),
    sender("comms", { parts: [{ text: "Mail for 2 names" }], needs: 20 }),
    sender("more", { parts: [], needs: 20, items: [item("q3", { noun: question }), item("x")] }),
  ]);
  assert.equal(nounWords(count), "3 questions, 1 decision, 2 other");
  assert.equal(nounWords(countOf([])), "");
});

test("the shell's list keeps a sender's report until Home hears from it again, and drops one no longer named", () => {
  const list = new NeedsList();
  assert.equal(list.heard, false);
  const needs = (key, n) => ({ ...sender(key, { parts: [], needs: 20, items: Array.from({ length: n }, (_, at) => item(`${key}${at}`)) }),
                               heard: true });
  list.take([needs("rounds", 3), needs("comms", 1)]);
  assert.equal(list.heard, true);
  assert.equal(list.count().needs, 4);
  // Home drew again: its rows have not reported yet, so the list keeps what it had.
  list.take([{ ...sender("rounds", null), heard: false }, { ...sender("comms", null), heard: false }]);
  assert.equal(list.count().needs, 4);
  // Each row's new report replaces its own part; one that says nothing now counts nothing.
  list.take([needs("rounds", 2), { ...sender("comms", null), heard: false }]);
  assert.equal(list.count().needs, 3);
  list.take([needs("rounds", 2), { ...sender("comms", null), heard: true }]);
  assert.equal(list.count().needs, 2);
  list.take([needs("rounds", 2)]);
  list.take([{ ...sender("comms", null), heard: false }]);
  assert.equal(list.count().needs, 0);
  list.clear();
  assert.equal(list.heard, false);
});

test("the list is blank until a sender has reported, and a failed one counts as heard", () => {
  const list = new NeedsList();
  list.take([{ ...sender("rounds", null), heard: false }]);
  assert.equal(list.heard, false);
  // Home draws again before any row has reported: still nothing heard.
  list.take([{ ...sender("rounds", null), heard: false }]);
  assert.equal(list.heard, false);
  list.take([{ ...sender("rounds", null), failed: true, heard: true }]);
  assert.equal(list.heard, true);
  assert.deepEqual(list.count().unread, ["rounds"]);
});

test("handed senders come from the event's list only", () => {
  assert.equal(readHanded(null), null);
  assert.equal(readHanded({ senders: "x" }), null);
  assert.deepEqual(readHanded({ senders: [null, 3, { key: "a" }] }), [{ key: "a" }]);
});
