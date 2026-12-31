import assert from "node:assert/strict";
import test from "node:test";

import { panelFields } from "../src/options-model.ts";
import { parsePresets } from "../src/panel.ts";
import {
  adoptForms, applyAnswer, askRemove, attachChild, bannerText, canSave, clearRow, CREATE_PRESET, editField, editName,
  editsOnKey,
  fieldValue,
  isWithheld, leadLines, openNew, openSheet, overlayOwn, parseSaved, presentFields,
  MORE_NAMES, nameMark, namesPath, parseSheetNames, presetRemove, presetSave, projectKey, setQuery, sheetCount,
  sheetNames,
  problemText,
  reopenSheet, replaceRow, setStart, sheetBlocks, sheetMatches, sheetSource, sheetTitle, sourceLine, startOff,
  takeStartOff, toggleOpen, SAVE_PRESET, EDIT,
  LISTED_LABEL, LISTED_NO, LISTED_UNSET, LISTED_YES, listedField,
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
  assert.deepEqual(names(leadLines(sheet)), ["name", "project", "home", "identity", "listed"]);
  const preset = blocks[0];
  assert.deepEqual(names(preset.subs[0].lines), [
    "name", "project", "home", "identity", "listed", "cwd", "brief", "brief_file", "target", "slot",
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
  assert.deepEqual(names(leadLines(sheet)), ["name", "project", "listed"]);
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

/** A sheet whose catalog offers Start texts left out beside Instructions. */
function offSheet(extra = []) {
  const listed = [
    field("instructions", { group: "seat", sub: "Instructions", label: "Instructions" }),
    field("start_text_off", {
      type: "list", group: "seat", sub: "Instructions", label: "Start texts left out",
      doc: "Texts the agent starts without.",
    }),
    ...extra,
  ];
  const held = preset("seat", "planner", { harness: "claude", start_text_off: ["memory", "notes"] });
  const filled = form([
    row("harness", "claude", "preset"),
    row("instructions", "", "shipped"),
    row("start_text_off", ["memory", "notes"], "preset"),
  ]);
  const choice = { kind: "seat", name: "planner" };
  return adoptForms(openSheet(held), presentFields(listed, filled, choice), filled, filled, false);
}

test("the sheet leaves start_text_off out of its groups and find still matches that one row", () => {
  const sheet = offSheet();
  const lines = sheetBlocks(sheet).flatMap((block) => block.subs.flatMap((sub) => sub.lines));
  assert.equal(lines.some((line) => line.name === "start_text_off"), false);
  const seat = sheetBlocks(sheet).find((block) => block.key === "seat");
  const words = seat.subs.flatMap((sub) => sub.words).map((word) => word.text);
  assert.equal(words.some((text) => text.includes("Start texts")), false);
  assert.equal(panelFields(sheet.fields).some((item) => item.name === "start_text_off"), true);
  for (const query of ["start texts", "start_text_off", "starts without", "start"]) {
    const found = sheetMatches(sheet, query);
    assert.deepEqual(found.map((line) => line.name), ["start_text_off"], query);
    assert.equal(found[0].where, "Seat › Instructions");
  }
  assert.deepEqual(sheetMatches(sheet, "").map((line) => line.name), []);

  const alone = offSheet().fields.filter((item) => item.name !== "instructions");
  const only = { ...offSheet(), fields: alone };
  assert.equal(sheetBlocks(only).some((block) => block.key === "seat"), false);
  assert.equal(sheetMatches(only, "start_text_off")[0].where, "Seat › Instructions");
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

test("the Listed line sets and clears the preset's listed, and another edit keeps it", () => {
  const listed = listedField();
  assert.deepEqual([listed.label, listed.type, listed.values], [LISTED_LABEL, "enum", ["Not set", "Yes", "No"]]);
  let sheet = seatSheet();
  const line = leadLines(sheet).find((one) => one.name === "listed");
  assert.equal(line.label, "Listed");
  assert.equal(line.value, LISTED_UNSET);
  assert.equal(line.clear, false);
  assert.equal(presetSave(sheet).values.listed, undefined);
  sheet = editField(sheet, listed, { name: "listed", value: LISTED_YES });
  assert.equal(presetSave(sheet).values.listed, "true");
  sheet = editField(sheet, listed, { name: "listed", value: LISTED_NO });
  assert.equal(presetSave(sheet).values.listed, "false");
  sheet = editField(sheet, listed, { name: "listed", value: LISTED_UNSET });
  assert.equal(presetSave(sheet).values.listed, undefined);
  assert.equal(presetSave(sheet).cleared.includes("listed"), false);

  // A preset that holds it: shown, sent again on another edit, cleared by Not set or Clear.
  const held = { ...seatSheet().held, values: [...seatSheet().held.values, { name: "listed", value: "true", items: null }] };
  let kept = adoptForms(openSheet(held), seatSheet().fields, seatSheet().form, seatSheet().base, false);
  assert.equal(fieldValue(kept, listed), LISTED_YES);
  assert.equal(sheetSource(kept, "listed"), "preset");
  assert.equal(leadLines(kept).find((one) => one.name === "listed").clear, true);
  const effort = kept.fields.find((item) => item.name === "effort");
  kept = editField(kept, effort, { name: "effort", value: "low" });
  let body = presetSave(kept);
  assert.equal(body.values.listed, "true");
  assert.equal(body.was.listed, "true");
  assert.equal(body.was_rows.includes("listed"), true);
  body = presetSave(editField(kept, listed, { name: "listed", value: LISTED_UNSET }));
  assert.equal(body.values.listed, undefined);
  assert.equal(body.cleared.includes("listed"), true);
  const clearedSheet = clearRow(kept, "listed");
  assert.equal(fieldValue(clearedSheet, listed), LISTED_UNSET);
  assert.equal(presetSave(clearedSheet).cleared.includes("listed"), true);
  // A harness change keeps it: no harness has the row, and none needs to.
  const moved = adoptForms(kept, kept.fields.filter((item) => item.name !== "effort"), kept.form, kept.base, true);
  assert.equal(moved.cleared.includes("listed"), false);
  assert.equal(fieldValue(moved, listed), LISTED_YES);
  // It is no launch row: the count never sends it.
  assert.equal(Object.hasOwn(sheetCount(kept).launch.values, "listed"), false);
  assert.equal(sheetCount(kept).launch.leave_out.includes("listed"), false);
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

test("an empty list the preset holds stays when another row is saved, and emptying a list clears it", () => {
  const listed = [...FIELDS, field("skills", { type: "list", group: "config", label: "Skills" })];
  // /api/presets spells `skills = []` with no value and no items.
  const open = (skills) => {
    const held = preset("seat", "planner", { harness: "claude", model: "opus", skills: skills.length > 0 ? skills : null });
    const filled = form([row("harness", "claude", "preset"), row("model", "opus", "preset"),
      row("skills", skills.length > 0 ? skills : null, "preset")]);
    const base = form([row("harness", "claude", "shipped"), row("model", null, "shipped"), row("skills", [], "shipped")]);
    return adoptForms(openSheet(held), presentFields(listed, filled, { kind: "seat", name: "planner" }), filled, base, false);
  };
  let sheet = open([]);
  sheet = editField(sheet, sheet.fields.find((item) => item.name === "model"), { name: "model", value: "sonnet" });
  let body = presetSave(sheet);
  assert.equal(body.values.model, "sonnet");
  assert.equal(body.values.skills, undefined);
  assert.equal(body.cleared.includes("skills"), false);
  assert.deepEqual(body.was.skills, []);
  assert.ok(body.was_rows.includes("skills"));
  sheet = open(["review"]);
  sheet = editField(sheet, sheet.fields.find((item) => item.name === "skills"), { name: "skills", remove: "review" });
  body = presetSave(sheet);
  assert.equal(body.values.skills, undefined);
  assert.ok(body.cleared.includes("skills"));
});

test("an empty list the preset holds goes in a save's and a removal's was as an empty list", () => {
  const listed = [...FIELDS, field("start_text_off", { type: "list", group: "config", label: "Start text off" })];
  const held = preset("seat", "scout", { harness: "claude", start_text_off: null, brief: null, unknown_row: null });
  const filled = form([row("harness", "claude", "preset"), row("start_text_off", null, "preset"),
    row("brief", null, "preset", { withheld: true })]);
  const sheet = adoptForms(openSheet(held), presentFields(listed, filled, { kind: "seat", name: "scout" }), filled, form([]), false);
  for (const body of [presetSave(editName(sheet, "scout-2")), presetRemove(sheet)]) {
    assert.deepEqual(body.was.start_text_off, []);
    assert.equal(body.was.brief, "");
    // A row whose field the sheet does not know is named alone.
    assert.equal(Object.hasOwn(body.was, "unknown_row"), false);
    assert.deepEqual(body.was_rows, ["harness", "start_text_off", "brief", "unknown_row"]);
  }
  // Before the form arrives no field is known, so such a row is named alone.
  const early = presetRemove(openSheet(held));
  assert.deepEqual(early.was, { harness: "claude" });
  assert.deepEqual(early.was_rows, ["harness", "start_text_off", "brief", "unknown_row"]);
});

test("emptying start_text_off sends [] over a list from the defaults and clears it without one", () => {
  const listed = [...FIELDS, field("start_text_off", { type: "list", group: "config", label: "Start text off" }),
    field("skills", { type: "list", group: "config", label: "Skills" })];
  const open = (base) => {
    const held = preset("seat", "scout", { harness: "claude", start_text_off: ["memory"], skills: ["review"] });
    const filled = form([row("harness", "claude", "preset"), row("start_text_off", ["memory"], "preset"),
      row("skills", ["review"], "preset")]);
    return adoptForms(openSheet(held), presentFields(listed, filled, { kind: "seat", name: "scout" }), filled, base, false);
  };
  const emptied = (sheet) => {
    let out = editField(sheet, sheet.fields.find((item) => item.name === "start_text_off"), { name: "start_text_off", remove: "memory" });
    out = editField(out, out.fields.find((item) => item.name === "skills"), { name: "skills", remove: "review" });
    return presetSave(out);
  };
  // `[defaults]` names one: the emptied list goes as it is, and another emptied list clears.
  let body = emptied(open(form([row("harness", "claude", "shipped"), row("start_text_off", ["notes"], "defaults"),
    row("skills", [], "shipped")])));
  assert.deepEqual(body.values.start_text_off, []);
  assert.equal(body.cleared.includes("start_text_off"), false);
  assert.equal(body.values.skills, undefined);
  assert.ok(body.cleared.includes("skills"));
  // No list in `[defaults]`: emptying clears, as for any other list.
  for (const base of [form([row("harness", "claude", "shipped"), row("start_text_off", [], "shipped")]),
    form([row("harness", "claude", "shipped"), row("start_text_off", [], "defaults")])]) {
    body = emptied(open(base));
    assert.equal(body.values.start_text_off, undefined);
    assert.ok(body.cleared.includes("start_text_off"));
  }
  // A new preset that empties the list over the defaults' writes it empty too.
  let fresh = openNew("seat");
  const base = form([row("harness", "claude", "shipped"), row("start_text_off", ["notes"], "defaults")]);
  fresh = adoptForms(editName(fresh, "fresh"), presentFields(listed, base, { kind: "seat", name: "" }), base, base, false);
  fresh = editField(fresh, fresh.fields.find((item) => item.name === "start_text_off"), { name: "start_text_off", remove: "notes" });
  assert.deepEqual(presetSave(fresh).values.start_text_off, []);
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
  assert.equal(bannerText(stayed), "planner has changed. reopen it.");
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
  assert.equal(problemText(refused, "effort"), "effort cannot be that. pick one.");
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

test("a new preset copies another preset's own rows and writes only what the user sets", () => {
  assert.equal(CREATE_PRESET, "Create preset");
  assert.equal(PALETTES.project.create, "+ New project preset");
  assert.equal(PALETTES.seat.create, "+ New seat preset");
  let sheet = openNew("seat");
  assert.equal(sheet.creating, true);
  assert.equal(sheetTitle(sheet), "New seat preset");
  assert.equal(canSave(sheet), false);
  const base = form([
    row("harness", "claude", "shipped"),
    row("model", "sonnet", "defaults"),
    row("effort", "low", "defaults"),
    row("cwd", "/work", "shipped"),
    row("brief", null, "shipped"),
    row("handoff", null, "shipped"),
  ]);
  const source = preset("seat", "planner", {
    harness: "claude", model: "opus", effort: "high", home: "proj-b", brief: null,
  });
  sheet = setStart(editName(sheet, "scout"), source);
  assert.equal(sheet.name, "scout");
  assert.equal(sheet.startFrom, "seat.planner");
  assert.equal(sheet.form, null);
  const overlaid = overlayOwn(base, sheet.held);
  const brief = overlaid.rows.find((item) => item.name === "brief");
  assert.equal(brief.source, "preset");
  assert.equal(brief.withheld, true);
  assert.equal(overlaid.rows.find((item) => item.name === "cwd").source, "shipped");
  sheet = adoptForms(sheet, presentFields(FIELDS, overlaid, { kind: "seat", name: "" }), overlaid, base, false);
  assert.equal(sourceLine(sheet, "model"), "set in this preset");
  assert.equal(sourceLine(sheet, "effort"), "set in this preset");
  assert.equal(fieldValue(sheet, sheet.fields.find((item) => item.name === "model")), "opus");
  assert.equal(sourceLine(sheet, "home"), "set in this preset");
  assert.equal(fieldValue(sheet, { name: "home", type: "string", label: "Home" }), "proj-b");
  assert.equal(isWithheld(sheet, "brief"), true);
  const copied = presetSave(sheet);
  assert.equal(copied.start_from, "seat.planner");
  assert.equal(copied.was, undefined);
  assert.equal(copied.was_rows, undefined);
  assert.equal(copied.old_name, undefined);
  assert.deepEqual(copied.values, {});
  assert.deepEqual(copied.cleared, []);
  const model = sheet.fields.find((item) => item.name === "model");
  let edited = editField(sheet, model, { name: "model", value: "haiku" });
  assert.equal(presetSave(edited).values.model, "haiku");
  assert.equal(presetSave(edited).values.effort, undefined);
  edited = editField(edited, model, { name: "model", value: "opus" });
  assert.equal(presetSave(edited).values.model, undefined);
  assert.ok(presetSave(clearRow(sheet, "effort")).cleared.includes("effort"));
  // Start from again drops those edits and keeps the typed name.
  const again = setStart(edited, null);
  assert.equal(again.name, "scout");
  assert.equal(again.startFrom, "");
  assert.equal(Object.keys(again.edited).length, 0);
  let fresh = openNew("project");
  assert.equal(sheetTitle(fresh), "New project preset");
  fresh = editName(fresh, "fresh");
  const plain = form([row("model", "sonnet", "defaults"), row("effort", "low", "defaults")]);
  fresh = adoptForms(fresh, presentFields(FIELDS, plain, { kind: "project", name: "" }), plain, plain, false);
  fresh = editField(fresh, fresh.fields.find((item) => item.name === "model"), { name: "model", value: "sonnet" });
  const made = presetSave(fresh);
  assert.equal(made.start_from, undefined);
  assert.equal(made.was, undefined);
  assert.deepEqual(made.values, { model: "sonnet" });
  const exists = applyAnswer(fresh, parseSaved({
    refused: { code: "preset-exists", row: null, problem: "a project preset named 'fresh' already exists",
               hint: "pick another name" },
    rows: [], changed: false, preset: null, problems: [],
  }));
  assert.equal(bannerText(exists), null);
  assert.equal(problemText(exists, "name"), "a project preset named 'fresh' already exists. pick another name.");
  assert.equal(problemText(exists, "model"), null);
});

test("remove asks once and sends the table the sheet opened on", () => {
  const sheet = askRemove(seatSheet());
  assert.equal(sheet.asking, true);
  const body = presetRemove(sheet);
  assert.equal(body.kind, "seat");
  assert.equal(body.name, "planner");
  assert.equal(body.was.model, "opus");
  assert.ok(body.was_rows.includes("brief"));
  const renamed = editName(sheet, "architect");
  assert.equal(renamed.asking, false);
  assert.equal(presetRemove(renamed).name, "planner");
  assert.equal(presetRemove(openNew("project")), null);
  assert.equal(askRemove(openNew("seat")).asking, false);
});

test("a project preset's names are read for the preset as the sheet has it, saved or not", () => {
  const entry = (name, state, source) => ({ name, state, source });
  const named = preset("project", "proj-a", { project: "proj-a", model: "sonnet" });
  let sheet = openSheet(named);
  assert.equal(projectKey(sheet), "proj-a");
  assert.equal(namesPath(sheet), "api/agent-names?project=proj-a&name=proj-a");
  const answer = {
    state: "up", detail: null, comms: true, checked: true, projects: [], seats: [],
    asked: { project: "proj-a", next: "lead-a", then: "helper",
             names: [entry("lead-a", "next", "lead"), entry("helper", "then", "associated")] },
  };
  const read = parseSheetNames(namesPath(sheet), answer);
  assert.deepEqual(read, { path: namesPath(sheet), project: "proj-a",
                           names: [entry("lead-a", "next", "lead"), entry("helper", "then", "associated")] });
  assert.equal(sheetNames(sheet, read), read);
  assert.equal(sheetNames(sheet, null), null);
  assert.equal(parseSheetNames(namesPath(sheet), { ...answer, asked: null }), null);
  assert.equal(parseSheetNames(namesPath(sheet), { ...answer, asked: { ...answer.asked, names: [] } }), null);
  assert.equal(parseSheetNames("p", { asked: { project: null, names: [entry("x-lead", "next", "pattern")] } }).project, null);

  // An unsaved Project or Name is asked again; the read for the old one no longer answers.
  const project = field("project", { label: "Project" });
  sheet = editField({ ...sheet, fields: [project] }, project, { name: "project", value: "other" });
  assert.equal(projectKey(sheet), "other");
  assert.equal(namesPath(sheet), "api/agent-names?project=other&name=proj-a");
  assert.equal(sheetNames(sheet, read), null);
  assert.equal(namesPath(editName(sheet, "renamed")), "api/agent-names?project=other&name=renamed");
  sheet = clearRow(sheet, "project");
  assert.equal(projectKey(sheet), "");
  assert.equal(namesPath(sheet), "api/agent-names?name=proj-a");

  // A new preset asks once it has a name or a project; a seat never asks.
  const fresh = openNew("project");
  assert.equal(namesPath(fresh), null);
  assert.equal(namesPath(editName(fresh, "atlas")), "api/agent-names?name=atlas");
  const typed = editField({ ...fresh, fields: [project] }, project, { name: "project", value: "kestrel" });
  assert.equal(namesPath(typed), "api/agent-names?project=kestrel");
  assert.equal(namesPath(openSheet(preset("seat", "proj-a", {}))), null);
});

test("the names line marks a name running, taken or next, and leaves the rest plain", () => {
  const marks = ["running", "taken", "next", "then", "free"]
    .map((state) => nameMark({ name: "kestrel-db", state, source: "associated" }));
  assert.deepEqual(marks, ["running", "taken", "next", null, null]);
  assert.equal(MORE_NAMES, "…");
});

const costFields = () => FIELDS.map((item) => (item.name === "permission_mode" ? { ...item, posture: true } : item))
  .concat([field("start_text_off", { type: "list", group: "config", label: "Start texts left out" })]);

const homeField = { name: "home", type: "string", label: "Home" };

/** A sheet with a form in, for the start-cost list and the launch it counts. */
function costSheet(kind, name, heldValues, filledRows, baseRows) {
  const listed = costFields();
  const harness = heldValues.harness ?? "claude";
  const held = preset(kind, name, heldValues, harness);
  const filled = form(filledRows, harness);
  const base = form(baseRows, harness);
  return adoptForms(openSheet(held), presentFields(listed, filled, { kind, name }), filled, base, false);
}

const SEAT_ROWS = [
  row("harness", "claude", "preset"),
  row("model", "opus", "preset"),
  row("effort", "low", "defaults"),
  row("cwd", null, "shipped"),
  row("project", null, "shipped"),
  row("brief", "kept", "preset"),
  row("permission_mode", "plan", "preset"),
  row("start_text_off", ["memory", "notes"], "preset"),
];

const SEAT_BASE = [
  row("harness", "claude", "shipped"),
  row("model", "haiku", "defaults"),
  row("effort", "low", "defaults"),
  row("cwd", null, "shipped"),
  row("project", null, "shipped"),
  row("brief", null, "shipped"),
  row("permission_mode", "default", "shipped"),
  row("start_text_off", ["notes"], "defaults"),
];

function seatCost() {
  return costSheet("seat", "planner", {
    harness: "claude", model: "opus", home: "proj-b", brief: "kept", permission_mode: "plan",
    start_text_off: ["memory", "notes"],
  }, SEAT_ROWS, SEAT_BASE);
}

const launchOf = (sheet) => JSON.stringify(sheetCount(sheet));

test("the part's list comes back as told, and each answer saves as that answer", () => {
  const sheet = seatCost();
  assert.deepEqual(startOff(sheet), ["memory", "notes"]);
  assert.equal(startOff(costSheet("seat", "scout", { harness: "claude" }, [
    row("harness", "claude", "preset"),
  ], [row("harness", "claude", "shipped")])), null);
  const emptyHeld = costSheet("seat", "scout", { harness: "claude", start_text_off: null }, [
    row("harness", "claude", "preset"), row("start_text_off", null, "preset"),
  ], [row("harness", "claude", "shipped"), row("start_text_off", ["notes"], "defaults")]);
  assert.deepEqual(startOff(emptyHeld), []);

  const before = presetSave(sheet);
  const reordered = takeStartOff(sheet, ["notes", "memory"]);
  assert.deepEqual(presetSave(reordered), before);
  assert.deepEqual(startOff(reordered), ["notes", "memory"]);
  assert.equal(JSON.stringify(startOff(reordered)), JSON.stringify(["notes", "memory"]));
  assert.equal(launchOf(reordered), launchOf(sheet));

  const told = takeStartOff(sheet, ["fleet"]);
  assert.deepEqual(startOff(told), ["fleet"]);
  assert.deepEqual(presetSave(told).values.start_text_off, ["fleet"]);
  assert.equal(presetSave(told).cleared.includes("start_text_off"), false);

  const none = takeStartOff(sheet, null);
  assert.equal(startOff(none), null);
  assert.equal(presetSave(none).values.start_text_off, undefined);
  assert.ok(presetSave(none).cleared.includes("start_text_off"));

  const emptied = takeStartOff(sheet, []);
  assert.deepEqual(startOff(emptied), []);
  assert.deepEqual(presetSave(emptied).values.start_text_off, []);
  assert.equal(presetSave(emptied).cleared.includes("start_text_off"), false);

  const extra = takeStartOff(sheet, ["memory", "run:keep"]);
  assert.deepEqual(startOff(extra), ["memory", "run:keep"]);
  assert.deepEqual(presetSave(extra).values.start_text_off, ["memory", "run:keep"]);

  // The same names twice leave a save that writes nothing new. One copy of a repeated name does not.
  assert.deepEqual(presetSave(takeStartOff(sheet, ["memory", "notes"])), before);
  const doubled = costSheet("seat", "planner", { harness: "claude", start_text_off: ["notes", "notes"] }, [
    row("harness", "claude", "preset"), row("start_text_off", ["notes", "notes"], "preset"),
  ], [row("harness", "claude", "shipped"), row("start_text_off", ["notes"], "defaults")]);
  assert.deepEqual(presetSave(takeStartOff(doubled, ["notes", "notes"])), presetSave(doubled));
  assert.deepEqual(presetSave(takeStartOff(doubled, ["notes"])).values.start_text_off, ["notes"]);

  // A list set on the row after the part told one follows the row.
  const field = told.fields.find((item) => item.name === "start_text_off");
  assert.deepEqual(startOff(editField(told, field, { name: "start_text_off", remove: "fleet" })), []);
  assert.equal(startOff(setStart(told, null)), null);
});

test("the launch names the preset as it stands, and the same sheet gives the same one", () => {
  const sheet = seatCost();
  const untouched = {
    launch: { seat: "planner", values: {}, leave_out: [], off_posture: false }, own_folder: false,
  };
  assert.equal(launchOf(sheet), JSON.stringify(untouched));
  assert.equal(launchOf(sheet), launchOf(sheet));
  assert.equal(sheetCount(openSheet(sheet.held)), null);
  const renamed = sheetCount(editName(sheet, "renamed"));
  assert.equal(renamed.launch.seat, "planner");
  assert.equal(JSON.stringify(renamed).includes("renamed"), false);
  for (const key of ["form_version", "resolution", "filled", "start_text_off", "name", "home"]) {
    assert.equal(JSON.stringify(sheetCount(sheet).launch).includes(`"${key}"`), false);
  }

  const project = costSheet("project", "atlas", { harness: "claude", model: "opus" }, [
    row("harness", "claude", "preset"), row("model", "opus", "preset"),
  ], [row("harness", "claude", "shipped"), row("model", null, "shipped")]);
  assert.equal(launchOf(project), JSON.stringify({
    launch: { project_preset: "atlas", values: {}, leave_out: [], off_posture: false }, own_folder: false,
  }));

  let fresh = openNew("seat");
  assert.equal(sheetCount(fresh), null);
  const bare = form([row("harness", "claude", "shipped"), row("model", null, "shipped")]);
  fresh = adoptForms(editName(fresh, "fresh"), presentFields(costFields(), bare, { kind: "seat", name: "" }),
    bare, bare, false);
  assert.equal(launchOf(fresh), JSON.stringify({
    launch: { values: {}, leave_out: [], off_posture: false }, own_folder: false,
  }));

  let copied = setStart(openNew("project"), preset("project", "atlas", { harness: "codex" }, "codex"));
  assert.equal(sheetCount(copied), null);
  const copiedForm = form([row("harness", "codex", "preset")], "codex");
  copied = adoptForms(copied, presentFields(costFields(), copiedForm, { kind: "project", name: "" }),
    copiedForm, copiedForm, false);
  assert.equal(launchOf(copied), JSON.stringify({
    launch: { project_preset: "atlas", values: {}, leave_out: [], off_posture: false }, own_folder: false,
  }));
});

test("a row set, cleared or emptied, and a home, go into the launch as the count reads them", () => {
  const sheet = seatCost();
  const model = sheet.fields.find((item) => item.name === "model");
  let next = editField(sheet, model, { name: "model", value: "sonnet" });
  assert.equal(sheetCount(next).launch.values.model, "sonnet");

  next = clearRow(sheet, "model");
  assert.equal(sheetCount(next).launch.values.model, "haiku");
  assert.equal(sheetCount(next).launch.leave_out.includes("model"), false);

  next = clearRow(sheet, "brief");
  assert.equal(sheetCount(next).launch.values.brief, undefined);
  assert.deepEqual(sheetCount(next).launch.leave_out, ["brief"]);

  const effort = sheet.fields.find((item) => item.name === "effort");
  next = editField(sheet, effort, { name: "effort", value: "" });
  assert.equal(sheetCount(next).launch.values.effort, undefined);
  assert.deepEqual(sheetCount(next).launch.leave_out, ["effort"]);

  next = editField(sheet, homeField, { name: "home", value: "/srv/work" });
  assert.equal(sheetCount(next).launch.values.cwd, "/srv/work");
  assert.equal(sheetCount(next).launch.values.project, undefined);
  next = editField(sheet, homeField, { name: "home", value: "C:\\work" });
  assert.equal(sheetCount(next).launch.values.cwd, "C:\\work");
  next = editField(sheet, homeField, { name: "home", value: "billing" });
  assert.equal(sheetCount(next).launch.values.project, "billing");
  assert.equal(sheetCount(next).launch.values.cwd, undefined);

  next = clearRow(sheet, "home");
  assert.equal(sheetCount(next).launch.leave_out.includes("home"), false);
  assert.equal(sheetCount(next).launch.values.home, undefined);
  assert.equal(sheetCount(next).launch.values.cwd, undefined);
  next = editField(sheet, homeField, { name: "home", value: "" });
  assert.equal(sheetCount(next).launch.leave_out.includes("home"), false);
  assert.equal(sheetCount(next).launch.values.cwd, undefined);
  assert.equal(sheetCount(next).launch.values.project, undefined);

  const cwd = sheet.fields.find((item) => item.name === "cwd");
  next = editField(sheet, cwd, { name: "cwd", value: "" });
  assert.ok(sheetCount(next).launch.leave_out.includes("cwd"));
  next = editField(next, homeField, { name: "home", value: "/srv/work" });
  assert.equal(sheetCount(next).launch.values.cwd, "/srv/work");
  assert.equal(sheetCount(next).launch.leave_out.includes("cwd"), false);

  assert.equal(sheetCount(sheet).launch.off_posture, false);
  const permission = sheet.fields.find((item) => item.name === "permission_mode");
  next = editField(sheet, permission, { name: "permission_mode", value: "default" });
  assert.equal(sheetCount(next).launch.off_posture, true);
  assert.equal(sheetCount(next).launch.values.permission_mode, "default");

  const told = takeStartOff(sheet, ["fleet", "run:keep"]);
  assert.equal(sheetCount(told).launch.values.start_text_off, undefined);
  assert.equal(sheetCount(told).launch.leave_out.includes("start_text_off"), false);
});

test("another tool keeps the last launch until its form is in, and a find or a refusal changes nothing", () => {
  const sheet = seatCost();
  const marked = editField(sheet, sheet.fields.find((item) => item.name === "model"), { name: "model", value: "sonnet" });
  const before = launchOf(marked);
  const harness = marked.fields.find((item) => item.name === "harness");
  const pending = editField(marked, harness, { name: "harness", value: "codex" });
  assert.equal(launchOf(pending), before);
  assert.equal(sheetCount(pending).launch.values.harness, undefined);
  assert.equal(sheetCount(pending).launch.values.model, "sonnet");

  const arrived = form(pending.form.rows.map((item) => (item.name === "harness"
    ? { ...item, value: "codex" } : item)), "codex");
  const ready = adoptForms(pending, presentFields(costFields(), arrived, { kind: "seat", name: "planner" }),
    arrived, pending.base, true);
  assert.equal(sheetCount(ready).launch.values.harness, "codex");
  assert.equal(sheetCount(ready).launch.values.model, "sonnet");
  assert.equal(launchOf(ready), launchOf(ready));

  const quiet = launchOf(sheet);
  assert.equal(launchOf(setQuery(sheet, "hand")), quiet);
  assert.equal(launchOf(toggleOpen(sheet, "access")), quiet);
  const refused = applyAnswer(sheet, {
    refused: { code: "bad-value", row: "model", problem: "no", hint: "" },
    rows: [], changed: false, preset: null, problems: [],
  });
  assert.equal(launchOf(refused), quiet);
  assert.equal(launchOf(attachChild(sheet, "subconscious")), quiet);
});
