import assert from "node:assert/strict";
import test from "node:test";

import {
  HERE, MARK_ATTRIBUTES, MARK_EVENT, MARK_FLAG_ATTRIBUTES, MARK_TEXT_ATTRIBUTES, MOTIONS, RAIL_ATTRIBUTES, ROW_STATES,
  STATES, STATE_WORDS, isMarkKey, markForm, markName, motionOf, railLine, stateOf,
} from "../src/rail-model.ts";
import { SHAPES } from "../src/rail.ts";

/** A step's eight states, as they were before the row states came. */
const STEP_STATES = ["done", "none", "yours", "failed", "owed", "waiting", "todo", "child"];
/** The five states of a row, each with its words. */
const ROW_WORDS = { running: "running", scheduled: "on schedule", idle: "idle", held: "held", off: "off" };

/** The cells for a line written as one letter a cell: `s` a settled marker, `o` one not
 * settled, `.` a cell with no marker. */
const cells = (text) => [...text].map((c) => ({ state: c === "." ? null : c === "s" ? "done" : "todo",
                                                 settled: c === "s" }));
/** Each cell's line as two letters, before and after: `=` solid, `-` dashed, ` ` none. */
const drawn = (text) => railLine(cells(text)).map(({ before, after }) =>
  [before, after].map((part) => (part === "solid" ? "=" : part === "dashed" ? "-" : " ")).join(""));
/** A mark's name for `attrs`, a flag given as `""`. */
const name = (attrs) => markName((key) => (key in attrs ? attrs[key] : null));

test("a mark takes a step's eight states or a row's five and reads five text attributes and eight flags", () => {
  assert.deepEqual([...STATES], [...STEP_STATES, ...Object.keys(ROW_WORDS)]);
  assert.deepEqual([...MOTIONS], ["moving", "stalled"]);
  assert.deepEqual(Object.keys(STATE_WORDS), [...STATES, ...MOTIONS]);
  assert.deepEqual([STATE_WORDS.moving, STATE_WORDS.stalled], ["moving", "stalled"]);
  assert.deepEqual([...MARK_TEXT_ATTRIBUTES], ["state", "word", "count", "label", "key"]);
  assert.deepEqual([...MARK_FLAG_ATTRIBUTES], ["settled", "here", "open", "quiet", "wide", "plain", "moving", "stalled"]);
  assert.deepEqual(MARK_ATTRIBUTES, [...MARK_TEXT_ATTRIBUTES, ...MARK_FLAG_ATTRIBUTES]);
  assert.deepEqual(RAIL_ATTRIBUTES, ["size", "vertical"]);
  assert.equal(MARK_EVENT, "moxi-rail-mark");
  assert.equal(HERE, "◂ here");
});

test("a state that is unset, blank or none of the thirteen draws no marker", () => {
  for (const state of STATES) assert.equal(stateOf(state), state);
  for (const value of [null, "", " ", "Done", "unknown", "done "]) assert.equal(stateOf(value), null, String(value));
});

test("the line is solid through settled markers up to and including the first not settled", () => {
  assert.deepEqual(drawn("ssoo"), [" =", "==", "=-", "- "]);
  assert.deepEqual(drawn("sooo"), [" =", "=-", "--", "- "]);
  assert.deepEqual(drawn("so"), [" =", "= "]);
});

test("with every marker settled the line is solid to the last; with the first not settled, dashed", () => {
  assert.deepEqual(drawn("sss"), [" =", "==", "= "]);
  assert.deepEqual(drawn("oss"), [" -", "--", "- "]);
  assert.deepEqual(drawn("ooo"), [" -", "--", "- "]);
});

test("a settled marker after the first not settled does not make its stretch solid", () => {
  assert.deepEqual(drawn("sosss"), [" =", "=-", "--", "--", "- "]);
});

test("nothing is drawn before the first marker or after the last", () => {
  assert.deepEqual(drawn("..ss.."), ["  ", "  ", " =", "= ", "  ", "  "]);
  assert.deepEqual(drawn("...."), ["  ", "  ", "  ", "  "]);
  assert.deepEqual(drawn(""), []);
  assert.deepEqual(drawn(".s."), ["  ", "  ", "  "]);
});

test("a cell with no marker between two takes the stretch it stands in, on both halves", () => {
  assert.deepEqual(drawn("s..s"), [" =", "==", "==", "= "]);
  assert.deepEqual(drawn("s.o.o"), [" =", "==", "=-", "--", "- "]);
  assert.deepEqual(drawn("o..s"), [" -", "--", "--", "- "]);
});

test("the settled flag counts only on a cell with a marker", () => {
  const line = railLine([{ state: "done", settled: true }, { state: null, settled: true },
                         { state: "todo", settled: false }, { state: null, settled: true },
                         { state: "todo", settled: false }]);
  assert.deepEqual(line.map((cell) => [cell.before, cell.after]), [
    [null, "solid"], ["solid", "solid"], ["solid", "dashed"], ["dashed", "dashed"], ["dashed", null],
  ]);
});

test("a mark's name is its label as given", () => {
  assert.equal(name({ state: "failed", word: "red", label: "check of B1, billing-export: failed, red" }),
               "check of B1, billing-export: failed, red");
  assert.equal(name({ state: "done", label: "<b>design</b>" }), "<b>design</b>");
});

test("with no label, a mark's name is its state in words, then its count and its word", () => {
  assert.equal(name({ state: "done", word: "v8" }), "done, v8");
  assert.equal(name({ state: "yours", count: "3" }), "waiting on you, 3");
  assert.equal(name({ state: "yours", count: "3", word: "held" }), "waiting on you, 3, held");
  assert.equal(name({ state: "none" }), "done, nothing owed");
  assert.equal(name({ state: "waiting", label: "  ", word: " " }), "waiting on something else first");
  for (const state of STATES) assert.equal(name({ state }), STATE_WORDS[state], state);
});

test("a mark's motion is stalled when it carries stalled, else moving when it carries moving", () => {
  const motion = (flags) => motionOf((key) => flags.includes(key));
  assert.equal(motion([]), null);
  assert.equal(motion(["moving"]), "moving");
  assert.equal(motion(["stalled"]), "stalled");
  assert.equal(motion(["moving", "stalled"]), "stalled");
  assert.equal(motion(["here", "settled"]), null);
});

test("a moving or stalled mark's name ends with its motion, after its label or its state words", () => {
  assert.equal(name({ state: "owed", moving: "" }), "owed by an agent, moving");
  assert.equal(name({ state: "owed", count: "2", word: "14m", stalled: "" }), "owed by an agent, 2, 14m, stalled");
  assert.equal(name({ state: "owed", label: "check of B1: owed", moving: "" }), "check of B1: owed, moving");
  assert.equal(name({ state: "owed", label: "check", moving: "", stalled: "" }), "check, stalled");
  // A flag is on whatever its value.
  assert.equal(name({ state: "waiting", moving: "false" }), "waiting on something else first, moving");
  assert.equal(name({ moving: "", label: "check" }), null);
});

test("a mark with no state has no name, label or not", () => {
  assert.equal(name({}), null);
  assert.equal(name({ label: "design", word: "v8" }), null);
  assert.equal(name({ state: "bogus", label: "design" }), null);
});

test("Enter or Space alone presses a mark; a held key, a modifier or another key does not", () => {
  assert.equal(isMarkKey({ key: "Enter" }), true);
  assert.equal(isMarkKey({ key: " " }), true);
  assert.equal(isMarkKey({ key: "Enter", repeat: true }), false);
  assert.equal(isMarkKey({ key: " ", repeat: true }), false);
  for (const mod of ["altKey", "ctrlKey", "metaKey", "shiftKey"]) {
    assert.equal(isMarkKey({ key: "Enter", [mod]: true }), false, mod);
    assert.equal(isMarkKey({ key: " ", [mod]: true }), false, mod);
  }
  for (const key of ["Escape", "Tab", "ArrowRight", "a", "Spacebar"]) assert.equal(isMarkKey({ key }), false, key);
});

test("each row state has its words, and a step's eight keep theirs", () => {
  for (const [state, words] of Object.entries(ROW_WORDS)) assert.equal(STATE_WORDS[state], words, state);
  assert.deepEqual(STEP_STATES.map((state) => STATE_WORDS[state]), [
    "done", "done, nothing owed", "waiting on you", "failed or sent back", "owed by an agent",
    "waiting on something else first", "not reached yet", "built in a round of its own",
  ]);
  assert.deepEqual([...ROW_STATES], ["running", "scheduled", "idle", "held", "off", "done", "yours", "failed"]);
  assert.ok(Object.isFrozen(ROW_STATES));
});

test("every state draws a shape of its own, and a step's eight are drawn as before", () => {
  // Each class draws a fill or stroke of its own, so a shape is its geometry and classes.
  const drawn = (state) => JSON.stringify(SHAPES[state].map(([tag, attrs, cls]) => [tag, attrs, cls]));
  assert.deepEqual(Object.keys(SHAPES), [...STATES]);
  assert.equal(new Set(STATES.map(drawn)).size, STATES.length);
  assert.deepEqual(SHAPES.done, [["circle", { cx: "8", cy: "8", r: "5.5" }, "p-done"]]);
  assert.deepEqual(SHAPES.yours, [["path", { d: "M8 1.5 14.5 8 8 14.5 1.5 8Z" }, "p-yours"]]);
  assert.deepEqual(SHAPES.waiting, [["circle", { cx: "8", cy: "8", r: "5.5" }, "p-waiting"]]);
  assert.deepEqual(SHAPES.todo, [["circle", { cx: "8", cy: "8", r: "3.4" }, "p-todo"]]);
  // A row's states: a filled dot in a soft ring, a ring round a dot, a ring, two bars, a dashed ring.
  assert.deepEqual(SHAPES.running.map(([tag, , cls]) => [tag, cls]), [["circle", "p-running-ring"], ["circle", "p-running"]]);
  assert.deepEqual(SHAPES.scheduled.map(([tag, , cls]) => [tag, cls]),
                   [["circle", "p-scheduled"], ["circle", "p-scheduled-dot"]]);
  assert.deepEqual(SHAPES.idle.map(([tag, , cls]) => [tag, cls]), [["circle", "p-idle"]]);
  assert.deepEqual(SHAPES.held.map(([tag, , cls]) => [tag, cls]), [["rect", "p-held"], ["rect", "p-held"]]);
  assert.deepEqual(SHAPES.off.map(([tag, , cls]) => [tag, cls]), [["circle", "p-off"]]);
});

test("a plain mark is no button and no picture, whatever its other flags or its rail's size", () => {
  const form = (flags, small = false) => markForm((name) => flags.includes(name), small);
  assert.equal(form(["plain"]), "plain");
  assert.equal(form(["plain", "quiet", "open"]), "plain");
  assert.equal(form(["plain"], true), "plain");
  assert.equal(form([]), "button");
  assert.equal(form(["quiet"]), "picture");
  assert.equal(form([], true), "picture");
});
