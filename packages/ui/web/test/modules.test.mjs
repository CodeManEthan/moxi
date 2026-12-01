import assert from "node:assert/strict";
import test from "node:test";

import { healthEntries, healthLine, healthRest } from "../src/health-model.ts";
import { healthView, joinAnd, moduleWords, pressFailure } from "../src/modules-model.ts";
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
  assert.equal(text(healthLine(odd, true).parts), "All checks pass", "and Home's line agrees");
  const all = healthView(run([marked]), LISTED, TIMES);
  assert.equal(text(all.parts), "All checks pass", "a run whose rows are all marked still ran");
});

test("a press that got no 200 says why", () => {
  assert.equal(pressFailure(0), "No answer from the shell.");
  assert.equal(pressFailure(403), "This browser is signed out.");
  assert.equal(pressFailure(500), "The shell answered 500.");
});
