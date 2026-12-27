import assert from "node:assert/strict";
import test from "node:test";

import { healthEntries, healthLine, healthRest } from "../src/health-model.ts";
import {
  BlockHold, HOLD_CAP_MS, catalogueFailure, checksView, componentsView, couldAdd, doctorFailure, footItems, healthMark,
  healthView, installedCount, installedRows, joinAnd, missingLine, modulesSummary, moduleWords, openedBy, ownHolds,
  phoneCounts, pressFailure, problemKind, requiresLine, routeOf, serversView, usedByLine, verdictMark, verdictOf,
} from "../src/modules-model.ts";
import { timesFor } from "../src/times.ts";

const TIMES = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
/** Now, so a kept run's `at` can be today by its exact text. */
const NOW = new Date();
const TODAY_AT = NOW.toISOString().replace(/\.\d+Z$/, "Z");
/** A moment well before today in every zone. */
const OTHER_DAY = "2026-03-04T05:06:00Z";

const row = (module, name, state, extra = {}) => ({ module, name, state, detail: `${name} is ${state}`, fix: null, ...extra });
const run = (rows, extra = {}) => ({ at: TODAY_AT, running: false, rows, error: null, ...extra });
const text = (parts) => parts.map((part) => part.text).join("");
const LISTED = new Set(["ui", "cache"]);

// --- Health --------------------------------------------------------------------------------

test("module words: the core for moxi, a name as it is; lists joined with and", () => {
  assert.equal(moduleWords("moxi"), "the core");
  assert.equal(moduleWords("ui"), "ui");
  assert.equal(joinAnd([]), "");
  assert.equal(joinAnd(["a"]), "a");
  assert.equal(joinAnd(["a", "b"]), "a and b");
  assert.equal(joinAnd(["a", "b", "c"]), "a, b and c");
});

test("Health's line for each kept state, with no check's own text and no clock", () => {
  const checking = healthView(null, LISTED, TIMES);
  assert.equal(text(checking.parts), "Checking…");
  assert.equal(checking.right, "");
  assert.equal(healthView({ at: null, running: true, rows: [], error: null }, LISTED, TIMES).right, "");

  const pass = healthView(run([row("ui", "shell", "ok"), row("cache", "store", "off")]), LISTED, TIMES);
  assert.equal(text(pass.parts), "All checks pass");
  assert.deepEqual(pass.problems, []);
  assert.equal(pass.foot, "", "with nothing wrong the group is the one line");

  const failed = healthView(run([], { error: "moxi doctor ran past 60 s" }), LISTED, TIMES);
  assert.equal(text(failed.parts), "The checks could not run · moxi doctor ran past 60 s");
  assert.equal(failed.checkAgain, true);
  assert.deepEqual(failed.problems, []);

  const warns = healthView(run([row("ui", "a", "warn"), row("ui", "b", "warn"), row("ui", "c", "ok")]), LISTED, TIMES);
  assert.deepEqual(warns.parts, [{ text: "2 warnings" }]);

  const fails = healthView(run([row("ui", "a", "fail"), row("cache", "b", "warn")]), LISTED, TIMES);
  assert.deepEqual(fails.parts, [{ text: "1 check failing", heavy: true }, { text: ", 1 warning" }]);
  assert.ok(!text(fails.parts).includes("is fail"), "the worst detail is not on the line");
});

test("checked <time> through the formatter: today by its exact text, another day as near gives it", () => {
  const today = healthView(run([row("ui", "a", "ok")]), LISTED, TIMES);
  assert.equal(today.right, `checked ${TIMES.clock(TODAY_AT)}`);
  assert.equal(today.right, `checked ${TIMES.near(TODAY_AT)}`);
  const other = healthView(run([row("ui", "a", "ok")], { at: OTHER_DAY }), LISTED, TIMES);
  assert.equal(other.right, `checked ${TIMES.near(OTHER_DAY)}`);
});

test("a run going keeps the kept result, reads Checking again… and the foot says when the rest passed", () => {
  const value = run([row("ui", "a", "fail"), row("ui", "b", "ok")], { running: true, at: OTHER_DAY });
  const view = healthView(value, LISTED, TIMES);
  assert.equal(view.right, "Checking again…");
  assert.equal(view.checkAgain, false);
  assert.equal(view.problems.length, 1);
  assert.equal(view.foot, `Every other check passed at ${TIMES.near(OTHER_DAY)}`);
  assert.equal(healthView({ ...value, running: false }, LISTED, TIMES).foot, "Every other check passes");
});

test("problems: fails then warnings in the doctor's order, the core named, a link only for a listed module or the core", () => {
  const value = run([row("cache", "w1", "warn"), row("moxi", "f1", "fail", { fix: "moxi install x" }),
                     row("stray", "f2", "fail"), row("ui", "w2", "warn")]);
  const view = healthView(value, LISTED, TIMES);
  assert.deepEqual(view.problems.map((p) => [p.module, p.name, p.failing]),
                   [["moxi", "f1", true], ["stray", "f2", true], ["cache", "w1", false], ["ui", "w2", false]]);
  assert.deepEqual(view.problems.map((p) => p.who), ["the core", "stray", "cache", "ui"]);
  assert.deepEqual(view.problems.map((p) => p.link), ["modules/moxi", null, "modules/cache", "modules/ui"]);
  assert.equal(view.problems[0].fix, "moxi install x");
  assert.equal(view.problems[0].detail, "f1 is fail");
  assert.deepEqual(view.parts, [{ text: "2 checks failing", heavy: true }, { text: ", 2 warnings" }],
                   "a stray's problem counts");
  assert.deepEqual(healthView(value, null, TIMES).problems.map((p) => p.link), [null, null, null, null],
                   "before the first ui.modules no name links");
});

test("past five: every fail in full, the warnings folded with their modules named", () => {
  const rows = [row("ui", "f1", "fail"), row("cache", "f2", "fail"),
                row("ui", "w1", "warn"), row("moxi", "w2", "warn"), row("comms", "w3", "warn"), row("ui", "w4", "warn")];
  const view = healthView(run(rows), LISTED, TIMES);
  assert.deepEqual(view.problems.map((p) => p.name), ["f1", "f2"]);
  assert.equal(view.folded.text, "4 warnings, in comms, the core and ui");
  assert.deepEqual(view.folded.problems.map((p) => p.name), ["w1", "w2", "w3", "w4"]);
  const five = healthView(run(rows.slice(0, 5)), LISTED, TIMES);
  assert.equal(five.folded, null, "five is not past five");
  assert.equal(five.problems.length, 5);
  const one = healthView(run([...rows.slice(0, 5).map((r) => ({ ...r, state: "fail" })), row("ui", "w9", "warn")]), LISTED, TIMES);
  assert.equal(one.folded.text, "1 warning, in ui");
});

test("rows with needs are out of Health: no problem, no count, not among the rest", () => {
  const marked = row("ui", "tunnel", "off", { needs: "tunnel" });
  const value = run([row("ui", "a", "fail"), marked]);
  const view = healthView(value, LISTED, TIMES);
  assert.equal(view.foot, "", "the only other row is marked");
  assert.equal(healthRest(value), "Every other check passes", "Home's foot counts it");
  assert.equal(healthRest(value, { leaveOutMarked: true }), "");
  const plain = healthView(run([row("ui", "a", "fail"), row("ui", "tunnel", "off", { needs: null })]), LISTED, TIMES);
  assert.equal(plain.foot, "Every other check passes", "the same row without the mark counts");
  // A marked row of another state is still left out, though the core never writes one.
  const odd = run([row("ui", "x", "warn", { needs: "tunnel" }), row("ui", "a", "ok")]);
  assert.deepEqual(healthEntries(odd), []);
  assert.equal(text(healthView(odd, LISTED, TIMES).parts), "All checks pass");
  assert.equal(text(healthLine(odd, true, TIMES).parts), "All checks pass", "and Home's line agrees");
  const all = healthView(run([marked]), LISTED, TIMES);
  assert.equal(text(all.parts), "All checks pass", "a run whose rows are all marked still ran");
});

test("a press that got no 200 says why", () => {
  assert.equal(pressFailure(0), "No answer from the shell.");
  assert.equal(pressFailure(403), "This browser is signed out.");
  assert.equal(pressFailure(500), "The shell answered 500.");
});

// --- Installed -----------------------------------------------------------------------------

const mod = (name, extra = {}) => ({
  name, state: "present", reason: "", version: "0.1.0", summary: `${name}'s summary`, page: false, mounted: false,
  export_error: null, components: [], refused: [], requires: [], optional: [], has_settings: false, ...extra,
});
const modules = (list, core = { version: "0.1.12" }) => ({ at: TODAY_AT, error: null, core, modules: list });

test("verdict words for each row of the table", () => {
  const value = run([
    row("a", "1", "fail"), row("a", "2", "warn"), row("a", "3", "ok"),
    row("b", "1", "warn"), row("b", "2", "warn"),
    row("c", "1", "ok"), row("c", "2", "ok"), row("c", "3", "off"),
    row("d", "1", "off"), row("d", "2", "off"),
    row("e", "1", "off", { needs: "x" }),
    row("f", "1", "ok"), row("f", "2", "off", { needs: "x" }),
  ]);
  assert.equal(verdictOf("a", null), null, "no run kept");
  assert.equal(verdictOf("a", run([], { error: "boom" })), null, "the run could not run");
  assert.equal(verdictOf("a", { at: null, running: true, rows: [], error: null }), null);
  assert.deepEqual(verdictOf("z", value), { text: "not checked yet", weight: "dim" });
  assert.equal(verdictOf("e", value), null, "every row marked: the run reached it and shows nothing");
  assert.deepEqual(verdictOf("a", value), { text: "1 check failing, 1 warning", weight: "heavy" });
  assert.deepEqual(verdictOf("b", value), { text: "2 warnings", weight: "text" });
  assert.deepEqual(verdictOf("c", value), { text: "2 checks pass", weight: "dim" });
  assert.deepEqual(verdictOf("d", value), { text: "2 not in use", weight: "dim" }, "not 0 checks pass");
  assert.deepEqual(verdictOf("f", value), { text: "1 check passes", weight: "dim" }, "the marked row is not counted");
  assert.deepEqual(verdictOf("g", run([row("g", "x", "off", { needs: null })])), { text: "1 not in use", weight: "dim" },
                   "the same row without the mark shows");
});

test("Installed: the core from core and every listed module, failing then warning then the rest, each by name", () => {
  const value = modules([mod("zeta"), mod("alpha"), mod("ui"), mod("cache")]);
  const checks = run([row("zeta", "x", "fail"), row("cache", "y", "warn"), row("moxi", "z", "ok"),
                      row("alpha", "m", "fail", { needs: null }), row("ui", "t", "off", { needs: "tunnel" })]);
  const rows = installedRows(value, checks);
  assert.deepEqual(rows.map((r) => r.name), ["alpha", "zeta", "cache", "moxi", "ui"]);
  assert.deepEqual(rows.find((r) => r.name === "moxi"), { name: "moxi", line: "", summary: "", version: "0.1.12",
                                                          verdict: { text: "1 check passes", weight: "dim" } });
  assert.equal(rows.find((r) => r.name === "ui").verdict, null);
  assert.equal(installedCount(value), "5 modules");
  assert.equal(installedCount(modules([], { version: "1" })), "1 module");
  assert.deepEqual(installedRows(modules([mod("ui")], null), null).map((r) => r.name), ["ui"], "no core read, no core row");
  assert.deepEqual(installedRows(null, checks), []);
});

test("Checks: problems in full, up to eight passing listed, Not in use; past eight one line, more when problems are above", () => {
  const oks = (n) => Array.from({ length: n }, (_, i) => row("cache", `ok${i}`, "ok"));
  const eight = checksView("cache", run([...oks(8), row("cache", "o", "off"), row("cache", "t", "off", { needs: "x" })]), null, true);
  assert.equal(eight.folded, null);
  assert.equal(eight.passing.length, 8);
  assert.deepEqual(eight.notInUse, [{ name: "o", detail: "o is off" }], "marked rows left out");
  assert.equal(eight.act, "Check cache");
  assert.equal(eight.heading, null);
  const nine = checksView("cache", run([...oks(9), row("cache", "o1", "off"), row("cache", "o2", "off")]), null, true);
  assert.equal(nine.folded, "9 checks pass, 2 are not in use");
  const more = checksView("cache", run([row("cache", "f", "fail"), ...oks(9)]), null, true);
  assert.equal(more.folded, "9 more checks pass");
  assert.deepEqual(more.problems.map((p) => [p.name, p.failing, p.detail]), [["f", true, "f is fail"]]);
  const one = checksView("cache", run([...oks(9), row("cache", "o1", "off")]), null, true);
  assert.equal(one.folded, "9 checks pass, 1 is not in use");
});

test("Check <name>: on every row but the core's, at the desk only; Checking… while it runs", () => {
  const checks = run([row("cache", "a", "ok")]);
  assert.equal(checksView("moxi", checks, null, true).act, null);
  assert.equal(checksView("cache", checks, null, false).act, null);
  assert.equal(checksView("cache", checks, { busy: true, at: TODAY_AT, rows: [], error: null }, true).act, "Checking…");
});

test("Check <name>: its rows, less marked ones, in place of the kept run's in the opened row only, until at changes", () => {
  const checks = run([row("cache", "kept", "fail"), row("ui", "u", "ok")]);
  const own = { busy: false, at: TODAY_AT, error: null,
                rows: [row("cache", "fresh", "ok"), row("cache", "gone", "off", { needs: "x" }), row("cache", "o", "off")] };
  const view = checksView("cache", checks, own, true);
  assert.equal(view.heading, "Checked on its own");
  assert.deepEqual(view.problems, []);
  assert.deepEqual(view.passing.map((l) => l.name), ["fresh"]);
  assert.deepEqual(view.notInUse.map((l) => l.name), ["o"]);
  assert.equal(ownHolds(own, checks), true);
  assert.deepEqual(verdictOf("cache", checks), { text: "1 check failing", weight: "heavy" }, "the verdict reads the kept run");
  assert.equal(text(healthView(checks, LISTED, TIMES).parts), "1 check failing", "and so does Health");
  const changed = { ...checks, at: OTHER_DAY };
  assert.equal(ownHolds(own, changed), false);
  const back = checksView("cache", changed, own, true);
  assert.equal(back.heading, null);
  assert.deepEqual(back.problems.map((p) => p.name), ["kept"], "the kept run's rows come back");
  const failed = checksView("cache", checks, { ...own, rows: [], error: doctorFailure(0, null) }, true);
  assert.equal(failed.heading, "Checked on its own");
  assert.equal(failed.error, "No answer from the shell, so the doctor could not be read.");
  assert.deepEqual([failed.passing, failed.notInUse, failed.problems], [[], [], []]);
});

test("the words for a `Check <name>` the doctor route refused or failed", () => {
  assert.equal(doctorFailure(403, {}), "This browser is signed out.");
  assert.equal(doctorFailure(409, { conflict: "A run is going." }), "A run is going.");
  assert.equal(doctorFailure(500, null), "The shell answered 500 for the doctor.");
});

test("the phone's counts line: each count only when above zero, marked rows left out", () => {
  const checks = run([row("a", "1", "fail"), row("a", "2", "fail"), row("a", "3", "warn"), row("a", "4", "ok"),
                      row("a", "5", "off"), row("a", "6", "off", { needs: "x" })]);
  assert.deepEqual(phoneCounts("a", checks), [
    { text: "2 checks failing", weight: "heavy" }, { text: "1 warning", weight: "text" },
    { text: "1 check passes", weight: "dim" }, { text: "1 not in use", weight: "dim" }]);
  assert.deepEqual(phoneCounts("a", run([row("a", "4", "ok"), row("a", "5", "ok")])), [{ text: "2 checks pass", weight: "dim" }]);
  assert.deepEqual(phoneCounts("b", checks), []);
});

test("Servers: each server in one bucket, the parts above zero, the lines with times through the formatter", () => {
  const servers = { servers: [
    { module: "usage", state: "running" },
    { module: "comms", state: "starting", failed_in_row: 3, last_exit_at: TODAY_AT },
    { module: "cache", state: "draining" },
    { module: "loadout", state: "failed", failed_in_row: 2, last_exit_at: OTHER_DAY },
    { module: "repo", state: "idle", last_exit_at: null },
    { module: "turns", state: "failed", failed_in_row: 4, last_exit_at: null },
  ] };
  const view = serversView(servers, TIMES);
  assert.equal(view.line, "2 page servers running, 2 idle, 2 won't start");
  assert.deepEqual(view.lines, [
    { label: "won't start", heavy: true, text: `comms · 3 failed starts, last at ${TIMES.clock(TODAY_AT)}` },
    { label: "won't start", heavy: true, text: "turns · 4 failed starts" },
    { label: "running", heavy: false, text: "cache and usage" },
    { label: "idle", heavy: false, text: `loadout since ${TIMES.near(OTHER_DAY)}, repo` },
  ]);
  assert.equal(serversView({ servers: [{ module: "a", state: "idle" }] }, TIMES).line, "1 page server idle");
  assert.equal(serversView({ servers: [] }, TIMES), null);
  assert.equal(serversView(null, TIMES), null);
});

test("Requires: joined, or the core only; none on the core's row, with a fail, or before the run checked it", () => {
  const value = modules([mod("comms", { requires: ["ui", "cache"] }), mod("cache")]);
  assert.equal(requiresLine("comms", value, run([row("comms", "a", "ok")])), "cache and ui");
  assert.equal(requiresLine("cache", value, run([row("cache", "a", "warn")])), "the core only");
  assert.equal(requiresLine("comms", value, run([row("comms", "a", "fail")])), null);
  assert.equal(requiresLine("comms", value, run([row("cache", "a", "ok")])), null, "the run holds no row of it");
  assert.equal(requiresLine("comms", value, null), null);
  assert.equal(requiresLine("moxi", value, run([row("moxi", "a", "ok")])), null);
});

test("Used by: who needs it and who uses it when it's there; ui's by page; none for the core", () => {
  const page = { name: "page", title: "Usage", doc: "", place: "page", home: false, contract: 1 };
  const value = modules([
    mod("ui"), mod("cache"),
    mod("comms", { requires: ["cache"], optional: [{ extra: "ui", sentence: "", installed: true }] }),
    mod("usage", { requires: ["cache"], components: [page], optional: [{ extra: "ui", sentence: "", installed: true }] }),
    mod("notes", { optional: [{ extra: "cache", sentence: "", installed: true }, { extra: "ui", sentence: "", installed: false }] }),
  ]);
  assert.equal(usedByLine("cache", value), "comms and usage need it · notes uses it when it's there");
  assert.equal(usedByLine("ui", value), "usage shows its page in it · comms uses it when it's there");
  assert.equal(usedByLine("notes", value), null);
  assert.equal(usedByLine("moxi", value), null);
  assert.equal(usedByLine("ui", modules([mod("ui")])), "no installed module shows a page in it yet");
  const two = modules([mod("ui"), mod("a", { components: [page] }), mod("b", { components: [page] })]);
  assert.equal(usedByLine("ui", two), "a and b show their pages in it");
});

test("the foot: page, failed export, not mounted, no page, ui, has_settings true and false, the core", () => {
  const page = { name: "page", title: "Live sessions", doc: "", place: "page", home: false, contract: 1 };
  const value = modules([
    mod("turns", { page: true, mounted: true, components: [page], has_settings: true }),
    mod("broken", { page: true, export_error: "it raised" }),
    mod("waiting", { page: true, mounted: false }),
    mod("plain"),
    mod("ui", { page: true, mounted: true, has_settings: true }),
  ]);
  assert.deepEqual(footItems("turns", value), [{ text: "Live sessions page", module: "turns", route: "" },
                                               { text: "Settings › turns", module: "ui", route: "settings/turns" }]);
  assert.deepEqual(footItems("broken", value), [{ text: "Its page can't be served: it raised" }]);
  assert.deepEqual(footItems("waiting", value), [{ text: "Its page is not mounted yet." }]);
  assert.deepEqual(footItems("plain", value), [{ text: "No page of its own." }]);
  assert.deepEqual(footItems("ui", value), [{ text: "Settings › ui", module: "ui", route: "settings/ui" }]);
  assert.deepEqual(footItems("moxi", value), [{ text: "Settings › moxi", module: "ui", route: "settings/moxi" }]);
});

test("Components: titles, refused ones in words, and the home blocks its Show places", () => {
  const comps = [
    { name: "page", title: "Usage", doc: "", place: "page", home: false, contract: 1 },
    { name: "limits", title: "Limits", doc: "", place: "block", home: true, contract: 1 },
    { name: "cost", title: "", doc: "", place: "block", home: true, contract: 1 },
    { name: "row", title: "Usage row", doc: "", place: "block", home: true, home_as: "row", contract: 1 },
  ];
  const value = modules([mod("usage", { components: comps, refused: [{ name: "x", reason: "no script" }] }), mod("plain")]);
  assert.deepEqual(componentsView("usage", value), {
    titles: "Usage, Limits, cost, Usage row",
    refused: ["x is not shown: no script"],
    blocks: [{ module: "usage", name: "cost", title: "" }, { module: "usage", name: "limits", title: "Limits" }],
  });
  assert.equal(componentsView("plain", value), null);
  assert.equal(componentsView("moxi", value), null);
});

test("the hold lets go when every block has ended and the mark is zero, at the cap, or when stopped; once", () => {
  const timers = [];
  const later = (fn, ms) => timers.push({ fn, ms });
  const ends = [];
  const hold = new BlockHold(2, 3, (why) => ends.push(why), later);
  assert.equal(timers[0].ms, HOLD_CAP_MS);
  hold.ended();
  hold.reading(0);
  assert.deepEqual(ends, [], "one block still placing");
  hold.reading(1);
  hold.ended();
  assert.deepEqual(ends, [], "a read still out");
  hold.reading(0);
  assert.deepEqual(ends, ["ready"]);
  assert.equal(hold.held, false);
  timers[0].fn();
  hold.stop();
  assert.deepEqual(ends, ["ready"], "it ends once");

  const capped = [];
  const slow = new BlockHold(2, 2, (why) => capped.push(why), later);
  slow.ended();
  assert.deepEqual(capped, []);
  timers[1].fn();
  assert.deepEqual(capped, ["cap"]);
  assert.equal(slow.held, false);

  const stopped = [];
  const closed = new BlockHold(1, 1, (why) => stopped.push(why), later);
  closed.stop();
  assert.deepEqual(stopped, ["stopped"]);
  closed.ended();
  closed.reading(0);
  timers[2].fn();
  assert.deepEqual(stopped, ["stopped"]);
});

// --- Could add and addresses ---------------------------------------------------------------

const catalogue = (rows, error = null) => ({ at: TODAY_AT, error, modules: rows });
const entry = (name, state) => ({ name, summary: `${name}'s line`, install: `moxi install ${name}`, state });

test("Could add: absent modules by name with each installer's sentence whole; extras but testing and module-named ones", () => {
  const value = modules([
    mod("ui", { optional: [{ extra: "gateway", sentence: "Serves pages to a phone.", installed: false },
                           { extra: "testing", sentence: "A kit for module authors.", installed: false },
                           { extra: "tunnel", sentence: "Reaches the shell from away.", installed: true }] }),
    mod("comms", { optional: [{ extra: "sessions", sentence: "Names each message's session, and more.", installed: false }] }),
    mod("cache", { optional: [{ extra: "sessions", sentence: "Reads session lengths.", installed: false }] }),
  ]);
  const cat = catalogue([entry("usage", "absent"), entry("sessions", "absent"), entry("comms", "present"), entry("ui", "present")]);
  const view = couldAdd(cat, value);
  assert.deepEqual(view.modules.map((m) => m.name), ["sessions", "usage"]);
  assert.deepEqual(view.modules[0], {
    name: "sessions", summary: "sessions's line", install: "moxi install sessions",
    with: ["With cache: Reads session lengths.", "With comms: Names each message's session, and more."], also: "",
  });
  assert.deepEqual(view.modules[1].with, []);
  assert.deepEqual(view.extras, [{ module: "ui", extra: "gateway", title: "gateway, an extra for ui",
                                   sentence: "Serves pages to a phone.", install: "moxi install ui --with gateway" }]);
  assert.equal(view.line, "2 more modules, and 1 extra for ui");
});

test("Could add's count words, and the group hidden when both lists are empty", () => {
  const one = modules([mod("ui")]);
  assert.equal(couldAdd(catalogue([entry("usage", "absent")]), one).line, "1 more module");
  const extras = modules([mod("ui", { optional: [{ extra: "gateway", sentence: "", installed: false },
                                                 { extra: "tunnel", sentence: "", installed: false }] }),
                          mod("turns", { optional: [{ extra: "codex", sentence: "", installed: false }] })]);
  assert.equal(couldAdd(catalogue([]), extras).line, "3 extras for turns and ui");
  assert.equal(couldAdd(catalogue([entry("ui", "present")]), one), null);
  assert.equal(couldAdd(null, one), null);
  assert.equal(couldAdd(catalogue([entry("usage", "absent")]), null), null);
});

test("a catalogue that can't be read leaves the group out and says why at the foot", () => {
  const failed = catalogue([entry("usage", "absent")], "moxi modules --available ran past 10 s");
  assert.equal(couldAdd(failed, modules([mod("ui")])), null);
  assert.equal(catalogueFailure(failed), "Could add can't be shown: moxi modules --available ran past 10 s");
  assert.equal(catalogueFailure(catalogue([])), "");
  assert.equal(catalogueFailure(null), "");
});

test("addresses: each route opens what it names; add unless a module is named add; the core; servers is ui's", () => {
  const listed = new Set(["ui", "cache"]);
  const none = { wait: false, open: null, shown: null, add: false, missing: null };
  assert.deepEqual(openedBy("modules", listed), none);
  assert.deepEqual(openedBy("modules/", listed), none);
  assert.deepEqual(openedBy("modules/cache", listed), { ...none, open: "cache" });
  assert.deepEqual(openedBy("modules/moxi", listed), { ...none, open: "moxi" });
  assert.deepEqual(openedBy("modules/cache/checks", listed), { ...none, open: "cache", shown: "checks" });
  assert.deepEqual(openedBy("modules/cache/components", listed), { ...none, open: "cache", shown: "components" });
  assert.deepEqual(openedBy("modules/ui/servers", listed), { ...none, open: "ui", shown: "servers" });
  assert.deepEqual(openedBy("modules/cache/servers", listed), { ...none, open: "cache" });
  assert.deepEqual(openedBy("modules/add", listed), { ...none, add: true });
  assert.deepEqual(openedBy("modules/add", new Set(["ui", "add"])), { ...none, open: "add" }, "a module named add wins");
  assert.deepEqual(openedBy("modules/turns", listed), { ...none, missing: "turns" });
  assert.equal(missingLine("turns"), "turns isn't installed here.");
});

test("an address naming a module waits for the first ui.modules", () => {
  assert.equal(openedBy("modules/turns", null).wait, true);
  assert.equal(openedBy("modules/cache/components", null).wait, true);
  assert.equal(openedBy("modules", null).wait, false);
  assert.deepEqual(openedBy("modules/turns", new Set(["turns"])).open, "turns", "its row opens once listed");
});

test("the route the page writes for what it has open", () => {
  assert.equal(routeOf(null, null, false), "modules");
  assert.equal(routeOf(null, null, true), "modules/add");
  assert.equal(routeOf("cache", null, false), "modules/cache");
  assert.equal(routeOf("cache", "components", false), "modules/cache/components");
  assert.equal(routeOf("ui", "servers", false), "modules/ui/servers");
});

// --- The header and the marks ----------------------------------------------------------------


test("the header's summary counts what is installed, then failing and warning checks only where there are some", () => {
  assert.deepEqual(modulesSummary(null, null), []);
  const value = { error: null, core: { version: "2.0.0" }, modules: [mod("ui"), mod("cache")] };
  assert.deepEqual(modulesSummary(value, null), [{ figure: 3, text: " installed" }]);
  assert.deepEqual(modulesSummary({ ...value, core: null }, run([row("ui", "a", "ok")])), [{ figure: 2, text: " installed" }]);
  assert.deepEqual(modulesSummary(value, run([row("ui", "a", "fail"), row("cache", "b", "warn")])),
                   [{ figure: 3, text: " installed" }, { figure: 1, text: " failing" }, { figure: 1, text: " warning" }]);
  assert.deepEqual(modulesSummary(value, run([row("ui", "a", "warn"), row("cache", "b", "warn")])),
                   [{ figure: 3, text: " installed" }, { figure: 2, text: " warnings" }]);
  // A check about a part not installed at the run counts for nothing.
  assert.deepEqual(modulesSummary(value, run([row("ui", "a", "fail", { needs: "x" })])), [{ figure: 3, text: " installed" }]);
});

test("Health's mark: failed for a failing check or a run that could not run, the diamond for warnings alone", () => {
  assert.equal(healthMark(null), null);
  assert.equal(healthMark({ at: null, running: true, rows: [], error: null }), null);
  assert.equal(healthMark(run([], { error: "boom" })), "failed");
  assert.equal(healthMark(run([row("ui", "a", "fail"), row("ui", "b", "warn")])), "failed");
  assert.equal(healthMark(run([row("ui", "a", "warn"), row("ui", "b", "ok")])), "yours");
  assert.equal(healthMark(run([row("ui", "a", "ok"), row("ui", "b", "off")])), "done");
});

test("a failing check is a failure notice and a warning a waiting one", () => {
  assert.equal(problemKind({ module: "ui", name: "a", failing: true, detail: null, fix: null }), "failure");
  assert.equal(problemKind({ module: "ui", name: "a", failing: false, detail: null, fix: null }), "waiting");
});

test("a row's mark follows its verdict: failed, the diamond, done, idle, or none with no verdict", () => {
  assert.equal(verdictMark("ui", null), null);
  assert.equal(verdictMark("ui", run([])), null);
  const value = run([row("ui", "a", "fail"), row("ui", "b", "warn"), row("cache", "c", "warn"), row("cache", "d", "ok"),
                     row("comms", "e", "ok"), row("turns", "f", "off"), row("usage", "g", "fail", { needs: "x" })]);
  assert.equal(verdictMark("ui", value), "failed");
  assert.equal(verdictMark("cache", value), "yours");
  assert.equal(verdictMark("comms", value), "done");
  assert.equal(verdictMark("turns", value), "idle");
  // Not checked yet: no row of the module at all.
  assert.equal(verdictOf("notes", value)?.text, "not checked yet");
  assert.equal(verdictMark("notes", value), "idle");
  // Only rows about parts not installed: no verdict, and no mark.
  assert.equal(verdictMark("usage", value), null);
});

test("Installed: each module's short line, else its summary; the core's line, else nothing", () => {
  const value = modules([mod("repo", { summary: "Git hooks for every project, and one committer for shared files",
                                       short_summary: "git hooks and one shared committer" }), mod("cache")],
                        { version: "0.1.12", short_summary: "the core every module builds on" });
  const rows = installedRows(value, null);
  const repo = rows.find((r) => r.name === "repo");
  assert.deepEqual([repo.line, repo.summary], ["git hooks and one shared committer",
                                               "Git hooks for every project, and one committer for shared files"]);
  const cache = rows.find((r) => r.name === "cache");
  assert.equal(cache.line, cache.summary, "no short line: the summary, as today");
  assert.equal(rows.find((r) => r.name === "moxi").line, "the core every module builds on");
  assert.equal(installedRows(modules([mod("ui", { short_summary: "" })]), null).find((r) => r.name === "ui").line,
               installedRows(modules([mod("ui")]), null).find((r) => r.name === "ui").line);
});

test("a page-less module says where its work shows, only while that module is installed and places its page", () => {
  const page = { name: "page", title: "Git hooks", doc: "", place: "page", home: false, contract: 1 };
  const notes = mod("notes", { shown_on: { repo: "its snapshot shows" } });
  assert.deepEqual(footItems("notes", modules([notes, mod("repo", { page: true, mounted: true, components: [page] })])),
                   [{ text: "No page of its own: its snapshot shows on Git hooks" }]);
  assert.deepEqual(footItems("notes", modules([notes])), [{ text: "No page of its own." }], "repo not installed");
  assert.deepEqual(footItems("notes", modules([notes, mod("repo")])), [{ text: "No page of its own." }], "no page placed");
  assert.deepEqual(footItems("notes", modules([notes, mod("repo", { state: "broken", components: [page] })])),
                   [{ text: "No page of its own." }], "a broken module places nothing");
  const two = modules([mod("notes", { shown_on: { turns: "its files show", repo: "its snapshot shows" } }),
                       mod("repo", { components: [page] }), mod("turns", { components: [{ ...page, title: "Live sessions" }] })]);
  assert.deepEqual(footItems("notes", two), [{ text: "No page of its own: its snapshot shows on Git hooks and its files show on Live sessions" }]);
});

test("Could add says what else an install brings, and nothing when that is unknown or none", () => {
  const value = modules([mod("ui")]);
  const cat = catalogue([{ ...entry("memory", "absent"), brings: ["turns", "secrets", "sessions"] },
                         { ...entry("usage", "absent"), brings: [] }, { ...entry("notes", "absent"), brings: null },
                         entry("cache", "absent")]);
  const also = Object.fromEntries(couldAdd(cat, value).modules.map((m) => [m.name, m.also]));
  assert.deepEqual(also, { cache: "", memory: "also installs secrets, sessions and turns", notes: "", usage: "" });
});
