import assert from "node:assert/strict";
import test from "node:test";

import { parsePresets } from "../src/panel.ts";
import {
  adoptForms, applyAnswer, bannerText, canSave, clearRow, editField, editName, editsOnKey, fieldValue, isWithheld,
  leadLines, openSheet, parseSaved, presentFields, presetSave, problemText, reopenSheet, replaceRow,
  sheetBlocks, sheetMatches, sheetSource, sourceLine, SAVE_PRESET, EDIT,
} from "../src/sheet-model.ts";
import { PALETTES } from "../src/preset-model.ts";

const field = (name, extra = {}) => ({
  name, type: "string", default: "", doc: `About ${name}.`, hidden: false, shown: true, ...extra,
});

const FIELDS = [
  field("harness", { type: "enum", default: "claude", values: ["claude", "codex"], group: "model", label: "Harness" }),
  field("model", { group: "model", label: "Model", values: ["opus", "sonnet"] }),
  field("effort", { type: "enum", group: "model", label: "Effort", values: ["low", "high"], default: "low" }),
  field("cwd", { type: "path", label: "Folder" }),
  field("project", { label: "Project" }),
  field("brief", { label: "Brief" }),
  field("brief_file", { type: "path", label: "Brief file" }),
  field("identity", { group: "seat", sub: "Comms", label: "Identity" }),
  field("handoff", { type: "path", group: "seat", sub: "Instructions", label: "Handoff" }),
  field("permission_mode", { type: "enum", group: "access", sub: "Mode", label: "Permission mode", values: ["default", "plan"] }),
  field("scratch", { type: "bool", group: "config", label: "Scratch", default: "false" }),
  field("subconscious", { group: "lifecycle", sub: "Memory", label: "Subconscious" }),
  field("target", { label: "Target" }),
  field("slot", { label: "Slot" }),
  field("secret", { group: "access", sub: "Mode", label: "Secret", shown: false }),
  field("recall", { group: "recall", label: "Recall" }),
];

const row = (name, value, source = "shipped", extra = {}) => ({
  name, value: Array.isArray(value) ? null : value, items: Array.isArray(value) ? value : null,
  source, withheld: false, ...extra,
});

const form = (rows, harness = "claude") => ({
  state: "up", detail: null, harness, rows, refused: null, modes: [],
});

const preset = (kind, name, values, harness = "claude") => parsePresets({
  state: "up", detail: null, problems: [],
  presets: [{
    kind, name, harness,
    values: Object.entries(values).map(([key, value]) => (Array.isArray(value)
      ? { name: key, value: null, items: value }
      : { name: key, value, items: null })),
  }],
}).presets[0];

/** A sheet open on the seat, its form filled. `brief` is inline and withheld. */
function seatSheet() {
  const held = preset("seat", "planner", {
    harness: "claude", model: "opus", home: "proj-b", brief: null, handoff: "/tmp/hand",
  });
  held.values.find((item) => item.name === "brief").value = null;
  const filled = form([
    row("harness", "claude", "preset"),
    row("model", "opus", "preset"),
    row("effort", "high", "defaults"),
    row("cwd", "/work", "shipped"),
    row("project", null, "shipped"),
    row("brief", null, "preset", { withheld: true }),
    row("brief_file", null, "shipped"),
    row("identity", "planner", "defaults"),
    row("handoff", "/tmp/hand", "preset"),
    row("permission_mode", "default", "shipped"),
    row("scratch", "false", "shipped"),
    row("target", "terminal", "shipped"),
    row("slot", null, "shipped"),
    row("subconscious", null, "shipped"),
    row("recall", null, "shipped"),
  ]);
  const base = form(filled.rows.map((item) => (item.source === "preset"
    ? { ...item, source: "shipped", value: item.name === "handoff" ? null : item.value, withheld: false }
    : item)));
  const choice = { kind: "seat", name: "planner" };
  let sheet = openSheet(held);
  sheet = adoptForms(sheet, presentFields(FIELDS, filled, choice), filled, base, false);
  return sheet;
}

const names = (lines) => lines.map((line) => line.name);

test("e edits only while the find field is empty and no modifier is down", () => {
  assert.equal(EDIT, "Edit");
  assert.equal(editsOnKey("e", "", false, false, false, false), true);
  assert.equal(editsOnKey("e", "  ", false, false, false, false), true);
  assert.equal(editsOnKey("e", "se", false, false, false, false), false);
  assert.equal(editsOnKey("e", "", true, false, false, false), false);
  assert.equal(editsOnKey("E", "", false, false, false, false), false);
  assert.equal(editsOnKey("Enter", "", false, false, false, false), false);
  assert.deepEqual(PALETTES.project.keys, [["↵", "pick"], ["shift ↵", "launch"], ["e", "edit"]]);
  assert.deepEqual(PALETTES.seat.keys[2], ["e", "edit"]);
});

test("the sheet draws the preset's own rows and every catalog group, including what Options leaves out", () => {
  const sheet = seatSheet();
  const blocks = sheetBlocks(sheet);
  assert.deepEqual(blocks.map((block) => block.title), [
    "Preset", "Harness", "Access", "Seat", "Lifecycle", "Config", "Recall",
  ]);
  assert.deepEqual(names(leadLines(sheet)), ["name", "project", "home", "identity"]);
  const preset = blocks[0];
  assert.deepEqual(names(preset.subs[0].lines), [
    "name", "project", "home", "identity", "cwd", "brief", "brief_file", "target", "slot",
  ]);
  // Identity is in the Preset group, not again under Seat. Handoff, which Options leaves out, is there.
  assert.deepEqual(names(blocks.find((block) => block.key === "seat").subs.flatMap((sub) => sub.lines)), ["handoff"]);
  // A subgroup the panel's list lacks follows the listed ones.
  const life = blocks.find((block) => block.key === "lifecycle");
  assert.deepEqual(life.subs.map((sub) => sub.name), ["Memory"]);
  assert.equal(blocks.find((block) => block.key === "access").subs.flatMap((sub) => sub.lines)
    .some((line) => line.name === "secret"), false);
  const model = blocks.find((block) => block.title === "Harness").subs.flatMap((sub) => sub.lines)
    .find((line) => line.name === "model");
  assert.equal(model.value, "opus");
  assert.equal(model.clear, true);
  assert.equal(model.sourceText, "set by the seat planner");
  assert.equal(sourceLine(sheet, "effort"), "set in your [defaults]");
  assert.equal(sheetSource(sheet, "cwd"), "shipped");
  assert.equal(sourceLine(sheet, "cwd"), null);
  assert.equal(isWithheld(sheet, "brief"), true);
});

test("a project preset has no Home or Identity, and a hidden project row stays when the preset sets it", () => {
  const held = preset("project", "atlas", { project: "atlas", model: "opus" });
  const filled = form([row("project", "atlas", "preset"), row("model", "opus", "preset"), row("identity", null, "shipped")]);
  const hidden = FIELDS.map((item) => (item.name === "project" ? { ...item, shown: false } : item));
  let sheet = openSheet(held);
  sheet = adoptForms(sheet, presentFields(hidden, filled, { kind: "project", name: "atlas" }), filled, filled, false);
  assert.deepEqual(names(leadLines(sheet)), ["name", "project"]);
  const omitted = FIELDS.map((item) => (item.name === "identity" ? { ...item, shown: false } : item));
  let seat = openSheet(preset("seat", "scout", { model: "haiku" }));
  const seatForm = form([row("identity", null, "shipped"), row("model", "haiku", "preset"), row("project", null, "shipped")]);
  seat = adoptForms(seat, presentFields(omitted, seatForm, { kind: "seat", name: "scout" }), seatForm, seatForm, false);
  assert.equal(leadLines(seat).some((line) => line.name === "identity"), false);
  assert.equal(leadLines(seat).some((line) => line.name === "home"), true);
});

test("find matches a row's label across groups and misses a row the sheet does not draw", () => {
  const sheet = seatSheet();
  assert.deepEqual(sheetMatches(sheet, "").map((line) => line.name), []);
  const found = sheetMatches(sheet, "HAND");
  assert.deepEqual(found.map((line) => line.name), ["handoff"]);
  assert.equal(found[0].where, "Seat › Instructions");
  assert.equal(sheetMatches(sheet, "secret").length, 0);
});

test("a save sends the preset's rows as shown, not the layers under it, and keeps a withheld text", () => {
  const body = presetSave(seatSheet());
  assert.equal(body.kind, "seat");
  assert.equal(body.name, "planner");
  assert.equal(body.old_name, undefined);
  assert.deepEqual(body.values, { harness: "claude", model: "opus", home: "proj-b", handoff: "/tmp/hand" });
  assert.deepEqual(body.cleared, []);
  assert.equal(body.was.brief, "");
  assert.deepEqual(body.was_rows, ["harness", "model", "home", "brief", "handoff"]);
  assert.equal(SAVE_PRESET, "Save preset");
});

test("an edit is sent, a cleared preset row is named and not sent empty, and a rename sends the old name", () => {
  let sheet = seatSheet();
  const effort = sheet.fields.find((item) => item.name === "effort");
  sheet = editField(sheet, effort, { name: "effort", value: "max" });
  assert.equal(sheetSource(sheet, "effort"), "preset");
  assert.equal(fieldValue(sheet, effort), "max");
  const model = sheet.fields.find((item) => item.name === "model");
  sheet = clearRow(sheet, "model");
  assert.equal(sheetSource(sheet, "model"), "shipped");
  assert.equal(sheet.cleared.includes("model"), true);
  // Putting the value back to the one the form filled is no longer an edit.
  sheet = editField(sheet, model, { name: "model", value: "opus" });
  assert.equal(sheet.cleared.includes("model"), false);
  assert.equal(Object.hasOwn(sheet.edited, "model"), false);
  sheet = clearRow(sheet, "model");
  sheet = editName(sheet, "architect");
  const body = presetSave(sheet);
  assert.equal(body.name, "architect");
  assert.equal(body.old_name, "planner");
  assert.equal(body.values.effort, "max");
  assert.equal(body.values.model, undefined);
  assert.ok(body.cleared.includes("model"));
  assert.equal(canSave(editName(sheet, "  ")), false);
});

test("emptying a text the preset holds clears it, and setting one place row clears the other", () => {
  let sheet = seatSheet();
  const handoff = sheet.fields.find((item) => item.name === "handoff");
  sheet = editField(sheet, handoff, { name: "handoff", value: "" });
  const body = presetSave(sheet);
  assert.equal(body.values.handoff, undefined);
  assert.ok(body.cleared.includes("handoff"));
  const cwd = sheet.fields.find((item) => item.name === "cwd");
  sheet = editField(sheet, cwd, { name: "cwd", value: "/srv" });
  const project = sheet.fields.find((item) => item.name === "project");
  sheet = editField(sheet, project, { name: "project", value: "atlas" });
  // The folder was only an edit, so setting the project drops it rather than clearing a row.
  assert.equal(Object.hasOwn(sheet.edited, "cwd"), false);
  assert.equal(presetSave(sheet).values.project, "atlas");
  assert.equal(presetSave(sheet).values.cwd, undefined);
  const held = preset("seat", "planner", { harness: "claude", cwd: "/work", model: "opus" });
  const filled = form([row("cwd", "/work", "preset"), row("project", null, "shipped"), row("model", "opus", "preset")]);
  let both = openSheet(held);
  both = adoptForms(both, presentFields(FIELDS, filled, { kind: "seat", name: "planner" }), filled, form([]), false);
  both = editField(both, both.fields.find((item) => item.name === "project"), { name: "project", value: "atlas" });
  assert.ok(both.cleared.includes("cwd"));
  assert.equal(presetSave(both).values.cwd, undefined);
  assert.equal(presetSave(both).values.project, "atlas");
});

test("replace keeps the inline text until a value is set, and clear takes it out", () => {
  let sheet = seatSheet();
  assert.equal(isWithheld(sheet, "brief"), true);
  sheet = replaceRow(sheet, "brief");
  assert.equal(isWithheld(sheet, "brief"), false);
  assert.equal(presetSave(sheet).values.brief, undefined);
  assert.equal(presetSave(sheet).cleared.includes("brief"), false);
  const brief = sheet.fields.find((item) => item.name === "brief");
  sheet = editField(sheet, brief, { name: "brief", value: "hello" });
  assert.equal(presetSave(sheet).values.brief, "hello");
  sheet = seatSheet();
  sheet = clearRow(sheet, "brief");
  assert.ok(presetSave(sheet).cleared.includes("brief"));
  assert.equal(presetSave(sheet).values.brief, undefined);
});

test("a value the user sets equal to the layers under the preset is still written", () => {
  let sheet = seatSheet();
  const effort = sheet.fields.find((item) => item.name === "effort");
  assert.equal(fieldValue(sheet, effort), "high");
  assert.equal(sheetSource(sheet, "effort"), "defaults");
  sheet = editField(sheet, effort, { name: "effort", value: "high" });
  assert.equal(presetSave(sheet).values.effort, "high");
});

test("preset-changed keeps the sheet and names Reopen; another refusal sits under its row", () => {
  const sheet = seatSheet();
  const changed = parseSaved({
    refused: { code: "preset-changed", row: null, problem: "planner has changed", hint: "reopen it" },
    rows: ["model"], changed: false, preset: null, problems: [],
  });
  const stayed = applyAnswer(sheet, changed);
  assert.equal(bannerText(stayed), "planner has changed reopen it");
  assert.equal(stayed.differ[0], "model");
  assert.equal(problemText(stayed, "model"), null);
  const bad = parseSaved({
    refused: { code: "bad-value", row: "effort", problem: "effort cannot be that", hint: "pick one" },
    rows: [], changed: false, preset: null,
    problems: [{ where: "seat.planner", key: "effort", problem: "effort cannot be that", hint: "pick one",
                 code: "bad-value", level: "error" }],
  });
  const refused = applyAnswer(sheet, bad);
  assert.equal(bannerText(refused), null);
  assert.equal(problemText(refused, "effort"), "effort cannot be that pick one");
  const saved = parseSaved({
    refused: null, rows: [], changed: true, problems: [],
    preset: { kind: "seat", name: "planner", harness: "claude", values: [] },
  });
  assert.equal(applyAnswer(sheet, saved), null);
  assert.equal(saved.preset.name, "planner");
});

test("reopen drops unsaved edits and reads the preset as it is now", () => {
  let sheet = editName(clearRow(seatSheet(), "model"), "architect");
  const again = preset("seat", "planner", { harness: "claude", model: "sonnet" });
  sheet = reopenSheet(sheet, again);
  assert.equal(sheet.name, "planner");
  assert.deepEqual(sheet.cleared, []);
  assert.equal(Object.keys(sheet.edited).length, 0);
  assert.equal(sheet.held.values.find((row) => row.name === "model").value, "sonnet");
});

test("a harness change clears a row the new harness does not offer", () => {
  const sheet = seatSheet();
  const nextFields = presentFields(FIELDS.filter((item) => item.name !== "handoff"), sheet.form, { kind: "seat", name: "planner" });
  const adopted = adoptForms(sheet, nextFields, { ...sheet.form, harness: "codex" }, sheet.base, true);
  assert.ok(adopted.cleared.includes("handoff"));
  assert.equal(presetSave(adopted).values.handoff, undefined);
  assert.ok(presetSave(adopted).cleared.includes("handoff"));
});

test("an answer that is not a save is not one", () => {
  assert.equal(parseSaved(null), null);
  assert.equal(parseSaved({ state: "up" }), null);
});
