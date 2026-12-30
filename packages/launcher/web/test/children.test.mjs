import assert from "node:assert/strict";
import test from "node:test";

import {
  childLeaveOut, childLeaveOutFlag, leftChildren, presetChildren, toggleLeftOut, withChildLeaveOuts,
} from "../src/fill-model.ts";
import { childChoices, childFieldsFor, childForm, childOffered, isNotYet } from "../src/options-model.ts";
import { parseCatalog, parsePresets, parsePreview } from "../src/panel.ts";
import { childWords } from "../src/preview-model.ts";
import {
  applyChildAnswer, attachChild, attachChoices, attachmentFields, attachmentProblems, attachmentRows, attachmentSave,
  canSaveChild, childLines, childNeedsIdentity, childProblemLines, childRemove, childRows, childSave, childStart,
  childTable, childTitle, clearAttachment, clearChild, detachChild, editAttachment, editChild, editChildName, editField,
  identityLine, identityNote, identitySupplied, LAUNCH_REFUSES, IDENTITY_SET, namesPath, openChild, openNewChild, openSheet,
  parseSaved, parseSheetNames, pickChild, presetSave, sheetHarness, toggleAttachment,
} from "../src/sheet-model.ts";

// The child block `/api/catalog` sends for a harness, as the page server generates it.
const spec = (name, type, extra = {}) => ({
  name, type, doc: `About ${name}.`, default: null, value_items: null, values: null, items: null,
  label: name, group: null, not_yet: [], shown: true, ...extra,
});
const DEFINITION = [
  spec("from", "string", { label: "Start from" }),
  spec("start", "enum", { default: "fork", values: ["fork", "fresh"] }),
  spec("context", "enum", { default: "none", values: ["none", "prompt", "recent-turns"] }),
  spec("context_turns", "int", { default: "3" }),
  spec("route", "enum", { default: "session", values: ["session", "subagent"] }),
  spec("target", "list", { value_items: ["headless"], values: ["slot", "headless"], items: "target" }),
  spec("brief_from", "string"),
  spec("hold_s", "int", { default: "10" }),
  spec("lifetime", "enum", { default: "with-parent", values: ["until-report", "with-parent"], not_yet: ["with-parent"] }),
  spec("requires", "list", { items: "module" }),
];
const REPORT = [
  spec("to", "enum", { default: "none", values: ["parent", "caller", "none"], group: "Report" }),
  spec("fields", "list", { group: "Report", items: "field" }),
  spec("deliver_nothing_found", "bool", { default: "false", group: "Report" }),
];
const ROW = (name, extra = {}) => ({ name, type: "string", default: "", group: "model", label: name, shown: true, ...extra });
const CHILD = {
  definition_fields: DEFINITION,
  attachment_fields: DEFINITION.filter((field) => field.name !== "from"),
  report_fields: REPORT,
  rows_by_start: {
    fork: [ROW("tool_limit_list", { type: "list", group: "tools" }),
           ...DEFINITION.filter((field) => field.name.startsWith("context"))
             .map((field) => ({ ...field, needs_absent: true, note: "unused for a fork" }))],
    fresh: [ROW("model"), ROW("tool_limit_list", { type: "list", group: "tools" }), ROW("owned_row", { owned: true })],
  },
};
const CATALOG = parseCatalog({
  state: "up", detail: null, harness_names: {},
  harnesses: [
    { name: "claude", fields: [], child: CHILD },
    { name: "antigravity", fields: [], child: CHILD },
    { name: "plain", fields: [] },
  ],
});
const child = CATALOG.harnesses[0].child;

const value = (name, said) => ({ name, value: Array.isArray(said) ? null : said, items: Array.isArray(said) ? said : null });
const SUMMARIES = [
  { name: "subconscious", origin: "memory", user: false, shadows: null, from: null, attachments: 0,
    values: [value("start", "fresh"), value("route", "session"), value("report.to", "parent"), value("brief_from", "memory.recall")],
    copy: [value("from", "subconscious")],
    edit: [value("start", "fresh"), value("route", "session"), value("report.to", "parent"), value("brief_from", "memory.recall")] },
  { name: "quiet", origin: "user", user: true, shadows: null, from: "subconscious", attachments: 1,
    values: [value("from", "subconscious"), value("report.to", "none")], copy: [], edit: [] },
  { name: "review", origin: "user", user: true, shadows: "lint", from: null, attachments: 0,
    values: [value("start", "fresh"), value("hold_s", "30"), value("requires", ["memory"])], copy: [], edit: [] },
  { name: "twice", origin: "conflict: a, b", user: false, shadows: null, from: null, attachments: 0,
    values: [], copy: [], edit: [] },
];
const PRESETS = parsePresets({
  state: "up", detail: null,
  presets: [
    { kind: "seat", name: "planner", harness: "claude", values: [value("model", "opus")],
      children: [{ name: "review", values: [value("hold_s", "20")] }] },
    { kind: "project", name: "app", harness: null, values: [], children: [] },
  ],
  children: SUMMARIES,
  default_children: [{ name: "subconscious", values: [] }],
  problems: [],
});

// --- descriptors and origins -----------------------------------------------------------------

test("the catalog's child block reads as the definition, attachment, report and per-start fields", () => {
  assert.deepEqual(child.definition.map((field) => field.name), DEFINITION.map((field) => field.name));
  assert.equal(child.attachment.some((field) => field.name === "from"), false);
  assert.deepEqual(child.report.map((field) => field.name), ["to", "fields", "deliver_nothing_found"]);
  assert.deepEqual(child.rowsByStart.fresh.map((field) => field.name), ["model", "tool_limit_list", "owned_row"]);
  assert.equal(CATALOG.harnesses[2].child, null);
});

test("a fork's form shows the context keys off as unused; a fresh child's keeps them open", () => {
  for (const kind of ["definition", "attachment"]) {
    const fork = childForm(child, kind, "fork");
    const marked = fork.filter((field) => field.name.startsWith("context"));
    assert.deepEqual(marked.map((field) => [field.name, field.needs_absent, field.note]),
                     [["context", true, "unused for a fork"], ["context_turns", true, "unused for a fork"]]);
    assert.equal(fork.filter((field) => field.name === "context").length, 1);
    const fresh = childForm(child, kind, "fresh").filter((field) => field.name.startsWith("context"));
    assert.deepEqual(fresh.map((field) => [field.name, field.needs_absent ?? false]),
                     [["context", false], ["context_turns", false]]);
  }
  assert.equal(child.definition.find((field) => field.name === "context").needs_absent, undefined);
});

test("a child's problem keeps the child it names; another problem has none", () => {
  const read = parsePresets({
    state: "up", detail: null, presets: [], children: [], default_children: [],
    problems: [
      { where: "child.later", key: null, problem: "lifetime = 'with-parent' is not built yet", hint: "h",
        code: "not-yet", level: "error", child: "later" },
      { where: "seat.planner", key: "model", problem: "p", hint: "h", code: "bad-value", level: "error" },
    ],
  });
  assert.equal(read.problems[0].child, "later");
  assert.equal("child" in read.problems[1], false);
});

test("a harness offers the child form its catalog sends", () => {
  assert.equal(childOffered(CATALOG, "claude"), true);
  assert.equal(childOffered(CATALOG, "antigravity"), true);
  assert.deepEqual(childFieldsFor(CATALOG, "antigravity"), child);
  assert.equal(childOffered(CATALOG, "plain"), false);
  assert.equal(childOffered(CATALOG, "nobody"), false);
});

test("the form is the definition's keys, the report's under report., then the start's catalog rows", () => {
  const fork = childForm(child, "definition", "fork").map((field) => field.name);
  assert.deepEqual(fork, [...DEFINITION.map((field) => field.name), "report.to", "report.fields",
                          "report.deliver_nothing_found", "tool_limit_list"]);
  const fresh = childForm(child, "attachment", "fresh").map((field) => field.name);
  assert.equal(fresh.includes("from"), false);
  assert.equal(fresh.includes("model"), true);
  assert.equal(fresh.includes("owned_row"), false);
  assert.equal(childForm(child, "definition", "fork").find((field) => field.name === "report.to").group, "Report");
});

test("child summaries keep their origin, shadow and seeds as the page server says them", () => {
  assert.deepEqual(PRESETS.children.map((item) => [item.name, item.origin, item.user, item.shadows]), [
    ["subconscious", "memory", false, null], ["quiet", "user", true, null], ["review", "user", true, "lint"],
    ["twice", "conflict: a, b", false, null]]);
  assert.deepEqual(PRESETS.defaultChildren, [{ name: "subconscious", values: [] }]);
  assert.deepEqual(PRESETS.presets[0].children, [{ name: "review", values: [value("hold_s", "20")] }]);
  assert.deepEqual(PRESETS.presets[1].children, []);
});

// --- not-yet choices --------------------------------------------------------------------------

test("a value this launcher can't run yet is offered, marked and disabled", () => {
  const lifetime = child.definition.find((field) => field.name === "lifetime");
  assert.deepEqual(childChoices(lifetime, "with-parent"), [
    { value: "", label: "unset (with-parent)", disabled: false },
    { value: "until-report", label: "until-report", disabled: false },
    { value: "with-parent", label: "with-parent (not yet)", disabled: true },
  ]);
  assert.equal(isNotYet(lifetime, "with-parent"), true);
  assert.equal(isNotYet(lifetime, "until-report"), false);
});

test("a child sheet draws start_text_off when the child form offers it", () => {
  const offered = {
    ...child,
    rowsByStart: {
      ...child.rowsByStart,
      fresh: [...child.rowsByStart.fresh, spec("start_text_off", "list", {
        label: "Start texts left out", group: "seat", sub: "Instructions",
      })],
    },
  };
  const lines = childLines(openChild(SUMMARIES[2]), SUMMARIES, offered);
  assert.equal(lines.some((item) => item.name === "start_text_off"), true);
});

test("a table already holding a not-yet value shows it and can't be saved", () => {
  const held = { ...SUMMARIES[2], values: [...SUMMARIES[2].values, value("lifetime", "with-parent")] };
  const sheet = openChild(held);
  const line = childLines(sheet, SUMMARIES, child).find((item) => item.name === "lifetime");
  assert.equal(line.value, "with-parent");
  assert.equal(line.notYet, true);
  assert.equal(canSaveChild(sheet, SUMMARIES, child), false);
  assert.equal(childSave(sheet, SUMMARIES, child), null);
  const fixed = pickChild(sheet, line.field, "until-report");
  assert.equal(canSaveChild(fixed, SUMMARIES, child), true);
});

// --- copy, edit and the user's own -------------------------------------------------------------

test("Copy starts a new name from the shipped child's copy seed and creates it", () => {
  const sheet = openChild(SUMMARIES[0], "copy");
  assert.equal(sheet.mode, "copy");
  assert.equal(sheet.name, "");
  assert.equal(childTitle(sheet), "Copy of child preset subconscious");
  assert.equal(childSave(sheet, SUMMARIES, child), null);
  const named = editChildName(sheet, "mysubconscious");
  assert.deepEqual(childSave(named, SUMMARIES, child), { name: "mysubconscious", values: { from: "subconscious" }, cleared: [] });
  const lines = childLines(named, SUMMARIES, child);
  const brief = lines.find((item) => item.name === "brief_from");
  assert.deepEqual([brief.value, brief.source, brief.sourceText], ["memory.recall", "base", "from subconscious"]);
  assert.equal(childStart(named, SUMMARIES, child), "fresh");
  assert.equal(lines.some((item) => item.name === "model"), true);
});

test("Edit saves the user's own table under the shipped name from the snapshot seed", () => {
  const sheet = openChild(SUMMARIES[0], "edit");
  assert.equal(sheet.mode, "edit");
  assert.equal(sheet.name, "subconscious");
  const body = childSave(sheet, SUMMARIES, child);
  assert.deepEqual(body, {
    name: "subconscious", cleared: [],
    values: { start: "fresh", route: "session", brief_from: "memory.recall", report: { to: "parent" } },
  });
  assert.equal("was" in body, false);
  assert.equal(childRemove(sheet, child), null);
});

test("the user's own table sends its edits, its clears and its rows as read", () => {
  let sheet = openChild(SUMMARIES[2]);
  assert.equal(sheet.mode, "own");
  const hold = child.definition.find((field) => field.name === "hold_s");
  sheet = editChild(sheet, hold, { name: "hold_s", value: "45" });
  sheet = clearChild(sheet, "requires");
  const to = childForm(child, "definition", "fresh").find((field) => field.name === "report.to");
  sheet = pickChild(sheet, to, "parent");
  assert.deepEqual(childSave(sheet, SUMMARIES, child), {
    name: "review", values: { hold_s: 45, report: { to: "parent" } }, cleared: ["requires"],
    was: { start: "fresh", hold_s: 30, requires: ["memory"] },
  });
  assert.deepEqual(childRemove(sheet, child), { name: "review", was: { start: "fresh", hold_s: 30, requires: ["memory"] } });
});

test("removing a child types its table by the catalog's child keys, with no harness's child form", () => {
  const catalog = parseCatalog({
    state: "up", detail: null, harness_names: {},
    harnesses: [{ name: "codex", fields: [], child: null }],
    child_keys: { definition_fields: DEFINITION, report_fields: REPORT },
  });
  assert.equal(childFieldsFor(catalog, "codex"), null);
  const held = { ...SUMMARIES[2], values: [...SUMMARIES[2].values, value("report.deliver_nothing_found", "true")] };
  assert.deepEqual(childRemove(openChild(held), catalog.childKeys), {
    name: "review", was: { start: "fresh", hold_s: 30, requires: ["memory"], report: { deliver_nothing_found: true } },
  });
});

test("a value put back to the table's own is untouched", () => {
  const hold = child.definition.find((field) => field.name === "hold_s");
  let sheet = editChild(openChild(SUMMARIES[2]), hold, { name: "hold_s", value: "45" });
  sheet = editChild(sheet, hold, { name: "hold_s", value: "30" });
  assert.deepEqual(sheet.edited, {});
});

test("a new child sends every row it sets, list, report and catalog rows typed", () => {
  let sheet = editChildName(openNewChild(), "scout");
  const fields = childForm(child, "definition", "fresh");
  const by = (name) => fields.find((field) => field.name === name);
  sheet = pickChild(sheet, by("start"), "fresh");
  sheet = editChild(sheet, by("target"), { name: "target", add: "slot" }, ["headless"]);
  sheet = editChild(sheet, by("report.fields"), { name: "report.fields", add: "summary" });
  sheet = editChild(sheet, by("report.deliver_nothing_found"), { name: "report.deliver_nothing_found", value: "true" });
  sheet = editChild(sheet, by("model"), { name: "model", value: "opus" });
  sheet = editChild(sheet, by("tool_limit_list"), { name: "tool_limit_list", add: "Read" });
  assert.deepEqual(childSave(sheet, SUMMARIES, child), {
    name: "scout", cleared: [],
    values: {
      start: "fresh", target: ["headless", "slot"], model: "opus", tool_limit_list: ["Read"],
      report: { fields: ["summary"], deliver_nothing_found: true },
    },
  });
});

test("a number typed that is not one goes as typed, for the page server to name", () => {
  assert.deepEqual(childTable(child, { hold_s: "soon", "report.to": "parent" }), { hold_s: "soon", report: { to: "parent" } });
  assert.deepEqual(childTable(child, { requires: [], brief_from: "" }), {});
});

test("a refused save keeps the edits and shows each problem in the page server's words", () => {
  const sheet = editChildName(openNewChild(), "scout");
  const saved = parseSaved({
    refused: { code: "preset-unsaved", row: null, problem: "the presets file would not check", hint: "fix the child" },
    rows: [], changed: false, child: null,
    problems: [
      { where: "child.scout", key: null, problem: "child.scout reports to its parent through comms", hint: "give it an identity",
        code: "child-needs", level: "error" },
      { where: "child.scout", key: null, problem: "lifetime with-parent is not yet runnable", hint: "", code: "not-yet", level: "error" },
    ],
  });
  const next = applyChildAnswer({ ...sheet, saving: true }, saved);
  assert.equal(next.saving, false);
  assert.deepEqual(childProblemLines(next), [
    "the presets file would not check. fix the child.",
    "child.scout reports to its parent through comms. give it an identity.",
    "lifetime with-parent is not yet runnable.",
  ]);
  assert.equal(applyChildAnswer(sheet, { refused: null, rows: [], changed: true, preset: null, problems: [] }), null);
});

test("a table changed on disk names the rows that differ", () => {
  const sheet = openChild(SUMMARIES[2]);
  const next = applyChildAnswer(sheet, parseSaved({
    refused: { code: "preset-changed", row: null, problem: "child.review changed on disk", hint: "reopen it" },
    rows: ["hold_s"], changed: false, problems: [],
  }));
  assert.deepEqual(next.differ, ["hold_s"]);
});

// --- attachments ------------------------------------------------------------------------------

const FIELDS = [
  { name: "identity", type: "string", group: "seat", sub: "Comms", label: "Identity", shown: true },
  { name: "model", type: "string", group: "model", label: "Model", shown: true },
];
const seatSheet = () => ({ ...openSheet(PRESETS.presets[0]), fields: FIELDS, form: { rows: [] } });

test("defaults' attachments come first, marked inherited, then the preset's own", () => {
  const rows = attachmentRows(seatSheet(), PRESETS.defaultChildren, SUMMARIES, child);
  assert.deepEqual(rows.map((row) => [row.name, row.layer, row.overridden, row.origin]), [
    ["subconscious", "defaults", false, "memory"], ["review", "local", false, "user"]]);
  assert.deepEqual(rows[1].values, { hold_s: "20" });
  assert.equal(rows[0].leaveOut, "--leave-out child.subconscious");
});

test("an inherited row overridden here shows both, each marked", () => {
  const sheet = attachChild(seatSheet(), "subconscious");
  const rows = attachmentRows(sheet, PRESETS.defaultChildren, SUMMARIES, child);
  assert.deepEqual(rows.map((row) => [row.name, row.layer, row.overridden]), [
    ["subconscious", "defaults", true], ["review", "local", false], ["subconscious", "local", true]]);
});

test("the sheet's harness is the one set here, else the preset's own, not a refused form's stand-in", () => {
  // The held harness remains distinct from the form's stand-in harness.
  const sheet = { ...seatSheet(), held: { ...PRESETS.presets[0], harness: "antigravity" }, form: { harness: "claude", rows: [] } };
  assert.equal(sheetHarness(sheet), "antigravity");
  assert.equal(sheetHarness({ ...sheet, edited: { harness: "codex" } }), "codex");
  assert.equal(sheetHarness({ ...sheet, cleared: ["harness"] }), "claude");
  assert.equal(sheetHarness({ ...sheet, held: { ...sheet.held, harness: null } }), "claude");
});

test("Attach child offers each child not attached here, never a conflicted name", () => {
  assert.deepEqual(attachChoices(seatSheet(), SUMMARIES), ["subconscious", "quiet"]);
});

test("detach takes out a local row and keeps the child; attaching it again brings it back", () => {
  let sheet = detachChild(seatSheet(), "review");
  assert.deepEqual(sheet.detach, ["review"]);
  assert.deepEqual(attachmentRows(sheet, [], SUMMARIES, child), []);
  sheet = attachChild(sheet, "review");
  assert.deepEqual(sheet.detach, []);
  const added = detachChild(attachChild(seatSheet(), "quiet"), "quiet");
  assert.deepEqual(added.attach, {});
  assert.deepEqual(added.detach, []);
});

test("an attachment's overrides take no from and follow its resolved start", () => {
  const rows = attachmentRows(seatSheet(), [], SUMMARIES, child);
  const names = attachmentFields(rows[0], SUMMARIES, child).map((field) => field.name);
  assert.equal(names.includes("from"), false);
  assert.equal(names.includes("model"), true);
  const sub = attachmentRows(attachChild(seatSheet(), "subconscious"), [], SUMMARIES, child)
    .find((row) => row.name === "subconscious");
  assert.equal(attachmentFields(sub, SUMMARIES, child).some((field) => field.name === "model"), true);
  assert.equal(toggleAttachment(seatSheet(), "review").childOpen.includes("review"), true);
});

test("a reporting child needs the parent's identity, from its resolved settings", () => {
  assert.equal(childNeedsIdentity("subconscious", SUMMARIES, child, []), true);
  assert.equal(childNeedsIdentity("quiet", SUMMARIES, child, []), false);
  assert.equal(childNeedsIdentity("quiet", SUMMARIES, child, [{ "report.to": "parent" }]), true);
  assert.equal(childNeedsIdentity("subconscious", SUMMARIES, child, [{ route: "subagent" }]), false);
  assert.equal(childNeedsIdentity("review", SUMMARIES, child, []), false);
});

test("the seat's identity row is drawn beside a child that needs it, the same value", () => {
  let sheet = attachChild(seatSheet(), "subconscious");
  const row = attachmentRows(sheet, [], SUMMARIES, child).find((item) => item.name === "subconscious");
  assert.equal(identitySupplied(sheet), false);
  assert.equal(identityNote(sheet, row), LAUNCH_REFUSES);
  const line = identityLine(sheet);
  assert.equal(line.name, "identity");
  sheet = editField(sheet, line.field, { name: "identity", value: "planner" });
  assert.equal(identitySupplied(sheet), true);
  assert.equal(identityNote(sheet, row), IDENTITY_SET);
  assert.equal(identityLine({ ...sheet, kind: "project" }), null);
});

test("a project preset's name sequence supplies the identity a child needs", () => {
  const sheet = attachChild({ ...openSheet(PRESETS.presets[1]), fields: FIELDS, form: { rows: [] } }, "subconscious");
  const row = attachmentRows(sheet, [], SUMMARIES, child).find((item) => item.name === "subconscious");
  const path = namesPath(sheet);
  const named = parseSheetNames(path, { asked: { project: "app", names: [
    { name: "app-1", state: "taken", source: "pattern" }, { name: "app-2", state: "next", source: "pattern" }] } });
  assert.equal(identitySupplied(sheet, named), true);
  assert.equal(identityNote(sheet, row, named), IDENTITY_SET);
  assert.equal(identityNote(sheet, row, null), LAUNCH_REFUSES);
  const stale = parseSheetNames("api/agent-names?name=other", { asked: { project: null, names: [
    { name: "other-1", state: "next", source: "pattern" }] } });
  assert.equal(identityNote(sheet, row, stale), LAUNCH_REFUSES);
  const none = parseSheetNames(path, { asked: { project: "app", names: [
    { name: "app-1", state: "taken", source: "pattern" }] } });
  assert.equal(identityNote(sheet, row, none), LAUNCH_REFUSES);
});

test("a project preset that sets identity itself supplies the identity a child needs", () => {
  const fields = [{ ...FIELDS[0], value: "app-lead" }, FIELDS[1]];
  const sheet = attachChild({ ...openSheet(PRESETS.presets[1]), fields, form: { rows: [] } }, "subconscious");
  const row = attachmentRows(sheet, [], SUMMARIES, child).find((item) => item.name === "subconscious");
  const none = parseSheetNames(namesPath(sheet), { asked: null });
  assert.equal(identitySupplied(sheet, none), true);
  assert.equal(identityNote(sheet, row, none), IDENTITY_SET);
  assert.equal(identityNote(sheet, row, null), IDENTITY_SET);
  const cleared = editField(sheet, fields[0], { name: "identity", value: "" });
  assert.equal(identityNote(cleared, row, none), LAUNCH_REFUSES);
});

test("one seat save carries its identity and its attachments together", () => {
  let sheet = attachChild(seatSheet(), "subconscious");
  sheet = editField(sheet, FIELDS[0], { name: "identity", value: "planner" });
  const lifetime = child.attachment.find((field) => field.name === "lifetime");
  sheet = editAttachment(sheet, "subconscious", lifetime, { name: "lifetime", value: "until-report" });
  sheet = editAttachment(sheet, "review", child.attachment.find((field) => field.name === "hold_s"), { name: "hold_s", value: "25" });
  const body = presetSave(sheet, child);
  assert.equal(body.values.identity, "planner");
  assert.deepEqual(JSON.parse(body.children), { subconscious: { lifetime: "until-report" }, review: { hold_s: 25 } });
  assert.deepEqual(JSON.parse(body.was_children), { review: { hold_s: 20 } });
  assert.equal("detached_children" in body, false);
});

test("a save names its detaches, and with no attachment change sends nothing of them", () => {
  assert.deepEqual(attachmentSave(seatSheet(), child), {});
  const body = presetSave(detachChild(seatSheet(), "review"), child);
  assert.deepEqual(body.detached_children, ["review"]);
  assert.equal("children" in body, false);
  assert.deepEqual(JSON.parse(body.was_children), { review: { hold_s: 20 } });
  const cleared = clearAttachment(seatSheet(), "review", "hold_s");
  assert.deepEqual(JSON.parse(presetSave(cleared, child).children), { review: {} });
});

test("a new preset's attachments go without was_children", () => {
  const sheet = { ...attachChild(seatSheet(), "quiet"), creating: true, held: { ...PRESETS.presets[0], children: [] } };
  const body = attachmentSave(sheet, child);
  assert.deepEqual(JSON.parse(body.children), { quiet: {} });
  assert.equal("was_children" in body, false);
});

test("a child's problem with no row is shown in the attachment section as it is worded", () => {
  const sheet = { ...seatSheet(), problems: [
    { key: null, problem: "child.subconscious cannot run here", hint: "attach it to a seat", code: "child-needs", level: "error" },
    { key: "model", problem: "is odd", hint: "", code: "bad-value", level: "error" },
    { key: null, problem: "a warning", hint: "", code: "x", level: "warning" },
  ] };
  assert.deepEqual(attachmentProblems(sheet), ["child.subconscious cannot run here. attach it to a seat."]);
});

// --- leave-outs and the preview -----------------------------------------------------------------

test("the applied preset carries its children, and a left-out one goes as child.NAME", () => {
  const attached = presetChildren(PRESETS, { kind: "seat", name: "planner" });
  assert.deepEqual(attached, ["subconscious", "review"]);
  assert.deepEqual(presetChildren(PRESETS, { kind: "", name: "" }), ["subconscious"]);
  const left = toggleLeftOut([], "subconscious");
  assert.deepEqual(left, ["subconscious"]);
  assert.deepEqual(toggleLeftOut(left, "subconscious"), []);
  assert.deepEqual(withChildLeaveOuts(["model"], [...left, "gone"], attached), ["model", "child.subconscious"]);
  assert.deepEqual(leftChildren(["gone"], attached), []);
  assert.equal(childLeaveOut("x"), "child.x");
  assert.equal(childLeaveOutFlag("x"), "--leave-out child.x");
});

test("a preview reads the children the launch records and words each", () => {
  const preview = parsePreview({
    refused: [], argv: [], harness: "claude",
    children: [
      { preset: "subconscious", origin: "memory", name: "subconscious", start: "fresh", route: "session",
        target: ["headless"], lifetime: "until-report", report_to: "parent", overrides: [{ name: "model", value: "\"opus\"" }] },
      { preset: "quiet", origin: "user", name: "quiet", start: "fork", route: "subagent", target: [], lifetime: "until-report",
        report_to: "none", overrides: [] },
      { nope: 1 },
    ],
  });
  assert.equal(preview.children.length, 2);
  assert.deepEqual(childWords(preview.children[0]), {
    name: "subconscious", from: "memory",
    runs: "start fresh · route session · target headless · lifetime until-report · report to parent",
    rows: ["model = \"opus\""],
  });
  assert.equal(childWords({ ...preview.children[1], preset: "base" }).from, "base, user");
  assert.equal(childWords(preview.children[1]).runs.includes("target none"), true);
  assert.deepEqual(parsePreview({ refused: [], argv: [] }).children, []);
});

test("the child rows a table holds now: its seed, less clears, with edits over it", () => {
  const sheet = clearChild(openChild(SUMMARIES[2]), "hold_s");
  assert.deepEqual(childRows(sheet), { start: "fresh", requires: ["memory"] });
});
