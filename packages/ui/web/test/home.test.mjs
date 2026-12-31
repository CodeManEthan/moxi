import assert from "node:assert/strict";
import test from "node:test";

import { anyNeeds, CLEAR_PX, COLUMN_PX, columnBox, columnMoves, DESK_CLEAR_PX, DESK_COLUMN_PX, deskBeside, FIGURES_MAX, handedFacts, homeSentence, inOrder, optionsReserve, readFacts, readReport, REPORT_FIGURES_MAX, readSide, rowMode, rowOpen, shownRows, SIDE_FROM_PX, sideMargin } from "../src/home-model.ts";

const entry = (key, order, detail) => ({ key, order, report: readReport(detail) });
const keys = (entries) => shownRows(entries).map((item) => item.key);

test("null, and anything that is not a report, is nothing to report", () => {
  for (const detail of [null, undefined, "text", 3, {}, { parts: "text" }, { text: "x" }]) {
    assert.equal(readReport(detail), null);
  }
});

test("a report: its parts in order, the heavy ones, the time, and what it leaves out", () => {
  assert.deepEqual(readReport({ parts: [{ text: "2 running", heavy: true }, { text: " · one goes cold" }, { text: 3 }, {}, null],
                                time: "read 19:08" }),
                   { parts: [{ text: "2 running", heavy: true }, { text: " · one goes cold", heavy: false }],
                     time: "read 19:08", needs: 0, opens: false, open: false, bare: false, items: [], figures: [],
                     also: null, unread: false });
  assert.deepEqual(readReport({ parts: [] }),
                   { parts: [], time: "", needs: 0, opens: false, open: false, bare: false, items: [], figures: [],
                     also: null, unread: false });
});

test("needs counts only as a number above 0, and open only with opens", () => {
  assert.equal(readReport({ parts: [], needs: 20 }).needs, 20);
  for (const needs of [0, -1, "10", NaN, Infinity, true]) assert.equal(readReport({ parts: [], needs }).needs, 0);
  assert.equal(readReport({ parts: [], open: true }).open, false);
  assert.equal(readReport({ parts: [], opens: true, open: true }).open, true);
});

test("bare counts only on a row held open", () => {
  assert.equal(readReport({ parts: [], opens: true, open: true, bare: true }).bare, true);
  assert.equal(readReport({ parts: [], opens: true, bare: true }).bare, false);
  assert.equal(readReport({ parts: [], bare: true }).bare, false);
  assert.equal(readReport({ parts: [], opens: true, open: true, bare: "yes" }).bare, false);
});

const item = (extra = {}) => ({ key: "20261201-1614-x", title: "planner", words: "goes cold at 05:07 PM", ...extra });
const figure = (extra = {}) => ({ label: "running", value: 3, ...extra });

test("an item keeps its fields, and its needs is its own above 0, else the report's", () => {
  const report = readReport({ parts: [], needs: 20, items: [
    item({ needs: 10, harness: "claude", harness_label: "Claude Code", model: "opus", detail: "slot 4",
           href: "/m/launcher/sessions/x", noun: { one: "session", many: "sessions" } }),
    item({ key: "two", needs: 0, noun: { one: "question" } }), item({ key: "three", needs: "10", noun: "questions" }),
    item({ key: "four" }),
  ] });
  assert.deepEqual(report.items[0], {
    key: "20261201-1614-x", title: "planner", words: "goes cold at 05:07 PM", needs: 10, harness: "claude",
    harness_label: "Claude Code", model: "opus", detail: "slot 4", href: "/m/launcher/sessions/x",
    noun: { one: "session", many: "sessions" } });
  assert.deepEqual(report.items.slice(1).map((one) => [one.key, one.needs]), [["two", 20], ["three", 20], ["four", 20]]);
  assert.deepEqual(report.items[3], { key: "four", title: "planner", words: "goes cold at 05:07 PM", needs: 20,
                                      harness: null, harness_label: null, model: null, detail: null, href: null,
                                      noun: null });
  assert.deepEqual(report.items.slice(1, 3).map((one) => one.noun), [null, null]);
});

test("items are read only while the report needs the user, every one of them", () => {
  const many = Array.from({ length: 40 }, (_, at) => item({ key: `k${at}` }));
  assert.equal(readReport({ parts: [], needs: 30, items: many }).items.length, 40);
  for (const needs of [undefined, 0, -5, "20"]) assert.deepEqual(readReport({ parts: [], needs, items: many }).items, []);
  assert.deepEqual(readReport({ parts: [], needs: 20, items: "x" }).items, []);
  assert.deepEqual(readReport({ parts: [], needs: 20 }).items, []);
});

test("an item that breaks its type is left out, and a second item with a key already taken", () => {
  const items = [null, "x", item({ key: "" }), item({ key: 3 }), item({ title: "" }), item({ title: "two\nlines" }),
                 item({ title: 7 }), item({ words: "" }), item({ words: null }), item(), item({ title: "again" })];
  const read = readReport({ parts: [], needs: 20, items }).items;
  assert.deepEqual(read.map((one) => [one.key, one.title]), [["20261201-1614-x", "planner"]]);
});

test("an item's optional field of the wrong type reads as none, and so does an href that is no web address", () => {
  const wrong = readReport({ parts: [], needs: 20, items: [item({ harness: 3, harness_label: "", model: [], detail: {},
                                                                   href: "javascript:alert(1)" })] }).items[0];
  assert.deepEqual([wrong.harness, wrong.harness_label, wrong.model, wrong.detail, wrong.href], [null, null, null, null, null]);
  const href = (value) => readReport({ parts: [], needs: 20, items: [item({ href: value })] }).items[0].href;
  for (const kept of ["/m/comms/", "https://example.com/x", "http://example.com", "page?x=1"]) assert.equal(href(kept), kept);
  for (const dropped of ["data:text/html,x", "mailto:a@b.c", "", 4]) assert.equal(href(dropped), null);
});

test("figures: a count, a meter with its tick, and what each leaves out", () => {
  const read = readReport({ parts: [], figures: [
    figure(), figure({ label: "Codex weekly", value: 92, unit: "%", max: 100, tick: 61, harness: "codex",
                       harness_label: "Codex" }),
    figure({ label: "jobs", value: 2, tick: 5 }), figure({ label: "zero", value: 0, max: 0, unit: 3 }),
  ] }).figures;
  assert.deepEqual(read, [
    { label: "running", value: 3, unit: null, max: null, tick: null, harness: null, harness_label: null },
    { label: "Codex weekly", value: 92, unit: "%", max: 100, tick: 61, harness: "codex", harness_label: "Codex" },
    { label: "jobs", value: 2, unit: null, max: null, tick: null, harness: null, harness_label: null },
    { label: "zero", value: 0, unit: null, max: null, tick: null, harness: null, harness_label: null },
  ]);
  assert.deepEqual(readReport({ parts: [], needs: 30, figures: [figure()] }).figures.length, 1, "with needs too");
});

test("a figure without a one-line label or a finite value is left out, and past twelve no more are read", () => {
  const broken = [null, figure({ label: "" }), figure({ label: "a\nb" }), figure({ value: "3" }), figure({ value: NaN }),
                  figure({ value: Infinity }), figure({ label: 5 })];
  assert.deepEqual(readReport({ parts: [], figures: broken }).figures, []);
  const many = Array.from({ length: 13 }, (_, at) => figure({ label: `f${at}` }));
  const labels = (count) => Array.from({ length: count }, (_, at) => `f${at}`);
  assert.equal(REPORT_FIGURES_MAX, 12);
  // Twelve are kept, thirteen keep twelve.
  assert.deepEqual(readReport({ parts: [], figures: many.slice(0, 12) }).figures.map((one) => one.label), labels(12));
  const read = readReport({ parts: [], figures: [broken[1], ...many] }).figures;
  assert.deepEqual(read.map((one) => one.label), labels(12));
  // A fact still keeps six.
  assert.equal(FIGURES_MAX, 6);
  const [fact] = readFacts({ facts: [{ key: "claude/s1", figures: many }] });
  assert.deepEqual(fact.figures.map((one) => one.label), labels(6));
  assert.deepEqual(readReport({ parts: [], figures: "x" }).figures, []);
});

test("a row shows only once its component has reported", () => {
  const rows = [entry("a.one", 100, null), entry("b.two", 200, { parts: [{ text: "x" }] })];
  assert.deepEqual(keys(rows), ["b.two"]);
  assert.deepEqual(keys([entry("a.one", 100, null)]), []);
});

test("rows keep their fixed places while none needs the user", () => {
  const said = { parts: [{ text: "x" }] };
  assert.deepEqual(keys([entry("a", 100, said), entry("b", 200, said), entry("c", 900, said)]), ["a", "b", "c"]);
});

test("a row that needs the user sits above every row that does not, lower needs first, then by order", () => {
  const said = (needs) => ({ parts: [{ text: "x" }], needs });
  const rows = [entry("quiet", 100, said(0)), entry("runs-out", 150, said(40)), entry("broken-late", 900, said(30)),
                entry("blocked", 300, said(10)), entry("broken-early", 200, said(30)), entry("silent", 50, null)];
  assert.deepEqual(keys(rows), ["blocked", "broken-early", "broken-late", "runs-out", "quiet"]);
  assert.equal(anyNeeds(rows), true);
  assert.equal(anyNeeds([entry("quiet", 100, said(0)), entry("silent", 50, null)]), false);
});

test("the document order is the order seen: the shown rows as they show, then the silent ones in place", () => {
  const said = (needs) => ({ parts: [{ text: "x" }], needs });
  const rows = [entry("silent-early", 50, null), entry("quiet", 100, said(0)), entry("silent-late", 500, null),
                entry("waits", 200, said(20)), entry("broken", 900, said(30))];
  const order = (entries) => inOrder(entries).map((item) => item.key);
  assert.deepEqual(order(rows), ["waits", "broken", "quiet", "silent-early", "silent-late"]);
  // The same objects, each once, so a renderer keyed on them moves elements and makes none.
  assert.equal(new Set(inOrder(rows)).size, rows.length);
  for (const item of inOrder(rows)) assert.ok(rows.includes(item));
  // A row that stops needing the user goes back to its fixed place; one that goes silent drops below.
  rows[3].report = readReport(said(0));
  rows[4].report = null;
  assert.deepEqual(order(rows), ["quiet", "waits", "silent-early", "silent-late", "broken"]);
  assert.deepEqual(order([]), []);
});

test("a row without opens is a link, one with opens a toggle, one held open neither", () => {
  assert.equal(rowMode(readReport({ parts: [] })), "link");
  assert.equal(rowMode(readReport({ parts: [], opens: true })), "toggle");
  assert.equal(rowMode(readReport({ parts: [], opens: true, open: true })), "held");
});

test("a component is shown under its row after a click or while it holds itself open", () => {
  const toggle = readReport({ parts: [], opens: true });
  assert.equal(rowOpen(toggle, false), false);
  assert.equal(rowOpen(toggle, true), true);
  assert.equal(rowOpen(readReport({ parts: [], opens: true, open: true }), false), true);
  // A click that came before the component stopped opening shows nothing.
  assert.equal(rowOpen(readReport({ parts: [] }), true), false);
  assert.equal(rowOpen(null, true), false);
});

test("a side panel's width is a number above 0, and anything else is no panel", () => {
  assert.equal(readSide({ width: 400 }), 400);
  assert.equal(readSide({ width: 312.5 }), 312.5);
  for (const detail of [null, undefined, 400, "400", {}, { width: 0 }, { width: -400 }, { width: "400" },
                        { width: NaN }, { width: Infinity }, { width: true }]) {
    assert.equal(readSide(detail), 0);
  }
});

// The column's centre in a window `inner` px wide, where the block that holds the
// column is `block` px wide and centred in the window, as the browser works the margin out.
function columnCentre(inner, block, width) {
  const [, less] = /^calc\(50% - ([\d.]+)px\)$/.exec(sideMargin(width));
  return (inner - block) / 2 + block / 2 - Number(less) + 340;
}

test("beside a side panel the column's centre is the centre of the window less the panel", () => {
  assert.equal(sideMargin(400), "calc(50% - 540px)");
  assert.equal(columnCentre(1400, 1136, 400), (1400 - 400) / 2);
  assert.equal(columnCentre(SIDE_FROM_PX, SIDE_FROM_PX - 64, 400), (SIDE_FROM_PX - 400) / 2);
  assert.equal(columnCentre(1920, 1136, 321), (1920 - 321) / 2);
});

test("no panel leaves the column centred, and the panel moves it from 1100 px of window", () => {
  assert.equal(sideMargin(0), "");
  assert.equal(SIDE_FROM_PX, 1100);
  assert.equal(COLUMN_PX, 680);
  assert.equal(CLEAR_PX, 700);
});

test("the column centres in the page area less what the options panel still covers", () => {
  assert.equal(optionsReserve(400, 44), 356);
  assert.equal(optionsReserve(400, 340), 60);
  assert.equal(optionsReserve(40, 44), 0);
  assert.equal(optionsReserve(0, 0), 0);
  assert.equal(columnMoves(820, 60), true);
  assert.equal(columnMoves(700, 0), true);
  assert.equal(columnMoves(700, 356), false);
  // Both sides docked: at 1440 the room is 756 and the column stays 680; at 1280 the room
  // is 596 and the column narrows to it. At 1024, left docked and the right a strip, the
  // room is 636.
  assert.deepEqual(columnBox(820, 0), { room: 756, width: 680 });
  assert.deepEqual(columnBox(660, 0), { room: 596, width: 596 });
  assert.deepEqual(columnBox(700, 0), { room: 636, width: 636 });
  assert.deepEqual(columnBox(820, 60), { room: 696, width: 680 });
});

test("a facts report: each fact by key with its fields, and null for nothing to report", () => {
  for (const detail of [null, undefined, 3, {}, { facts: "x" }]) assert.equal(readFacts(detail), null);
  assert.deepEqual(readFacts({ facts: [] }), []);
  assert.deepEqual(readFacts({ facts: [
    { key: "s1", name: "planner", mark: "working", words: "in a turn" }, { key: "s2", mark: "idle" },
    { key: "s3", mark: "busy", words: "busy" }, { key: "s4", name: "two\nlines", mark: "asleep" },
    { key: "s1", name: "again" }, { key: "", name: "x" }, { name: "x" }, null, "s5",
    { key: "s6", name: 3, words: "" },
  ] }), [{ key: "s1", name: "planner", mark: "working", words: "in a turn" }, { key: "s2", mark: "idle" },
         { key: "s3", words: "busy" }]);
});

const source = (about, order, facts) => ({ about: [about], order, facts });

test("facts are merged by key, the lower order winning each field, and only of the kind asked for", () => {
  const sources = [
    source("session", 200, [{ key: "s1", name: "later", mark: "idle", words: "quiet" }, { key: "s2", name: "only" }]),
    source("session", 100, [{ key: "s1", name: "planner" }]),
    source("harness", 1, [{ key: "s1", name: "a harness" }]),
    source("session", 50, null),
  ];
  assert.deepEqual({ ...handedFacts(sources, "session", []) }, {
    s1: { name: "planner", mark: "idle", words: "quiet" }, s2: { name: "only" } });
  assert.deepEqual({ ...handedFacts(sources, "harness", []) }, { s1: { name: "a harness" } });
  assert.deepEqual({ ...handedFacts([], "session", []) }, {});
  const tie = [source("session", 100, [{ key: "s1", name: "first" }]), source("session", 100, [{ key: "s1", name: "second" }])];
  assert.equal(handedFacts(tie, "session", []).s1.name, "first");
});

test("a fact's yours is kept only as true beside its words", () => {
  assert.deepEqual(readFacts({ facts: [
    { key: "s1", mark: "idle", words: "waiting on you", yours: true }, { key: "s2", words: "idle", yours: "yes" },
    { key: "s3", mark: "working", yours: true }, { key: "s4", yours: true }, { key: "s5", words: "", yours: true },
  ] }), [{ key: "s1", mark: "idle", words: "waiting on you", yours: true }, { key: "s2", words: "idle" },
         { key: "s3", mark: "working" }]);
});

test("yours goes with the words of the source they come from, never from another", () => {
  const asks = source("session", 20, readFacts({ facts: [{ key: "s1", mark: "idle", words: "waiting on you", yours: true }] }));
  const plain = source("session", 10, readFacts({ facts: [{ key: "s1", words: "in a turn" }] }));
  const later = source("session", 30, readFacts({ facts: [{ key: "s1", words: "quiet" }] }));
  assert.deepEqual({ ...handedFacts([asks], "session", []) }, { s1: { mark: "idle", words: "waiting on you", yours: true } });
  // Words from a source ahead of the one that asks take no yours of its.
  assert.deepEqual({ ...handedFacts([asks, plain], "session", []) }, { s1: { mark: "idle", words: "in a turn" } });
  // The asking source's words win over a later one's, and keep their yours.
  assert.deepEqual({ ...handedFacts([later, asks], "session", []) }, { s1: { mark: "idle", words: "waiting on you", yours: true } });
  // A yours with no words, from a source a facts component made by hand, is no yours.
  const bare = source("session", 5, [{ key: "s1", yours: true }]);
  assert.deepEqual({ ...handedFacts([bare, later], "session", []) }, { s1: { words: "quiet" } });
});

test("a harness takes every figure that names it, in the reports' order, and a session takes none", () => {
  const reports = [
    readReport({ parts: [], figures: [{ label: "Codex weekly", value: 92, unit: "%", max: 100, harness: "codex" },
                                      { label: "jobs", value: 2 }] }),
    null,
    readReport({ parts: [], figures: [{ label: "Codex", value: 2, harness: "codex" }, { label: "Claude Code", value: 9, harness: "claude" }] }),
  ];
  const handed = handedFacts([source("harness", 1, [{ key: "claude", name: "Claude" }])], "harness", reports);
  assert.deepEqual(Object.keys(handed).sort(), ["claude", "codex"]);
  assert.deepEqual(handed.codex.figures.map((one) => one.label), ["Codex weekly", "Codex"]);
  assert.deepEqual(handed.claude, { name: "Claude", figures: [reports[2].figures[1]] });
  assert.deepEqual({ ...handedFacts([], "session", reports) }, {});
});

test("the facts have no prototype, so a key that names an object's own field finds only a fact", () => {
  const handed = handedFacts([source("session", 1, [{ key: "__proto__", name: "odd" }, { key: "toString", name: "t" }])], "session", []);
  assert.deepEqual(Object.keys(handed), ["__proto__", "toString"]);
  assert.equal(Object.getPrototypeOf(handed), null);
  assert.equal(handed.toString.name, "t");
  assert.equal(handed.__proto__.name, "odd");
  assert.equal(handedFacts([], "session", []).constructor, undefined);
});

test("also needs a one-line text and a link, and unread counts only as true", () => {
  const also = { text: "125 jobs and 66 switches also wait on the Rounds page", href: "/m/rounds/" };
  assert.deepEqual(readReport({ parts: [], also }).also, also);
  for (const wrong of [{ text: "x" }, { href: "/m/rounds/" }, { text: "two\nlines", href: "/" }, { text: "x", href: "javascript:alert(1)" }, "x"]) {
    assert.equal(readReport({ parts: [], also: wrong }).also, null);
  }
  assert.equal(readReport({ parts: [], unread: true }).unread, true);
  for (const unread of [1, "true", false]) assert.equal(readReport({ parts: [], unread }).unread, false);
});

test("a fact reads its figures, its work and its since, and leaves out what breaks their types", () => {
  const [fact] = readFacts({ facts: [{ key: "s1", figures: [{ label: "context", value: 41, unit: "%", max: 100 }, { label: 3 }],
                                       work: { text: "B3 build", href: "/m/rounds/" }, since: "2026-12-24T12:00:00Z" }] });
  assert.deepEqual(fact, { key: "s1", figures: [{ label: "context", value: 41, unit: "%", max: 100, tick: null, harness: null,
                                                  harness_label: null }],
                           work: { text: "B3 build", href: "/m/rounds/" }, since: "2026-12-24T12:00:00Z" });
  assert.deepEqual(readFacts({ facts: [{ key: "s1", work: { text: "x", href: "javascript:x" } }] })[0].work, { text: "x" });
  assert.deepEqual(readFacts({ facts: [{ key: "s1", figures: [], work: { href: "/" }, since: "soon" }, { key: "s2", name: "n" }] }),
                   [{ key: "s2", name: "n" }]);
  const many = Array.from({ length: FIGURES_MAX + 2 }, (_, at) => ({ label: `f${at}`, value: at }));
  assert.equal(readFacts({ facts: [{ key: "s1", figures: many }] })[0].figures.length, FIGURES_MAX);
});

test("a source about a list of kinds gives each kind its facts, and its fields merge as names do", () => {
  const both = { about: ["session", "harness"], order: 1, facts: [{ key: "claude", work: { text: "w" }, since: "2026-12-24T12:00:00Z" },
                                                                  { key: "claude/s1", figures: [{ label: "context", value: 9 }] }] };
  const later = source("session", 9, [{ key: "claude/s1", figures: [{ label: "other", value: 1 }], since: "2026-12-24T13:00:00Z" }]);
  const sources = [later, both].map((one) => ({ ...one, facts: readFacts({ facts: one.facts }) }));
  const session = handedFacts(sources, "session", []);
  assert.deepEqual(session["claude/s1"].figures.map((one) => one.label), ["context"]);
  assert.equal(session["claude/s1"].since, "2026-12-24T13:00:00Z");
  assert.deepEqual(handedFacts(sources, "harness", []).claude.work, { text: "w" });
});

test("a harness takes as notes the items at needs 40 or more that name it, and its source's figures stay its own", () => {
  const reports = [
    readReport({ parts: [], needs: 40, items: [{ key: "w", title: "Codex weekly", words: "runs out about 3:40 PM", harness: "codex" },
                                               { key: "q", title: "x", words: "y", needs: 20, harness: "codex" },
                                               { key: "n", title: "x", words: "no harness" }] }),
    readReport({ parts: [], needs: 30, items: [{ key: "f", title: "x", words: "broken", harness: "codex" }],
                 figures: [{ label: "Codex", value: 2, harness: "codex" }] }),
  ];
  const own = [{ label: "plan", value: 1 }];
  const handed = handedFacts([source("harness", 1, [{ key: "codex", figures: own }])], "harness", reports);
  assert.deepEqual(handed.codex.notes.map((one) => one.key), ["w"]);
  assert.deepEqual(handed.codex.figures.map((one) => one.label), ["plan", "Codex"]);
  assert.equal(own.length, 1);
  assert.equal(handedFacts([], "session", reports).codex, undefined);
});

test("the desk's column narrows to the room beside a side panel, 32 px clear at each side", () => {
  for (const [area, width] of [[1024, 560], [1280, 816], [1400, 936], [1520, 1056], [1600, 1120], [1920, 1120]]) {
    assert.deepEqual(deskBeside(area, 400), { width, margin: `calc(50% - ${(width + 400) / 2}px)` });
    // The block that holds the column is centred, so 50% of it stands at the middle of the area.
    const left = area / 2 - (width + 400) / 2;
    assert.equal(left, area - 400 - (left + width));
    assert.ok(left >= 32);
  }
  assert.equal(DESK_COLUMN_PX, 1120);
});

test("with no panel, or no room for the desk's column and the panel, the column stays", () => {
  assert.equal(deskBeside(1400, 0), null);
  assert.equal(DESK_CLEAR_PX, 600);
  assert.notEqual(deskBeside(1000, 400), null);
  assert.equal(deskBeside(999, 400), null);
  assert.equal(columnMoves(1000, 356, DESK_CLEAR_PX), true);
  assert.equal(columnMoves(1000, 356), false);
});

test("Home's sentence for the phone says what stays at the desk, and none without launcher", () => {
  assert.equal(homeSentence(false, true), "Launch and answer at the desk.");
  assert.equal(homeSentence(true, true), "Launch at the desk.");
  assert.equal(homeSentence(false, false), null);
  assert.equal(homeSentence(true, false), null);
});
