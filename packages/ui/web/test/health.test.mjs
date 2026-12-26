import assert from "node:assert/strict";
import test from "node:test";

import { clock, dimDetail, firstLine, fixView, healthEntries, healthLine, healthRest, runFailed } from "../src/health-model.ts";
import { readReport } from "../src/home-model.ts";
import { noRawTimes, timesFor } from "../src/times.ts";

const AT = "2026-10-30T19:06:00Z";
const SHOWN = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
const STAMP = "12:36 AM";
const TIME = `checked ${STAMP}`;

const row = (module, name, state, detail = `${name} is ${state}`, fix = null) => ({ module, name, state, detail, fix });
const run = (rows, extra = {}) => ({ at: AT, running: false, rows, error: null, ...extra });
/** A run as the gateway sends it: no text of a check's own. */
const cut = (value) => ({ ...value, error: null, rows: value.rows.map((item) => ({ ...item, detail: null, fix: null })) });
const text = (line) => line.parts.map((part) => part.text).join("");
/** An entry's new texts, from a row that gives none of them. */
const NO_WORDS = { problem: null, fixWords: null, fixCommand: null };
/** A row with its sentence and its fix in parts, as the core gives them. */
const worded = (extra = {}) => ({
  module: "turns", name: "guard", state: "fail", detail: "at 17:22 the check took longer than 2000 ms",
  problem: "A guard could not check a Bash call", fix_words: "To turn the guard off",
  fix_command: "moxi config set sessions guard.transcript_read false",
  fix: "To turn the guard off. Run: moxi config set sessions guard.transcript_read false", ...extra,
});
const shownLine = (value, desk) => healthLine(value, desk, SHOWN);

test("a time reads as the hour and minute, and no time as nothing", () => {
  assert.equal(clock(AT, SHOWN), STAMP);
  assert.equal(clock(null, SHOWN), "");
  assert.equal(clock("soon", SHOWN), "");
  noRawTimes(STAMP, "12-hour");
});

test("with no run kept the row says it is checking, and needs nothing", () => {
  for (const value of [null, { at: null, running: true, rows: [], error: null },
                       { at: null, running: false, rows: [], error: null }]) {
    assert.deepEqual(shownLine(value, true), { parts: [{ text: "Checking…" }] });
  }
});

test("every check ok or off: all checks pass, with the time, and nothing to open", () => {
  const line = shownLine(run([row("ui", "shell", "ok"), row("cache", "store", "off")]), true);
  assert.deepEqual(line, { parts: [{ text: "All checks pass" }], time: TIME,
                           figures: [{ label: "failing", value: 0 }, { label: "warnings", value: 0 }] });
  noRawTimes(line.time, "12-hour");
});

test("warnings only: the count and the first warning's detail; it opens and needs nothing", () => {
  const one = shownLine(run([row("ui", "shell", "ok"), row("projects", "roots", "warn", "A folder is missing")]), true);
  assert.equal(text(one), "1 warning · A folder is missing");
  assert.deepEqual([one.time, one.needs, one.opens], [TIME, undefined, true]);
  const two = shownLine(run([row("a", "x", "warn", "First"), row("b", "y", "odd", "Second")]), true);
  assert.equal(text(two), "2 warnings · First");
  assert.deepEqual(two.figures, [{ label: "failing", value: 0 }, { label: "warnings", value: 2 }]);
});

test("a failing check: the count heavy, the warnings, the first fail's detail, and it needs the user", () => {
  const line = shownLine(run([row("projects", "roots", "warn", "A folder is missing"), row("ui", "shell", "ok"),
                              row("turns", "guard", "fail", "A guard could not check a call")]), true);
  assert.deepEqual(line.parts, [{ text: "1 check failing", heavy: true }, { text: ", 1 warning" },
                                { text: " · A guard could not check a call" }]);
  assert.deepEqual([line.time, line.needs, line.opens], [TIME, 30, true]);
  assert.deepEqual(line.figures, [{ label: "failing", value: 1 }, { label: "warnings", value: 1 }]);
  assert.equal(line.items, undefined, "its line is its item");
  const two = shownLine(run([row("a", "x", "fail", "First"), row("b", "y", "fail", "Second")]), true);
  assert.equal(text(two), "2 checks failing · First");
});

test("a run that gave no rows could not run: its reason, and it opens only at the desk", () => {
  const failed = run([], { error: "the doctor gave no answer within 60 s" });
  assert.equal(runFailed(failed), true);
  const line = shownLine(failed, true);
  assert.equal(text(line), "The checks could not run · the doctor gave no answer within 60 s");
  assert.deepEqual([line.time, line.needs, line.opens], [TIME, 30, true]);
  const phone = shownLine(cut(failed), false);
  assert.deepEqual(phone, { parts: [{ text: "The checks could not run" }], time: TIME, needs: 30 });
  assert.equal(runFailed(run([row("ui", "shell", "ok")])), false);
  assert.equal(runFailed({ at: null, running: true, rows: [], error: null }), false);
});

test("the counts reach Home as figures it reads, and a run not read or that could not run sends none", () => {
  const line = shownLine(run([row("a", "x", "fail", "First"), row("b", "y", "warn"), row("c", "z", "warn")]), false);
  assert.deepEqual(readReport(line).figures, [
    { label: "failing", value: 1, unit: null, max: null, tick: null, harness: null, harness_label: null },
    { label: "warnings", value: 2, unit: null, max: null, tick: null, harness: null, harness_label: null }]);
  assert.deepEqual(readReport(line).items, []);
  assert.equal(shownLine(null, true).figures, undefined);
  assert.equal(shownLine(run([], { error: "no answer" }), true).figures, undefined);
});

test("on the phone a cut detail is left out together with its separator", () => {
  const rows = [row("turns", "guard", "fail"), row("projects", "roots", "warn")];
  assert.equal(text(shownLine(cut(run(rows)), false)), "1 check failing, 1 warning");
  assert.equal(text(shownLine(cut(run(rows.slice(1))), false)), "1 warning");
  assert.equal(text(shownLine(cut(run(rows.slice(0, 1))), false)), "1 check failing");
  assert.equal(text(shownLine(cut(run([row("ui", "shell", "ok")])), false)), "All checks pass");
});

test("opened: the failing checks, then the warnings, and none that pass", () => {
  const value = run([row("projects", "roots", "warn", "A folder is missing", "moxi projects set x --root DIR"),
                     row("ui", "shell", "ok"), row("cache", "store", "off"),
                     row("turns", "guard", "fail", "A guard could not check a call"), row("ui", "page:x", "fail", "")]);
  assert.deepEqual(healthEntries(value), [
    { module: "turns", name: "guard", failing: true, detail: "A guard could not check a call", fix: null, ...NO_WORDS },
    { module: "ui", name: "page:x", failing: true, detail: null, fix: null, ...NO_WORDS },
    { module: "projects", name: "roots", failing: false, detail: "A folder is missing", fix: "moxi projects set x --root DIR",
      ...NO_WORDS },
  ]);
  assert.equal(healthRest(value), "Every other check passes");
  assert.equal(healthRest(run([row("turns", "guard", "fail")])), "");
  assert.deepEqual(healthEntries(null), []);
});

test("a row's sentence leads, its detail goes to the dim line, and the line on Home ends with the sentence", () => {
  const value = run([worded()]);
  const [entry] = healthEntries(value);
  assert.equal(entry.problem, "A guard could not check a Bash call");
  assert.equal(firstLine(entry), "A guard could not check a Bash call");
  assert.equal(dimDetail(entry), "at 17:22 the check took longer than 2000 ms");
  assert.equal(text(shownLine(value, true)), "1 check failing · A guard could not check a Bash call");
  // A detail that was the sentence already is said once.
  const same = healthEntries(run([worded({ detail: "A guard could not check a Bash call" })]))[0];
  assert.equal(dimDetail(same), null);
});

test("a row from before the sentence reads as today: its detail leads and the line ends with it", () => {
  const value = run([row("projects", "roots", "warn", "A folder is missing", "moxi projects set x --root DIR")]);
  const [entry] = healthEntries(value);
  assert.deepEqual([firstLine(entry), dimDetail(entry)], ["A folder is missing", null]);
  assert.deepEqual(fixView(entry), { words: null, code: "moxi projects set x --root DIR" });
  assert.equal(text(shownLine(value, true)), "1 warning · A folder is missing");
  // Null, an empty text and a value that is no text all read as none.
  const odd = healthEntries(run([{ ...row("a", "b", "warn"), problem: "", fix_words: 3, fix_command: null }]))[0];
  assert.deepEqual([odd.problem, odd.fixWords, odd.fixCommand], [null, null, null]);
});

test("a fix in parts: the words, then the command alone to copy; words alone have nothing to copy", () => {
  const [parts] = healthEntries(run([worded()]));
  assert.deepEqual(fixView(parts), { words: "To turn the guard off",
                                     code: "moxi config set sessions guard.transcript_read false" });
  const [command] = healthEntries(run([worded({ fix_words: null, fix: "moxi doctor --clear repo k",
                                                fix_command: "moxi doctor --clear repo k" })]));
  assert.deepEqual(fixView(command), { words: null, code: "moxi doctor --clear repo k" });
  const [words] = healthEntries(run([worded({ fix_command: null, fix_words: "Fix the remote", fix: "Fix the remote" })]));
  assert.deepEqual(fixView(words), { words: "Fix the remote", code: null });
});

test("a fix given whole beside a sentence is drawn as it is, to copy, after any words", () => {
  const log = { module: "ui", name: "page:turns", state: "fail", detail: "its page server exited at start three times",
                problem: "The Turns page won't start", fix: "/home/you/.local/state/moxi/ui/logs/shell.log" };
  const [entry] = healthEntries(run([log]));
  assert.deepEqual(fixView(entry), { words: null, code: "/home/you/.local/state/moxi/ui/logs/shell.log" });
  const [said] = healthEntries(run([{ ...log, fix_words: "Read the shell's log" }]));
  assert.deepEqual(fixView(said), { words: "Read the shell's log", code: "/home/you/.local/state/moxi/ui/logs/shell.log" });
});

test("on the phone the new texts come as null, and the line reads the counts alone as today", () => {
  const value = cut(run([worded()]));
  const phone = { ...value, rows: value.rows.map((item) => ({ ...item, problem: null, fix_words: null, fix_command: null })) };
  const [entry] = healthEntries(phone);
  assert.deepEqual([firstLine(entry), fixView(entry)], [null, { words: null, code: null }]);
  assert.equal(text(shownLine(phone, false)), "1 check failing");
});
