import assert from "node:assert/strict";
import test from "node:test";

import { NO_PRESET, parsePreview } from "../src/panel.ts";
import { launchRequest, runMenu } from "../src/prompt-model.ts";
import {
  briefOwner, CLOUD_NO_PREVIEW, DONT_SEND, inlineBrief, PREVIEW, PREVIEW_SAYS, previewEntry, previewIdentity, SEND_TOO, sendForAt, sentRows,
} from "../src/preview-model.ts";

const field = (name, extra = {}) => ({ name, type: "string", default: null, values: null, ...extra });
const FIELDS = [
  field("harness", { type: "enum", values: ["claude", "codex"], value: "claude" }),
  field("brief", { value: "" }), field("brief_file", { type: "path", value: "" }), field("cwd", { type: "path", value: "" }),
  field("instructions", { value: "" }),
  field("target", { type: "enum", values: ["terminal", "headless", "slot"], default: "terminal", value: "headless" }),
];
const PLANNER = { kind: "seat", name: "planner" };
const KESTREL = { kind: "project", name: "kestrel" };
const row = (name, source, withheld = true) => ({ name, value: null, items: null, source, withheld });
const form = (...rows) => ({ state: "up", detail: null, harness: "claude", refused: null, modes: [], rows });
const HEADLESS = { target: "headless" };
const EMPTY = { cwd: "~/code", brief: null };

// --- the Preview entry ---------------------------------------------------------------------

test("Preview is offered for every place the button launches in", () => {
  for (const run of [HEADLESS, { target: "terminal" }, { target: "slot", slot: 2, named: true },
                     { target: "slot", slot: null, named: false }]) {
    assert.deepEqual(previewEntry(run), { lead: PREVIEW, words: PREVIEW_SAYS, able: true });
  }
});

test("Preview is dim while the button is set to Cloud, which starts no launch", () => {
  assert.deepEqual(previewEntry({ target: "cloud" }), { lead: PREVIEW, words: CLOUD_NO_PREVIEW, able: false });
});

test("the places a launch runs in are listed as before, Preview being no place of them", () => {
  const menu = runMenu({ slots: [], default: { target: "terminal" }, unread: false }, { target: "terminal" });
  assert.deepEqual(menu.others.map((item) => item.lead), ["Your terminal", "Headless"]);
});

// --- a brief written inline ----------------------------------------------------------------

test("the line names whose brief it is", () => {
  assert.equal(briefOwner("preset", PLANNER), "seat planner's brief");
  assert.equal(briefOwner("preset", KESTREL), "project preset kestrel's brief");
  assert.equal(briefOwner("defaults", PLANNER), "your [defaults]' brief");
  assert.equal(briefOwner("defaults", NO_PRESET), "your [defaults]' brief");
});

test("a brief the preset writes inline is named as not sent, with Send it too", () => {
  const line = inlineBrief(form(row("brief", "preset")), FIELDS, PLANNER, false, "", "");
  assert.deepEqual(line, { text: "Seat planner's brief is not sent", act: SEND_TOO, sending: false });
  assert.deepEqual(sentRows(line), []);
});

test("chosen, the line says what goes: the preset's brief, or the box's text or the file in its place", () => {
  const withheld = form(row("brief", "preset"));
  assert.deepEqual(inlineBrief(withheld, FIELDS, KESTREL, true, "", ""),
                   { text: "Project preset kestrel's brief is sent", act: DONT_SEND, sending: true });
  assert.equal(inlineBrief(withheld, FIELDS, KESTREL, true, "fix it", "").text,
               "The text in the box is sent in place of project preset kestrel's brief");
  assert.equal(inlineBrief(withheld, FIELDS, KESTREL, true, "", "notes/first.md").text,
               "The brief file is sent in place of project preset kestrel's brief");
  assert.deepEqual(sentRows(inlineBrief(withheld, FIELDS, KESTREL, true, "", "")), ["brief"]);
});

test("Send it too holds while its preset stays applied, and another preset clears it", () => {
  assert.equal(sendForAt("seat:planner", PLANNER), "seat:planner");
  assert.equal(sendForAt("seat:planner", KESTREL), null);
  assert.equal(sendForAt("seat:planner", NO_PRESET), null);
  assert.equal(sendForAt(null, PLANNER), null);
  // Picking planner again after another preset finds the choice gone: the brief is not sent.
  const back = sendForAt(sendForAt("seat:planner", KESTREL), PLANNER);
  assert.equal(back, null);
  assert.equal(inlineBrief(form(row("brief", "preset")), FIELDS, PLANNER, back === "seat:planner", "", "").text,
               "Seat planner's brief is not sent");
});

test("no line where nothing is withheld, for instructions alone, or where the form has no brief row", () => {
  assert.equal(inlineBrief(null, FIELDS, PLANNER, false, "", ""), null);
  assert.equal(inlineBrief(form(row("brief", "preset", false)), FIELDS, PLANNER, false, "", ""), null);
  assert.equal(inlineBrief(form(row("instructions", "preset")), FIELDS, PLANNER, false, "", ""), null);
  const noBrief = FIELDS.filter((item) => item.name !== "brief");
  assert.equal(inlineBrief(form(row("brief", "preset")), noBrief, PLANNER, false, "", ""), null);
  assert.equal(inlineBrief(form(row("brief", "defaults")), FIELDS, NO_PRESET, false, "", "").text,
               "Your [defaults]' brief is not sent");
});

test("Send it too keeps the withheld brief out of both lists, so the launch takes the preset's", () => {
  const withheld = form(row("brief", "preset"), row("instructions", "preset"));
  const unsent = launchRequest(FIELDS, withheld, EMPTY, HEADLESS, FIELDS, PLANNER);
  assert.equal(unsent.leave_out.includes("brief"), true);
  const sent = launchRequest(FIELDS, withheld, EMPTY, HEADLESS, FIELDS, PLANNER, [], ["brief"]);
  assert.equal("brief" in sent.values || sent.leave_out.includes("brief"), false);
  // The instructions are kept either way.
  for (const body of [unsent, sent]) {
    assert.equal("instructions" in body.values || body.leave_out.includes("instructions"), false);
  }
  assert.equal(sent.seat, "planner");
});

test("with Send it too, the box's text or a brief file is the first turn in the preset's brief's place", () => {
  const withheld = form(row("brief", "preset"));
  const typed = launchRequest(FIELDS, withheld, { ...EMPTY, brief: "fix it" }, HEADLESS, FIELDS, PLANNER, [], ["brief"]);
  assert.equal(typed.values.brief, "fix it");
  const filed = launchRequest(FIELDS, withheld, { ...EMPTY, brief_file: "notes/first.md" }, HEADLESS, FIELDS, PLANNER,
                              [], ["brief"]);
  assert.equal(filed.values.brief_file, "notes/first.md");
  assert.equal(filed.leave_out.includes("brief"), true);
});

test("previewIdentity returns the resolved comms identity when set and null when absent", () => {
  const named = parsePreview({ refused: [], argv: ["claude"], identity: "kestrel-helper", identity_filled: true });
  assert.equal(previewIdentity(named), "kestrel-helper");
  const unnamed = parsePreview({ refused: [], argv: ["claude"], identity: null, identity_filled: false });
  assert.equal(previewIdentity(unnamed), null);
});

test("previewIdentity shows a name bound in a scope as name@scope", () => {
  const scoped = parsePreview({ refused: [], argv: ["claude"], identity: "kestrel-lead", scope: "kestrel",
                                identity_filled: true });
  assert.equal(scoped.identity, "kestrel-lead");
  assert.equal(previewIdentity(scoped), "kestrel-lead@kestrel");
});
