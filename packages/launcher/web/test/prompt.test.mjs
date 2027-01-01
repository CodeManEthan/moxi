import assert from "node:assert/strict";
import test from "node:test";

import { fieldsFor, filledFields, launchBodyForPreview, NO_PRESET, parseCatalog, parseForm, parsePreview } from "../src/panel.ts";
import {
  briefFileOf, buttonWords, CLOUD_NO_FILE, CLOUD_NO_SCRATCH, CLOUD_PRESSED, CLOUD_SAYS, CLOUD_STARTING, cloudDim, cloudRequest,
  cloudStarted, handoffAtCopy, handoffAtLaunch, handoffAtPreset, handoffOf, copied, edited, FIRST_TURN, RESUMING, resumeSent, followed, following, HOME_REFUSALS, IDLE, inFlight, launched, LAUNCHED, launchRequest, nextAgentName, notesOf, NO_TARGETS,
  afterNoAnswer, aroundLaunches, parseAgentNames, parseTargets, PRESSED, UNREAD_TARGETS, previewed, relabelOf, runMenu, runOf, slotWords, startedWords, stopped,
  chipFace, chipMenu, firstOpen, folderFace, formValues, harnessName, hasEffort, HOME, openWhere, parsePlaces, pickOf, pickValues, placed,
  formUnread, NO_PLACE, notLaunched, placeTime, samePick, SCRATCH_PICK, takesInbox, takesScratch, tilde, typedFolder, valueOf, whereFace,
  withProjects,
  CLOUD_NOTES_NOTE, NOTES_DEFAULT, NOTES_NONE, notesFace, notesKept, notesMenu, notesMoved, notesQuery, notesSent,
  notesToggled, OWN_NOTES_WORDS, parseNotesChoices,
} from "../src/prompt-model.ts";
import { ACP, acpOffered, runWords, SESSIONS_PAGE, SESSIONS_SAYS } from "../src/prompt-model.ts";
import { pastLine } from "../src/address-model.ts";
import { runningWhere } from "../src/facts-model.ts";
import { runningWords } from "../src/preset-model.ts";
import { whereWords } from "../src/preview.ts";
import { timesFor } from "../../../ui/web/src/times.ts";
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });
import { setHarnessNames } from "../src/harness-names.ts";

const place = (project_key, cwd, at = "2026-11-10T18:45:00Z") => ({ project_key, cwd, at });
const ALICE = "/home/alice";
const LISTED = [{ key: "proj-a", kind: "project", root: "/home/alice/code/proj-a" },
                { key: "proj-b", kind: "project", root: "/srv/proj-b" }];
const PLACES = { state: "up", detail: null, projects: true, actor: "operator", home: ALICE,
                 places: [place("proj-a", "/home/alice/code/proj-a/web"), place(null, "/home/alice/notes"),
                          place("proj-b", "/srv/proj-b")], listed: LISTED, unread: null };
const field = (name, extra = {}) => ({ name, type: "string", default: null, values: null, ...extra });

test("harness names are raw until page data supplies them", () => {
  assert.equal(harnessName("claude"), "claude");
  setHarnessNames({ claude: "Claude Code", codex: "Codex", opencode: "OpenCode" });
});

/** Reads that answer from a table by `module path`, and say what was asked. */
function reads(table) {
  const asked = [];
  const read = async (module, path) => {
    asked.push(`${module} ${path}`);
    return table[`${module} ${path}`] ?? { status: 404, data: null };
  };
  return { read, asked };
}

// --- the places ----------------------------------------------------------------------------

test("the places read keeps each place's project, folder and time", () => {
  const read = parsePlaces(PLACES);
  assert.equal(read.projects, true);
  assert.equal(read.home, ALICE);
  assert.equal(parsePlaces({ ...PLACES, home: undefined }).home, "");
  assert.equal(read.actor, "operator");
  assert.equal(parsePlaces({ ...PLACES, actor: undefined }).actor, "");
  assert.deepEqual(read.places[0], place("proj-a", "/home/alice/code/proj-a/web"));
  assert.equal(read.places[1].project_key, null);
  assert.deepEqual(parsePlaces({ ...PLACES, places: [{ cwd: "" }, "x", { project_key: 3, cwd: "/a" }] }).places,
                   [{ project_key: null, cwd: "/a", at: "" }]);
});

test("the places read keeps the projects rows, the inbox and why either was not read", () => {
  const read = parsePlaces({ ...PLACES, listed: [...LISTED, { key: "", root: "/x" }, { key: "y" }, "z"],
                             inbox: [{ slug: "2026-11-26-tax", path: "/n/inbox/2026-11-26-tax", modified: "2026-11-26T10:00:00Z" },
                                     { slug: "", path: "/n" }],
                             unread: "notes can't be read: it broke" });
  assert.deepEqual(read.listed, LISTED);
  assert.deepEqual(read.inbox, [{ slug: "2026-11-26-tax", path: "/n/inbox/2026-11-26-tax", modified: "2026-11-26T10:00:00Z" }]);
  assert.equal(read.unread, "notes can't be read: it broke");
  const bare = parsePlaces({ ...PLACES, listed: undefined });
  assert.equal(bare.listed, null);
  assert.equal(bare.inbox, null);
  assert.equal(bare.unread, "");
});

test("a places answer that is an error or no answer reads as none", () => {
  assert.equal(parsePlaces({ state: "error", detail: "it broke", projects: true, places: [] }), null);
  assert.equal(parsePlaces({ state: "up", projects: true }), null);
  assert.equal(parsePlaces("nope"), null);
});

test("projects is there only when the page server takes a project and lists the projects rows", () => {
  assert.equal(withProjects(parsePlaces(PLACES)), true);
  assert.equal(withProjects(parsePlaces({ ...PLACES, projects: false })), false);
  assert.equal(withProjects(parsePlaces({ ...PLACES, listed: undefined })), false);
  assert.equal(withProjects(null), false);
});

// --- the pick ------------------------------------------------------------------------------

test("a place with a project is picked as the project with projects and as its folder without", () => {
  const row = place("proj-a", "/home/alice/code/proj-a/web");
  assert.deepEqual(pickOf(row, true), { kind: "project", key: "proj-a" });
  assert.deepEqual(pickOf(row, false), { kind: "folder", path: "/home/alice/code/proj-a/web" });
  assert.deepEqual(pickOf(place(null, "/srv/x"), true), { kind: "folder", path: "/srv/x" });
});

test("a pick sets its own place row and empties the others", () => {
  assert.deepEqual(pickValues({ kind: "project", key: "proj-a" }), { project: "proj-a", cwd: null, scratch: "false", inbox: null });
  assert.deepEqual(pickValues({ kind: "folder", path: "~/notes" }), { project: null, cwd: "~/notes", scratch: "false", inbox: null });
  assert.deepEqual(pickValues(SCRATCH_PICK), { project: null, cwd: null, scratch: "true", inbox: null });
  assert.deepEqual(pickValues({ kind: "choose" }), { project: null, cwd: null, scratch: "false", inbox: null });
  assert.deepEqual(pickValues({ kind: "inbox" }, "2026-11-26-tax"),
                   { project: null, cwd: null, scratch: "false", inbox: "2026-11-26-tax" });
  assert.equal(placed({ kind: "inbox" }), true);
  assert.equal(placed({ kind: "choose" }), false);
  assert.equal(placed({ kind: "folder", path: HOME }), true);
  assert.equal(placed(SCRATCH_PICK), true);
});

test("the line's menu offers Scratch only where the form has the row", () => {
  assert.equal(takesScratch([field("scratch", { type: "bool" })]), true);
  assert.equal(takesScratch([field("cwd", { type: "path" })]), false);
  assert.equal(takesScratch([field("scratch", { type: "bool", needs_absent: true })]), false);
});

test("the line's menu offers a new inbox folder only where the form has the row", () => {
  assert.equal(takesInbox([field("inbox")]), true);
  assert.equal(takesInbox([field("scratch", { type: "bool" })]), false);
  assert.equal(takesInbox([field("inbox", { needs_absent: true })]), false);
});

test("the first open is the one project, a choice among several, else the home folder", () => {
  const home = { kind: "folder", path: "~" };
  assert.deepEqual(firstOpen(true, ["proj-a"]), { kind: "project", key: "proj-a" });
  assert.deepEqual(firstOpen(true, ["proj-a", "proj-b"]), { kind: "choose" });
  assert.deepEqual(firstOpen(true, []), home);
  assert.deepEqual(firstOpen(true, null), home);
  assert.deepEqual(firstOpen(false, ["proj-a"]), home);
});

test("Home opens on the newest place and does not read the projects", async () => {
  const { read, asked } = reads({ "launcher api/places": { status: 200, data: PLACES } });
  const where = await openWhere(read);
  assert.equal(where.withProjects, true);
  assert.deepEqual(where.pick, { kind: "project", key: "proj-a" });
  assert.equal(where.places.length, 3);
  assert.deepEqual(where.read.listed, LISTED);
  assert.deepEqual(asked, ["launcher api/places"]);
});

test("without the projects rows the newest place is its folder, though the page server takes projects", async () => {
  const { read } = reads({ "launcher api/places": { status: 200, data: { ...PLACES, listed: undefined } } });
  const where = await openWhere(read);
  assert.equal(where.withProjects, false);
  assert.deepEqual(where.pick, { kind: "folder", path: "/home/alice/code/proj-a/web" });
});

test("with projects not listed by the shell the newest place is its folder", async () => {
  const { read } = reads({ "launcher api/places": { status: 200, data: PLACES } });
  const where = await openWhere(read, false);
  assert.equal(where.withProjects, false);
  assert.deepEqual(where.pick, { kind: "folder", path: "/home/alice/code/proj-a/web" });
});

test("a Home that never launched opens by how many projects rows the places list", async () => {
  const opened = async (listed) => {
    const { read, asked } = reads({ "launcher api/places": { status: 200, data: { ...PLACES, places: [], listed } } });
    return { where: await openWhere(read), asked };
  };
  const one = await opened([LISTED[0]]);
  assert.deepEqual(one.where.pick, { kind: "project", key: "proj-a" });
  assert.deepEqual(one.asked, ["launcher api/places"]);
  const several = await opened(LISTED);
  assert.deepEqual(several.where.pick, { kind: "choose" });
  assert.equal(several.where.withProjects, true);
  assert.deepEqual((await opened([])).where.pick, { kind: "folder", path: "~" });
});

test("a Home that never launched, without projects, opens on the home folder", async () => {
  for (const data of [{ ...PLACES, places: [], listed: undefined }, { ...PLACES, projects: false, places: [] }]) {
    const { read, asked } = reads({ "launcher api/places": { status: 200, data } });
    const where = await openWhere(read);
    assert.equal(where.withProjects, false);
    assert.deepEqual(where.pick, { kind: "folder", path: "~" });
    assert.deepEqual(asked, ["launcher api/places"]);
  }
});

test("a places read that fails opens on the home folder with no projects", async () => {
  const { read, asked } = reads({});
  assert.deepEqual(await openWhere(read),
                   { withProjects: false, home: "", actor: "", places: [], read: null, pick: { kind: "folder", path: "~" } });
  assert.deepEqual(asked, ["launcher api/places"]);
});

// --- folders -------------------------------------------------------------------------------

test("the home folder the page server names is written ~ and any other path as it is", () => {
  assert.equal(tilde("/home/alice/code/proj-a", ALICE), "~/code/proj-a");
  assert.equal(tilde("/home/alice", ALICE), "~");
  assert.equal(tilde("/home/alice/notes/", "/home/alice/"), "~/notes");
  assert.equal(tilde("/home/alice-two/x", ALICE), "/home/alice-two/x");
  assert.equal(tilde("/home/bob/x", ALICE), "/home/bob/x");
  assert.equal(tilde("/srv/proj-b", ALICE), "/srv/proj-b");
  assert.equal(tilde("~/notes", ALICE), "~/notes");
  assert.equal(tilde("/", ALICE), "/");
});

test("a home folder of any form is written ~, and none is recognised by its form", () => {
  assert.equal(tilde("/data/people/alice/code", "/data/people/alice"), "~/code");
  assert.equal(tilde("/home/alice/code", "/data/people/alice"), "/home/alice/code");
  // With no home folder named, or the root as one, every path is drawn whole.
  assert.equal(tilde("/home/alice/code/", ""), "/home/alice/code");
  assert.equal(tilde("/root/x", ""), "/root/x");
  assert.equal(tilde("/srv/x", "/"), "/srv/x");
});

test("a folder's face is the dim path and its own name", () => {
  assert.deepEqual(folderFace("/home/alice/code/proj-a", ALICE), { dim: "~/code/", name: "proj-a" });
  assert.deepEqual(folderFace("/srv/proj-b", ALICE), { dim: "/srv/", name: "proj-b" });
  assert.deepEqual(folderFace("/home/alice", ALICE), { dim: "", name: "~" });
  assert.deepEqual(folderFace("~", ALICE), { dim: "", name: "~" });
  assert.deepEqual(folderFace("/", ALICE), { dim: "", name: "/" });
  assert.deepEqual(folderFace("/srv", ALICE), { dim: "/", name: "srv" });
});

test("a long folder is cut in the middle of its dim part, keeping the first segment and the name", () => {
  assert.deepEqual(folderFace("/home/alice/one/two/three/four/proj-a", ALICE, 16), { dim: "~/…/four/", name: "proj-a" });
  assert.deepEqual(folderFace("/home/alice/one/two/three/four/proj-a", ALICE, 24), { dim: "~/…/three/four/", name: "proj-a" });
  assert.deepEqual(folderFace("/var/lib/one/two/proj-a", ALICE, 16), { dim: "/var/…/", name: "proj-a" });
  assert.deepEqual(folderFace("/home/alice/one/a-very-long-folder-name-that-is-never-cut", ALICE, 20),
                   { dim: "~/…/", name: "a-very-long-folder-name-that-is-never-cut" });
  // Nothing between the first segment and the name to cut.
  assert.deepEqual(folderFace("/home/alice/a-very-long-folder-name", ALICE, 10), { dim: "~/", name: "a-very-long-folder-name" });
});

test("a typed folder must be absolute, start with ~ or with a drive letter", () => {
  assert.equal(typedFolder(" /srv/proj-b "), "/srv/proj-b");
  assert.equal(typedFolder("C:\\work\\proj"), "C:\\work\\proj");
  assert.equal(typedFolder("d:/work"), "d:/work");
  assert.equal(typedFolder("C:work"), null);
  assert.equal(typedFolder("~/notes"), "~/notes");
  assert.equal(typedFolder("~"), "~");
  assert.equal(typedFolder("notes"), null);
  assert.equal(typedFolder("./notes"), null);
  assert.equal(typedFolder(""), null);
});

// --- the line and its menu -----------------------------------------------------------------

test("the line reads Project with a key and Folder with a path", () => {
  assert.deepEqual(whereFace({ kind: "project", key: "proj-a" }, ALICE), { word: "Project", dim: "", name: "proj-a" });
  assert.deepEqual(whereFace({ kind: "folder", path: "/home/alice/code/proj-a" }, ALICE),
                   { word: "Folder", dim: "~/code/", name: "proj-a" });
  assert.deepEqual(whereFace({ kind: "folder", path: "~" }, ALICE), { word: "Folder", dim: "", name: "~" });
  assert.deepEqual(whereFace({ kind: "choose" }, ALICE), { word: "Project", dim: "", name: "choose" });
  assert.deepEqual(whereFace(SCRATCH_PICK, ALICE), { word: "Scratch", dim: "", name: "a throwaway folder" });
});

test("the line's word for a key is its row's kind, and a kept inbox folder reads as that one-off", () => {
  const known = { listed: [{ key: "kestrel", kind: "project", root: "/k" }, { key: "career", kind: "agent", root: "/a" },
                           { key: "garden", kind: "topic", root: "/t" }, { key: "web", kind: "site", root: "/w" }],
                  inbox: [{ slug: "2026-11-26-tax", path: "/home/alice/notes/inbox/2026-11-26-tax", modified: "" }] };
  const word = (key) => whereFace({ kind: "project", key }, ALICE, known).word;
  assert.deepEqual(["kestrel", "career", "garden", "web", "unknown"].map(word),
                   ["Project", "Agent", "Topic", "Project", "Project"]);
  assert.deepEqual(whereFace({ kind: "folder", path: "~/notes/inbox/2026-11-26-tax" }, ALICE, known),
                   { word: "One-off", dim: "inbox/", name: "2026-11-26-tax" });
  assert.deepEqual(whereFace({ kind: "inbox" }, ALICE, known), { word: "One-off", dim: "inbox/", name: "new folder" });
  assert.equal(whereFace({ kind: "folder", path: "~/notes" }, ALICE, known).word, "Folder");
});

test("two picks are the same place by key, or by folder however home is written", () => {
  assert.equal(samePick({ kind: "folder", path: "~/notes" }, { kind: "folder", path: "/home/alice/notes/" }, ALICE), true);
  assert.equal(samePick({ kind: "project", key: "proj-a" }, { kind: "project", key: "proj-a" }, ALICE), true);
  assert.equal(samePick({ kind: "project", key: "notes" }, { kind: "folder", path: "notes" }, ALICE), false);
  assert.equal(samePick({ kind: "choose" }, { kind: "choose" }, ALICE), false);
  assert.equal(samePick(SCRATCH_PICK, { kind: "scratch" }, ALICE), true);
  assert.equal(samePick(SCRATCH_PICK, { kind: "folder", path: "scratch" }, ALICE), false);
});

test("a place's time is the time of day today and the day before that", () => {
  const now = Date.parse("2026-11-10T19:00:00Z") / 1000;
  assert.equal(placeTime("2026-11-10T08:20:00Z", TIMES, now), "08:20");
  assert.equal(placeTime("2026-11-09T23:59:00Z", TIMES, now), "Nov 9");
  assert.equal(placeTime("2025-11-10T08:20:00Z", TIMES, now), "2025-11-10");
  assert.equal(placeTime("", TIMES, now), "");
  assert.equal(placeTime("not a time", TIMES, now), "");
  assert.match(placeTime("2026-11-10T08:20:00Z", TIMES, now), /20/);
});

// --- the form's values ---------------------------------------------------------------------

test("the form's values are each row's filled value with the rows set here over them", () => {
  const fields = [field("harness", { type: "enum", value: "claude" }), field("model", { value: "opus" }),
                  field("brief", { value: "" }), field("cwd", { type: "path", value: "/srv/old" }),
                  field("project", { needs_absent: true }), field("add_dir", { type: "list", value_items: ["/a"] })];
  const values = formValues(fields, { brief: "Fix the build", ...pickValues({ kind: "folder", path: "~/notes" }) });
  assert.deepEqual(values, { harness: "claude", model: "opus", brief: "Fix the build", cwd: "~/notes", add_dir: ["/a"] });
  assert.equal(valueOf(fields, {}, "model"), "opus");
  assert.equal(valueOf(fields, { model: null }, "model"), "");
  assert.equal(valueOf(fields, { model: "sonnet" }, "model"), "sonnet");
  assert.equal(valueOf(fields, {}, "effort"), "");
});

// --- the chip ------------------------------------------------------------------------------

const HARNESS_ROW = field("harness", { type: "enum", default: "claude", values: ["claude", "codex"] });
const CATALOG = parseCatalog({ state: "up", detail: null, harnesses: [
  { name: "claude", fields: [HARNESS_ROW, field("model", { default: "", values: ["fable", "opus", "sonnet"] }),
                             field("effort", { type: "enum", default: "", values: ["low", "medium", "high"] })] },
  { name: "codex", fields: [HARNESS_ROW, field("model", { default: "" })] },
] });
const row = (name, value) => ({ name, value, items: null, source: "shipped", withheld: false });
/** The fields the piece holds for a harness, filled as `/api/form` answers. */
const filled = (harness, rows = []) => filledFields(
  fieldsFor(CATALOG, harness), parseForm({ state: "up", detail: null, harness, rows, refused: null }), NO_PRESET);

test("the chip's face names the harness, the model or that it is the default, and a set effort", () => {
  assert.equal(chipFace("claude", "", ""), "claude · default model");
  assert.equal(chipFace("claude", "sonnet", ""), "claude · sonnet");
  assert.equal(chipFace("claude", "sonnet", "medium"), "claude · sonnet · medium");
  assert.equal(chipFace("claude", "", "medium"), "claude · default model · medium");
});

test("a harness with no effort row never shows the third part", () => {
  assert.equal(hasEffort(filled("claude")), true);
  assert.equal(hasEffort(filled("codex")), false);
  assert.equal(chipFace("codex", "gpt-5", null), "codex · gpt-5");
  assert.equal(chipFace("codex", "", null), "codex · default model");
  assert.equal(hasEffort([field("effort", { type: "enum", needs_absent: true })]), false);
});

test("the harnesses are drawn by their names, and one with no name as its value", () => {
  setHarnessNames({ claude: "Claude Code", codex: "Codex", opencode: "OpenCode",
                    grok: "Grok Build", copilot: "Copilot CLI", antigravity: "Antigravity" });
  assert.equal(harnessName("claude"), "Claude Code");
  assert.equal(harnessName("codex"), "Codex");
  assert.equal(harnessName("opencode"), "OpenCode");
  assert.equal(harnessName("grok"), "Grok Build");
  assert.equal(harnessName("copilot"), "Copilot CLI");
  assert.equal(harnessName("antigravity"), "Antigravity");
  assert.equal(harnessName("unlisted"), "unlisted");
  assert.equal(harnessName("other"), "other");
  assert.equal(harnessName("constructor"), "constructor");
});

test("the menu lists the harnesses, the models after Default, and the efforts after Default", () => {
  const menu = chipMenu(filled("claude"), "claude", "opus", "high");
  assert.deepEqual(menu.harness, [{ value: "claude", label: "Claude Code", current: true },
                                  { value: "codex", label: "Codex", current: false }]);
  assert.deepEqual(menu.model.map((item) => [item.label, item.value, item.current]),
                   [["Default", "", false], ["fable", "fable", false], ["opus", "opus", true], ["sonnet", "sonnet", false]]);
  assert.deepEqual(menu.effort.map((item) => [item.label, item.current]),
                   [["Default", false], ["low", false], ["medium", false], ["high", true]]);
  assert.equal(menu.typed, "");
});

test("with the model and the effort empty, Default is the current choice of each", () => {
  const menu = chipMenu(filled("claude"), "claude", "", "");
  assert.deepEqual(menu.model.filter((item) => item.current).map((item) => item.label), ["Default"]);
  assert.deepEqual(menu.effort.filter((item) => item.current).map((item) => item.label), ["Default"]);
});

test("a full model name typed is none of the list's and is kept as typed", () => {
  const menu = chipMenu(filled("claude"), "claude", "claude-opus-4-1", "");
  assert.equal(menu.typed, "claude-opus-4-1");
  assert.ok(menu.model.every((item) => !item.current));
});

test("a harness whose model row offers no names has Default alone and no effort list", () => {
  const menu = chipMenu(filled("codex"), "codex", "", "");
  assert.deepEqual(menu.model, [{ value: "", label: "Default", current: true }]);
  assert.equal(menu.effort, null);
  assert.deepEqual(menu.harness.map((item) => item.current), [false, true]);
  assert.equal(chipMenu(filled("codex"), "codex", "gpt-5", "").typed, "gpt-5");
});

test("the chip reads the values the form is filled with until one is set here", () => {
  const fields = filled("claude", [row("model", "sonnet"), row("effort", "medium")]);
  const face = (set) => chipFace("claude", valueOf(fields, set, "model"), valueOf(fields, set, "effort"));
  assert.equal(face({}), "claude · sonnet · medium");
  assert.equal(face({ model: "opus" }), "claude · opus · medium");
  assert.equal(face({ model: null, effort: null }), "claude · default model");
  assert.deepEqual(formValues(fields, { model: null, effort: "high" }), { harness: "claude", model: null, effort: "high" });
});

// --- where it runs -------------------------------------------------------------------------

const slot = (number, state, extra = {}) => ({
  number, state, launchable: false, choosable: false, crashed: false, holder: null, until: null, taken_by: null,
  parked: null, ...extra,
});
const TARGETS = {
  state: "up", detail: null, new_slot: true, default: { target: "slot", slot: 2 },
  slots: [
    slot(1, "occupied", { taken_by: { request_id: "r1", label: "planner" } }),
    slot(2, "free", { launchable: true, choosable: true }),
    slot(3, "free", { holder: "reviewer", until: 1900000000.5 }),
    slot(4, "missing"),
    slot(5, "occupied"),
    slot(6, "ended", { launchable: true, choosable: true }),
  ],
};
const NONE_FREE = { ...TARGETS, default: { target: "slot", slot: null }, slots: [TARGETS.slots[0], TARGETS.slots[3]] };
const NO_SLOTS = { state: "up", detail: null, slots: [], new_slot: false, default: { target: "terminal", slot: null } };
const SLOT_2 = { target: "slot", slot: 2, named: false };
const NEW_SLOT = { target: "slot", slot: null, named: false };
const clock = TIMES;

test("the listing's default is the lowest free slot, a new slot with none free, the terminal without slots", () => {
  assert.deepEqual(parseTargets(TARGETS).default, SLOT_2);
  assert.deepEqual(parseTargets(TARGETS).slots.map((row) => row.number), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(parseTargets(NONE_FREE).default, NEW_SLOT);
  assert.deepEqual(parseTargets(NO_SLOTS), NO_TARGETS);
});

test("a listing that can't be read offers no slot and the command to copy", () => {
  assert.deepEqual(parseTargets(null), NO_TARGETS);
  assert.deepEqual(parseTargets({ ...NO_SLOTS, state: "error", detail: "RuntimeError" }), NO_TARGETS);
  assert.deepEqual(parseTargets({ state: "up" }), NO_TARGETS);
  // Slots that are there and can't be read are told apart from no slots at all.
  assert.equal(NO_TARGETS.unread, false);
  assert.deepEqual(parseTargets({ ...NO_SLOTS, unread: true }), UNREAD_TARGETS);
  assert.deepEqual(parseTargets({ ...NO_SLOTS, state: "error", detail: "RuntimeError", unread: true }), UNREAD_TARGETS);
  assert.deepEqual(parseTargets({ ...NO_SLOTS, unread: false }), NO_TARGETS);
  assert.equal(parseTargets(TARGETS).unread, false);
  assert.deepEqual(UNREAD_TARGETS.default, { target: "terminal" });
  // A request with no answer: unread only where the reading before it had slots.
  assert.deepEqual(afterNoAnswer(null), NO_TARGETS);
  assert.deepEqual(afterNoAnswer(parseTargets(NO_SLOTS)), NO_TARGETS);
  assert.deepEqual(afterNoAnswer(parseTargets(TARGETS)), UNREAD_TARGETS);
  assert.deepEqual(afterNoAnswer(UNREAD_TARGETS), UNREAD_TARGETS);
  // A default that names a slot the listing does not show free is a new slot's.
  assert.deepEqual(parseTargets({ ...TARGETS, default: { target: "slot", slot: 1 } }).default, NEW_SLOT);
  // Headless is never the default, whatever the answer says.
  assert.deepEqual(parseTargets({ ...NO_SLOTS, default: { target: "headless", slot: null } }).default, { target: "terminal" });
});

test("the button's four words", () => {
  assert.equal(buttonWords(SLOT_2), "Launch in slot 2");
  assert.equal(buttonWords(NEW_SLOT), "Launch in a new slot");
  assert.equal(buttonWords({ target: "terminal" }), "Copy command");
  assert.equal(buttonWords({ target: "headless" }), "Launch headless");
});

test("with no pick the launch runs at the listing's default, and a pick holds while it is offered", () => {
  const targets = parseTargets(TARGETS);
  assert.deepEqual(runOf(targets, null), SLOT_2);
  const six = { target: "slot", slot: 6, named: true };
  assert.deepEqual(runOf(targets, six), six);
  assert.deepEqual(runOf(targets, { target: "headless" }), { target: "headless" });
  assert.deepEqual(runOf(parseTargets(NO_SLOTS), { target: "headless" }), { target: "headless" });
  // A picked slot that was taken since, or is gone, falls back to the default.
  assert.deepEqual(runOf(parseTargets(NONE_FREE), six), NEW_SLOT);
  assert.deepEqual(runOf(parseTargets(NO_SLOTS), six), { target: "terminal" });
});

test("the menu's rows say each slot's state, and only a free one can be picked", () => {
  const menu = runMenu(parseTargets(TARGETS), SLOT_2, clock);
  assert.deepEqual(menu.slots.map((row) => [row.lead, row.words, row.run !== null, row.current]), [
    ["Slot 1", "taken · planner", false, false],
    ["Slot 2", "free", true, true],
    ["Slot 3", "held for reviewer until 17:46", false, false],
    ["Slot 4", "not running", false, false],
    ["Slot 5", "taken", false, false],
    ["Slot 6", "free", true, false],
  ]);
  assert.deepEqual(menu.slots[5].run, { target: "slot", slot: 6, named: true });
  assert.deepEqual(menu.others.map((row) => [row.lead, row.words, row.current]), [
    ["Your terminal", "copies the command for you to paste", false],
    ["Headless", "no terminal, runs in the background", false],
  ]);
  assert.equal(slotWords({ ...parseTargets(TARGETS).slots[2], until: null }), "held for reviewer");
});

test("a missing slot can be picked and made again, a crashed or reserved one can't", () => {
  const listing = {
    ...TARGETS, default: { target: "slot", slot: 1 },
    slots: [
      slot(1, "missing", { choosable: true }),
      slot(2, "missing", { crashed: true }),
      slot(3, "missing", { holder: "park-p1", parked: { session_id: "s1", label: "planner" } }),
      slot(4, "missing", { holder: "reviewer" }),
      slot(5, "free", { launchable: true, crashed: true }),
    ],
  };
  const targets = parseTargets(listing);
  assert.deepEqual(targets.default, { target: "slot", slot: 1, named: false });
  const menu = runMenu(targets, targets.default, clock);
  assert.deepEqual(menu.slots.map((row) => [row.lead, row.words, row.run !== null]), [
    ["Slot 1", "missing, made again at launch", true],
    ["Slot 2", "crashed, reserved at the next launch", false],
    ["Slot 3", "held for park-p1 · parked planner", false],
    ["Slot 4", "held for reviewer", false],
    ["Slot 5", "crashed, reserved at the next launch", false],
  ]);
  // A pick of a slot crash discovery would reserve falls back to the default.
  assert.deepEqual(runOf(targets, { target: "slot", slot: 5, named: true }), targets.default);
  assert.deepEqual(runOf(targets, { target: "slot", slot: 1, named: true }), { target: "slot", slot: 1, named: true });
});

test("a new slot is offered only while no slot is free, and is then the ticked default", () => {
  assert.equal(runMenu(parseTargets(TARGETS), SLOT_2, clock).slots.some((row) => row.lead === "A new slot"), false);
  const menu = runMenu(parseTargets(NONE_FREE), NEW_SLOT, clock);
  assert.deepEqual(menu.slots.map((row) => [row.lead, row.current]), [["Slot 1", false], ["Slot 4", false], ["A new slot", true]]);
  assert.deepEqual(menu.slots[2].run, NEW_SLOT);
});

test("without slots the menu is the terminal, ticked, and headless", () => {
  const menu = runMenu(parseTargets(NO_SLOTS), { target: "terminal" });
  assert.deepEqual(menu.slots, []);
  assert.deepEqual(menu.others.map((row) => [row.lead, row.current]), [["Your terminal", true], ["Headless", false]]);
  assert.equal(runMenu(parseTargets(NO_SLOTS), { target: "headless" }).others[1].current, true);
});

// --- the request ---------------------------------------------------------------------------

const FORM_FIELDS = [
  field("harness", { type: "enum", values: ["claude", "codex"], value: "claude" }),
  field("brief", { value: "" }), field("cwd", { type: "path", value: "" }), field("project", { value: "" }),
  field("model", { value: "" }), field("instructions", { value: "" }),
  field("target", { type: "enum", values: ["terminal", "headless", "slot"], default: "terminal", value: "headless" }),
  field("slot", { value: "7" }),
];
const SET = { brief: "fix the build", project: null, cwd: "~/code" };

test("the request always says where it runs, and names a slot only for one picked by its number", () => {
  const byDefault = launchRequest(FORM_FIELDS, null, SET, SLOT_2);
  assert.deepEqual(byDefault.values, { harness: "claude", brief: "fix the build", cwd: "~/code", target: "slot" });
  assert.deepEqual(byDefault.leave_out.sort(), ["instructions", "model", "project", "slot"]);
  assert.equal("off_posture" in byDefault || "seat" in byDefault || "project_preset" in byDefault, false);
  const picked = launchRequest(FORM_FIELDS, null, SET, { target: "slot", slot: 6, named: true });
  assert.equal(picked.values.slot, "6");
  assert.equal(picked.leave_out.includes("slot"), false);
  assert.equal(launchRequest(FORM_FIELDS, null, SET, NEW_SLOT).leave_out.includes("slot"), true);
});

test("a target or slot the form is filled with never places the launch", () => {
  // The form's rows say headless and slot 7; the button says the terminal.
  const sent = launchRequest(FORM_FIELDS, null, SET, { target: "terminal" });
  assert.equal(sent.values.target, "terminal");
  assert.equal("slot" in sent.values, false);
  assert.equal(sent.leave_out.includes("slot"), true);
  assert.equal(launchRequest(FORM_FIELDS, null, SET, { target: "headless" }).values.target, "headless");
});

test("the request names the one place the line picks, and a switch between them never sends two", () => {
  const fields = [...FORM_FIELDS, field("scratch", { type: "bool", default: "false", value: "false" })];
  const places = (body) => ["cwd", "project", "scratch"].filter((name) => name in body.values);
  const sent = (pick) => launchRequest(fields, null, { brief: "go", ...pickValues(pick) }, SLOT_2);
  const folder = sent({ kind: "folder", path: "~/code" });
  assert.deepEqual(places(folder), ["cwd"]);
  assert.equal(folder.values.cwd, "~/code");
  assert.deepEqual(folder.leave_out.filter((name) => name !== "slot").sort(), ["instructions", "model", "project", "scratch"]);
  const project = sent({ kind: "project", key: "proj-a" });
  assert.deepEqual(places(project), ["project"]);
  assert.equal(project.values.project, "proj-a");
  const scratch = sent(SCRATCH_PICK);
  assert.deepEqual(places(scratch), ["scratch"]);
  assert.equal(scratch.values.scratch, "true");
  assert.equal(scratch.leave_out.includes("cwd") && scratch.leave_out.includes("project"), true);
  // A form filled with a scratch folder, by a preset or the user's defaults, still sends the
  // line's one place: a folder or a project picked turns Scratch off.
  const filled = fields.map((item) => item.name === "scratch" ? { ...item, value: "true" } : item);
  for (const pick of [{ kind: "folder", path: "~/code" }, { kind: "project", key: "proj-a" }]) {
    const body = launchRequest(filled, null, { brief: "go", ...pickValues(pick) }, SLOT_2);
    assert.equal(places(body).length, 1, JSON.stringify(body));
    assert.equal(body.leave_out.includes("scratch"), true);
  }
  // Without the row nothing of it is sent.
  const bare = launchRequest(FORM_FIELDS, null, { brief: "go", ...pickValues({ kind: "folder", path: "~/code" }) }, SLOT_2);
  assert.equal("scratch" in bare.values || bare.leave_out.includes("scratch"), false);
});

test("an install with no slot row sends no slot either way", () => {
  const fields = FORM_FIELDS.map((item) => item.name === "slot" ? { ...item, needs_absent: true } : item);
  const sent = launchRequest(fields, null, SET, { target: "terminal" });
  assert.equal("slot" in sent.values || sent.leave_out.includes("slot"), false);
});

test("an empty box leaves out a brief the form withheld, and the box's text replaces it", () => {
  const form = { state: "up", detail: null, harness: "claude", refused: null, rows: [
    { name: "brief", value: null, items: null, source: "defaults", withheld: true },
    { name: "instructions", value: null, items: null, source: "defaults", withheld: true }] };
  assert.equal(launchRequest(FORM_FIELDS, null, { ...SET, brief: null }, SLOT_2).leave_out.includes("brief"), true);
  const empty = launchRequest(FORM_FIELDS, form, { ...SET, brief: null }, SLOT_2);
  assert.equal("brief" in empty.values, false);
  assert.equal(empty.leave_out.includes("brief"), true);
  // Standing instructions the form withheld are no part of the box, and are kept.
  assert.equal("instructions" in empty.values || empty.leave_out.includes("instructions"), false);
  assert.equal(launchRequest(FORM_FIELDS, form, SET, SLOT_2).values.brief, "fix the build");
});

test("a brief file the form is filled with is left out, with the box empty and with text in it", () => {
  const fields = [...FORM_FIELDS, field("brief_file", { type: "path", value: "notes/first.md" })];
  const empty = launchRequest(fields, null, { ...SET, brief: null }, SLOT_2);
  assert.equal("brief_file" in empty.values, false);
  assert.equal(empty.leave_out.includes("brief_file") && empty.leave_out.includes("brief"), true);
  const typed = launchRequest(fields, null, SET, SLOT_2);
  assert.equal(typed.values.brief, "fix the build");
  assert.equal("brief_file" in typed.values, false);
  assert.equal(typed.leave_out.includes("brief_file"), true);
  // A form with no such row sends nothing of it.
  assert.equal(launchRequest(FORM_FIELDS, null, SET, SLOT_2).leave_out.includes("brief_file"), false);
});

test("no brief row reaches the request but the box's text", () => {
  // Each row filled by the form, each withheld by it, and both at once.
  const BRIEF_ROWS = FIRST_TURN.filter((name) => name !== "handoff");
  const filled = (name) => field(name, { type: name === "brief" ? "string" : "path", value: `/form/${name}.md` });
  const without = FORM_FIELDS.filter((item) => !FIRST_TURN.includes(item.name));
  const withheld = { state: "up", detail: null, harness: "claude", refused: null,
                     rows: BRIEF_ROWS.map((name) => ({ name, value: null, items: null, source: "defaults", withheld: true })) };
  const cases = [...BRIEF_ROWS.map((name) => [name]), [...BRIEF_ROWS]];
  for (const names of cases) {
    const fields = [...without, ...names.map(filled)];
    for (const form of [null, withheld]) {
      const empty = launchRequest(fields, form, { ...SET, brief: null }, SLOT_2);
      const typed = launchRequest(fields, form, SET, SLOT_2);
      for (const name of BRIEF_ROWS) {
        assert.equal(name in empty.values, false, `${name} sent from an empty box`);
        assert.equal(empty.leave_out.includes(name), names.includes(name), `${name} left out of an empty box`);
        if (name === "brief") continue;
        assert.equal(name in typed.values, false, `${name} sent beside the box's text`);
        assert.equal(typed.leave_out.includes(name), names.includes(name), `${name} left out beside the box's text`);
      }
      // The brief is the box's text where the form has the row, and never the form's own.
      assert.equal(typed.values.brief, names.includes("brief") ? "fix the build" : undefined);
      assert.equal(typed.leave_out.includes("brief"), false);
      // A request built with no box text at all sends no brief the form is filled with.
      const unset = launchRequest(fields, form, { project: null, cwd: "~/code" }, SLOT_2);
      assert.equal(BRIEF_ROWS.some((name) => name in unset.values), false);
    }
  }
});

test("a brief file set through the + is the first turn: brief_file sent, no brief, the box's text left out", () => {
  const fields = [...FORM_FIELDS, field("brief_file", { type: "path", value: "" }), field("handoff", { type: "path", value: "" })];
  const sent = launchRequest(fields, null, { ...SET, brief_file: "/srv/briefs/first.md" }, SLOT_2);
  assert.equal(sent.values.brief_file, "/srv/briefs/first.md");
  assert.equal("brief" in sent.values || "handoff" in sent.values, false);
  assert.equal(sent.leave_out.includes("brief") && sent.leave_out.includes("handoff"), true);
  assert.equal(sent.leave_out.includes("brief_file"), false);
  // The same with an empty box, and over a form filled with another brief file.
  const filled = fields.map((item) => item.name === "brief_file" ? { ...item, value: "notes/other.md" } : item);
  const empty = launchRequest(filled, null, { ...SET, brief: null, brief_file: "/srv/briefs/first.md" }, SLOT_2);
  assert.equal(empty.values.brief_file, "/srv/briefs/first.md");
  assert.equal("brief" in empty.values, false);
});

test("a handoff set through the + is sent beside the box's text or the brief file", () => {
  const fields = [...FORM_FIELDS, field("brief_file", { type: "path", value: "" }), field("handoff", { type: "path", value: "" })];
  const typed = launchRequest(fields, null, { ...SET, handoff: " ~/notes/handoff.md " }, SLOT_2);
  assert.equal(typed.values.handoff, "~/notes/handoff.md");
  assert.equal(typed.values.brief, "fix the build");
  const filed = launchRequest(fields, null, { ...SET, brief_file: "/srv/b.md", handoff: "/srv/h.md" }, SLOT_2);
  assert.deepEqual([filed.values.brief_file, filed.values.handoff], ["/srv/b.md", "/srv/h.md"]);
  // None set and none filled: left out, as before.
  const none = launchRequest(fields, null, SET, SLOT_2);
  assert.equal("handoff" in none.values, false);
  assert.equal(none.leave_out.includes("handoff"), true);
  // A form with no handoff row sends nothing of it, set or not.
  const bare = launchRequest(FORM_FIELDS, null, { ...SET, handoff: "/srv/h.md" }, SLOT_2);
  assert.equal("handoff" in bare.values || bare.leave_out.includes("handoff"), false);
  assert.equal(handoffOf(FORM_FIELDS, { handoff: "/srv/h.md" }), null);
  assert.equal(handoffOf([field("handoff", { type: "path", value: "/srv/h.md", needs_absent: true })], {}), null);
});

test("a handoff the defaults or a preset fill is sent unless cleared, and a cleared one is left out", () => {
  const fields = [...FORM_FIELDS, field("handoff", { type: "path", value: "/home/alice/handoffs/last.md" })];
  // Filled: shown, and sent with nothing set over it.
  assert.equal(handoffOf(fields, {}), "/home/alice/handoffs/last.md");
  const sent = launchRequest(fields, null, SET, SLOT_2);
  assert.equal(sent.values.handoff, "/home/alice/handoffs/last.md");
  // Another set through the + stands over the fill.
  assert.equal(launchRequest(fields, null, { ...SET, handoff: "/srv/mine.md" }, SLOT_2).values.handoff, "/srv/mine.md");
  // Cleared, blank or empty: none shown, and the row left out so no layer gives it.
  for (const handoff of ["", "  ", null]) {
    assert.equal(handoffOf(fields, { handoff }), null);
    const cleared = launchRequest(fields, null, { ...SET, handoff }, SLOT_2);
    assert.equal("handoff" in cleared.values, false);
    assert.equal(cleared.leave_out.includes("handoff"), true);
  }
});

test("a Clear covers the one launch it was made for; after it, or a preset change, the form's handoff shows and is sent", () => {
  const filled = (path) => [...FORM_FIELDS, field("handoff", { type: "path", value: path })];
  const alpha = filled("/home/alice/handoffs/alpha.md");
  const beta = filled("/home/alice/handoffs/beta.md");
  const setOf = (held) => (held === null ? SET : { ...SET, handoff: held });
  // Cleared over alpha's handoff: none shown, and the launch it was made for leaves it out.
  let held = "";
  assert.equal(handoffOf(alpha, setOf(held)), null);
  const cleared = launchRequest(alpha, null, setOf(held), SLOT_2);
  assert.equal("handoff" in cleared.values, false);
  assert.equal(cleared.leave_out.includes("handoff"), true);
  // That launch started with the Clear: it is let go, so the next launch shows and sends
  // alpha's handoff.
  held = handoffAtLaunch(held, "");
  assert.equal(held, null);
  assert.equal(handoffOf(alpha, setOf(held)), "/home/alice/handoffs/alpha.md");
  assert.equal(launchRequest(alpha, null, setOf(held), SLOT_2).values.handoff, "/home/alice/handoffs/alpha.md");
  // A Clear made after the press is for the next launch, so the one in flight keeps it.
  assert.equal(handoffAtLaunch("", null), "");
  assert.equal(handoffAtLaunch("", "/srv/mine.md"), "");
  // Cleared, then another preset picked, or the same picked again: its handoff shows and is sent.
  held = handoffAtPreset("");
  assert.equal(held, null);
  assert.equal(handoffOf(beta, setOf(held)), "/home/alice/handoffs/beta.md");
  assert.equal(launchRequest(beta, null, setOf(held), SLOT_2).values.handoff, "/home/alice/handoffs/beta.md");
  // One set through the + stays over a preset change, as a brief file does, and goes after a
  // launch that sent it, unless it was changed since.
  assert.equal(handoffAtPreset("/srv/mine.md"), "/srv/mine.md");
  assert.equal(launchRequest(beta, null, setOf(handoffAtPreset("/srv/mine.md")), SLOT_2).values.handoff,
               "/srv/mine.md");
  assert.equal(handoffAtLaunch("/srv/mine.md", "/srv/mine.md"), null);
  assert.equal(handoffAtLaunch("/srv/other.md", "/srv/mine.md"), "/srv/other.md");
  assert.equal(handoffAtLaunch(null, null), null);
  assert.equal(handoffAtPreset(null), null);
});

test("a command copied with a Clear lets go of it, so the next shows and sends the form's handoff; a + one stays", () => {
  const alpha = [...FORM_FIELDS, field("handoff", { type: "path", value: "/home/alice/handoffs/alpha.md" })];
  const setOf = (held) => (held === null ? SET : { ...SET, handoff: held });
  // Cleared for the command copied: let go, so alpha's handoff shows and goes with the next.
  const held = handoffAtCopy("", "");
  assert.equal(held, null);
  assert.equal(handoffOf(alpha, setOf(held)), "/home/alice/handoffs/alpha.md");
  assert.equal(launchRequest(alpha, null, setOf(held), SLOT_2).values.handoff, "/home/alice/handoffs/alpha.md");
  // A Clear made after the press covers the next command, not the one copied.
  assert.equal(handoffAtCopy("", null), "");
  assert.equal(handoffAtCopy("", "/srv/mine.md"), "");
  // One set through the + stays after a copy, as a brief file does, and so does a fill.
  assert.equal(handoffAtCopy("/srv/mine.md", "/srv/mine.md"), "/srv/mine.md");
  assert.equal(handoffAtCopy("/srv/other.md", ""), "/srv/other.md");
  assert.equal(handoffAtCopy(null, null), null);
});

test("a handoff alone, with an empty box and no brief file, is the launch's first turn", () => {
  const fields = [...FORM_FIELDS, field("brief_file", { type: "path", value: "" }), field("handoff", { type: "path", value: "" })];
  for (const set of [{ cwd: "~/code", handoff: "/srv/h.md" }, { cwd: "~/code", brief: null }]) {
    const body = launchRequest(fields.map((item) => item.name === "handoff" && !("handoff" in set)
      ? { ...item, value: "/srv/h.md" } : item), null, set, { target: "headless" });
    assert.equal(body.values.handoff, "/srv/h.md");
    assert.equal(body.values.target, "headless");
    assert.equal("brief" in body.values || "brief_file" in body.values, false);
  }
});

test("with no brief file set the rule is the box's: an empty or blank file is none", () => {
  const fields = [...FORM_FIELDS, field("brief_file", { type: "path", value: "notes/other.md" })];
  for (const brief_file of [undefined, null, "", "   "]) {
    const sent = launchRequest(fields, null, { ...SET, brief_file }, SLOT_2);
    assert.equal(sent.values.brief, "fix the build");
    assert.equal("brief_file" in sent.values, false);
    assert.equal(sent.leave_out.includes("brief_file"), true);
  }
  assert.equal(briefFileOf({ brief_file: " /a/b.md " }), "/a/b.md");
  assert.equal(briefFileOf({}), null);
});

// --- the launch, and the lines under the box -----------------------------------------------

const PREVIEW = { refused: [], harness: "claude", mode: "interactive", target: "slot", argv: ["claude"], stamps: [],
                  first_turn: null, not_applied: [], warnings: [], left_out: [], command: null,
                  request_id: "r1", ticket: "r1.9.abc", expires_at: "2026-11-10T19:10:00Z" };
const ok = (data) => ({ status: 200, data });
const refusal = (problem, hint, code = "bad-value") => ({ code, row: "cwd", problem, hint });
const launch = (state, extra = {}) => ({ request_id: "r1", created_at: "2026-11-10T19:06:00Z", updated_at: "", harness: "claude",
                                      target: "slot", state, reason: null, stale: false, slot: "2", cwd: "/srv/x", ...extra });
const status = (...rows) => ok({ state: "up", detail: null, launches: rows, refused: null });
const STARTED = { status: 202, data: { status: "/api/launches?request=r1" } };
const texts = (flight) => [...flight.lines, ...flight.notes].map((line) => line.text);
const back = (flight) => !inFlight(flight);

test("a press turns the button off and takes the last launch's lines away", () => {
  assert.equal(inFlight(PRESSED), true);
  assert.deepEqual(texts(PRESSED), []);
  assert.equal(inFlight(IDLE), false);
});

test("a refused preview gives the button back with each refusal's problem and hint", () => {
  const answer = previewed(ok({ ...PREVIEW, ticket: null, refused: [
    refusal("the folder /nope is not there", "name a folder that exists"), refusal("claude is not found.", "")] }));
  assert.equal(answer.next, "end");
  assert.equal(back(answer.flight), true);
  assert.deepEqual(texts(answer.flight), ["the folder /nope is not there. name a folder that exists", "claude is not found"]);
  assert.deepEqual(answer.flight.lines.map((line) => line.name), ["refused", "refused"]);
  assert.equal(answer.flight.started, false);
});

test("a headless launch from an empty box is refused in Home's own words, others in the launcher's", () => {
  const empty = { code: "no-brief", row: "brief", problem: "a headless launch needs a brief or a handoff to run",
                  hint: "give it --brief, --brief-file or --handoff" };
  const answer = previewed(ok({ ...PREVIEW, ticket: null, refused: [empty, refusal("the folder /nope is not there", "name one")] }));
  assert.deepEqual(texts(answer.flight), [HOME_REFUSALS["no-brief"], "the folder /nope is not there. name one"]);
  assert.equal(/--|handoff|brief/.test(HOME_REFUSALS["no-brief"]), false);
  const sent = launched(ok({ refused: empty, command: null }), { target: "headless" }, []);
  assert.deepEqual(texts(sent.flight), [HOME_REFUSALS["no-brief"]]);
});

test("a launch that never leaves the page ends with the line that says why", () => {
  const flight = notLaunched(NO_PLACE);
  assert.equal(inFlight(flight), false);
  assert.deepEqual(flight.lines, [{ name: "refused", tone: "problem", text: NO_PLACE }]);
  assert.equal(formUnread("no answer from the shell"), "The launch form can't be read: no answer from the shell.");
  assert.equal(formUnread(""), "The launch form for this preset can't be read.");
});

test("a preview that can't be read ends the launch and says why", () => {
  assert.deepEqual(texts(previewed({ status: 0, data: null }).flight), ["The launch failed: no answer from the shell"]);
  assert.deepEqual(texts(previewed({ status: 503, data: { error: "busy" } }).flight),
                   ["The launch failed: the launcher's page server answered 503: busy"]);
  assert.deepEqual(texts(previewed(ok({ ...PREVIEW, ticket: null })).flight),
                   ["The launch failed: the launcher's page server gave no ticket to launch with"]);
});

test("a preview with a ticket is launched, and one for the terminal gives its command to copy", () => {
  const go = previewed(ok(PREVIEW));
  assert.equal(go.next, "launch");
  assert.equal(go.ticket, "r1.9.abc");
  assert.deepEqual(go.notes, []);
  const terminal = previewed(ok({ ...PREVIEW, target: "terminal", ticket: null, command: "moxi launcher run --cwd /srv/x" }));
  assert.equal(terminal.next, "copy");
  assert.equal(terminal.command, "moxi launcher run --cwd /srv/x");
  assert.deepEqual(terminal.notes, []);
});

test("the command copied ends the launch with a line, and one the browser would not copy is shown", () => {
  const done = copied("moxi launcher run", true, []);
  assert.deepEqual([back(done), texts(done), done.started], [true, ["Copied. Paste it in your terminal."], false]);
  const shown = copied("moxi launcher run", false, []);
  assert.equal(back(shown), true);
  assert.deepEqual(shown.lines.map((line) => [line.name, line.command]), [["not-copied", "moxi launcher run"]]);
});

test("warnings are dim lines, and the rows left out are named without slot and target", () => {
  const notes = notesOf(parsePreview({ ...PREVIEW, warnings: ["the model is old"], left_out: ["slot", "model", "target", "effort"] }));
  assert.deepEqual(notes.map((line) => [line.tone, line.text]), [["dim", "the model is old"], ["dim", "Left out: model, effort"]]);
  assert.deepEqual(notesOf(parsePreview({ ...PREVIEW, left_out: ["slot", "target"] })), []);
  // They stay under the line of every end that follows the preview.
  assert.deepEqual(texts(copied("moxi launcher run", true, notes)).slice(1), ["the model is old", "Left out: model, effort"]);
});

test("a started job keeps the button off and names the slot the button named", () => {
  const { flight, copy } = launched(STARTED, SLOT_2, []);
  assert.equal(copy, null);
  assert.deepEqual([flight.phase, inFlight(flight), following(flight), texts(flight)],
                   ["starting", true, true, ["Starting in slot 2…"]]);
  assert.equal(flight.status.path, "api/launches?request=r1");
  assert.deepEqual(texts(launched(STARTED, NEW_SLOT, []).flight), ["Starting…"]);
  assert.deepEqual(texts(launched(STARTED, { target: "headless" }, []).flight), ["Starting…"]);
});

test("every answer of the launch route that starts nothing gives the button back with its words", () => {
  const refused = launched(ok({ refused: refusal("the ticket is too old", "preview the launch again", "expired"), command: null }), SLOT_2, []);
  assert.deepEqual([back(refused.flight), texts(refused.flight)], [true, ["the ticket is too old. preview the launch again"]]);
  const used = launched({ status: 409, data: { conflict: "the ticket for launch r1 was used already" } }, SLOT_2, []);
  assert.deepEqual([back(used.flight), texts(used.flight)], [true, ["the ticket for launch r1 was used already"]]);
  const gone = launched({ status: 0, data: null }, SLOT_2, []);
  assert.deepEqual([back(gone.flight), texts(gone.flight)], [true, ["The launch failed: no answer from the shell"]]);
  const lost = launched({ status: 202, data: {} }, SLOT_2, []);
  assert.equal(back(lost.flight), true);
  assert.match(texts(lost.flight)[0], /^The launch failed: /);
  // A terminal launch is never run by the page: its command is copied instead.
  const terminal = launched(ok({ refused: refusal("a launch in a terminal is not run by the page", "", "terminal"),
                                 command: "moxi launcher run" }), { target: "terminal" }, []);
  assert.equal(terminal.copy, "moxi launcher run");
});

test("a row that started ends the launch, says where and when, and empties the box", () => {
  const { flight } = launched(STARTED, SLOT_2, []);
  for (const state of LAUNCHED) {
    const done = followed(flight, status(launch(state, { slot: "3" })), clock);
    assert.deepEqual([back(done), following(done), done.started, texts(done)], [true, false, true, ["Started in slot 3 · 19:06"]]);
  }
  const made = followed(flight, ok({ state: "up", detail: null, launches: [launch("started", { slot: "3" })],
                                     refused: null, slot_made: true }), clock);
  assert.deepEqual(texts(made), ["Started in slot 3 · 19:06 · made slot 3: no slot was free"]);
  assert.equal(startedWords(launch("started", { target: "headless", slot: null }), clock), "Started headless · 19:06");
  assert.equal(startedWords(launch("started", { created_at: "" }), clock), "Started in slot 2");
});

test("a failed row, or a refusal met before the row, ends the launch with the reason and keeps the box", () => {
  const { flight } = launched(STARTED, SLOT_2, []);
  const failed = followed(flight, status(launch("failed", { reason: "slot 2 is occupied" })));
  assert.deepEqual([back(failed), following(failed), failed.started, texts(failed)],
                   [true, false, false, ["The launch failed: slot 2 is occupied"]]);
  const refused = followed(flight, ok({ state: "up", detail: null, launches: [],
                                        refused: refusal("codex is not found on the PATH", "install it") }));
  assert.deepEqual([back(refused), refused.started, texts(refused)],
                   [true, false, ["The launch failed: codex is not found on the PATH. install it"]]);
});

test("a failed row shows the sentence recorded for it, and its reason word where none was", () => {
  const flight = launched(STARTED, SLOT_2, []).flight;
  const row = launch("failed", { reason: "occupied" });
  const told = followed(flight, ok({ state: "up", detail: null, launches: [row], refused: null,
                                     why: "slots refused the slot: slot 2 is taken" }));
  assert.deepEqual(texts(told), ["The launch failed: slots refused the slot: slot 2 is taken"]);
  assert.deepEqual(texts(followed(flight, ok({ state: "up", detail: null, launches: [row], refused: null, why: null }))),
                   ["The launch failed: occupied"]);
  assert.deepEqual(texts(followed(flight, status(row))), ["The launch failed: occupied"]);
});

test("the two lines that send the user to Home's Launches list name the launch and are cut around the list's name", () => {
  const flight = launched(STARTED, SLOT_2, []).flight;
  const late = followed(flight, status(launch("spawning", { stale: true })));
  assert.equal(late.lines[0].request, "r1");
  assert.deepEqual(aroundLaunches(late.lines[0]), ["Not started yet, and it should have been by now. ", ", below, lists it."]);
  // A launch whose row never came is still named by the request id its status path holds.
  assert.equal(stopped(flight).lines[0].request, "r1");
  assert.deepEqual(aroundLaunches(stopped(flight).lines[0]), ["Stopped watching this launch. ", ", below, lists it."]);
  assert.equal(aroundLaunches(flight.lines[0]), null);
  assert.equal(aroundLaunches({ name: "warning", tone: "dim", text: "Launches are elsewhere", request: "r1" }), null);
  assert.equal(aroundLaunches({ name: "late", tone: "plain", text: "Launches, below, lists it." }), null);
});

test("no row yet, a row still starting, and a read that failed change nothing", () => {
  const { flight } = launched(STARTED, SLOT_2, []);
  assert.equal(followed(flight, status()), flight);
  assert.equal(followed(flight, status(launch("spawning"))), flight);
  assert.equal(followed(flight, { status: 0, data: null }), flight);
  assert.equal(followed(IDLE, status(launch("started"))), IDLE);
});

test("a row that should have started gives the button back and is followed on to its end", () => {
  const { flight } = launched(STARTED, SLOT_2, []);
  const late = followed(flight, status(launch("spawning", { stale: true })));
  assert.deepEqual([late.phase, back(late), following(late), late.started, texts(late)],
                   ["late", true, true, false, ["Not started yet, and it should have been by now. Launches, below, lists it."]]);
  assert.equal(followed(late, status(launch("spawning", { stale: true }))), late);
  assert.deepEqual(texts(followed(late, status(launch("started")), clock)), ["Started in slot 2 · 19:06"]);
  assert.deepEqual(texts(followed(late, status(launch("failed", { reason: "tmux is gone" })))), ["The launch failed: tmux is gone"]);
});

test("the end of the follow gives the button back, with no row or a row still starting", () => {
  const { flight } = launched(STARTED, SLOT_2, []);
  const late = followed(flight, status(launch("spawning", { stale: true })));
  for (const open of [flight, late]) {
    const done = stopped(open);
    assert.deepEqual([back(done), following(done), done.started, texts(done)],
                     [true, false, false, ["Stopped watching this launch. Launches, below, lists it."]]);
  }
  assert.equal(stopped(IDLE), IDLE);
});

test("an edit of the box takes an ended launch's lines away and leaves a starting one's", () => {
  const { flight } = launched(STARTED, SLOT_2, []);
  assert.equal(edited(flight), flight);
  assert.equal(edited(PRESSED), PRESSED);
  assert.equal(edited(copied("moxi launcher run", true, [])), IDLE);
  const late = followed(flight, status(launch("spawning", { stale: true })));
  assert.deepEqual([edited(late), following(edited(late))], [IDLE, false]);
});

// --- a resume from the + ---------------------------------------------------------------------

test("a resume's 202 says Resuming and is followed to Resumed in its slot, the box kept", () => {
  const { flight, copy } = resumeSent(STARTED);
  assert.equal(copy, null);
  assert.deepEqual([flight.phase, inFlight(flight), following(flight), texts(flight)], ["starting", true, true, [RESUMING]]);
  const done = followed(flight, status(launch("ready", { slot: "4" })), clock);
  assert.deepEqual([back(done), following(done), texts(done)], [true, false, ["Resumed in slot 4 · 19:06"]]);
});

test("a resume that fails, or meets a refusal on its path, says the resume failed", () => {
  const { flight } = resumeSent(STARTED);
  assert.deepEqual(texts(followed(flight, status(launch("failed", { reason: "live" })))), ["The resume failed: live"]);
  const refused = followed(flight, ok({ state: "up", detail: null, launches: [], refused: refusal("slot 3 is taken", "pick another") }));
  assert.deepEqual(texts(refused), ["The resume failed: slot 3 is taken. pick another"]);
});

test("a resume that goes stale, or is watched to the end, has the launch's two lines", () => {
  const { flight } = resumeSent(STARTED);
  const late = followed(flight, status(launch("spawning", { stale: true })));
  assert.deepEqual([late.phase, back(late), texts(late)],
                   ["late", true, ["Not started yet, and it should have been by now. Launches, below, lists it."]]);
  assert.deepEqual(texts(followed(late, status(launch("started", { slot: "3" })), clock)), ["Resumed in slot 3 · 19:06"]);
  assert.deepEqual(texts(stopped(flight)), ["Stopped watching this launch. Launches, below, lists it."]);
});

test("a resume refused, used already, copied as a command or unanswered gives the button back", () => {
  const refused = resumeSent(ok({ refused: refusal("its session is live now", "attach to it instead: moxi slots attach 3", "live"),
                                  command: null }));
  assert.deepEqual([back(refused.flight), texts(refused.flight)],
                   [true, ["its session is live now. attach to it instead: moxi slots attach 3"]]);
  const used = resumeSent({ status: 409, data: { conflict: "the request for launch r9 was used already" } });
  assert.deepEqual([back(used.flight), texts(used.flight)], [true, ["the request for launch r9 was used already"]]);
  const command = resumeSent(ok({ refused: null, command: "moxi launcher resume 5f6e" }));
  assert.equal(command.copy, "moxi launcher resume 5f6e");
  const gone = resumeSent({ status: 0, data: null });
  assert.deepEqual([back(gone.flight), texts(gone.flight)], [true, ["The resume failed: no answer from the shell"]]);
});

// --- project preset agent names, button label and relabel ----------------------------------

test("parseAgentNames reads projects and seats, and rejects non-objects", () => {
  const parsed = parseAgentNames({
    state: "up", detail: null, comms: true, checked: true,
    projects: [{
      preset: "kestrel", next: "kestrel-helper", then: "kestrel-worker-1",
      names: [
        { name: "kestrel-lead", state: "running", source: "lead" },
        { name: "kestrel-helper", state: "next", source: "pattern" },
        { name: "kestrel-worker-1", state: "then", source: "pattern" },
      ],
    }],
    seats: [{ preset: "planner", identity: "planner", state: "running" }],
  });
  assert.equal(parsed.comms, true);
  assert.equal(parsed.checked, true);
  assert.equal(parsed.projects[0].next, "kestrel-helper");
  assert.equal(parsed.seats[0].state, "running");
  assert.equal(parseAgentNames(null), null);
  assert.equal(parseAgentNames({ state: "unknown" }), null);
});

test("nextAgentName names no name for a launch whose target's rows leave the identity row out", () => {
  const names = parseAgentNames({
    state: "up", detail: null, comms: true, checked: true,
    projects: [{ preset: "kestrel", next: "kestrel-helper", then: "kestrel-worker-1", names: [] }],
    seats: [],
  });
  const choice = { kind: "project", name: "kestrel" };
  const identity = { name: "identity", kind: "text", label: "Comms identity", doc: "", default: "",
                     needs_absent: true, shown: false,
                     targets: { acp: { needs_absent: false, shown: true, note: null } } };
  const catalog = { state: "up", detail: null, harnesses: [{ name: "grok", fields: [identity] }] };
  assert.equal(nextAgentName(names, choice, "", fieldsFor(catalog, "grok", "acp")), "kestrel-helper");
  assert.equal(nextAgentName(names, choice, "", fieldsFor(catalog, "grok")), "kestrel-helper");
  assert.equal(nextAgentName(names, choice, "", fieldsFor(catalog, "grok", "slot")), null);
  assert.equal(nextAgentName(names, choice, "", fieldsFor(catalog, "grok", "terminal")), null);
});

test("buttonWords labels a project preset from /api/agent-names and relabels when taken", () => {
  const slot = { target: "slot", slot: 2, named: false };
  const terminal = { target: "terminal" };
  const names = parseAgentNames({
    state: "up", detail: null, comms: true, checked: true,
    projects: [{ preset: "kestrel", next: "kestrel-helper", then: "kestrel-worker-1", names: [] }],
    seats: [],
  });
  const choice = { kind: "project", name: "kestrel" };
  assert.equal(nextAgentName(names, choice, ""), "kestrel-helper");
  assert.equal(nextAgentName(names, choice, "custom"), null);
  assert.equal(nextAgentName(names, { kind: "seat", name: "planner" }, ""), null);
  assert.equal(nextAgentName({ ...names, comms: false }, choice, ""), null);

  assert.equal(buttonWords(slot, "kestrel-helper"), "Launch kestrel-helper");
  assert.equal(buttonWords(slot, "kestrel-worker-1", "kestrel-helper"),
               "kestrel-helper was taken · Launch kestrel-worker-1");
  assert.equal(buttonWords(terminal, "kestrel-helper"), "Copy command for kestrel-helper");
  assert.equal(buttonWords(terminal, "kestrel-worker-1", "kestrel-helper"),
               "kestrel-helper was taken · Copy command for kestrel-worker-1");
  assert.equal(buttonWords(slot), "Launch in slot 2");
});

test("relabelOf triggers only when a project preset preview shifts the sequence-filled name", () => {
  const choice = { kind: "project", name: "kestrel" };
  const shifted = parsePreview({ ...PREVIEW, identity: "kestrel-worker-1", identity_filled: true });
  assert.deepEqual(relabelOf("kestrel-helper", shifted, choice),
                   { preset: "kestrel", was: "kestrel-helper", now: "kestrel-worker-1", taken: true,
                     harness: shifted.harness ?? "", target: shifted.target ?? "" });
  assert.equal(relabelOf("kestrel-worker-1", shifted, choice), null);
  assert.equal(relabelOf(null, shifted, choice), null);
  const explicit = parsePreview({ ...PREVIEW, identity: "kestrel-worker-1", identity_filled: false });
  assert.equal(relabelOf("kestrel-helper", explicit, choice), null);
  assert.equal(relabelOf("kestrel-helper", shifted, { kind: "seat", name: "planner" }), null);
});

test("a relabel says the name changed when the preview's name comes before the promised one", () => {
  const choice = { kind: "project", name: "kestrel" };
  const names = parseAgentNames({
    state: "up", comms: true, checked: true, seats: [],
    projects: [{ preset: "kestrel", next: "kestrel-helper", then: "kestrel-worker-1", names: [
      { name: "kestrel-lead", state: "running", source: "lead" },
      { name: "kestrel-helper", state: "next", source: "pattern" },
      { name: "kestrel-worker-1", state: "then", source: "pattern" },
    ] }],
  });
  const earlier = parsePreview({ ...PREVIEW, identity: "kestrel-lead", identity_filled: true });
  const changed = relabelOf("kestrel-helper", earlier, choice, names);
  assert.equal(changed.taken, false);
  const later = parsePreview({ ...PREVIEW, identity: "kestrel-worker-1", identity_filled: true });
  assert.equal(relabelOf("kestrel-helper", later, choice, names).taken, true);
  const beyond = parsePreview({ ...PREVIEW, identity: "kestrel-worker-3", identity_filled: true });
  assert.equal(relabelOf("kestrel-helper", beyond, choice, names).taken, true);
  const slot = { target: "slot", slot: 2, named: true };
  assert.equal(buttonWords(slot, "kestrel-lead", "kestrel-helper", false),
               "Name changed from kestrel-helper · Launch kestrel-lead");
});

test("a preview that fills no name drops the name from the button for its harness and place", () => {
  const choice = { kind: "project", name: "kestrel" };
  const nameless = parsePreview({ ...PREVIEW, harness: "claude", target: "headless", identity: null,
                                  identity_filled: false, warnings: ["agent name kestrel-helper is not filled: …"] });
  assert.deepEqual(relabelOf("kestrel-helper", nameless, choice),
                   { preset: "kestrel", was: "kestrel-helper", now: null, taken: false, harness: "claude",
                     target: "headless" });
  assert.equal(relabelOf(null, nameless, choice), null);
  assert.equal(buttonWords({ target: "headless" }, null, "kestrel-helper", false), "Launch headless");
});

test("launchBodyForPreview sends a sequence-filled identity in values and filled", () => {
  const base = { project_preset: "kestrel", values: { target: "slot" }, leave_out: ["identity", "brief"] };
  const filledPreview = parsePreview({ ...PREVIEW, identity: "kestrel-helper", identity_filled: true });
  assert.deepEqual(launchBodyForPreview(base, filledPreview), {
    project_preset: "kestrel",
    values: { target: "slot", identity: "kestrel-helper" },
    leave_out: ["brief"],
    filled: ["identity"],
  });
  const unfiledPreview = parsePreview({ ...PREVIEW, identity: "planner", identity_filled: false });
  assert.deepEqual(launchBodyForPreview(base, unfiledPreview), base);
});

test("a name filled in a scope is sent back and compared bare, as the ticket signs it", () => {
  const choice = { kind: "project", name: "kestrel" };
  const scoped = parsePreview({ ...PREVIEW, identity: "kestrel-lead", scope: "kestrel", identity_filled: true });
  const base = { project_preset: "kestrel", values: { target: "slot" }, leave_out: ["identity"] };
  assert.equal(launchBodyForPreview(base, scoped).values.identity, "kestrel-lead");
  assert.equal(relabelOf("kestrel-lead", scoped, choice), null);
});

// --- a session started in the cloud -----------------------------------------------------------

const CLOUD = { target: "cloud" };
const SHOP = { kind: "project", key: "shop" };
const WITH_CLOUD = { ...TARGETS, cloud_offered: true };

test("the listing offers the cloud only where it says so, slots read or not", () => {
  assert.equal(parseTargets(WITH_CLOUD).cloud, true);
  assert.equal(parseTargets(TARGETS).cloud, false);
  assert.equal(parseTargets({ ...TARGETS, cloud_offered: "yes" }).cloud, false);
  assert.equal(parseTargets(null).cloud, false);
  assert.equal(NO_TARGETS.cloud, false);
  assert.deepEqual(parseTargets({ ...NO_SLOTS, unread: true, cloud_offered: true }), { ...UNREAD_TARGETS, cloud: true });
  // The default is never the cloud.
  assert.deepEqual(parseTargets(WITH_CLOUD).default, SLOT_2);
});

test("the menu has a Cloud row after Headless only while the listing offers it", () => {
  assert.equal(runMenu(parseTargets(TARGETS), SLOT_2, clock).others.some((row) => row.lead === "Cloud"), false);
  const menu = runMenu(parseTargets(WITH_CLOUD), SLOT_2, clock);
  assert.deepEqual(menu.others.map((row) => row.lead), ["Your terminal", "Headless", "Cloud"]);
  assert.deepEqual(menu.others[2], { lead: "Cloud", words: CLOUD_SAYS, run: CLOUD, current: false });
  assert.equal(runMenu(parseTargets(WITH_CLOUD), CLOUD, clock).others[2].current, true);
});

test("the Cloud row is dim with its reason while Scratch is on the line or a brief file is set", () => {
  assert.equal(cloudDim(SHOP, null), null);
  assert.equal(cloudDim({ kind: "folder", path: "~/shop" }, ""), null);
  assert.equal(cloudDim(SCRATCH_PICK, null), CLOUD_NO_SCRATCH);
  assert.equal(cloudDim(SHOP, "/work/brief.md"), CLOUD_NO_FILE);
  assert.equal(CLOUD_NO_SCRATCH, "needs a project or a folder in a git checkout");
  assert.equal(CLOUD_NO_FILE, "starts from the text in the box; clear the brief file first");
  for (const why of [CLOUD_NO_SCRATCH, CLOUD_NO_FILE]) {
    const row = runMenu(parseTargets(WITH_CLOUD), SLOT_2, clock, why).others[2];
    assert.deepEqual([row.lead, row.words, row.run], ["Cloud", why, null]);
  }
});

test("a Cloud pick falls back to the default while it is dim or not offered, and comes back after", () => {
  const targets = parseTargets(WITH_CLOUD);
  assert.deepEqual(runOf(targets, CLOUD), CLOUD);
  assert.deepEqual(runOf(targets, CLOUD, cloudDim(SCRATCH_PICK, null)), SLOT_2);
  assert.deepEqual(runOf(targets, CLOUD, cloudDim(SHOP, "/work/brief.md")), SLOT_2);
  // The pick is held: a project back on the line brings Cloud back.
  assert.deepEqual(runOf(targets, CLOUD, cloudDim(SHOP, null)), CLOUD);
  assert.deepEqual(runOf(parseTargets(TARGETS), CLOUD), SLOT_2);
});

test("the button says a cloud start", () => {
  assert.equal(buttonWords(CLOUD), "Launch in the cloud");
  // A cloud session takes no comms name, so a project preset's next name is not promised.
  assert.equal(buttonWords(CLOUD, "kestrel-helper"), "Launch in the cloud");
});

test("a cloud start sends the place and the box's text, and nothing else", () => {
  const set = { brief: "fix the cart", model: "opus", permission_mode: "plan", handoff: "/work/h.md" };
  assert.deepEqual(cloudRequest(SHOP, set), { project: "shop", task: "fix the cart" });
  assert.deepEqual(cloudRequest({ kind: "folder", path: "~/shop" }, set), { cwd: "~/shop", task: "fix the cart" });
  assert.deepEqual(cloudRequest(SHOP, { brief: null }), { project: "shop" });
  assert.deepEqual(cloudRequest(SHOP, { brief: "" }), { project: "shop" });
  assert.deepEqual(cloudRequest(SCRATCH_PICK, {}), { scratch: true });
});

const cloudLine = (piece, state, text) => ({ piece, state, text });
const LINES = [cloudLine("project", "done", "shop"), cloudLine("loadout", "warning", "not pushed since its last change"),
               cloudLine("memory", "skipped", "not installed"), cloudLine("origin", "not-checked", "offline"),
               cloudLine("", "done", "a line with no piece")];
const LINK = "https://claude.ai/code/new?environment=env_1";

test("a started cloud session draws every line in order by its state, then the link", () => {
  assert.deepEqual(CLOUD_PRESSED.lines.map((line) => line.text), [CLOUD_STARTING]);
  assert.equal(inFlight(CLOUD_PRESSED), true);
  const flight = cloudStarted({ status: 200, data: { refused: null, lines: LINES, link: LINK, project: "shop" } });
  assert.equal(inFlight(flight), false);
  assert.equal(flight.started, false);
  assert.deepEqual(flight.lines.map((line) => [line.name, line.tone, line.text]), [
    ["cloud", "plain", "project: shop"],
    ["cloud", "warning", "loadout: not pushed since its last change"],
    ["cloud", "dim", "memory: not installed"],
    ["cloud", "dim", "origin: offline"],
    ["cloud", "plain", "a line with no piece"],
    ["cloud-ready", "plain",
     "Ready for shop. Open it to start the session on claude.ai, where you pick its mode and send the task."],
  ]);
  assert.equal(flight.lines[5].link, LINK);
});

test("a cloud refusal draws after the lines cloud gave, its problem alone with no hint", () => {
  const refused = { code: "cloud-refused", row: null, problem: "origin: not on GitHub", hint: "" };
  const flight = cloudStarted({ status: 200, data: { refused, lines: LINES.slice(0, 1), link: null, project: "shop" } });
  assert.deepEqual(flight.lines.map((line) => [line.name, line.tone, line.text]), [
    ["cloud", "plain", "project: shop"], ["refused", "problem", "origin: not on GitHub"]]);
  assert.equal(flight.lines.some((line) => line.link !== undefined), false);
  const own = { code: "no-cloud", row: null, problem: "cloud is not installed", hint: "moxi install cloud" };
  assert.deepEqual(cloudStarted({ status: 200, data: { refused: own, lines: [], link: null, project: null } }).lines
    .map((line) => line.text), ["cloud is not installed. moxi install cloud"]);
});

test("a cloud answer with no https link, or no answer, is a failure line", () => {
  for (const link of [null, "javascript:alert(1)", "http://claude.ai/x"]) {
    const flight = cloudStarted({ status: 200, data: { refused: null, lines: [], link, project: "shop" } });
    assert.deepEqual(flight.lines.map((line) => [line.name, line.tone]), [["failed", "problem"]]);
  }
  assert.match(cloudStarted({ status: 0, data: null }).lines[0].text, /^The cloud start failed: no answer from the shell/);
  const ready = cloudStarted({ status: 200, data: { refused: null, lines: [], link: LINK, project: null } });
  assert.match(ready.lines[0].text, /^Ready\. Open it/);
});

// --- the notes a cloud session gets ---------------------------------------------------------

const choice = (name, fields = {}) => ({ name, label: name, own: false, pickable: true, reason: "", ...fields });
const NOTES_ANSWER = {
  state: "up", detail: null, offered: true, available: true, reason: "", place_refused: null, refused: null,
  choices: [choice("shop", { own: true }), choice("books"), choice("cards"), choice("docs", { pickable: false, reason: "never exported" }),
            choice("maps")],
};
const notesOk = (data = NOTES_ANSWER) => parseNotesChoices({ status: 200, data });
const READ = notesOk();

test("the listing offers a notes pick only where it says so", () => {
  assert.equal(parseTargets({ ...WITH_CLOUD, cloud_notes_offered: true }).cloudNotes, true);
  assert.equal(parseTargets(WITH_CLOUD).cloudNotes, false);
  assert.equal(parseTargets({ ...WITH_CLOUD, cloud_notes_offered: "yes" }).cloudNotes, false);
  assert.equal(parseTargets(null).cloudNotes, false);
  assert.equal(NO_TARGETS.cloudNotes, false);
});

test("the notes choices are read in cloud's order, and a failed or refused read is none", () => {
  assert.deepEqual(READ.choices.map((row) => row.name), ["shop", "books", "cards", "docs", "maps"]);
  assert.deepEqual(READ.choices[3], { name: "docs", label: "docs", own: false, pickable: false, reason: "never exported" });
  assert.deepEqual(notesOk({ ...NOTES_ANSWER, choices: [{ name: "x", own: "yes" }, { label: "no name" }] }).choices,
                   [{ name: "x", label: "x", own: false, pickable: false, reason: "" }]);
  const away = notesOk({ ...NOTES_ANSWER, available: false, reason: "notes is not installed", choices: [] });
  assert.deepEqual([away.available, away.reason], [false, "notes is not installed"]);
  assert.equal(notesOk({ ...NOTES_ANSWER, place_refused: "the notes repo" }).placeRefused, "the notes repo");
  assert.equal(READ.placeRefused, null);
  assert.equal(parseNotesChoices({ status: 500, data: NOTES_ANSWER }), null);
  assert.equal(notesOk({ ...NOTES_ANSWER, state: "failed" }), null);
  assert.equal(notesOk({ ...NOTES_ANSWER, refused: { code: "bad-value", problem: "p", hint: "h", row: null } }), null);
});

test("the notes read names a project or a folder, and nothing else", () => {
  assert.equal(notesQuery(SHOP), "project=shop");
  assert.equal(notesQuery({ kind: "folder", path: "~/my shop" }), "cwd=~%2Fmy%20shop");
  assert.equal(notesQuery(SCRATCH_PICK), null);
  assert.equal(notesQuery(null), null);
});

test("the notes face names the own row first, then the others, past two as +N", () => {
  assert.equal(notesFace(READ, NOTES_DEFAULT), "shop");
  assert.equal(notesFace(READ, { own: true, others: ["cards"] }), "shop, cards");
  assert.equal(notesFace(READ, { own: false, others: ["cards", "books"] }), "books, cards");
  assert.equal(notesFace(READ, { own: true, others: ["maps", "books", "cards"] }), "shop, books +2");
  assert.equal(notesFace(READ, { own: false, others: [] }), NOTES_NONE);
  // A pick the answer can't give is not named.
  assert.equal(notesFace(READ, { own: false, others: ["docs"] }), NOTES_NONE);
});

test("the notes menu gives the own row its words and dims a row cloud can't give", () => {
  const rows = notesMenu(READ, { own: true, others: ["books"] });
  assert.deepEqual(rows.map((row) => [row.name, row.checked, row.dim, row.words]), [
    ["shop", true, false, OWN_NOTES_WORDS], ["books", true, false, ""], ["cards", false, false, ""],
    ["docs", false, true, "never exported"], ["maps", false, false, ""]]);
});

test("a click picks and unpicks a row, the own row included", () => {
  let picks = notesToggled(NOTES_DEFAULT, { name: "books", own: false });
  assert.deepEqual(picks, { own: true, others: ["books"] });
  picks = notesToggled(picks, { name: "shop", own: true });
  assert.deepEqual(picks, { own: false, others: ["books"] });
  assert.deepEqual(notesToggled(picks, { name: "books", own: false }), { own: false, others: [] });
});

test("nothing is sent at cloud's default, and only what differs from it otherwise", () => {
  assert.deepEqual(notesSent(READ, NOTES_DEFAULT), {});
  assert.deepEqual(notesSent(READ, { own: true, others: ["maps", "books"] }), { notes: ["books", "maps"] });
  assert.deepEqual(notesSent(READ, { own: false, others: [] }), { own_notes: false });
  assert.deepEqual(notesSent(READ, { own: true, others: ["docs", "gone"] }), {});
  // An own row cloud doesn't list, or can't give, is never left out by the press.
  const noOwn = notesOk({ ...NOTES_ANSWER, choices: NOTES_ANSWER.choices.slice(1) });
  assert.deepEqual(notesSent(noOwn, { own: false, others: [] }), {});
  const ownAway = notesOk({ ...NOTES_ANSWER, choices: [choice("shop", { own: true, pickable: false, reason: "never exported" })] });
  assert.deepEqual(notesSent(ownAway, { own: false, others: [] }), {});
});

test("a cloud start carries the notes sent, and the same body as before at the default", () => {
  const set = { brief: "fix the cart" };
  assert.deepEqual(cloudRequest(SHOP, set, {}), cloudRequest(SHOP, set));
  assert.deepEqual(cloudRequest(SHOP, set, { notes: ["books"], own_notes: false }),
                   { project: "shop", task: "fix the cart", notes: ["books"], own_notes: false });
  assert.deepEqual(cloudRequest(SHOP, set, { notes: [] }), { project: "shop", task: "fix the cart" });
});

test("a place change picks the own row again and keeps only the picks the new answer gives", () => {
  const moved = notesMoved({ own: false, others: ["books", "cards", "docs"] });
  assert.deepEqual(moved, { own: true, others: ["books", "cards", "docs"] });
  const there = notesOk({ ...NOTES_ANSWER, choices: [choice("home", { own: true }), choice("cards"),
                                                     choice("books", { pickable: false, reason: "no session can reach it" })] });
  assert.deepEqual(notesKept(there, moved), { own: true, others: ["cards"] });
  // A held name that is the new place's own row is let go too.
  const own = notesOk({ ...NOTES_ANSWER, choices: [choice("cards", { own: true })] });
  assert.deepEqual(notesKept(own, { own: true, others: ["cards"] }), { own: true, others: [] });
});

test("the dim line names the notes picked while they can be", () => {
  assert.match(CLOUD_NOTES_NOTE, /the notes picked here/);
});

// --- a launch on turns' ACP host: the Sessions page ----------------------------------------

const SESSIONS = { target: "acp" };
const MODES = (acp) => [{ target: "acp", mode: acp, fixed: [] }, { target: "terminal", mode: "interactive", fixed: [] }];

test("the menu has a Sessions page row while the form names an acp mode, or while it is picked", () => {
  assert.equal(acpOffered(MODES("acp")), true);
  assert.equal(acpOffered(MODES(null)), false);
  assert.equal(acpOffered([]), false);
  assert.deepEqual(runMenu(parseTargets(WITH_CLOUD), SLOT_2, clock, null, true).others.map((row) => row.lead),
                   ["Your terminal", "Headless", SESSIONS_PAGE, "Cloud"]);
  const row = runMenu(parseTargets(TARGETS), SLOT_2, clock, null, true).others[2];
  assert.deepEqual(row, { lead: "Sessions page", words: SESSIONS_SAYS, run: SESSIONS, current: false });
  assert.equal(runMenu(parseTargets(TARGETS), SESSIONS, clock, null, true).others[2].current, true);
  // Not offered, it is gone, unless it is the choice now.
  assert.equal(runMenu(parseTargets(TARGETS), SLOT_2, clock).others.some((one) => one.lead === SESSIONS_PAGE), false);
  const held = runMenu(parseTargets(TARGETS), SESSIONS, clock).others.find((one) => one.lead === SESSIONS_PAGE);
  assert.deepEqual([held.run, held.current], [SESSIONS, true]);
});

test("a Sessions page pick holds whatever the slots say, and the launch says acp", () => {
  for (const listing of [TARGETS, NONE_FREE, NO_SLOTS]) assert.deepEqual(runOf(parseTargets(listing), SESSIONS), SESSIONS);
  assert.deepEqual(runOf(parseTargets(TARGETS), SESSIONS, CLOUD_NO_SCRATCH), SESSIONS);
  const sent = launchRequest(FORM_FIELDS, null, SET, SESSIONS);
  assert.equal(sent.values.target, ACP);
  assert.equal("slot" in sent.values, false);
  assert.equal(buttonWords(SESSIONS), "Launch on the Sessions page");
  assert.equal(buttonWords(SESSIONS, "kestrel-3"), "Launch kestrel-3");
  assert.equal(runWords(SESSIONS), "on the Sessions page");
});

test("an acp launch is said to run on the Sessions page wherever the page says where", () => {
  // The preview.
  assert.equal(whereWords("acp"), ", on the Sessions page");
  assert.equal(whereWords("slot"), ", in a slot");
  assert.equal(whereWords("terminal"), ", in a terminal");
  // A running launch: in `agents`, on a seat's line, and its started line.
  assert.equal(runningWhere({ target: "acp", slot: null, project_key: null, folder: "" }), "on the Sessions page");
  const entry = { where: { target: "acp", slot: null, project_key: null, folder: "" } };
  assert.equal(runningWords(entry), "running on the Sessions page");
  assert.equal(startedWords(launch("started", { target: "acp", slot: null }), clock), "Started on the Sessions page · 19:06");
  // The session a resume address names.
  const past = { harness: "grok", target: "acp", slot: null, identity: null, project_key: "shop", cwd: "/work/shop",
                 created_at: "" };
  assert.equal(pastLine("s1", past, { projects: true, home: "/home/you", times: TIMES, now: 0 }), "grok · Sessions page · shop");
});

test("a row only the acp target takes is sent on it and not from a terminal", () => {
  const catalog = parseCatalog({ state: "up", detail: null, harnesses: [{ name: "toy", fields: [
    field("harness", { type: "enum", values: ["toy"] }), field("brief"), field("cwd", { type: "path" }),
    field("target", { type: "enum", values: ["acp", "headless", "slot", "terminal"], default: "terminal" }),
    field("identity", { needs_absent: true, shown: false, note: "toy launches take no comms name",
                        targets: { acp: { needs_absent: false, shown: true, note: null } } }),
  ] }] });
  const form = parseForm({ state: "up", detail: null, harness: "toy", refused: null, modes: MODES("acp"), accounts: [],
                           rows: [{ name: "identity", value: "", items: null, source: "shipped", withheld: false }] });
  const set = { brief: "go", identity: "kestrel" };
  const on = (target) => filledFields(fieldsFor(catalog, "toy", target), form, NO_PRESET);
  assert.equal(launchRequest(on("acp"), form, set, SESSIONS).values.identity, "kestrel");
  const terminal = launchRequest(on("terminal"), form, set, { target: "terminal" });
  assert.equal("identity" in terminal.values || terminal.leave_out.includes("identity"), false);
});


// --- the button in the box that says where a launch works ----------------------------------------

import { AGENT_OR_PROJECT, placeButton } from "../src/prompt-model.ts";

test("the place button names the place, and an agent beside it, for the eye and for a screen reader", () => {
  const home = "/home/alice";
  const known = { listed: [{ key: "moxi", kind: "project", root: "/srv/moxi" }, { key: "planner", kind: "agent", root: "/a/planner" }],
                  inbox: [] };
  const face = (pick, agent = null, slug = "") => placeButton(pick, agent, home, known, slug);
  assert.deepEqual(face({ kind: "project", key: "moxi" }),
                   { icon: "project", lead: "", dim: "", name: "moxi", label: "Where it works: Project moxi", title: "moxi" });
  assert.deepEqual(face({ kind: "project", key: "moxi" }, "planner"),
                   { icon: "session", lead: "planner in ", dim: "", name: "moxi",
                     label: "Where it works: Project moxi, agent planner", title: "moxi" });
  assert.deepEqual(face({ kind: "project", key: "planner" }, "planner"),
                   { icon: "session", lead: "", dim: "", name: "planner", label: "Where it works: Agent planner, agent planner",
                     title: "planner" });
  assert.deepEqual(face({ kind: "choose" }),
                   { icon: "project", lead: "", dim: "", name: AGENT_OR_PROJECT, label: "Where it works: Agent or project", title: "" });
  assert.equal(AGENT_OR_PROJECT, "Agent or project");
  const inbox = face({ kind: "inbox" }, null, "2026-11-26-paint");
  assert.deepEqual([inbox.icon, inbox.dim, inbox.name, inbox.title], ["home", "inbox/", "2026-11-26-paint", "inbox/2026-11-26-paint"]);
  assert.equal(face({ kind: "scratch" }).name, "Scratch");
  const deep = `/home/alice/${"d".repeat(30)}/${"e".repeat(30)}/${"f".repeat(30)}/leaf`;
  const folder = face({ kind: "folder", path: deep });
  assert.equal(folder.name, "leaf");
  assert.ok(folder.dim.includes("…"));
  assert.equal(folder.title, `~/${"d".repeat(30)}/${"e".repeat(30)}/${"f".repeat(30)}/leaf`);
  assert.equal(folder.label, `Where it works: Folder ${folder.title}`);
});
