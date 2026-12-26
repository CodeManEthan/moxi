import assert from "node:assert/strict";
import test from "node:test";

import {
  addList, dateFormat, dateSample, draftOf, followsClock, keepShown, nameNote, nameQuery, parseName, PIECES, saveBody,
  saveSaid, titleFace, tokens, typedName, withDate, withoutPiece, withPiece,
} from "../src/name-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });


/** A catalog field as the page server sends one. */
const field = (name, extra = {}) => ({
  name, type: "string", default: "", values: null, doc: `About ${name}.`, hidden: false, posture: false,
  group: null, sub: null, label: null, danger: [], carry: true, modes: [], shown: true, typed: true, needs_absent: false,
  ...extra,
});

// A template of a project's own, holding a model and a date with a format.
const OWN = "<project>-<model>-<date:mmm-dd hh:mm>";
const CONTEXT = { seat: "", project: "proj-a", cwd: "", model: "opus", identity: "", scope: "", agent: "", harness: "claude" };

test("the add list offers every piece the template lacks on an install with comms and slots", () => {
  const fields = [field("identity"), field("scope"), field("slot")];
  assert.deepEqual(addList(fields, OWN), ["agent", "identity", "scope", "instance", "time"]);
  assert.deepEqual(addList(fields, ""), [...PIECES]);
});

test("the add list leaves out the comms name and scope without comms, and the number without slots", () => {
  const noComms = [field("identity", { shown: false }), field("scope", { shown: false }), field("slot")];
  assert.deepEqual(addList(noComms, OWN), ["agent", "instance", "time"]);
  const noSlots = [field("identity"), field("scope"), field("slot", { needs_absent: true, shown: false })];
  assert.deepEqual(addList(noSlots, OWN), ["agent", "identity", "scope", "time"]);
  // A form that lacks the rows altogether is an install without either.
  assert.deepEqual(addList([], ""), ["project", "agent", "model", "date", "time"]);
});

test("Keep for is drawn only with projects and a project on the line", () => {
  assert.equal(keepShown(true, "proj-a"), true);
  assert.equal(keepShown(false, "proj-a"), false);
  assert.equal(keepShown(true, ""), false);
});

test("the read's query names only what the launch has, and an edited template with where it is kept", () => {
  assert.equal(nameQuery(CONTEXT), "project=proj-a&model=opus&harness=claude");
  const seat = { ...CONTEXT, seat: "planner", project: "", cwd: "/work/box-1", model: "" };
  assert.equal(nameQuery(seat), "seat=planner&cwd=%2Fwork%2Fbox-1&harness=claude");
  assert.equal(nameQuery(CONTEXT, { template: "<model> in <project>", keep: "project", project: "proj-a" }),
               "project=proj-a&model=opus&harness=claude&template=%3Cmodel%3E+in+%3Cproject%3E&keep=project");
  assert.equal(nameQuery(CONTEXT, { template: "<model>", keep: "global", project: "proj-a" }),
               "project=proj-a&model=opus&harness=claude&template=%3Cmodel%3E");
  // A folder's template is kept for the project the draft names, which the query then asks for.
  const folder = { ...CONTEXT, project: "", cwd: "/work/proj-a/sub" };
  assert.equal(nameQuery(folder, { template: "<model>", keep: "project", project: "proj-a" }),
               "cwd=%2Fwork%2Fproj-a%2Fsub&model=opus&harness=claude&template=%3Cmodel%3E&project=proj-a&keep=project");
  // With no project for the draft there is no project to keep it for.
  assert.equal(nameQuery({ ...CONTEXT, project: "" }, { template: "", keep: "project", project: "" }),
               "model=opus&harness=claude&template=");
});

test("the answer is read with its refusal, its save, and why a failed read gave nothing", () => {
  const up = { state: "up", detail: null, name: "opus in proj-a", template: "<model> in <project>", from: "project",
               project: "proj-a", refused: null,
               save: { key: "name.templates", value: "{proj-a = \"<model> in <project>\"}" } };
  assert.deepEqual(parseName(up, "x"), { name: "opus in proj-a", template: "<model> in <project>", from: "project",
                                         project: "proj-a", refused: null, save: up.save, failed: "" });
  assert.equal(parseName({ ...up, from: "global", project: null }, "x").project, null);
  const refused = parseName({ ...up, name: null, save: null,
                              refused: { code: "bad-template", row: "name", problem: "P", hint: "H" } }, "x");
  assert.deepEqual([refused.name, refused.refused, refused.save], [null, { problem: "P", hint: "H" }, null]);
  assert.equal(parseName({ state: "error", detail: "the log is busy" }, "x").failed, "the log is busy");
  assert.equal(parseName(null, "the launcher's page server answered 500").failed, "the launcher's page server answered 500");
});

test("the note says whose template it is and what the name follows", () => {
  const named = parseName({ state: "up", name: "proj-a-opus-Nov-08 12:45", template: OWN, from: "project",
                            refused: null, save: null }, "");
  assert.equal(nameNote(named, "proj-a"),
               "From proj-a's template. It follows the project, the model and the clock; type over it to name this "
               + "launch yourself.");
  assert.equal(nameNote({ ...named, from: "global", template: "<agent>-<time>-<date>" }, "proj-a"),
               "From the template for every launch. It follows the seat and the clock; type over it to name this "
               + "launch yourself.");
  assert.equal(nameNote({ ...named, from: "global", template: "build" }, ""),
               "From the template for every launch. It is the same for every launch; type over it to name this "
               + "launch yourself.");
});

test("the note names the project the answer took the template from, for a folder inside it too", () => {
  const named = parseName({ state: "up", name: "proj-a-opus", template: "<project>-<model>", from: "project",
                            project: "proj-a", refused: null, save: null }, "");
  // A folder pick names no project on the line; the answer does.
  assert.equal(nameNote(named, ""),
               "From proj-a's template. It follows the project and the model; type over it to name this launch "
               + "yourself.");
  assert.equal(nameNote({ ...named, from: "global", project: null }, ""),
               "From the template for every launch. It follows the project and the model; type over it to name this "
               + "launch yourself.");
});

test("the editor opens on the answer's template, kept for the project the answer names, else the line's", () => {
  const named = parseName({ state: "up", name: "proj-a-opus", template: "<project>-<model>", from: "project",
                            project: "proj-a", refused: null, save: null }, "");
  assert.deepEqual(draftOf(named, ""), { template: "<project>-<model>", keep: "project", project: "proj-a" });
  const global = { ...named, from: "global", project: null };
  assert.deepEqual(draftOf(global, "proj-a"), { template: "<project>-<model>", keep: "global", project: "proj-a" });
  assert.deepEqual(draftOf(global, ""), { template: "<project>-<model>", keep: "global", project: "" });
  assert.deepEqual(draftOf(null, ""), { template: "", keep: "global", project: "" });
});

test("a piece is taken out with the text before it, or the first with the text after it", () => {
  assert.deepEqual(tokens(OWN).map((token) => token.piece), ["project", "model", "date"]);
  assert.equal(withoutPiece(OWN, 1), "<project>-<date:mmm-dd hh:mm>");
  assert.equal(withoutPiece(OWN, 2), "<project>-<model>");
  assert.equal(withoutPiece(OWN, 0), "<model>-<date:mmm-dd hh:mm>");
  assert.equal(withoutPiece("<model> in <project>", 0), "<project>");
  assert.equal(withoutPiece("run-<agent>", 0), "run-");
  assert.equal(withoutPiece(OWN, 5), OWN);
});

test("a piece is added at the end after a dash, the date with the shipped format", () => {
  assert.equal(withPiece("<project>", "agent"), "<project>-<agent>");
  assert.equal(withPiece("", "model"), "<model>");
  assert.equal(withPiece("<model>", "date"), "<model>-<date:mmm-dd hh:mm>");
});

test("the date's format is read and set on the first date piece, and shown as the name would show it", () => {
  assert.equal(dateFormat(OWN), "mmm-dd hh:mm");
  assert.equal(dateFormat("<model>-<date>"), "");
  assert.equal(dateFormat("<model>-<time:hh>"), null);
  assert.equal(withDate(OWN, "yyyy-mm-dd"), "<project>-<model>-<date:yyyy-mm-dd>");
  assert.equal(withDate("<date:yy>", ""), "<date>");
  const at = Date.parse("2026-11-08T09:05:07Z") / 1000;
  assert.equal(dateSample("mmm-dd hh:mm", TIMES, at), "Nov-08 09:05");
  assert.equal(dateSample("", TIMES, at), "20261108");
  assert.equal(dateSample("YY.MM.DD hh-mm-ss", TIMES, at), "26.11.08 09-05-07");
  assert.equal(dateSample("%Y", TIMES, at), "%Y");
});

test("the save is sent to the shell's settings route for the launcher, and a refusal is said in its words", () => {
  assert.deepEqual(saveBody({ key: "name.template", value: "<model>" }),
                   { module: "launcher", key: "name.template", value: "<model>" });
  assert.equal(saveSaid({ status: 200, data: { ok: true, lines: [], warning: null, fix: null } }), null);
  const locked = "launcher name.template is locked for this run of the shell, so it can't be changed from a page";
  assert.equal(saveSaid({ status: 422, data: { refused: locked } }), `Not saved: ${locked}`);
  assert.equal(saveSaid({ status: 409, data: { conflict: "settings file busy" } }), "Not saved: settings file busy");
  assert.equal(saveSaid({ status: 0, data: null }), "Not saved: no answer from the shell");
  assert.equal(saveSaid({ status: 500, data: null }), "Not saved: the shell answered 500");
});

test("the title says the typed name, else the rendered one, reading before the first answer and why none", () => {
  const named = parseName({ state: "up", name: "proj-a-opus", template: "<project>-<model>", from: "global",
                            refused: null, save: null }, "");
  assert.deepEqual(titleFace("", false, named), { text: "proj-a-opus", typed: false, dim: false });
  assert.deepEqual(titleFace("orders", true, named), { text: "orders", typed: true, dim: false });
  // A name a preset or the user's defaults set is the launch's, but not typed for this one.
  assert.deepEqual(titleFace("seat-name", false, named), { text: "seat-name", typed: false, dim: false });
  assert.deepEqual(titleFace("", false, null), { text: "reading…", typed: false, dim: true });
  assert.deepEqual(titleFace("", false, parseName(null, "no answer from the shell")),
                   { text: "can't be read", typed: false, dim: true });
  const refused = parseName({ state: "up", name: null, template: "<n>", from: "global", save: null,
                              refused: { problem: "P", hint: "H" } }, "");
  assert.deepEqual(titleFace("", false, refused), { text: "can't be read", typed: false, dim: true });
});

test("a typed name is what a press sends for one launch, and an emptied one is none", () => {
  assert.deepEqual(typedName({ name: "orders", model: "opus" }), { name: "orders" });
  assert.deepEqual(typedName({ name: "" }), {});
  assert.deepEqual(typedName({ name: null }), {});
  assert.deepEqual(typedName({ model: "opus" }), {});
});

test("a name follows the clock only when its template holds a date or a time", () => {
  assert.equal(followsClock("<date>-<time>-<project>-<agent>"), true);
  assert.equal(followsClock("<project>-<date:mmm-dd>"), true);
  assert.equal(followsClock("<project>-<time:hh>"), true);
  assert.equal(followsClock("<project>-<model>"), false);
  assert.equal(followsClock(""), false);
});
