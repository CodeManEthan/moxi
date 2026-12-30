import assert from "node:assert/strict";
import test from "node:test";

import {
  aKind, actLanded, drawnPins, dropMove, dueAct, emptyWords, fileLine, FIND_MAX, findLines, gapAt, isKeyTooLong, kindsPhrase,
  matches, moreItem, moreLine, moreWords, nameOf, NO_REPORT, optionStep, pinId, placeWords, readFolded, readOptions,
  readReport,
  SHOWN_MAX, shownCount, stepMove, stripFit, stripLabel, stripRoom, waitingCount,
} from "../src/pinned-model.ts";

const pin = (kind, key, label = key) => ({ kind, key, label, at: "2026-12-24T12:00:00Z" });

test("the words with no pin name each kind announced, hyphens as spaces", () => {
  assert.equal(emptyWords(["round"]), "Nothing pinned yet. Pin a round to keep it here.");
  assert.equal(emptyWords(["work-session", "round"]), "Nothing pinned yet. Pin a work session or a round to keep it here.");
  assert.equal(kindsPhrase(["x", "y", "z"]), "an x, a y or a z");
  assert.equal(kindsPhrase(["item", "note", "agent-run"]), "an item, a note or an agent run");
  assert.equal(aKind("hook"), "a hook");
  assert.equal(aKind("issue"), "an issue");
  assert.equal(kindsPhrase([]), "");
});

test("the file's state is one dim line, and on the phone unreadable says its first sentence", () => {
  assert.equal(fileLine("ok", null, false), "");
  assert.equal(fileLine("unreadable", null, false),
               "The pins file can't be read. Your next pin starts a new list and keeps the old file beside it.");
  assert.equal(fileLine("unreadable", null, true), "The pins file can't be read.");
  assert.equal(fileLine("aside", "pins.unreadable-2.json", false),
               "The old pins file couldn't be read. It is kept beside the new one as pins.unreadable-2.json.");
  assert.equal(fileLine("aside", null, false), "");
  assert.equal(fileLine("unavailable", null, true), "The pins file can't be opened. Pins can't be changed now.");
  assert.equal(fileLine("other", null, false), "");
});

test("only the pins of an announced kind are drawn, in their order", () => {
  const pins = [pin("round", "a"), pin("lane", "b"), pin("note", "c"), pin("round", "d")];
  assert.deepEqual(drawnPins(pins, ["round", "note"]).map((item) => item.key), ["a", "c", "d"]);
  assert.deepEqual(drawnPins(pins, []), []);
  assert.equal(pinId("round", "a"), JSON.stringify(["round", "a"]));
  assert.notEqual(pinId("round", "a,b"), pinId("round,a", "b"));
});

test("a move by keys goes one place and names the pin that then follows, none at the end", () => {
  const ids = ["a", "b", "c", "d"];
  assert.deepEqual(stepMove(ids, 2, -1), { to: 1, before: "b" });
  assert.deepEqual(stepMove(ids, 1, 1), { to: 2, before: "d" });
  assert.deepEqual(stepMove(ids, 2, 1), { to: 3, before: null });
  assert.equal(stepMove(ids, 0, -1), null, "at the top nothing happens");
  assert.equal(stepMove(ids, 3, 1), null, "at the foot nothing happens");
  assert.equal(stepMove(ids, 7, 1), null);
  assert.equal(placeWords("Round 3", 1, 6), "Round 3, 2 of 6");
});

test("an act is worked out from the order when its turn comes", () => {
  const ids = ["a", "b", "c", "d", "e"];
  assert.deepEqual(dueAct(ids, { kind: "step", id: "a", by: 1 }), { kind: "move", before: "c" });
  assert.deepEqual(dueAct(["b", "a", "c", "d", "e"], { kind: "step", id: "a", by: 1 }), { kind: "move", before: "d" });
  assert.deepEqual(dueAct(["b", "c", "a", "d", "e"], { kind: "step", id: "a", by: 1 }), { kind: "move", before: "e" });
  assert.equal(dueAct(["b", "c", "d", "e", "a"], { kind: "step", id: "a", by: 1 }), null);
  assert.equal(dueAct(ids, { kind: "step", id: "a", by: -1 }), null);
  assert.equal(dueAct(ids, { kind: "step", id: "gone", by: 1 }), null);
  assert.deepEqual(dueAct(ids, { kind: "unpin", id: "b" }), { kind: "unpin" });
  assert.equal(dueAct(ids, { kind: "unpin", id: "gone" }), null);
  assert.deepEqual(dueAct(ids, { kind: "drop", id: "a", before: "d" }), { kind: "move", before: "d" });
  assert.deepEqual(dueAct(ids, { kind: "drop", id: "c", before: null }), { kind: "move", before: null });
  assert.equal(dueAct(ids, { kind: "drop", id: "a", before: "gone" }), null);
  assert.equal(dueAct(ids, { kind: "drop", id: "gone", before: "d" }), null);
  assert.equal(dueAct(["b", "a", "c", "d"], { kind: "drop", id: "a", before: "c" }), null);
  assert.equal(dueAct(["b", "c", "a"], { kind: "drop", id: "a", before: null }), null);
});

test("the rows show an act once its pin has moved or gone", () => {
  const ids = ["a", "b", "c", "d"];
  assert.equal(actLanded(ids, "a", { kind: "move", before: "c" }), false);
  assert.equal(actLanded(["b", "a", "c", "d"], "a", { kind: "move", before: "c" }), true);
  assert.equal(actLanded(["b", "c", "d", "a"], "a", { kind: "move", before: null }), true);
  assert.equal(actLanded(ids, "b", { kind: "unpin" }), false);
  assert.equal(actLanded(["a", "c", "d"], "b", { kind: "unpin" }), true);
  assert.equal(actLanded(["b", "c"], "a", { kind: "move", before: "c" }), false);
});

test("a drop names the pin that then follows, and one that lands where it was moves nothing", () => {
  const ids = ["a", "b", "c", "d"];
  assert.deepEqual(dropMove(ids, 3, 0), { to: 0, before: "a" });
  assert.deepEqual(dropMove(ids, 0, 4), { to: 3, before: null });
  assert.deepEqual(dropMove(ids, 0, 2), { to: 1, before: "c" });
  assert.deepEqual(dropMove(ids, 3, 2), { to: 2, before: "c" });
  assert.equal(dropMove(ids, 1, 1), null);
  assert.equal(dropMove(ids, 1, 2), null);
  assert.equal(dropMove(ids, 1, 5), null);
  const rows = [{ top: 0, bottom: 20 }, { top: 22, bottom: 42 }, { top: 44, bottom: 64 }];
  assert.equal(gapAt(rows, -5), 0);
  assert.equal(gapAt(rows, 9), 0);
  assert.equal(gapAt(rows, 11), 1);
  assert.equal(gapAt(rows, 33), 2);
  assert.equal(gapAt(rows, 60), 3);
  assert.equal(gapAt([], 10), 0);
});

test("12 rows show, then Show all <n>, then Show 12", () => {
  assert.equal(SHOWN_MAX, 12);
  assert.equal(shownCount(5, false), 5);
  assert.equal(shownCount(30, false), 12);
  assert.equal(shownCount(30, true), 30);
  assert.equal(moreWords(12, false), "");
  assert.equal(moreWords(13, false), "Show all 13");
  assert.equal(moreWords(30, true), "Show 12");
});

test("the strip fits its 32 px items 6 px apart with 10 px at both ends, and shows at least one pin", () => {
  assert.equal(stripRoom(0), 0);
  assert.equal(stripRoom(52), 1);
  assert.equal(stripRoom(89), 1);
  assert.equal(stripRoom(90), 2);
  assert.equal(stripRoom(886), 22);
  assert.equal(stripRoom(Number.NaN), 0);
  // 886 px: 22 items, `Pinned` and a section among them.
  assert.deepEqual(stripFit(886, 2, 20), { shown: 20, more: 0 });
  assert.deepEqual(stripFit(886, 2, 21), { shown: 19, more: 2 });
  assert.deepEqual(stripFit(368, 1, 20), { shown: 7, more: 13 });
  assert.deepEqual(stripFit(100, 1, 5), { shown: 1, more: 4 }, "one pin shows however short the strip");
  assert.deepEqual(stripFit(400, 1, 0), { shown: 0, more: 0 });
  assert.deepEqual(moreItem(7), { text: "+7", name: "7 more pins" });
  assert.deepEqual(moreItem(1), { text: "+1", name: "1 more pin" });
});

test("a strip item's label is its kind, its name now and what its row adds", () => {
  assert.equal(stripLabel("round", "Login rework", "2 questions waiting on you"),
               "Pinned round Login rework, 2 questions waiting on you");
  assert.equal(stripLabel("work-session", "planner", ""), "Pinned work session planner");
  const stored = pin("round", "r1", "Stored name");
  assert.equal(nameOf(stored, NO_REPORT), "Stored name");
  assert.equal(nameOf(stored, readReport({ label: "Name now" })), "Name now");
  const reports = [readReport({ count: 2, waits: true }), readReport({ count: 0, waits: true }),
                   readReport({ count: 3 }), readReport({ count: 1, waits: true })];
  assert.equal(waitingCount(reports), 2);
});

test("a wrong report reads as none, field by field", () => {
  assert.deepEqual(readReport(null), NO_REPORT);
  assert.deepEqual(readReport("gone"), NO_REPORT);
  assert.deepEqual(readReport({ label: 3, mark: "purple", count: "2", waits: "yes", words: ["a"], gone: 1 }), NO_REPORT);
  assert.deepEqual(readReport({ label: "two\nlines", count: -1 }), NO_REPORT);
  assert.equal(readReport({ count: 2 }).count, 2);
  assert.deepEqual(readReport({ label: " Round 1 ", mark: "yours", count: 2.7, waits: true, words: "2 waiting", gone: false }),
                   { label: "Round 1", mark: "yours", count: 0, waits: true, words: "2 waiting", gone: false });
  assert.deepEqual(readReport({ gone: true }), { ...NO_REPORT, gone: true });
  assert.equal(readReport({ count: Number.POSITIVE_INFINITY }).count, 0);
});

test("the finder's options leave out a bad item and a key too long to pin", () => {
  const long = "k".repeat(301);
  const answer = readOptions({ items: [
    { key: "r1", label: "Round 1", words: "in review", mark: "done", harness: "claude" },
    { key: "r1", label: "Again" }, { key: "", label: "Blank" }, { key: "r2" }, null,
    { key: long, label: "Long" }, { key: "😀".repeat(300), label: "Emoji", mark: "nope" },
  ] });
  assert.deepEqual(answer.items.map((item) => item.key), ["r1", "😀".repeat(300)]);
  assert.deepEqual(answer.items[0], { key: "r1", label: "Round 1", words: "in review", mark: "done", harness: "claude" });
  assert.equal(answer.items[1].mark, "");
  assert.equal(answer.error, "");
  assert.deepEqual(readOptions({ items: [], error: "The list can't be read." }), { items: [], error: "The list can't be read." });
  assert.deepEqual(readOptions(null), { items: [], error: "" });
  assert.equal(isKeyTooLong(long), true);
  assert.equal(isKeyTooLong("😀".repeat(300)), false);
});

test("the filter takes every word typed from the label, the words or the key, whatever the case", () => {
  const item = { key: "orchard-demo/login-rework", label: "Round Login rework", words: "2 questions", mark: "", harness: "" };
  assert.equal(matches(item, []), true);
  assert.equal(matches(item, ["login", "round"]), true);
  assert.equal(matches(item, ["orchard-demo/"]), true);
  assert.equal(matches(item, ["questions", "2"]), true);
  assert.equal(matches(item, ["login", "landed"]), false);
  const items = Array.from({ length: 80 }, (_, n) => ({ key: `r${n}`, label: `Round ${n}`, words: n % 2 ? "odd" : "even",
                                                      mark: "", harness: "" }));
  assert.equal(findLines(items, "").shown.length, FIND_MAX);
  assert.equal(findLines(items, "").more, 30);
  assert.deepEqual(findLines(items, "  ODD   round 7 ").shown.map((one) => one.key), ["r7", "r17", "r27", "r37", "r47", "r57",
                                                                                   "r67", "r71", "r73", "r75", "r77", "r79"]);
  assert.equal(findLines(items, "none").shown.length, 0);
  assert.equal(moreLine(30), "30 more. Type to narrow.");
});

test("the arrows walk the options and wrap, and the fold reads its kept item", () => {
  assert.equal(optionStep(0, 3, "ArrowDown"), 1);
  assert.equal(optionStep(2, 3, "ArrowDown"), 0);
  assert.equal(optionStep(0, 3, "ArrowUp"), 2);
  assert.equal(optionStep(-1, 3, "ArrowUp"), 2);
  assert.equal(optionStep(0, 0, "ArrowDown"), null);
  assert.equal(optionStep(0, 3, "Enter"), null);
  assert.equal(readFolded("folded"), true);
  assert.equal(readFolded(null), false);
  assert.equal(readFolded("open"), false);
});
